#!/usr/bin/env bash
set -euo pipefail

# Configures and links the single-threaded MultiCraft WASM client.
# Requires emsdk and the outputs of scripts/build-deps.sh + scripts/fetch-multicraft.sh
# + scripts/apply-multicraft-patches.py + scripts/stage-assets.sh.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/versions.env
source "$ROOT/scripts/versions.env"

SRC="$ROOT/src/multicraft"
BUILD="$ROOT/build/multicraft-wasm"
PREFIX="${DEPS_PREFIX:-$ROOT/build/wasm-deps}"
DEPS_PREFIX="$PREFIX"
IRRLICHT_DIR="$ROOT/deps/irrlicht"
ASSETS="$ROOT/web-assets"
DIST="$ROOT/dist"
JOBS="${JOBS:-$(nproc)}"

if ! command -v emcc >/dev/null 2>&1; then
	echo "emcc not found in PATH; activate emsdk first" >&2
	exit 1
fi

EM_FLAGS_COMMON="-sUSE_SDL=3 -sMIN_WEBGL_VERSION=2 -sUSE_WEBGL2 -fwasm-exceptions -sALLOW_MEMORY_GROWTH=1 -sENVIRONMENT=web"
# Emscripten's libc++ exposes float math overloads (std::fabs/std::fmax) only
# through <cmath>; several engine files rely on them being visible.
EM_CXX_FLAGS="$EM_FLAGS_COMMON -include cmath"

# Emscripten link-time flags requested for this milestone, plus the shell,
# preloaded assets and runtime options required by the single-threaded main loop.
# Emscripten's OpenAL 1.1 implementation is backed by Web Audio and linked with
# -lopenal; libogg/libvorbis come from the wasm32 dependency prefix.
EM_LINK_FLAGS="$EM_FLAGS_COMMON -sFULL_ES3=1 -lidbfs.js -sFORCE_FILESYSTEM=1 -sNO_EXIT_RUNTIME=1 -sINITIAL_MEMORY=268435456 -sSTACK_SIZE=8388608 -lGL -lopenal --shell-file=$ROOT/web/shell.html --preload-file=$ASSETS@/game"

mkdir -p "$BUILD" "$DIST"

emcmake cmake -S "$SRC" -B "$BUILD" -G "Unix Makefiles" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_C_COMPILER=emcc \
	-DCMAKE_CXX_COMPILER=em++ \
	-DCMAKE_AR=emar \
	-DCMAKE_RANLIB=emranlib \
	-DCMAKE_C_FLAGS="$EM_FLAGS_COMMON" \
	-DCMAKE_CXX_FLAGS="$EM_CXX_FLAGS" \
	-DCMAKE_EXE_LINKER_FLAGS="$EM_LINK_FLAGS" \
	-DBUILD_CLIENT=ON \
	-DBUILD_SERVER=OFF \
	-DBUILD_UNITTESTS=OFF \
	-DENABLE_LUAJIT=OFF \
	-DENABLE_SYSTEM_GMP=OFF \
	-DENABLE_SYSTEM_JSONCPP=OFF \
	-DENABLE_CURL=OFF \
	-DENABLE_SOUND="${ENABLE_SOUND:-ON}" \
	-DENABLE_GETTEXT=OFF \
	-DENABLE_OPENSSL=OFF \
	-DENABLE_CURSES=OFF \
	-DENABLE_POSTGRESQL=OFF \
	-DENABLE_REDIS=OFF \
	-DENABLE_SPATIAL=OFF \
	-DENABLE_PROMETHEUS=OFF \
	-DENABLE_LEVELDB=OFF \
	-DENABLE_SQLITE=ON \
	-DENABLE_UPDATE_CHECKER=OFF \
	-DUSE_SDL=ON \
	-DENABLE_GLES=ON \
	-DRUN_IN_PLACE=OFF \
	-DCUSTOM_SHAREDIR=/game \
	-DCUSTOM_LOCALEDIR=/game/locale \
	-DIRRLICHT_SOURCE_DIR="$IRRLICHT_DIR" \
	-DIRRLICHT_INCLUDE_DIR="$IRRLICHT_DIR/include" \
	-DIRRLICHT_LIBRARY="$IRRLICHT_DIR/lib/Linux/libIrrlicht.a" \
	-DSQLITE3_INCLUDE_DIR="$PREFIX/include" \
	-DSQLITE3_LIBRARY="$PREFIX/lib/libsqlite3.a" \
	-DZSTD_INCLUDE_DIR="$PREFIX/include" \
	-DZSTD_LIBRARY="$PREFIX/lib/libzstd.a" \
	-DHAVE_ZSTD_INITCSTREAM=1 \
	-DZLIB_INCLUDE_DIR="$PREFIX/include" \
	-DZLIB_LIBRARY="$PREFIX/lib/libz.a" \
	-DZLIB_LIBRARY_RELEASE="$PREFIX/lib/libz.a" \
	-DZLIB_LIBRARY_DEBUG="$PREFIX/lib/libz.a" \
	-DFREETYPE_LIBRARY="$PREFIX/lib/libfreetype.a" \
	-DFREETYPE_INCLUDE_DIRS="$PREFIX/include/freetype2" \
	-DHARFBUZZ_INCLUDE_DIR="$PREFIX/include" \
	-DHARFBUZZ_LIBRARY="$PREFIX/lib/libharfbuzz.a" \
	-DOPENAL_INCLUDE_DIR="$PREFIX/include" \
	-DOPENAL_LIBRARY="" \
	-DOGG_INCLUDE_DIR="$PREFIX/include" \
	-DVORBIS_INCLUDE_DIR="$PREFIX/include" \
	-DOGG_LIBRARY="$PREFIX/lib/libogg.a" \
	-DVORBIS_LIBRARY="$PREFIX/lib/libvorbis.a" \
	-DVORBISFILE_LIBRARY="$PREFIX/lib/libvorbisfile.a" \
	-DWASM_EXTRA_LIBS="$PREFIX/lib/libjpeg.a;$PREFIX/lib/libfreetype.a"

if ! cmake --build "$BUILD" -j"$JOBS" 2>&1 | tee "$BUILD/build.log"; then
	echo "==================== BUILD ERRORS ===================="
	grep -n -C 4 -E "error:|fatal error|undefined symbol|CMake Error" "$BUILD/build.log" | head -300 || true
	exit 1
fi

HTML_PATH="$(find "$BUILD" "$SRC/bin" -maxdepth 3 -name 'multicraft.html' 2>/dev/null | head -n 1 || true)"
if [ -z "$HTML_PATH" ]; then
	echo "multicraft.html was not produced" >&2
	find "$BUILD" "$SRC/bin" -maxdepth 4 -type f 2>/dev/null | head -100 >&2 || true
	exit 1
fi

OUT_DIR="$(dirname "$HTML_PATH")"
rm -rf "$DIST"/*
cp -a "$OUT_DIR"/multicraft.* "$DIST/"
# Copy assets that Emscripten emits next to the html/js/wasm/data bundle.
for f in multicraft.data multicraft.wasm multicraft.js multicraft.html; do
	if [ -f "$OUT_DIR/$f" ]; then cp -a "$OUT_DIR/$f" "$DIST/"; fi
done
# If --preload-file generated the data file under a different name, gather it too.
find "$OUT_DIR" -maxdepth 1 -name '*.data' -exec cp -a {} "$DIST/" \;

echo "==> WASM build ready in $DIST"
ls -lh "$DIST"
for f in multicraft.wasm multicraft.data; do
	if [ -f "$DIST/$f" ]; then
		echo "==> $f: $(du -h "$DIST/$f" | cut -f1) ($(wc -c < "$DIST/$f" | tr -d ' ') bytes)"
	fi
done
