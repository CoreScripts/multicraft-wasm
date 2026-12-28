# MultiCraft WASM (single-threaded)

A reproducible single-threaded WebAssembly build of
[MultiCraft](https://github.com/MultiCraft/MultiCraft) for the browser, using
MoNTE48/Irrlicht's SDL branch with the GLES3/WebGL2 driver. The build needs no
`SharedArrayBuffer`, no `-pthread`, no JSPI, no WasmFS and no COOP/COEP headers,
so it can be hosted on GitHub Pages or any static host.

## Pinned dependencies

| Component | Source | Pin |
| --- | --- | --- |
| MultiCraft | `MultiCraft/MultiCraft` | `ef757b6d30f55d46d37d48848c05e81f974ae2d5` (`main`) |
| Irrlicht | `MoNTE48/Irrlicht` branch `SDL` | `b1443fe263776523adf936c835e79d900849935f` |
| zlib | zlib | `1.3.1` |
| libjpeg-turbo | libjpeg-turbo | `3.0.4` |
| zstd | facebook/zstd | `1.5.6` |
| SQLite amalgamation | sqlite.org | `3.46.1` (`3460100`) |
| FreeType | freetype | `2.13.3` |

The renderer is pinned to `MoNTE48/Irrlicht` (not `minetest/irrlicht`), checked
out at `deps/irrlicht`, with headers at `deps/irrlicht/include` and the
Emscripten static library copied to `deps/irrlicht/lib/Linux/libIrrlicht.a`.

## Repository layout

- `.github/workflows/wasm-build.yml` — installs Emscripten, builds the
  dependencies and Irrlicht, applies the minimal single-threaded patches,
  stages `/game`, links the WASM client and uploads `dist/` as a downloadable
  Actions artifact.
- `scripts/versions.env` — pinned commits and source versions.
- `scripts/build-deps.sh` — builds zlib, libjpeg-turbo, zstd, SQLite,
  FreeType and `libIrrlicht.a` for wasm32.
- `scripts/fetch-multicraft.sh` — checks out the pinned MultiCraft commit into
  `src/multicraft`.
- `scripts/apply-multicraft-patches.py` — applies the anchored minimal patches
  (single-threaded loop, server/mesh/emerge stepping, WebGL2/OGLES2 selection,
  no X11, Emscripten paths, IDBFS save tree).
- `scripts/stage-assets.sh` — builds `web-assets/` for `--preload-file
  web-assets@/game`.
- `scripts/build-multicraft.sh` — configures and links the `.html`/`.js`/
  `.wasm`/`.data` bundle into `dist/`.
- `web/shell.html` — dark browser shell mounting IDBFS at `/save` and syncing
  it on load, on world saves, periodically, and on `visibilitychange`/
  `pagehide`. Append `?trace=1` to the page URL to log startup and frame
  milestones into the on-screen Debug panel.

## Build configuration

CMake options:

```text
BUILD_CLIENT=ON BUILD_SERVER=OFF BUILD_UNITTESTS=OFF
ENABLE_LUAJIT=OFF ENABLE_SYSTEM_GMP=OFF ENABLE_SYSTEM_JSONCPP=OFF
ENABLE_CURL=OFF ENABLE_SOUND=OFF ENABLE_GETTEXT=OFF ENABLE_OPENSSL=OFF
ENABLE_CURSES=OFF ENABLE_POSTGRESQL=OFF ENABLE_REDIS=OFF
ENABLE_SPATIAL=OFF ENABLE_PROMETHEUS=OFF ENABLE_LEVELDB=OFF
ENABLE_SQLITE=ON ENABLE_UPDATE_CHECKER=OFF USE_SDL=ON ENABLE_GLES=ON
RUN_IN_PLACE=OFF CUSTOM_SHAREDIR=/game CUSTOM_LOCALEDIR=/game/locale
IRRLICHT_SOURCE_DIR=<abs>/deps/irrlicht
```

Emscripten flags:

```text
-sUSE_SDL=3 -sMIN_WEBGL_VERSION=2 -sUSE_WEBGL2 -lidbfs.js
-sFORCE_FILESYSTEM=1 -fwasm-exceptions -sALLOW_MEMORY_GROWTH=1
-sENVIRONMENT=web
```

Additional link-only flags required by the single-threaded main loop, GLES3
client-side arrays and static shell: `-sFULL_ES3=1 -sNO_EXIT_RUNTIME=1
-sINITIAL_MEMORY=268435456 -sSTACK_SIZE=1048576 -lGL
--shell-file=web/shell.html --preload-file=web-assets@/game`. No `-pthread`,
`-sPROXY_TO_PTHREAD`, `-sPTHREAD_POOL_SIZE`, `-sJSPI`, or `-sWASMFS=1` are
used.

## Runtime layout

- Read-only preloaded MEMFS: `path_share = /game` containing `builtin`,
  `games/devtest` (or `games/minetest_game` when present), `textures/base/pack`,
  `fonts`, `client/shaders`, and `client/shaders/Irrlicht/Common/CDriverCommon.*`.
- Writable IDBFS at `/save`:
  - `path_user = /save/.multicraft`
  - `path_cache = /save/.multicraft/cache`
  - default world at `/save/.multicraft/worlds/world` (SQLite map/player/auth
    databases).
- On boot the shell mounts IDBFS and runs `FS.syncfs(true, ...)`; the C++
  bootstrap waits for that callback before creating any files. `syncfs(false)`
  is called after world saves, every 15 seconds, on `visibilitychange`/
  `pagehide`, and when the game shuts down.

## Building and running

Push to `main` or run the `wasm-build` workflow manually. Download the
`dist/` artifact from the Actions run and serve it from any static host, for
example:

```sh
python3 -m http.server 8080 -d dist
```

Then open `http://localhost:8080/multicraft.html`.

## GitHub Pages deployment

The workflow deploys every successful `main` build to GitHub Pages with
`actions/upload-pages-artifact` and `actions/deploy-pages`. The static site
contains `index.html` (a copy of `multicraft.html`), `multicraft.js`,
`multicraft.wasm` and `multicraft.data`. No COOP/COEP headers or service
worker are required.

Before the first deployment, enable Pages once in the repository:
**Settings → Pages → Build and deployment → Source: GitHub Actions**. The
live site is then published at:

```text
https://corescripts.github.io/multicraft-wasm/
```

## Verification checklist (singleplayer save survives reload)

1. Open the deployed/static `multicraft.html` in a browser and wait for the
   `devtest` world to load.
2. Break/place a block or move in the world, then open the pause menu and
   wait for a save interval, or stay in the world for at least 15 seconds and
   return to the page after a `visibilitychange`.
3. Reload the page completely (not just reload the canvas) and verify
   `/save/.multicraft/worlds/world` was restored: the world, player position
   and edited blocks persist, and `debug.txt` in `/save/.multicraft/` appends
   across loads.
4. Check DevTools → Application → IndexedDB shows a database named `/save`.
5. Verify the page loads on a static host without `Cross-Origin-Opener-Policy`
   or `Cross-Origin-Embedder-Policy` headers.
