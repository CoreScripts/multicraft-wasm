# Patches

The single-threaded Emscripten patches are kept as an anchored Python patcher
(`scripts/apply-multicraft-patches.py`) rather than free-form diffs so they
fail loudly if the pinned MultiCraft commit changes. The workflow checks out
`MultiCraft/MultiCraft` at
`ef757b6d30f55d46d37d48848c05e81f974ae2d5`, then applies these changes:

- `src/CMakeLists.txt`: Emscripten platform/library handling (SDL3 port, no
  X11/JPEG/PNG link discovery, no `-lpthread`, FreeType from the WASM deps
  prefix, `.html` target suffix, extra static libjpeg link).
- `src/main.cpp`: browser bootstrap waiting for IDBFS before touching `/save`;
  heap `ClientLauncher`; Emscripten defaults (`address=""`,
  `video_driver=ogles2`, `go=true`, staged default game).
- `src/porting.cpp`: `/game` share path and `/save/.multicraft` user/cache
  paths; `crypto.getRandomValues` randomness; no signal thread; no external
  browser launcher.
- `src/client/clientlauncher.h/.cpp`: `ClientLauncher::wasm_run()` driving the
  game from `emscripten_set_main_loop_arg(..., fps=0, simulate_infinite_loop=false)`.
- `src/client/renderingengine.cpp`: exclude X11 (`XORG_USED`), force
  `EDT_OGLES2` on Emscripten, report SDL/Irrlicht device failure.
- `src/client/game.h/.cpp`: `Game::runFrame()` as a single browser frame,
  non-blocking `FpsControl::limit`, heap-owned `Game` with
  `wasm_game_start`/`wasm_game_frame`/`wasm_game_shutdown`.
- `src/client/client.cpp`: drive mesh generation synchronously from
  `Client::step()`.
- `src/client/mesh_generator_thread.h/.cpp`: bounded `stepWasm()` replacing
  the mesh worker thread.
- `src/threading/sdl_thread.h/.cpp`: no worker thread creation on Emscripten;
  main-thread semantics for `Thread` and single CPU count.
- `src/threading/sdl_semaphore.h/.cpp`: counter-based semaphore on Emscripten
  instead of `SDL_CreateSemaphore` (which fails without pthreads).
- `src/server.cpp`: no `ServerThread`; `Server::step()` runs
  `AsyncRunStep()`/`Receive()` directly for the local-link singleplayer path;
  triggers IDBFS sync after world saves.
- `src/emerge.h/.cpp`: cooperative `EmergeManager::step()`/`EmergeThread::runOne()`
  replacing emerge worker threads.
- `src/gui/guiEngine.cpp`: non-blocking wait guards (the main menu is bypassed
  in the first browser singleplayer milestone).
