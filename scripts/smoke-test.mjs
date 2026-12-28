import { chromium } from 'playwright';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';

const siteDir = path.resolve(process.argv[2] || 'site');
const logFile = path.resolve(process.argv[3] || 'smoke-test.log');
const screenshotFile = path.resolve(process.argv[4] || 'smoke-test.png');

const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.wasm': 'application/wasm',
  '.data': 'application/octet-stream',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.png': 'image/png',
};

const lines = [];
function log(line) {
  const text = String(line);
  lines.push(text);
  console.log(text);
}

let server;
let browser;
let exitCode = 1;

try {
  if (!fs.existsSync(path.join(siteDir, 'index.html'))) {
    throw new Error(`index.html not found in ${siteDir}`);
  }

  server = http.createServer((req, res) => {
    try {
      const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
      let rel = urlPath === '/' ? '/index.html' : urlPath;
      const filePath = path.resolve(siteDir, '.' + rel);
      if (!filePath.startsWith(siteDir)) {
        res.writeHead(403);
        res.end('forbidden');
        return;
      }
      if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
        res.writeHead(404);
        res.end('not found');
        return;
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, {
        'Content-Type': mimeTypes[ext] || 'application/octet-stream',
        'Cache-Control': 'no-store',
      });
      fs.createReadStream(filePath).pipe(res);
    } catch (err) {
      res.writeHead(500);
      res.end(String(err));
    }
  });

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const port = server.address().port;
  const url = `http://127.0.0.1:${port}/index.html`;
  log(`Serving ${siteDir} at ${url}`);

  browser = await chromium.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-dev-shm-usage',
      '--ignore-gpu-blocklist',
      '--enable-unsafe-swiftshader',
      '--use-gl=angle',
      '--use-angle=swiftshader',
      '--enable-webgl',
    ],
  });
  const context = await browser.newContext({ viewport: { width: 1024, height: 768 } });
  const page = await context.newPage();

  const browserLogs = [];
  page.on('console', (msg) => {
    const text = `[console.${msg.type()}] ${msg.text()}`;
    browserLogs.push(text);
  });
  page.on('pageerror', (err) => {
    const text = `[pageerror] ${err && (err.stack || err.message) ? (err.stack || err.message) : err}`;
    browserLogs.push(text);
  });
  page.on('requestfailed', (req) => {
    const text = `[requestfailed] ${req.url()} ${req.failure() ? req.failure().errorText : ''}`;
    browserLogs.push(text);
  });
  let pageCrashed = false;
  page.on('crash', () => {
    pageCrashed = true;
    browserLogs.push('[page.crash] Renderer process crashed');
  });

  await page.goto(url, { waitUntil: 'load', timeout: 180000 });

  async function inspect() {
    return page.evaluate(() => {
      const status = document.getElementById('status');
      const debugLog = document.getElementById('debug-log');
      const body = document.body ? document.body.innerText : '';
      const debugText = debugLog ? debugLog.innerText : '';
      const canvas = document.getElementById('canvas');
      const hidden = !!(status && status.classList.contains('hidden'));
      const statusError = !!(status && status.classList.contains('error'));
      const fatal = /RuntimeError|Aborted\(\)|Unreachable code|wasm-function|\[error\]/i.test(debugText) ||
        /RuntimeError|Aborted\(\)|Unreachable code/i.test(body);
      return {
        hidden,
        statusError,
        fatal,
        statusText: status ? status.innerText : '',
        debugText,
        bodyText: body,
        soundInitialized: /Audio: Global Initialized/.test(debugText),
        soundDummy: /Using dummy audio/.test(debugText) || /Sound disabled/.test(debugText),
        canvas: canvas ? { width: canvas.width, height: canvas.height } : null,
      };
    });
  }

  const start = Date.now();
  let state = null;
  while (Date.now() - start < 360000) {
    if (pageCrashed) {
      state = Object.assign({}, state || {}, { hidden: false, fatal: true });
      break;
    }
    try {
      state = await inspect();
    } catch (err) {
      browserLogs.push(`[inspect.error] ${err && (err.message || err)}`);
      state = Object.assign({}, state || {}, { hidden: false, fatal: true });
      break;
    }
    if (state.hidden || state.statusError || state.fatal) {
      break;
    }
    await page.waitForTimeout(500);
  }

  // Give the game time to run real frames and mapgen work (catch crashes after load).
  if (state && state.hidden && !state.fatal && !pageCrashed) {
    await page.waitForTimeout(35000);
    try {
      state = pageCrashed ? Object.assign({}, state, { fatal: true }) : await inspect();
    } catch (err) {
      browserLogs.push(`[inspect.error] ${err && (err.message || err)}`);
      state = Object.assign({}, state, { fatal: true });
    }
  }

  log('=== SMOKE STATE ===');
  log(JSON.stringify({
    hidden: state ? state.hidden : false,
    statusError: state ? state.statusError : false,
    fatal: state ? state.fatal : false,
    soundInitialized: state ? state.soundInitialized : false,
    soundDummy: state ? state.soundDummy : false,
    statusText: state ? state.statusText : '',
    canvas: state ? state.canvas : null,
  }, null, 2));
  if (state && state.debugText) {
    log('=== DEBUG LOG ===');
    log(state.debugText.slice(-20000));
  }
  if (state && state.bodyText) {
    log('=== BODY TEXT ===');
    log(state.bodyText.slice(-4000));
  }

  // Print a concise, readable slice of browser logs (dedupe repeated WebGL warnings).
  log('=== FILTERED BROWSER LOGS ===');
  const seen = new Map();
  const interesting = [];
  for (const line of browserLogs) {
    if (/vertexAttribPointer|no buffer is bound to enabled attribute|too many errors/i.test(line)) {
      const key = line.slice(0, 120);
      seen.set(key, (seen.get(key) || 0) + 1);
      continue;
    }
    interesting.push(line);
  }
  for (const [line, count] of seen) {
    log(`${line} (x${count})`);
  }
  for (const line of interesting.slice(-500)) {
    log(line);
  }
  log(`Total browser log lines: ${browserLogs.length}`);

  try {
    await page.screenshot({ path: screenshotFile, fullPage: false });
    log(`Saved screenshot to ${screenshotFile}`);
  } catch (err) {
    log(`Screenshot failed: ${err && (err.message || err)}`);
  }

  let passed = !!(state && state.hidden && !state.statusError && !state.fatal && !pageCrashed);

  // Touch controls overlay, settings toggle and synthetic input check.
  if (passed) {
    try {
      const touchCheck = await page.evaluate(async () => {
        const settingsBtn = document.getElementById('settings-toggle');
        const panel = document.getElementById('settings-panel');
        const sw = document.getElementById('touch-switch');
        const controls = document.getElementById('touch-controls');
        const up = document.getElementById('tc-up');
        if (!settingsBtn || !panel || !sw || !controls || !up) {
          return { ok: false, reason: 'touch controls DOM missing' };
        }
        const api = window.MultiCraftTouch;
        const detected = api ? api.isTouchDevice() : null;
        const before = sw.getAttribute('aria-checked');
        const beforeVisible = getComputedStyle(controls).display !== 'none';
        settingsBtn.click();
        const panelOpened = !panel.classList.contains('hidden');
        sw.click();
        const after = sw.getAttribute('aria-checked');
        const stored = (() => { try { return localStorage.getItem('multicraft.touchControls'); } catch (e) { return null; } })();
        const afterVisible = getComputedStyle(controls).display !== 'none';

        const events = [];
        const canvas = document.getElementById('canvas');
        const onKey = (ev) => events.push(ev.type + ':' + ev.code);
        canvas.addEventListener('keydown', onKey, true);
        canvas.addEventListener('keyup', onKey, true);
        const rect = up.getBoundingClientRect();
        const init = {
          bubbles: true, cancelable: true, pointerId: 91, pointerType: 'touch',
          isPrimary: true, button: 0, buttons: 1,
          clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2
        };
        try {
          up.dispatchEvent(new PointerEvent('pointerdown', init));
          up.dispatchEvent(new PointerEvent('pointerup', { ...init, buttons: 0 }));
        } catch (e) {}
        await new Promise((resolve) => setTimeout(resolve, 140));
        canvas.removeEventListener('keydown', onKey, true);
        canvas.removeEventListener('keyup', onKey, true);

        const keyDown = events.includes('keydown:KeyW');
        const keyUp = events.includes('keyup:KeyW');
        const expectedStored = after === 'true' ? 'on' : 'off';
        return {
          ok: panelOpened && before !== after && stored === expectedStored && afterVisible && keyDown && keyUp,
          detectedTouchDevice: detected,
          panelOpened,
          before,
          after,
          stored,
          beforeVisible,
          afterVisible,
          keyDown,
          keyUp,
          events,
        };
      });
      log('=== TOUCH CONTROLS CHECK ===');
      log(JSON.stringify(touchCheck, null, 2));
      if (!touchCheck.ok) {
        passed = false;
      } else {
        try {
          const touchShot = screenshotFile.replace(/\.png$/i, '') + '-touch.png';
          await page.screenshot({ path: touchShot, fullPage: false });
          log(`Saved touch controls screenshot to ${touchShot}`);
        } catch (err) {
          log(`Touch screenshot failed: ${err && (err.message || err)}`);
        }
      }
    } catch (err) {
      log(`Touch controls check failed: ${err && (err.message || err)}`);
      passed = false;
    }
  }

  log(`SMOKE TEST: ${passed ? 'PASS' : 'FAIL'}`);
  exitCode = passed ? 0 : 1;
} catch (err) {
  log(`Smoke test threw: ${err && (err.stack || err.message) ? (err.stack || err.message) : err}`);
  exitCode = 1;
} finally {
  try {
    if (browser) await browser.close();
  } catch (err) {}
  try {
    if (server) server.close();
  } catch (err) {}
  try {
    fs.writeFileSync(logFile, lines.join('\n') + '\n');
  } catch (err) {}
}

process.exit(exitCode);
