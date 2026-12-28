#!/usr/bin/env bash
set -euo pipefail

# Builds the WebAssembly dependencies for a single-threaded MultiCraft build:
# zlib, libjpeg-turbo, zstd, sqlite3, freetype, libogg/libvorbis, and
# MoNTE48/Irrlicht (SDL branch).
# Requires emsdk to be active in PATH (source emsdk_env.sh first).
# Usage: scripts/build-deps.sh

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/versions.env
source "$ROOT/scripts/versions.env"

BUILD_DIR="$ROOT/build"
DEPS_PREFIX="${DEPS_PREFIX:-$ROOT/build/wasm-deps}"
DOWNLOAD_DIR="$BUILD_DIR/downloads"
IRRLICHT_DIR="$ROOT/deps/irrlicht"
JOBS="${JOBS:-$(nproc)}"
WASM_EXC="-fwasm-exceptions"

mkdir -p "$BUILD_DIR" "$DEPS_PREFIX/include" "$DEPS_PREFIX/lib" "$DOWNLOAD_DIR"

if ! command -v emcc >/dev/null 2>&1; then
	echo "emcc not found in PATH; activate emsdk first" >&2
	exit 1
fi

fetch_tarball() {
	local url="$1"
	local dest="$2"
	if [ ! -f "$dest" ]; then
		echo "==> Downloading $url"
		curl -fL --retry 3 -o "$dest" "$url"
	fi
}

# Make sure the Emscripten SDL3 port headers and library are installed before
# any dependency or project source includes <SDL3/SDL.h>.
trigger_port() {
	local port="$1"
	embuilder build "$port" >/dev/null 2>&1 || true
}

trigger_port sdl3
trigger_port zlib

echo "==> Building zlib $ZLIB_VERSION for wasm32"
ZLIB_TAR="$DOWNLOAD_DIR/zlib-$ZLIB_VERSION.tar.gz"
fetch_tarball "https://github.com/madler/zlib/releases/download/v$ZLIB_VERSION/zlib-$ZLIB_VERSION.tar.gz" "$ZLIB_TAR"
rm -rf "$BUILD_DIR/zlib-$ZLIB_VERSION"
tar -xzf "$ZLIB_TAR" -C "$BUILD_DIR"
(
	cd "$BUILD_DIR/zlib-$ZLIB_VERSION"
	mkdir -p build-wasm
	cd build-wasm
	for src in adler32 compress crc32 deflate gzclose gzlib gzread gzwrite infback inffast inflate inftrees trees uncompr zutil; do
		emcc -O3 $WASM_EXC -DHAVE_UNISTD_H -I.. -c "../$src.c" -o "$src.o"
	done
	emar rcs "$DEPS_PREFIX/lib/libz.a" ./*.o
	cp ../zconf.h ../zlib.h "$DEPS_PREFIX/include/"
)

echo "==> Building libjpeg-turbo $LIBJPEG_TURBO_VERSION for wasm32"
JPEG_TAR="$DOWNLOAD_DIR/libjpeg-turbo-$LIBJPEG_TURBO_VERSION.tar.gz"
fetch_tarball "https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/$LIBJPEG_TURBO_VERSION/libjpeg-turbo-$LIBJPEG_TURBO_VERSION.tar.gz" "$JPEG_TAR"
rm -rf "$BUILD_DIR/libjpeg-turbo-$LIBJPEG_TURBO_VERSION"
tar -xzf "$JPEG_TAR" -C "$BUILD_DIR"
emcmake cmake -S "$BUILD_DIR/libjpeg-turbo-$LIBJPEG_TURBO_VERSION" -B "$BUILD_DIR/build-libjpeg-turbo" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DENABLE_SHARED=OFF \
	-DENABLE_STATIC=ON \
	-DWITH_SIMD=OFF \
	-DWITH_TURBOJPEG=OFF \
	-DWITH_TOOLS=OFF \
	-DWITH_TESTS=OFF \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC"
cmake --build "$BUILD_DIR/build-libjpeg-turbo" -j"$JOBS"
cmake --install "$BUILD_DIR/build-libjpeg-turbo"

echo "==> Building zstd $ZSTD_VERSION for wasm32"
ZSTD_TAR="$DOWNLOAD_DIR/zstd-$ZSTD_VERSION.tar.gz"
fetch_tarball "https://github.com/facebook/zstd/releases/download/v$ZSTD_VERSION/zstd-$ZSTD_VERSION.tar.gz" "$ZSTD_TAR"
rm -rf "$BUILD_DIR/zstd-$ZSTD_VERSION"
tar -xzf "$ZSTD_TAR" -C "$BUILD_DIR"
emcmake cmake -S "$BUILD_DIR/zstd-$ZSTD_VERSION/build/cmake" -B "$BUILD_DIR/build-zstd" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DZSTD_BUILD_SHARED=OFF \
	-DZSTD_BUILD_STATIC=ON \
	-DZSTD_BUILD_PROGRAMS=OFF \
	-DZSTD_BUILD_TESTS=OFF \
	-DZSTD_BUILD_CONTRIB=OFF \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC"
cmake --build "$BUILD_DIR/build-zstd" -j"$JOBS"
cmake --install "$BUILD_DIR/build-zstd"

echo "==> Building SQLite $SQLITE_VERSION for wasm32"
SQLITE_ZIP="$DOWNLOAD_DIR/sqlite-amalgamation-$SQLITE_VERSION.zip"
fetch_tarball "https://www.sqlite.org/$SQLITE_YEAR/sqlite-amalgamation-$SQLITE_VERSION.zip" "$SQLITE_ZIP"
rm -rf "$BUILD_DIR/sqlite-amalgamation-$SQLITE_VERSION"
unzip -q "$SQLITE_ZIP" -d "$BUILD_DIR"
(
	cd "$BUILD_DIR/sqlite-amalgamation-$SQLITE_VERSION"
	emcc -O3 $WASM_EXC -c sqlite3.c -o sqlite3.o \
		-DSQLITE_THREADSAFE=0 \
		-DSQLITE_OMIT_LOAD_EXTENSION \
		-DSQLITE_DEFAULT_MEMSTATUS=0 \
		-DSQLITE_DISABLE_LFS
	emar rcs "$DEPS_PREFIX/lib/libsqlite3.a" sqlite3.o
	cp sqlite3.h "$DEPS_PREFIX/include/"
)

echo "==> Building FreeType $FREETYPE_VERSION for wasm32"
FT_TAR="$DOWNLOAD_DIR/freetype-$FREETYPE_TAG.tar.gz"
fetch_tarball "https://github.com/freetype/freetype/archive/refs/tags/$FREETYPE_TAG.tar.gz" "$FT_TAR"
rm -rf "$BUILD_DIR/freetype-$FREETYPE_TAG"
tar -xzf "$FT_TAR" -C "$BUILD_DIR"
emcmake cmake -S "$BUILD_DIR/freetype-$FREETYPE_TAG" -B "$BUILD_DIR/build-freetype" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DBUILD_SHARED_LIBS=OFF \
	-DFT_DISABLE_ZLIB=TRUE \
	-DFT_DISABLE_BZIP2=TRUE \
	-DFT_DISABLE_PNG=TRUE \
	-DFT_DISABLE_HARFBUZZ=TRUE \
	-DFT_DISABLE_BROTLI=TRUE \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC"
cmake --build "$BUILD_DIR/build-freetype" -j"$JOBS"
cmake --install "$BUILD_DIR/build-freetype"

echo "==> Building HarfBuzz $HARFBUZZ_VERSION for wasm32"
HB_TAR="$DOWNLOAD_DIR/harfbuzz-$HARFBUZZ_VERSION.tar.xz"
fetch_tarball "https://github.com/harfbuzz/harfbuzz/releases/download/$HARFBUZZ_VERSION/harfbuzz-$HARFBUZZ_VERSION.tar.xz" "$HB_TAR"
rm -rf "$BUILD_DIR/harfbuzz-$HARFBUZZ_VERSION"
tar -xJf "$HB_TAR" -C "$BUILD_DIR"
PKG_CONFIG_PATH="$DEPS_PREFIX/lib/pkgconfig:${PKG_CONFIG_PATH:-}" \
emcmake cmake -S "$BUILD_DIR/harfbuzz-$HARFBUZZ_VERSION" -B "$BUILD_DIR/build-harfbuzz" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DBUILD_SHARED_LIBS=OFF \
	-DHB_HAVE_FREETYPE=ON \
	-DHB_HAVE_GLIB=OFF \
	-DHB_HAVE_ICU=OFF \
	-DHB_HAVE_GRAPHITE2=OFF \
	-DHB_HAVE_CAIRO=OFF \
	-DHB_HAVE_GOBJECT=OFF \
	-DHB_BUILD_UTILS=OFF \
	-DHB_BUILD_TESTS=OFF \
	-DHB_BUILD_SUBSET=OFF \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC" \
	-DFREETYPE_INCLUDE_DIRS="$DEPS_PREFIX/include/freetype2;$DEPS_PREFIX/include" \
	-DFREETYPE_LIBRARY="$DEPS_PREFIX/lib/libfreetype.a"
cmake --build "$BUILD_DIR/build-harfbuzz" -j"$JOBS"
cmake --install "$BUILD_DIR/build-harfbuzz"

echo "==> Building libogg $LIBOGG_VERSION for wasm32"
OGG_TAR="$DOWNLOAD_DIR/ogg-$LIBOGG_VERSION.tar.gz"
fetch_tarball "https://github.com/xiph/ogg/archive/refs/tags/v$LIBOGG_VERSION.tar.gz" "$OGG_TAR"
rm -rf "$BUILD_DIR/ogg-$LIBOGG_VERSION"
tar -xzf "$OGG_TAR" -C "$BUILD_DIR"
emcmake cmake -S "$BUILD_DIR/ogg-$LIBOGG_VERSION" -B "$BUILD_DIR/build-libogg" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DBUILD_SHARED_LIBS=OFF \
	-DBUILD_TESTING=OFF \
	-DINSTALL_DOCS=OFF \
	-DINSTALL_PKG_CONFIG_MODULE=OFF \
	-DINSTALL_CMAKE_PACKAGE_MODULE=OFF \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC"
cmake --build "$BUILD_DIR/build-libogg" -j"$JOBS"
cmake --install "$BUILD_DIR/build-libogg"

echo "==> Building libvorbis $LIBVORBIS_VERSION for wasm32"
VORBIS_TAR="$DOWNLOAD_DIR/vorbis-$LIBVORBIS_VERSION.tar.gz"
fetch_tarball "https://github.com/xiph/vorbis/archive/refs/tags/v$LIBVORBIS_VERSION.tar.gz" "$VORBIS_TAR"
rm -rf "$BUILD_DIR/vorbis-$LIBVORBIS_VERSION"
tar -xzf "$VORBIS_TAR" -C "$BUILD_DIR"
emcmake cmake -S "$BUILD_DIR/vorbis-$LIBVORBIS_VERSION" -B "$BUILD_DIR/build-libvorbis" \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_INSTALL_PREFIX="$DEPS_PREFIX" \
	-DBUILD_SHARED_LIBS=OFF \
	-DINSTALL_CMAKE_PACKAGE_MODULE=OFF \
	-DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
	-DCMAKE_C_FLAGS="$WASM_EXC" \
	-DCMAKE_CXX_FLAGS="$WASM_EXC" \
	-DOGG_INCLUDE_DIR="$DEPS_PREFIX/include" \
	-DOGG_LIBRARY="$DEPS_PREFIX/lib/libogg.a"
cmake --build "$BUILD_DIR/build-libvorbis" -j"$JOBS"
cmake --install "$BUILD_DIR/build-libvorbis"

echo "==> Fetching MoNTE48/Irrlicht $IRRLICHT_COMMIT (branch $IRRLICHT_BRANCH)"
if [ ! -d "$IRRLICHT_DIR/.git" ]; then
	mkdir -p "$IRRLICHT_DIR"
	git -C "$IRRLICHT_DIR" init -q
	git -C "$IRRLICHT_DIR" remote add origin "$IRRLICHT_REPO"
fi
git -C "$IRRLICHT_DIR" fetch --depth 1 origin "$IRRLICHT_COMMIT"
git -C "$IRRLICHT_DIR" checkout -q --force FETCH_HEAD

echo "==> Building Irrlicht (EDT_OGLES2 / WebGL2, SDL3) for wasm32"
(
	cd "$IRRLICHT_DIR/source/Irrlicht"
	emmake make -j"$JOBS" emscripten NDEBUG=1 MINIZIPOBJ= \
		CXXFLAGS="-O3 -Wall -pipe -fno-exceptions -fno-rtti -std=gnu++17 -U__STRICT_ANSI__ -sUSE_SDL=3 -fwasm-exceptions -DNO_IRR_COMPILE_WITH_ZIP_ENCRYPTION_ -DNO_IRR_COMPILE_WITH_PNG_WRITER_ -I$DEPS_PREFIX/include"
)
mkdir -p "$IRRLICHT_DIR/lib/Linux"
cp "$IRRLICHT_DIR/lib/emscripten/libIrrlicht.a" "$IRRLICHT_DIR/lib/Linux/libIrrlicht.a"

echo "==> Dependencies built"
ls -l "$IRRLICHT_DIR/lib/Linux/libIrrlicht.a" "$DEPS_PREFIX/lib/"
