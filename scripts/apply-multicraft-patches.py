#!/usr/bin/env python3
"""Apply the minimal single-threaded Emscripten patches to a pinned MultiCraft tree.

Usage: python3 scripts/apply-multicraft-patches.py <path-to-multicraft-source>

Every replacement is anchored and fails loudly if the pinned source changes.
"""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: apply-multicraft-patches.py <multicraft-source-dir>")

ROOT = Path(sys.argv[1]).resolve()


def read(rel: str) -> str:
    p = ROOT / rel
    if not p.is_file():
        raise SystemExit(f"missing expected source file: {rel}")
    return p.read_text(encoding="utf-8")


def write(rel: str, text: str) -> None:
    (ROOT / rel).write_text(text, encoding="utf-8")


def _find(text: str, old: str):
    if old in text:
        start = text.index(old)
        if text.find(old, start + len(old)) != -1:
            raise SystemExit(f"anchor is not unique: {old[:80]!r}")
        return start, start + len(old)
    parts = re.split(r"(\s+)", old)
    pattern = "".join(r"\s+" if p.strip() == "" else re.escape(p) for p in parts)
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        raise SystemExit(
            f"anchor failed (matches={len(matches)}): {old[:120]!r}"
        )
    return matches[0].start(), matches[0].end()


def replace(text: str, old: str, new: str) -> str:
    a, b = _find(text, old)
    return text[:a] + new + text[b:]


def replace_all(text: str, old: str, new: str) -> str:
    a, b = _find(text, old)
    return text[:a] + new + text[b:]


def block(text: str, start: str, end: str, new: str) -> str:
    a, b = _find(text, start)
    c, d = _find(text[b:], end)
    return text[:a] + new + text[b + c:]


def patch(rel: str, fn):
    text = read(rel)
    new = fn(text)
    if new == text:
        raise SystemExit(f"no change produced for {rel}")
    write(rel, new)
    print(f"patched {rel}")


# ---------------------------------------------------------------------------
# CMake: Emscripten platform handling
# ---------------------------------------------------------------------------

def patch_src_cmake(t: str) -> str:
    t = replace(
        t,
        """if(USE_SDL)
	if(NOT USE_STATIC_BUILD)
		find_library(SDL_LIBRARIES NAMES SDL3 libSDL3)
		find_path(SDL_INCLUDE_DIRS NAMES SDL.h PATH_SUFFIXES SDL3 include/SDL3 include PATHS)
	endif()
	if (SDL_LIBRARIES AND SDL_INCLUDE_DIRS)
		message(STATUS "SDL found.")
		include_directories(${SDL_INCLUDE_DIRS})
	else()
		message(FATAL_ERROR "SDL not found.")
	endif()
endif()""",
        """if(USE_SDL)
	if(EMSCRIPTEN)
		# SDL3 headers and library are supplied by the Emscripten SDL3 port (-sUSE_SDL=3).
		message(STATUS "Using SDL3 from the Emscripten port.")
	else()
		if(NOT USE_STATIC_BUILD)
			find_library(SDL_LIBRARIES NAMES SDL3 libSDL3)
			find_path(SDL_INCLUDE_DIRS NAMES SDL.h PATH_SUFFIXES SDL3 include/SDL3 include PATHS)
		endif()
		if (SDL_LIBRARIES AND SDL_INCLUDE_DIRS)
			message(STATUS "SDL found.")
			include_directories(${SDL_INCLUDE_DIRS})
		else()
			message(FATAL_ERROR "SDL not found.")
		endif()
	endif()
endif()""",
    )

    t = replace(
        t,
        """if(BUILD_CLIENT)
	# transitive dependency from Irrlicht (see longer explanation below)
	if(NOT WIN32)
		if(ENABLE_GLES)
			find_package(OpenGLES2 REQUIRED)
		else()
			set(OPENGL_GL_PREFERENCE "LEGACY" CACHE STRING
				"See CMake Policy CMP0072 for reference. GLVND is broken on some nvidia setups")
			set(OpenGL_GL_PREFERENCE ${OPENGL_GL_PREFERENCE})

			find_package(OpenGL REQUIRED)
		endif()
	endif()
endif()""",
        """if(BUILD_CLIENT)
	# transitive dependency from Irrlicht (see longer explanation below)
	if(EMSCRIPTEN)
		# WebGL2 is enabled through -sMIN_WEBGL_VERSION=2 -sUSE_WEBGL2 and -lGL.
		set(OPENGLES2_LIBRARIES "GL")
		set(EGL_LIBRARIES "")
	elseif(NOT WIN32)
		if(ENABLE_GLES)
			find_package(OpenGLES2 REQUIRED)
		else()
			set(OPENGL_GL_PREFERENCE "LEGACY" CACHE STRING
				"See CMake Policy CMP0072 for reference. GLVND is broken on some nvidia setups")
			set(OpenGL_GL_PREFERENCE ${OPENGL_GL_PREFERENCE})

			find_package(OpenGL REQUIRED)
		endif()
	endif()
endif()""",
    )

    t = replace(
        t,
        """if(BUILD_CLIENT)
	find_package(Freetype REQUIRED)

	find_library(HARFBUZZ_LIBRARY NAMES harfbuzz libharfbuzz)
	find_path(HARFBUZZ_INCLUDE_DIR NAMES harfbuzz/hb.h hb.h PATHS)
	if (HARFBUZZ_LIBRARY AND HARFBUZZ_INCLUDE_DIR)
		message(STATUS "HarfBuzz found.")
		include_directories(${HARFBUZZ_INCLUDE_DIR})
	endif()
	
	if (USE_HARFBUZZ_RASTER)""",
        """if(BUILD_CLIENT)
	if(EMSCRIPTEN)
		message(STATUS "Using FreeType from the WASM dependency prefix.")
	else()
		find_package(Freetype REQUIRED)
	endif()

	find_library(HARFBUZZ_LIBRARY NAMES harfbuzz libharfbuzz)
	find_path(HARFBUZZ_INCLUDE_DIR NAMES harfbuzz/hb.h hb.h PATHS)
	if (HARFBUZZ_LIBRARY AND HARFBUZZ_INCLUDE_DIR)
		message(STATUS "HarfBuzz found.")
		include_directories(${HARFBUZZ_INCLUDE_DIR})
	endif()
	
	if (USE_HARFBUZZ_RASTER)""",
    )

    t = replace(
        t,
        """	# Unix probably
	if(BUILD_CLIENT)
		if(NOT HAIKU AND NOT APPLE)
			find_package(X11 REQUIRED)
		endif(NOT HAIKU AND NOT APPLE)""",
        """	# Unix probably
	if(BUILD_CLIENT AND NOT EMSCRIPTEN)
		if(NOT HAIKU AND NOT APPLE)
			find_package(X11 REQUIRED)
		endif(NOT HAIKU AND NOT APPLE)""",
    )

    t = replace(
        t,
        """	set(PLATFORM_LIBS -lpthread ${CMAKE_DL_LIBS})
	if(APPLE)
		set(PLATFORM_LIBS "-framework CoreFoundation" ${PLATFORM_LIBS})
	else()
		check_library_exists(rt clock_gettime "" HAVE_LIBRT)
		if (HAVE_LIBRT)
			set(PLATFORM_LIBS -lrt ${PLATFORM_LIBS})
		endif(HAVE_LIBRT)
	endif(APPLE)

	# Prefer local iconv if installed
	find_library(ICONV_LIBRARY iconv)
	mark_as_advanced(ICONV_LIBRARY)
	if (ICONV_LIBRARY)
		set(PLATFORM_LIBS ${PLATFORM_LIBS} ${ICONV_LIBRARY})
	endif()
	if (HAIKU)
		set(PLATFORM_LIBS ${PLATFORM_LIBS} intl network)
	endif()
""",
        """	if(EMSCRIPTEN)
		# Single-threaded: Emscripten provides libc/libdl; do not pass -lpthread.
		set(PLATFORM_LIBS "")
	else()
		set(PLATFORM_LIBS -lpthread ${CMAKE_DL_LIBS})
		if(APPLE)
			set(PLATFORM_LIBS "-framework CoreFoundation" ${PLATFORM_LIBS})
		else()
			check_library_exists(rt clock_gettime "" HAVE_LIBRT)
			if (HAVE_LIBRT)
				set(PLATFORM_LIBS -lrt ${PLATFORM_LIBS})
			endif(HAVE_LIBRT)
		endif(APPLE)

		# Prefer local iconv if installed
		find_library(ICONV_LIBRARY iconv)
		mark_as_advanced(ICONV_LIBRARY)
		if (ICONV_LIBRARY)
			set(PLATFORM_LIBS ${PLATFORM_LIBS} ${ICONV_LIBRARY})
		endif()
		if (HAIKU)
			set(PLATFORM_LIBS ${PLATFORM_LIBS} intl network)
		endif()
	endif()
""",
    )

    t = replace(
        t,
        """if(BUILD_CLIENT AND ENABLE_SOUND)
	# Sound libraries
	find_package(OpenAL)
	find_package(Vorbis)
	if(NOT OPENAL_FOUND)
		message(STATUS "Sound enabled, but OpenAL not found!")
		mark_as_advanced(CLEAR OPENAL_LIBRARY OPENAL_INCLUDE_DIR)
	endif()
	if(NOT VORBIS_FOUND)
		message(STATUS "Sound enabled, but Vorbis libraries not found!")
		mark_as_advanced(CLEAR OGG_INCLUDE_DIR VORBIS_INCLUDE_DIR OGG_LIBRARY VORBIS_LIBRARY VORBISFILE_LIBRARY)
	endif()
	if(OPENAL_FOUND AND VORBIS_FOUND)
		set(USE_SOUND TRUE)
		message(STATUS "Sound enabled.")
	else()
		message(FATAL_ERROR "Sound enabled, but cannot be used.\\n"
			"To continue, either fill in the required paths or disable sound. (-DENABLE_SOUND=0)")
	endif()
endif()""",
        """if(BUILD_CLIENT AND ENABLE_SOUND)
	if(EMSCRIPTEN)
		# Emscripten ships an OpenAL 1.1 implementation on Web Audio (linked
		# with -lopenal); libogg/libvorbis are cross-compiled into the WASM
		# dependency prefix with matching -fwasm-exceptions flags.
		set(OPENAL_FOUND TRUE)
		set(OPENAL_INCLUDE_DIR "${OGG_INCLUDE_DIR}")
		set(OPENAL_LIBRARY "")
		set(VORBIS_FOUND TRUE)
		set(VORBIS_LIBRARIES "${VORBISFILE_LIBRARY}" "${VORBIS_LIBRARY}" "${OGG_LIBRARY}")
		set(USE_SOUND TRUE)
		message(STATUS "Sound enabled (Emscripten OpenAL + Vorbis).")
	else()
		# Sound libraries
		find_package(OpenAL)
		find_package(Vorbis)
		if(NOT OPENAL_FOUND)
			message(STATUS "Sound enabled, but OpenAL not found!")
			mark_as_advanced(CLEAR OPENAL_LIBRARY OPENAL_INCLUDE_DIR)
		endif()
		if(NOT VORBIS_FOUND)
			message(STATUS "Sound enabled, but Vorbis libraries not found!")
			mark_as_advanced(CLEAR OGG_INCLUDE_DIR VORBIS_INCLUDE_DIR OGG_LIBRARY VORBIS_LIBRARY VORBISFILE_LIBRARY)
		endif()
		if(OPENAL_FOUND AND VORBIS_FOUND)
			set(USE_SOUND TRUE)
			message(STATUS "Sound enabled.")
		else()
			message(FATAL_ERROR "Sound enabled, but cannot be used.\\n"
				"To continue, either fill in the required paths or disable sound. (-DENABLE_SOUND=0)")
		endif()
	endif()
endif()""",
    )

    t = replace(
        t,
        """	add_executable(${PROJECT_NAME} ${client_SRCS} ${extra_windows_SRCS})
	add_dependencies(${PROJECT_NAME} GenerateVersion)""",
        """	add_executable(${PROJECT_NAME} ${client_SRCS} ${extra_windows_SRCS})
	add_dependencies(${PROJECT_NAME} GenerateVersion)
	if(EMSCRIPTEN)
		set_target_properties(${PROJECT_NAME} PROPERTIES SUFFIX ".html")
		# Extra static libraries needed by the Emscripten build (libjpeg for Irrlicht).
		target_link_libraries(${PROJECT_NAME} ${WASM_EXTRA_LIBS})
	endif()""",
    )

    t = replace(
        t,
        """	if(NOT USE_LUAJIT)
		set_target_properties(${PROJECT_NAME} PROPERTIES
			# This is necessary for dynamic Lua modules
			# to work when Lua is statically linked (issue #10806)
			ENABLE_EXPORTS 1
		)
	endif()""",
        """	if(NOT USE_LUAJIT AND NOT EMSCRIPTEN)
		set_target_properties(${PROJECT_NAME} PROPERTIES
			# This is necessary for dynamic Lua modules
			# to work when Lua is statically linked (issue #10806)
			ENABLE_EXPORTS 1
		)
	endif()""",
    )
    return t


# ---------------------------------------------------------------------------
# porting.cpp: Emscripten paths, randomness, signal handler, URI opener
# ---------------------------------------------------------------------------

def patch_porting_h(t: str) -> str:
    t = replace(
        t,
        """inline void os_get_clock(struct timespec *ts)
{
#if defined(__ANDROID__)""",
        """inline void os_get_clock(struct timespec *ts)
{
#if defined(__EMSCRIPTEN__)
	// Emscripten's clock_gettime rejects CLOCK_MONOTONIC_RAW, leaving ts
	// uninitialized; use the supported monotonic clock.
	clock_gettime(CLOCK_MONOTONIC, ts);
#elif defined(__ANDROID__)""",
    )
    return t


def patch_porting(t: str) -> str:
    t = replace(
        t,
        """#ifdef _IRR_COMPILE_WITH_SDL_DEVICE_
	#include <SDL3/SDL.h>
#endif""",
        """#ifdef _IRR_COMPILE_WITH_SDL_DEVICE_
	#include <SDL3/SDL.h>
#endif
#ifdef __EMSCRIPTEN__
	#include <emscripten.h>
#endif""",
    )

    t = replace(
        t,
        """//// Linux
#elif defined(__linux__) || defined(__FreeBSD__) || defined(__NetBSD__) || defined(__DragonFly__)

bool setSystemPaths()""",
        """//// Emscripten
#elif defined(__EMSCRIPTEN__)

bool setSystemPaths()
{
	// Read-only preloaded assets live at /game; saves live in IDBFS at /save.
	path_share = STATIC_SHAREDIR;
	path_user = "/save/.multicraft";
	path_cache = "/save/.multicraft/cache";
	return true;
}


//// Linux
#elif defined(__linux__) || defined(__FreeBSD__) || defined(__NetBSD__) || defined(__DragonFly__)

bool setSystemPaths()""",
    )

    t = replace(
        t,
        """#  ifdef _WIN32
	path_cache = path_user + DIR_DELIM + "cache";
#  else""",
        """#  if defined(__EMSCRIPTEN__)
	path_cache = path_user + DIR_DELIM + "cache";
#  elif defined(_WIN32)
	path_cache = path_user + DIR_DELIM + "cache";
#  else""",
    )

    t = replace(
        t,
        """#elif defined(WIN32)

bool secure_rand_fill_buf(void *buf, size_t len)
{
	HCRYPTPROV wctx;""",
        """#elif defined(__EMSCRIPTEN__)

bool secure_rand_fill_buf(void *buf, size_t len)
{
	EM_ASM({
		var bytes = HEAPU8.subarray($0, $0 + $1);
		if (typeof crypto !== 'undefined' && crypto.getRandomValues) {
			for (var i = 0; i < $1; i += 65536) {
				crypto.getRandomValues(bytes.subarray(i, Math.min(i + 65536, $1)));
			}
		} else {
			for (var i = 0; i < $1; ++i)
				bytes[i] = Math.floor(Math.random() * 256);
		}
	}, buf, len);
	return true;
}

#elif defined(WIN32)

bool secure_rand_fill_buf(void *buf, size_t len)
{
	HCRYPTPROV wctx;""",
    )

    t = replace(
        t,
        """void signal_handler_init()
{
	if (pipe(g_signal_pipe) == 0)
		std::thread(signal_thread).detach();
	(void)signal(SIGINT, signal_handler);
	(void)signal(SIGTERM, signal_handler);

	/*
	 * Writing to a closed pipe or socket must not kill the entire process.
	 * Code should handle write failures directly where relevant.
	 * If we're unlucky the user's desktop environment might even connect std::cout
	 * to a closed pipe (see issue #17366) and there's nothing we can do about it...
	 */
	(void)signal(SIGPIPE, SIG_IGN);
}""",
        """void signal_handler_init()
{
#ifdef __EMSCRIPTEN__
	// Single-threaded: no helper thread (std::thread needs pthreads).
	(void)signal(SIGINT, signal_handler);
	(void)signal(SIGTERM, signal_handler);
#else
	if (pipe(g_signal_pipe) == 0)
		std::thread(signal_thread).detach();
	(void)signal(SIGINT, signal_handler);
	(void)signal(SIGTERM, signal_handler);

	/*
	 * Writing to a closed pipe or socket must not kill the entire process.
	 * Code should handle write failures directly where relevant.
	 * If we're unlucky the user's desktop environment might even connect std::cout
	 * to a closed pipe (see issue #17366) and there's nothing we can do about it...
	 */
	(void)signal(SIGPIPE, SIG_IGN);
#endif
}""",
    )

    t = replace(
        t,
        """#else
	const char *argv[] = {"xdg-open", uri.c_str(), NULL};
	return posix_spawnp(NULL, "xdg-open", NULL, NULL, (char**)argv, environ) == 0;
#endif""",
        """#elif defined(__EMSCRIPTEN__)
	(void)uri;
	// Opening an external browser is not supported in the browser build.
	return false;
#else
	const char *argv[] = {"xdg-open", uri.c_str(), NULL};
	return posix_spawnp(NULL, "xdg-open", NULL, NULL, (char**)argv, environ) == 0;
#endif""",
    )
    return t


# ---------------------------------------------------------------------------
# main.cpp: browser bootstrap and Emscripten defaults
# ---------------------------------------------------------------------------

def patch_main(t: str) -> str:
    t = replace(
        t,
        """#if USE_CURSES
	#include "terminal_chat_console.h"
#endif""",
        """#if USE_CURSES
	#include "terminal_chat_console.h"
#endif
#ifdef __EMSCRIPTEN__
	#include <emscripten.h>
void wasm_trace(const char *msg)
{
	static int enabled = -1;
	if (enabled < 0)
		enabled = EM_ASM_INT({ return window.MC_TRACE ? 1 : 0; });
	if (enabled)
		actionstream << "WASM_TRACE: " << msg << std::endl;
}
#endif""",
    )

    t = replace(
        t,
        """static bool create_userdata_path()
{
	bool success;
#if defined(__ANDROID__) || defined(__IOS__)
	success = fs::PathExists(porting::path_user);
#else
	// Create user data directory
	success = fs::CreateDir(porting::path_user);
#endif

	return success;
}""",
        """static bool create_userdata_path()
{
	bool success;
#if defined(__EMSCRIPTEN__)
	success = fs::CreateAllDirs(porting::path_user) &&
		fs::CreateAllDirs(porting::path_cache);
#elif defined(__ANDROID__) || defined(__IOS__)
	success = fs::PathExists(porting::path_user);
#else
	// Create user data directory
	success = fs::CreateDir(porting::path_user);
#endif

	return success;
}""",
    )

    t = replace(
        t,
        """#ifdef __ANDROID__
int real_main(int argc, char *argv[])
#else
int main(int argc, char *argv[])
#endif
{""",
        """#ifdef __ANDROID__
int real_main(int argc, char *argv[])
#elif defined(__EMSCRIPTEN__)
static int multicraft_real_main(int argc, char *argv[])
#else
int main(int argc, char *argv[])
#endif
{""",
    )

    t = replace(
        t,
        """	if (!init_common(cmd_args, argc, argv))
		return 1;

	if (g_settings->getBool("enable_console"))
		porting::attachOrCreateConsole();""",
        """	if (!init_common(cmd_args, argc, argv))
		return 1;

#ifdef __EMSCRIPTEN__
	// Browser singleplayer milestone: no remote address, WebGL2/OGLES3 driver,
	// no main menu, and use the game staged into /game/games.
	g_settings->set("address", "");
	g_settings->set("video_driver", "ogles2");
	g_settings->set("fullscreen", "false");
	g_settings->set("enable_console", "false");
	g_settings->set("enable_sound", "true");
	{
		std::set<std::string> gameids = getAvailableGameIds();
		std::string chosen;
		for (const std::string &id : gameids) {
			if (id == "voxelibre") { chosen = id; break; }
			if (chosen.empty() && id == "minetest") chosen = id;
			if (chosen.empty() && id == "devtest") chosen = id;
		}
		if (!chosen.empty())
			g_settings->set("default_game", chosen);
	}
	cmd_args.setBool("go", true);
#endif

	if (g_settings->getBool("enable_console"))
		porting::attachOrCreateConsole();""",
    )

    t = replace(
        t,
        """#ifndef SERVER
	{
		ClientLauncher launcher;
		retval = launcher.run(game_params, cmd_args) ? 0 : 1;
		// The fetch thread is an SDL thread: it ends before the device quits SDL
		httpfetch_cleanup();
	}
#else
	retval = 0;
#endif""",
        """#ifndef SERVER
#ifdef __EMSCRIPTEN__
	{
		// The launcher owns the rendering engine and the game for the lifetime of
		// the page; the browser main loop drives it after this function returns.
		ClientLauncher *launcher = new ClientLauncher();
		retval = launcher->run(game_params, cmd_args) ? 0 : 1;
	}
#else
	{
		ClientLauncher launcher;
		retval = launcher.run(game_params, cmd_args) ? 0 : 1;
		// The fetch thread is an SDL thread: it ends before the device quits SDL
		httpfetch_cleanup();
	}
#endif
#else
	retval = 0;
#endif""",
    )

    t = replace(
        t,
        """#if defined(WIN32) && !defined(_MSC_VER)
int APIENTRY WinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance,""",
        """#ifdef __EMSCRIPTEN__
static int g_wasm_argc = 0;
static char **g_wasm_argv = nullptr;
static bool g_wasm_started = false;

bool wasm_client_frame_step();

static void multicraft_wasm_bootstrap_frame(void *arg)
{
	if (!g_wasm_started) {
		if (!EM_ASM_INT({ return Module.__multicraft_idbfs_ready ? 1 : 0; }))
			return;
		g_wasm_started = true;
		wasm_trace("bootstrap: multicraft_real_main begin");
		int ret = multicraft_real_main(g_wasm_argc, g_wasm_argv);
		wasm_trace("bootstrap: multicraft_real_main returned");
		if (ret != 0)
			emscripten_cancel_main_loop();
		return;
	}
	if (!wasm_client_frame_step())
		emscripten_cancel_main_loop();
}

int main(int argc, char *argv[])
{
	g_wasm_argc = argc;
	g_wasm_argv = argv;
	wasm_trace("bootstrap: waiting for IDBFS");
	// Wait for the IDBFS /save mount to finish loading before touching files.
	emscripten_set_main_loop_arg(multicraft_wasm_bootstrap_frame, nullptr, 0, false);
	return 0;
}
#endif

#if defined(WIN32) && !defined(_MSC_VER)
int APIENTRY WinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance,""",
    )
    return t


# ---------------------------------------------------------------------------
# clientlauncher.h / .cpp
# ---------------------------------------------------------------------------

def patch_clientlauncher_h(t: str) -> str:
    t = replace(
        t,
        """class RenderingEngine;

class ClientLauncher""",
        """class RenderingEngine;
class ChatBackend;

class ClientLauncher""",
    )
    t = replace(
        t,
        """	bool run(GameStartData &start_data, const Settings &cmd_args);

private:""",
        """	bool run(GameStartData &start_data, const Settings &cmd_args);

#ifdef __EMSCRIPTEN__
	bool wasm_run(GameStartData &start_data, const Settings &cmd_args,
		std::string &error_message, bool &reconnect_requested,
		ChatBackend &chat_backend);
#endif

private:""",
    )
    return t


def patch_clientlauncher_cpp(t: str) -> str:
    t = replace(
        t,
        """#include "network/networkexceptions.h"
""",
        """#include "network/networkexceptions.h"
#include "settings.h"
#ifdef __EMSCRIPTEN__
	#include <emscripten.h>
void wasm_trace(const char *msg);
#endif
""",
    )

    t = replace(
        t,
        """	/*
		GUI stuff
	*/

	ChatBackend chat_backend;
""",
        """	/*
		GUI stuff
	*/

#ifdef __EMSCRIPTEN__
	ChatBackend *wasm_chat_backend = new ChatBackend();

	std::string wasm_error_message;
	bool wasm_reconnect_requested = false;

	if (!wasm_run(start_data, cmd_args, wasm_error_message,
			wasm_reconnect_requested, *wasm_chat_backend)) {
		EM_ASM({
			if (window.MultiCraftShowError)
				window.MultiCraftShowError(UTF8ToString($0));
		}, wasm_error_message.c_str());
		return false;
	}
	return true;
#else
	ChatBackend chat_backend;
""",
    )

    t = replace(
        t,
        """	g_menusky->drop();
	g_menuclouds->drop();
	g_menucloudsmgr->drop();

	delete m_shader_src;

	return retval;
}""",
        """	g_menusky->drop();
	g_menuclouds->drop();
	g_menucloudsmgr->drop();

	delete m_shader_src;

	return retval;
#endif
}""",
    )

    t = replace(
        t,
        """		if (!fs::PathExists(worldspec.path)) {
			error_message = gettext("Provided world path doesn't exist: ")
					+ worldspec.path;
			errorstream << error_message << std::endl;
			return false;
		}""",
        """#ifdef __EMSCRIPTEN__
		// Browser upgrade: worlds saved by the old devtest build cannot be
		// loaded because only VoxeLibre is staged now. Keep a copy of the old
		// world and let the staged default game create a fresh one.
		if (fs::PathExists(worldspec.path)) {
			SubgameSpec current = findWorldSubgame(worldspec.path);
			if (!current.isValid()) {
				SubgameSpec fallback = findSubgame(g_settings->get("default_game"));
				if (fallback.isValid()) {
					const std::string legacy = worldspec.path + "-legacy";
					if (!fs::PathExists(legacy))
						fs::CopyDir(worldspec.path, legacy);
					fs::RecursiveDelete(worldspec.path);
					start_data.game_spec = fallback;
					worldspec.gameid = fallback.id;
					infostream << "Reset legacy browser world for game ["
						<< fallback.id << "]" << std::endl;
				}
			}
		}
#endif
		if (!fs::PathExists(worldspec.path)) {
#ifdef __EMSCRIPTEN__
			// First browser run: create the default world in IDBFS before
			// continuing (loadGameConfAndInitWorld writes world.mt/map_meta.txt).
			if (start_data.game_spec.isValid()) {
				loadGameConfAndInitWorld(worldspec.path, "world",
						start_data.game_spec, false);
			}
#endif
		}
		if (!fs::PathExists(worldspec.path)) {
			error_message = gettext("Provided world path doesn't exist: ")
					+ worldspec.path;
			errorstream << error_message << std::endl;
			return false;
		}""",
    )

    wasm_impl = """

#ifdef __EMSCRIPTEN__
namespace {

struct WasmClientRunState {
	bool kill = false;
	GameStartData start_data;
	std::string error_message;
	bool reconnect_requested = false;
	ChatBackend *chat_backend = nullptr;
	InputHandler *input = nullptr;
	RenderingEngine *rendering_engine = nullptr;
	int stage = 0;
};

static WasmClientRunState *g_wasm_client_state = nullptr;

} // namespace

bool wasm_client_frame_step()
{
	WasmClientRunState *st = g_wasm_client_state;
	if (!st || st->stage == 2)
		return false;
	static int wasm_frame_count = 0;
	if (st->stage == 0) {
		wasm_trace("wasm frame: stage 0 startup begin");
		EM_ASM({
			if (window.MultiCraftSetStatus)
				window.MultiCraftSetStatus('Starting MultiCraft', 'Preparing the world...');
		});
		if (!wasm_game_start(&st->kill, st->input, st->rendering_engine,
				st->start_data, st->error_message, *st->chat_backend,
				&st->reconnect_requested)) {
			st->stage = 2;
			wasm_trace("wasm frame: stage 0 startup failed");
			std::string msg = st->error_message.empty()
				? std::string("Failed to start the game") : st->error_message;
			EM_ASM({
				if (window.MultiCraftShowError)
					window.MultiCraftShowError(UTF8ToString($0));
			}, msg.c_str());
			return false;
		}
		st->stage = 1;
		wasm_trace("wasm frame: stage 0 startup succeeded");
		EM_ASM({
			if (window.MultiCraftHideStatus)
				window.MultiCraftHideStatus();
		});
		return true;
	}
	if (st->stage == 1) {
		wasm_frame_count++;
		bool trace_frame = wasm_frame_count <= 5 || wasm_frame_count % 120 == 0;
		if (trace_frame) {
			std::string msg = "wasm frame " + std::to_string(wasm_frame_count) + " begin";
			wasm_trace(msg.c_str());
		}
		if (!wasm_game_frame()) {
			st->stage = 2;
			wasm_trace("wasm frame: game ended");
			emscripten_run_script(
				"if (window.MultiCraftSync) window.MultiCraftSync();");
			if (!g_settings_path.empty())
				g_settings->updateConfigFile(g_settings_path.c_str());
			EM_ASM({
				if (window.MultiCraftShowError)
					window.MultiCraftShowError('The game has ended. Reload the page to play again.');
			});
			return false;
		} else if (trace_frame) {
			std::string msg = "wasm frame " + std::to_string(wasm_frame_count) + " end";
			wasm_trace(msg.c_str());
		}
	}
	return st->stage != 2;
}

bool ClientLauncher::wasm_run(GameStartData &start_data, const Settings &cmd_args,
		std::string &error_message, bool &reconnect_requested,
		ChatBackend &chat_backend)
{
	if (!launch_game(error_message, reconnect_requested, start_data, cmd_args))
		return false;

	wasm_trace("wasm_run: launch_game done, installing browser main loop");
	WasmClientRunState *st = new WasmClientRunState();
	st->start_data = start_data;
	st->chat_backend = &chat_backend;
	st->input = input;
	st->rendering_engine = m_rendering_engine;
	g_wasm_client_state = st;
	return true;
}
#endif
"""
    t = t.rstrip() + "\n" + wasm_impl
    return t


# ---------------------------------------------------------------------------
# renderingengine.cpp
# ---------------------------------------------------------------------------

def patch_renderingengine(t: str) -> str:
    t = replace(
        t,
        """#ifdef _IRR_COMPILE_WITH_SDL_DEVICE_
#include <SDL3/SDL.h>
#endif""",
        """#ifdef _IRR_COMPILE_WITH_SDL_DEVICE_
#include <SDL3/SDL.h>
#endif
#ifdef __EMSCRIPTEN__
void wasm_trace(const char *msg);
#endif""",
    )
    t = replace(
        t,
        """#if !defined(_WIN32) && !defined(__APPLE__) && !defined(__ANDROID__) && \\
		!defined(SERVER) && !defined(__HAIKU__)
#define XORG_USED
#endif""",
        """#if !defined(_WIN32) && !defined(__APPLE__) && !defined(__ANDROID__) && \\
		!defined(__EMSCRIPTEN__) && !defined(SERVER) && !defined(__HAIKU__)
#define XORG_USED
#endif""",
    )

    t = replace(
        t,
        """#elif defined(__ANDROID__) || defined(__IOS__)
	video::E_DRIVER_TYPE driverType = video::EDT_OGLES2;
#else
	video::E_DRIVER_TYPE driverType = video::EDT_OPENGL;
#endif""",
        """#elif defined(__ANDROID__) || defined(__IOS__) || defined(__EMSCRIPTEN__)
	video::E_DRIVER_TYPE driverType = video::EDT_OGLES2;
#else
	video::E_DRIVER_TYPE driverType = video::EDT_OPENGL;
#endif""",
    )

    t = replace(
        t,
        """#if defined(__ANDROID__) || defined(__APPLE__)
	// SDL names a window that did not open, Irrlicht a driver that did not start
	const char *sdl_error = SDL_GetError();""",
        """#if defined(__ANDROID__) || defined(__APPLE__) || defined(__EMSCRIPTEN__)
	// SDL names a window that did not open, Irrlicht a driver that did not start
	const char *sdl_error = SDL_GetError();""",
    )
    t = replace(
        t,
        """	if (cur_time - m_last_time < 1000.0f / fps_max && percent == m_percent)
		return;

	dtime = m_load_screen_dtime;""",
        """	if (cur_time - m_last_time < 1000.0f / fps_max && percent == m_percent)
		return;

#ifdef __EMSCRIPTEN__
	bool wasm_trace_draw = false;
	{
		static int wasm_last_pct = -1;
		if (percent != wasm_last_pct) {
			wasm_last_pct = percent;
			wasm_trace_draw = true;
			std::string msg = "draw_load_screen: begin pct=" + std::to_string(percent);
			wasm_trace(msg.c_str());
		}
	}
#endif

	dtime = m_load_screen_dtime;""",
    )
    t = replace(
        t,
        """	guienv->drawAll();
	driver->endScene();

	m_load_screen_drawn = true;
}""",
        """	guienv->drawAll();
	driver->endScene();

#ifdef __EMSCRIPTEN__
	if (wasm_trace_draw)
		wasm_trace("draw_load_screen: end");
#endif
	m_load_screen_drawn = true;
}""",
    )
    return t


# ---------------------------------------------------------------------------
# game.h / game.cpp
# ---------------------------------------------------------------------------

def patch_game_h(t: str) -> str:
    t = replace(
        t,
        """void the_game(bool *kill,
		InputHandler *input,
		RenderingEngine *rendering_engine,
		const GameStartData &start_data,
		std::string &error_message,
		ChatBackend &chat_backend,
		bool *reconnect_requested);""",
        """void the_game(bool *kill,
		InputHandler *input,
		RenderingEngine *rendering_engine,
		const GameStartData &start_data,
		std::string &error_message,
		ChatBackend &chat_backend,
		bool *reconnect_requested);

#ifdef __EMSCRIPTEN__
// Single-threaded browser driver: constructs the Game on the heap and returns
// to the Emscripten main loop between frames.
bool wasm_game_start(bool *kill, InputHandler *input,
		RenderingEngine *rendering_engine, const GameStartData &start_data,
		std::string &error_message, ChatBackend &chat_backend,
		bool *reconnect_requested);
bool wasm_game_frame();
void wasm_game_shutdown();
#endif""",
    )
    return t


def patch_game_cpp(t: str) -> str:
    t = replace(
        t,
        """#include "gui/guiEngine.h"
""",
        """#include "gui/guiEngine.h"
#ifdef __EMSCRIPTEN__
#include <emscripten.h>
void wasm_trace(const char *msg);
#endif
""",
    )

    t = replace(
        t,
        """	void run();
	void shutdown();""",
        """	void run();
#ifdef __EMSCRIPTEN__
	bool runFrame();
#endif
	void shutdown();""",
    )

    # Add the Emscripten frame function before the original blocking run(),
    # keeping the original implementation intact for other platforms.
    runframe = """#ifdef __EMSCRIPTEN__
struct GameWasmFrameState {
	ProfilerGraph graph;
	RunStats stats = {};
	CameraOrientation cam_view_target = {};
	CameraOrientation cam_view = {};
	FpsControl draw_times = {};
	f32 dtime = 0;
	irr::core::dimension2d<u32> previous_screen_size;
	bool initialized = false;
};

bool Game::runFrame()
{
	static GameWasmFrameState st;
	wasm_trace("runFrame: begin");
	if (!st.initialized) {
		st.initialized = true;
		/* Clear the profiler */
		Profiler::GraphValues dummyvalues;
		g_profiler->graphGet(dummyvalues);
		st.draw_times.reset();
		set_light_table(g_settings->getFloat("display_gamma"));
		st.previous_screen_size = irr::core::dimension2d<u32>(
			g_settings->getU16("screen_w"), g_settings->getU16("screen_h"));
		wasm_trace("runFrame: state initialized");
	}

	if (!m_rendering_engine->run()
			|| *kill || g_gamecallback->shutdown_requested
			|| (server && server->isShutdownRequested())) {
		wasm_trace("runFrame: engine run returned false");
		return false;
	}
	wasm_trace("runFrame: engine run done");

	const irr::core::dimension2d<u32> &current_screen_size =
		m_rendering_engine->get_video_driver()->getScreenSize();
	// Verify if window size has changed and save it if it's the case
	// Ensure evaluating settings->getBool after verifying screensize
	// First condition is cheaper
	if (st.previous_screen_size != current_screen_size &&
			current_screen_size != irr::core::dimension2d<u32>(0,0) &&
			g_settings->getBool("autosave_screensize")) {
		g_settings->setU16("screen_w", current_screen_size.Width);
		g_settings->setU16("screen_h", current_screen_size.Height);
		st.previous_screen_size = current_screen_size;
	}

	g_fontengine->handleReload();

	bool isMinimized = device->isWindowMinimized();
	if (isMinimized)
		sound->setListenerGain(0.0f);

#if defined(__MACH__) && defined(__APPLE__) && !defined(__IOS__) && !defined(__aarch64__)
	if (!device->isWindowFocused())
#else
	if (isMinimized)
#endif
	{
		if (m_does_lost_focus_pause_game && !isMenuActive())
			showPauseMenu();
		limitFps(&st.draw_times, &st.dtime);
		return true;
	}

	// Prepare render data for next iteration
	updateStats(&st.stats, st.draw_times, st.dtime);
	updateInteractTimers(st.dtime);

	if (!checkConnection())
		return false;
	if (!handleCallbacks())
		return false;

#if defined(__ANDROID__) || defined(__APPLE__)
	if (client->modsLoaded() && !g_menumgr.pausesGame()) {
		std::string key, value;
		if (GUIEngine::readUpdate(&key, &value))
			client->getScript()->on_update(key, value);
	}
#endif

	processQueues();

	m_game_ui->clearInfoText();
	hud->resizeHotbar();

	updateProfilers(st.stats, st.draw_times, st.dtime);
	processUserInput(st.dtime);
	// Update camera before player movement to avoid camera lag of one frame
	updateCameraDirection(&st.cam_view_target, st.dtime);
	st.cam_view.camera_yaw += (st.cam_view_target.camera_yaw -
			st.cam_view.camera_yaw) * m_cache_cam_smoothing;
	st.cam_view.camera_pitch += (st.cam_view_target.camera_pitch -
			st.cam_view.camera_pitch) * m_cache_cam_smoothing;
	updatePlayerControl(st.cam_view);

	{
		bool was_paused = m_is_paused;
		m_is_paused = simple_singleplayer_mode && g_menumgr.pausesGame();
		if (m_is_paused)
			st.dtime = 0.0f;

		if (!was_paused && m_is_paused)
			pauseAnimation();
		else if (was_paused && !m_is_paused)
			resumeAnimation();
	}

	if (!m_is_paused) {
		wasm_trace("runFrame: step begin");
		step(st.dtime);
		wasm_trace("runFrame: step done");
	}

	wasm_trace("runFrame: client events begin");
	processClientEvents(&st.cam_view_target);
	wasm_trace("runFrame: client events done");
	updateDebugState();
	updateCamera(st.dtime);
	updateSound(st.dtime);
	processPlayerInteraction(st.dtime, m_game_ui->m_flags.show_hud);
	wasm_trace("runFrame: updateFrame begin");
	updateFrame(&st.graph, &st.stats, st.dtime, st.cam_view);
	wasm_trace("runFrame: updateFrame done");
	updateProfilerGraphs(&st.graph);

	// Update if minimap has been disabled by the server
	m_game_ui->m_flags.show_minimap &= client->shouldShowMinimap();

	if (m_does_lost_focus_pause_game && !device->isWindowFocused() && !isMenuActive()) {
		showPauseMenu();
	}

	// Compute dtime from this frame's m_rendering_engine->run() timing;
	// FpsControl::limit does not sleep on Emscripten.
	limitFps(&st.draw_times, &st.dtime);
	wasm_trace("runFrame: end");
	return true;
}

void Game::run()
{
	while (runFrame()) {
	}
}
#else
void Game::run()
{
"""
    t = replace(t, "void Game::run()\n{\n", runframe)

    # Close the #else branch before Game::shutdown().
    t = replace(
        t,
        """		limitFps(&draw_times, &dtime);
	}
}


void Game::shutdown()""",
        """		limitFps(&draw_times, &dtime);
	}
}
#endif


void Game::shutdown()""",
    )

    t = replace(
        t,
        """	if (busy_time < frametime_min) {
		sleep_time = frametime_min - busy_time;
		if (sleep_time > 1000)
			sleep_ms(sleep_time / 1000);
	} else {""",
        """	if (busy_time < frametime_min) {
		sleep_time = frametime_min - busy_time;
#ifndef __EMSCRIPTEN__
		if (sleep_time > 1000)
			sleep_ms(sleep_time / 1000);
#endif
	} else {""",
    )

    wasm_game = """
#ifdef __EMSCRIPTEN__
static Game *g_wasm_game = nullptr;

bool wasm_game_start(bool *kill, InputHandler *input,
		RenderingEngine *rendering_engine, const GameStartData &start_data,
		std::string &error_message, ChatBackend &chat_backend,
		bool *reconnect_requested)
{
	Game *game = new Game();
	wasm_trace("wasm_game_start: Game created");
	try {
		if (!game->startup(kill, input, rendering_engine, start_data,
				error_message, reconnect_requested, &chat_backend)) {
			delete game;
			return false;
		}
		wasm_trace("wasm_game_start: startup succeeded");
	} catch (SerializationError &e) {
		const std::string ver_err = fmtgettext("The server is probably running a different version of %s.", PROJECT_NAME_C);
		error_message = strgettext("A serialization error occurred:") + "\\n"
				+ e.what() + "\\n\\n" + ver_err;
		errorstream << error_message << std::endl;
		delete game;
		return false;
	} catch (ServerError &e) {
		error_message = e.what();
		errorstream << "ServerError: " << error_message << std::endl;
		delete game;
		return false;
	} catch (ModError &e) {
		error_message = std::string("ModError: ") + e.what() +
				strgettext("\\nCheck debug.txt for details.");
		errorstream << error_message << std::endl;
		delete game;
		return false;
	} catch (DatabaseException &e) {
		error_message = std::string("DatabaseException: ") + e.what() +
				strgettext("\\nCheck debug.txt for details.");
		errorstream << error_message << std::endl;
		delete game;
		return false;
	} catch (con::PeerNotFoundException &e) {
		error_message = gettext("Connection error (timed out?)");
		errorstream << error_message << std::endl;
		delete game;
		return false;
	} catch (std::exception &e) {
		error_message = std::string("Exception: \\"") + e.what() + "\\"";
		errorstream << error_message << std::endl;
		delete game;
		return false;
	}
	g_wasm_game = game;
	return true;
}

bool wasm_game_frame()
{
	if (!g_wasm_game)
		return false;
	bool keep_running = false;
	try {
		keep_running = g_wasm_game->runFrame();
	} catch (SerializationError &e) {
		errorstream << "SerializationError: " << e.what() << std::endl;
	} catch (ServerError &e) {
		errorstream << "ServerError: " << e.what() << std::endl;
	} catch (ModError &e) {
		errorstream << "ModError: " << e.what() << std::endl;
	} catch (DatabaseException &e) {
		errorstream << "DatabaseException: " << e.what() << std::endl;
	} catch (con::PeerNotFoundException &e) {
		errorstream << "Connection error (timed out?)" << std::endl;
	} catch (std::exception &e) {
		errorstream << "Exception: " << e.what() << std::endl;
	}

	if (!keep_running) {
		try {
			g_wasm_game->shutdown();
		} catch (std::exception &e) {
			errorstream << "Shutdown exception: " << e.what() << std::endl;
		}
		delete g_wasm_game;
		g_wasm_game = nullptr;
		emscripten_run_script("if (window.MultiCraftSync) window.MultiCraftSync();");
		return false;
	}
	return true;
}

void wasm_game_shutdown()
{
	if (!g_wasm_game)
		return;
	try {
		g_wasm_game->shutdown();
	} catch (std::exception &e) {
		errorstream << "Shutdown exception: " << e.what() << std::endl;
	}
	delete g_wasm_game;
	g_wasm_game = nullptr;
}
#endif
"""
    t = replace(
        t,
        """	game.shutdown();
}

#if defined(__ANDROID__) || defined(__IOS__)
extern "C" void external_pause_game""",
        """	game.shutdown();
}
""" + wasm_game + """
#if defined(__ANDROID__) || defined(__IOS__)
extern "C" void external_pause_game""",
    )

    t = replace(
        t,
        """bool Game::startup(bool *kill,
		InputHandler *input,
		RenderingEngine *rendering_engine,
		const GameStartData &start_data,
		std::string &error_message,
		bool *reconnect,
		ChatBackend *chat_backend)
{

	// "cache"
""",
        """bool Game::startup(bool *kill,
		InputHandler *input,
		RenderingEngine *rendering_engine,
		const GameStartData &start_data,
		std::string &error_message,
		bool *reconnect,
		ChatBackend *chat_backend)
{
	wasm_trace("Game::startup begin");

	// "cache"
""",
    )

    t = replace(
        t,
        """	if (!init(start_data.world_spec.path, start_data.address,
			start_data.socket_port, start_data.game_spec))
		return false;

	if (!createClient(start_data))
		return false;

	m_rendering_engine->initialize(client, hud);

	return true;
}""",
        """	if (!init(start_data.world_spec.path, start_data.address,
			start_data.socket_port, start_data.game_spec))
		return false;
	wasm_trace("Game::startup init done");

	if (!createClient(start_data))
		return false;
	wasm_trace("Game::startup createClient done");

	m_rendering_engine->initialize(client, hud);
	wasm_trace("Game::startup initialize done");

	return true;
}""",
    )

    t = replace(
        t,
        """	texture_src = createTextureSource(false);

	bool result = m_rendering_engine->run();
	if (!result)
		return false;

	load_time_ms = porting::getAwakeTimeUs() / 1000;
	load_last_time_ms = load_time_ms;
	showOverlayMessage(N_("Loading..."), 0, 0);

	shader_src = createShaderSource();""",
        """	wasm_trace("Game::init begin");
	texture_src = createTextureSource(false);

	bool result = m_rendering_engine->run();
	if (!result)
		return false;
	wasm_trace("Game::init engine run done");

	load_time_ms = porting::getAwakeTimeUs() / 1000;
	load_last_time_ms = load_time_ms;
	showOverlayMessage(N_("Loading..."), 0, 0);
	wasm_trace("Game::init initial overlay done");

	shader_src = createShaderSource();""",
    )

    t = replace(
        t,
        """	if (address.empty()) {
		if (!createSingleplayerServer(map_dir, gamespec, port))
			return false;
	}

	return true;
}

bool Game::initSound()""",
        """	if (address.empty()) {
		if (!createSingleplayerServer(map_dir, gamespec, port))
			return false;
	}
	wasm_trace("Game::init server ready");

	return true;
}

bool Game::initSound()""",
    )

    t = replace(
        t,
        """	server = new Server(map_dir, gamespec, simple_singleplayer_mode, bind_addr,
			false, nullptr, error_message);
	server->start();

	copyServerClientCache();

	return true;
}""",
        """	wasm_trace("createSingleplayerServer: creating Server");
	server = new Server(map_dir, gamespec, simple_singleplayer_mode, bind_addr,
			false, nullptr, error_message);
	wasm_trace("createSingleplayerServer: Server created, starting");
	server->start();
	wasm_trace("createSingleplayerServer: Server started");

	copyServerClientCache();

	return true;
}""",
    )

    t = replace(
        t,
        """	showOverlayMessage(N_("Creating client..."), dtime, 10);

	draw_control = new MapDrawControl();""",
        """	showOverlayMessage(N_("Creating client..."), dtime, 10);
	wasm_trace("createClient: overlay done, connecting");

	draw_control = new MapDrawControl();""",
    )

    t = replace(
        t,
        """#if defined(__ANDROID__) || defined(__IOS__)
	porting::notifyServerConnect(!simple_singleplayer_mode);
#endif

	if (!getServerContent()) {""",
        """#if defined(__ANDROID__) || defined(__IOS__)
	porting::notifyServerConnect(!simple_singleplayer_mode);
#endif
	wasm_trace("createClient: connected, fetching content");

	if (!getServerContent()) {""",
    )

    t = replace(
        t,
        """		return false;
	}

	auto *scsf = new GameGlobalShaderConstantSetterFactory(
			&runData.disable_fog, &runData.fog_range, client);""",
        """		return false;
	}
	wasm_trace("createClient: content received");

	auto *scsf = new GameGlobalShaderConstantSetterFactory(
			&runData.disable_fog, &runData.fog_range, client);""",
    )

    t = replace(
        t,
        """	if (!client->afterContentReceived()) {
		infostream << "Connect aborted [Escape]" << std::endl;
		return false;
	}

	m_rendering_engine->draw_load_cleanup();

	/* Camera
	 */
	camera = new Camera(*draw_control, client, m_rendering_engine);""",
        """	if (!client->afterContentReceived()) {
		infostream << "Connect aborted [Escape]" << std::endl;
		return false;
	}
	wasm_trace("createClient: afterContentReceived done");

	m_rendering_engine->draw_load_cleanup();
	wasm_trace("createClient: draw_load_cleanup done");

	/* Camera
	 */
	camera = new Camera(*draw_control, client, m_rendering_engine);""",
    )

    t = replace(
        t,
        """	/* Skybox
	 */
	sky = new Sky(-1, m_rendering_engine, texture_src, shader_src);
	scsf->setSky(sky);
	skybox = NULL;	// This is used/set later on in the main run loop""",
        """	/* Skybox
	 */
	sky = new Sky(-1, m_rendering_engine, texture_src, shader_src);
	scsf->setSky(sky);
	skybox = NULL;	// This is used/set later on in the main run loop
	wasm_trace("createClient: sky created");""",
    )

    t = replace(
        t,
        """	if (!initGui())
		return false;

	/* Set window caption
	 */""",
        """	if (!initGui())
		return false;
	wasm_trace("createClient: gui initialized");

	/* Set window caption
	 */""",
    )

    t = replace(
        t,
        """	if (mapper && client->modsLoaded())
		client->getScript()->on_minimap_ready(mapper);

	return true;
}""",
        """	if (mapper && client->modsLoaded())
		client->getScript()->on_minimap_ready(mapper);
	wasm_trace("createClient: done");

	return true;
}""",
    )

    t = replace(
        t,
        """	bool result = true;
	while ((result = m_rendering_engine->run())) {

		fps_control.limit(device, &dtime);

		// Update client and server
		client->step(dtime);

		if (server != NULL)
			server->step(dtime);

		// End condition
		if (client->mediaReceived() && client->itemdefReceived() &&
				client->nodedefReceived()) {
			break;
		}""",
        """	bool result = true;
	wasm_trace("getServerContent: begin");
	int wasm_content_stage = -1;
	int wasm_content_iter = 0;
	while ((result = m_rendering_engine->run())) {

		fps_control.limit(device, &dtime);

		bool trace_iter = ++wasm_content_iter <= 3 || wasm_content_iter % 50 == 0;
		if (trace_iter)
			wasm_trace("getServerContent: client step begin");

		// Update client and server
		client->step(dtime);

		if (trace_iter)
			wasm_trace("getServerContent: client step done");

		if (server != NULL) {
			if (trace_iter)
				wasm_trace("getServerContent: server step begin");
			server->step(dtime);
			if (trace_iter)
				wasm_trace("getServerContent: server step done");
		}

		int content_stage = !client->mediaReceived() ? 0 :
				(!client->itemdefReceived() ? 1 :
				(!client->nodedefReceived() ? 2 : 3));
		if (content_stage != wasm_content_stage) {
			wasm_content_stage = content_stage;
			wasm_trace(content_stage == 0 ? "getServerContent: waiting media" :
					content_stage == 1 ? "getServerContent: waiting itemdef" :
					content_stage == 2 ? "getServerContent: waiting nodedef" :
					"getServerContent: content ready");
		}

		// End condition
		if (client->mediaReceived() && client->itemdefReceived() &&
				client->nodedefReceived()) {
			wasm_trace("getServerContent: breaking out");
			break;
		}""",
    )

    t = replace(
        t,
        """inline void Game::step(f32 dtime)
{
	if (server)
		server->step(dtime);

	client->step(dtime);
}""",
        """inline void Game::step(f32 dtime)
{
	if (server) {
		wasm_trace("Game::step: server begin");
		server->step(dtime);
		wasm_trace("Game::step: server done");
	}
	wasm_trace("Game::step: client begin");
	client->step(dtime);
	wasm_trace("Game::step: client done");
}""",
    )

    t = replace(
        t,
        """	TimeTaker tt_draw("Draw scene", nullptr, PRECISION_MICRO);
	driver->beginScene(true, true, skycolor);""",
        """	TimeTaker tt_draw("Draw scene", nullptr, PRECISION_MICRO);
	wasm_trace("updateFrame: beginScene begin");
	driver->beginScene(true, true, skycolor);
	wasm_trace("updateFrame: beginScene done");""",
    )

    t = replace(
        t,
        """	m_rendering_engine->draw_scene(skycolor, show_hud,
			m_game_ui->m_flags.show_minimap, draw_wield_tool, draw_crosshair,
			m_game_ui->m_flags.show_nametags);""",
        """	wasm_trace("updateFrame: draw_scene begin");
	m_rendering_engine->draw_scene(skycolor, show_hud,
			m_game_ui->m_flags.show_minimap, draw_wield_tool, draw_crosshair,
			m_game_ui->m_flags.show_nametags);
	wasm_trace("updateFrame: draw_scene done");""",
    )

    t = replace(
        t,
        """	/*
		==================== End scene ====================
	*/
	driver->endScene();

	stats->drawtime = tt_draw.stop(true);""",
        """	/*
		==================== End scene ====================
	*/
	wasm_trace("updateFrame: endScene begin");
	driver->endScene();
	wasm_trace("updateFrame: endScene done");

	stats->drawtime = tt_draw.stop(true);""",
    )
    return t


# ---------------------------------------------------------------------------
# client.cpp / mesh_generator_thread
# ---------------------------------------------------------------------------

def patch_client_cpp(t: str) -> str:
    t = replace(
        t,
        """extern gui::IGUIEnvironment* guienv;""",
        """extern gui::IGUIEnvironment* guienv;
#ifdef __EMSCRIPTEN__
void wasm_trace(const char *msg);
#endif""",
    )
    t = replace(
        t,
        """void Client::step(float dtime)
{
	// Limit a bit
	if (dtime > 2.0)
		dtime = 2.0;""",
        """void Client::step(float dtime)
{
	wasm_trace("Client::step begin");
	// Limit a bit
	if (dtime > 2.0)
		dtime = 2.0;""",
    )
    t = replace(
        t,
        """	ReceiveAll();

	/*
		Packet counter
	*/""",
        """	ReceiveAll();
	wasm_trace("Client::step: ReceiveAll done");

#ifdef __EMSCRIPTEN__
	// Single-threaded: build a small slice of pending block meshes each frame.
	m_mesh_update_thread.stepWasm();
	wasm_trace("Client::step: stepWasm done");
#endif

	/*
		Packet counter
	*/""",
    )
    t = replace(
        t,
        """	// Step environment (also handles player controls)
	m_env.step(dtime);
	m_sound->step(dtime);""",
        """	// Step environment (also handles player controls)
	wasm_trace("Client::step: env begin");
	m_env.step(dtime);
	wasm_trace("Client::step: env done");
	m_sound->step(dtime);""",
    )
    t = replace(
        t,
        """#if USE_SQLITE
	// Write server map
	if (m_localdb && m_localdb_save_interval.step(dtime,
			m_cache_save_interval)) {
		m_localdb->endSave();
		m_localdb->beginSave();
	}
#endif
}""",
        """#if USE_SQLITE
	// Write server map
	if (m_localdb && m_localdb_save_interval.step(dtime,
			m_cache_save_interval)) {
		m_localdb->endSave();
		m_localdb->beginSave();
	}
#endif
	wasm_trace("Client::step end");
}""",
    )
    t = replace(
        t,
        """	infostream<<"Client::afterContentReceived() started"<<std::endl;
	assert(m_itemdef_received); // pre-condition
	assert(m_nodedef_received); // pre-condition
	assert(mediaReceived()); // pre-condition""",
        """	infostream<<"Client::afterContentReceived() started"<<std::endl;
	wasm_trace("afterContentReceived: begin");
	assert(m_itemdef_received); // pre-condition
	assert(m_nodedef_received); // pre-condition
	assert(mediaReceived()); // pre-condition""",
    )
    t = replace(
        t,
        """	m_tsrc->rebuildImagesAndTextures();
	delete[] text;""",
        """	m_tsrc->rebuildImagesAndTextures();
	wasm_trace("afterContentReceived: images and textures rebuilt");
	delete[] text;""",
    )
    t = replace(
        t,
        """	m_shsrc->rebuildShaders();
	delete[] text;""",
        """	m_shsrc->rebuildShaders();
	wasm_trace("afterContentReceived: shaders rebuilt");
	delete[] text;""",
    )
    t = replace(
        t,
        """	m_nodedef->runNodeResolveCallbacks();
	delete[] text;""",
        """	m_nodedef->runNodeResolveCallbacks();
	wasm_trace("afterContentReceived: node aliases updated");
	delete[] text;""",
    )
    t = replace(
        t,
        """	// Update node textures and assign shaders to each tile
	infostream<<"- Updating node textures"<<std::endl;""",
        """	// Update node textures and assign shaders to each tile
	wasm_trace("afterContentReceived: updateTextures begin");
	infostream<<"- Updating node textures"<<std::endl;""",
    )
    t = replace(
        t,
        """	bool result = m_nodedef->updateTextures(this, &tu_args);
	delete[] tu_args.text_base;

	if (!result || *m_connect_aborted)
		return false;""",
        """	bool result = m_nodedef->updateTextures(this, &tu_args);
	wasm_trace("afterContentReceived: updateTextures done");
	delete[] tu_args.text_base;

	if (!result || *m_connect_aborted)
		return false;""",
    )
    t = replace(
        t,
        """	// Start mesh update thread after setting up content definitions
	infostream<<"- Starting mesh update thread"<<std::endl;
	m_mesh_update_thread.start();

	m_state = LC_Ready;
	sendReady();""",
        """	// Start mesh update thread after setting up content definitions
	infostream<<"- Starting mesh update thread"<<std::endl;
	m_mesh_update_thread.start();
	wasm_trace("afterContentReceived: mesh update thread started");

	m_state = LC_Ready;
	wasm_trace("afterContentReceived: sending ready");
	sendReady();
	wasm_trace("afterContentReceived: ready sent");""",
    )
    t = replace(
        t,
        """	infostream<<"Client::afterContentReceived() done"<<std::endl;
	delete[] text;

	return true;
}""",
        """	infostream<<"Client::afterContentReceived() done"<<std::endl;
	wasm_trace("afterContentReceived: done");
	delete[] text;

	return true;
}""",
    )
    return t


def patch_mesh_h(t: str) -> str:
    t = replace(
        t,
        """	void updateBlock(Map *map, v3s16 p, bool ack_block_to_server, bool urgent,
			bool update_neighbors = false);

	v3s16 m_camera_offset;""",
        """	void updateBlock(Map *map, v3s16 p, bool ack_block_to_server, bool urgent,
			bool update_neighbors = false);

#ifdef __EMSCRIPTEN__
	// Runs one bounded mesh-generation step on the main thread.
	void stepWasm();
#endif

	v3s16 m_camera_offset;""",
    )
    return t


def patch_mesh_cpp(t: str) -> str:
    step = """
#ifdef __EMSCRIPTEN__
void MeshUpdateThread::stepWasm()
{
	if (stopRequested())
		return;

	// One queued block per browser frame keeps input responsive while blocks
	// stream in; the remaining queue is drained on later frames.
	for (int n = 0; n < 1; n++) {
		QueuedMeshUpdate *q = m_queue_in.pop();
		if (!q)
			break;
		ScopeProfiler sp(g_profiler, "Client: Mesh making (sum)");
		MapBlockMesh *mesh_new = new MapBlockMesh(q->data, m_camera_offset);

		MeshUpdateResult r;
		r.p = q->p;
		r.mesh = mesh_new;
		r.ack_block_to_server = q->ack_block_to_server;
		r.map_blocks = q->map_blocks;
		m_queue_out.push_back(r);

		delete q;
	}
}
#endif
"""
    t = replace(
        t,
        """		m_queue_out.push_back(r);

		delete q;
	}
}""",
        """		m_queue_out.push_back(r);

		delete q;
	}
}
""" + step,
    )
    return t


# ---------------------------------------------------------------------------
# threading/sdl_thread
# ---------------------------------------------------------------------------

def patch_sdl_semaphore_h(t: str) -> str:
    t = replace(
        t,
        """private:
	SDL_Semaphore *semaphore;
};""",
        """private:
#ifdef __EMSCRIPTEN__
	// Single-threaded: SDL_CreateSemaphore fails without pthreads, so keep a counter.
	int m_wasm_count = 0;
#else
	SDL_Semaphore *semaphore;
#endif
};""",
    )
    return t


def patch_sdl_semaphore_cpp(t: str) -> str:
    t = replace(
        t,
        """Semaphore::Semaphore(int val)
{
	semaphore = SDL_CreateSemaphore(val);
	FATAL_ERROR_IF(!semaphore, "SDL_CreateSemaphore failed");
}

Semaphore::~Semaphore()
{
	SDL_DestroySemaphore(semaphore);
}

void Semaphore::post(unsigned int num)
{
	assert(num > 0);
	for (unsigned i = 0; i < num; i++) {
		SDL_SignalSemaphore(semaphore);
	}
}

void Semaphore::wait()
{
	SDL_WaitSemaphore(semaphore);
}

bool Semaphore::wait(unsigned int time_ms)
{
	bool ret;
	if (time_ms > 0) {
		ret = SDL_WaitSemaphoreTimeout(semaphore, time_ms);
	} else {
		ret = SDL_TryWaitSemaphore(semaphore);
	}
	return ret;
}""",
        """Semaphore::Semaphore(int val)
{
#ifdef __EMSCRIPTEN__
	// Single-threaded build: SDL semaphores are not available without pthreads.
	m_wasm_count = val;
#else
	semaphore = SDL_CreateSemaphore(val);
	FATAL_ERROR_IF(!semaphore, "SDL_CreateSemaphore failed");
#endif
}

Semaphore::~Semaphore()
{
#ifdef __EMSCRIPTEN__
	// Nothing to destroy.
#else
	SDL_DestroySemaphore(semaphore);
#endif
}

void Semaphore::post(unsigned int num)
{
	assert(num > 0);
#ifdef __EMSCRIPTEN__
	m_wasm_count += (int)num;
#else
	for (unsigned i = 0; i < num; i++) {
		SDL_SignalSemaphore(semaphore);
	}
#endif
}

void Semaphore::wait()
{
#ifdef __EMSCRIPTEN__
	// The only waiters are worker threads, which are not started in the
	// single-threaded build; never block the browser main thread.
	if (m_wasm_count > 0)
		--m_wasm_count;
#else
	SDL_WaitSemaphore(semaphore);
#endif
}

bool Semaphore::wait(unsigned int time_ms)
{
#ifdef __EMSCRIPTEN__
	if (m_wasm_count > 0) {
		--m_wasm_count;
		return true;
	}
	return false;
#else
	bool ret;
	if (time_ms > 0) {
		ret = SDL_WaitSemaphoreTimeout(semaphore, time_ms);
	} else {
		ret = SDL_TryWaitSemaphore(semaphore);
	}
	return ret;
#endif
}""",
    )
    return t


def patch_sdl_thread_h(t: str) -> str:
    t = replace(
        t,
        """	bool isCurrentThread() { return SDL_GetCurrentThreadID() == getThreadId(); }""",
        """#ifdef __EMSCRIPTEN__
	// Only the main thread exists in the single-threaded build.
	bool isCurrentThread() { return true; }
#else
	bool isCurrentThread() { return SDL_GetCurrentThreadID() == getThreadId(); }
#endif""",
    )
    return t


def patch_sdl_thread_cpp(t: str) -> str:
    t = replace(
        t,
        """bool Thread::start()
{
	MutexAutoLock lock(m_mutex);

	if (m_running || m_thread_obj)
		return false;""",
        """bool Thread::start()
{
#ifdef __EMSCRIPTEN__
	// Single-threaded build: no worker threads are created. The mesh update
	// "thread" is driven synchronously from Client::step().
	MutexAutoLock lock(m_mutex);
	if (m_running || m_thread_obj)
		return false;
	m_request_stop = false;
	m_started = false;
	m_running = true;
	m_started = true;
	return true;
#else
	MutexAutoLock lock(m_mutex);

	if (m_running || m_thread_obj)
		return false;""",
    )
    t = replace(
        t,
        """	m_joinable = true;

	return true;
}

bool Thread::stop()""",
        """	m_joinable = true;

	return true;
#endif
}

bool Thread::stop()""",
    )
    t = replace(
        t,
        """unsigned int Thread::getNumberOfProcessors()
{
	return SDL_GetNumLogicalCPUCores();
}""",
        """unsigned int Thread::getNumberOfProcessors()
{
#ifdef __EMSCRIPTEN__
	return 1;
#else
	return SDL_GetNumLogicalCPUCores();
#endif
}""",
    )
    return t


# ---------------------------------------------------------------------------
# server.cpp
# ---------------------------------------------------------------------------

def patch_server_cpp(t: str) -> str:
    t = replace(
        t,
        """#include "gameparams.h"

class ClientNotFoundException""",
        """#include "gameparams.h"
#ifdef __EMSCRIPTEN__
#include <emscripten.h>
void wasm_trace(const char *msg);
static bool g_wasm_server_initial_step_done = false;
#endif

class ClientNotFoundException""",
    )

    t = replace(
        t,
        """	// Start thread
	m_thread->start();

	actionstream << "World at [" << m_path_world << "]" << std::endl;""",
        """	// Start thread
#ifdef __EMSCRIPTEN__
	// Single-threaded: Server::step() runs AsyncRunStep() and Receive() directly.
	g_wasm_server_initial_step_done = false;
#else
	m_thread->start();
#endif

	actionstream << "World at [" << m_path_world << "]" << std::endl;""",
    )

    t = replace(
        t,
        """	// Throw if fatal error occurred in thread
	std::string async_err = m_async_fatal_error.get();
	if (!async_err.empty()) {
		if (!m_simple_singleplayer_mode) {
			m_env->kickAllPlayers(SERVER_ACCESSDENIED_CRASH,
				g_settings->get("kick_msg_crash"),
				g_settings->getBool("ask_reconnect_on_crash"));
		}
		throw ServerError("AsyncErr: " + async_err);
	}
}""",
        """	// Throw if fatal error occurred in thread
	std::string async_err = m_async_fatal_error.get();
	if (!async_err.empty()) {
		if (!m_simple_singleplayer_mode) {
			m_env->kickAllPlayers(SERVER_ACCESSDENIED_CRASH,
				g_settings->get("kick_msg_crash"),
				g_settings->getBool("ask_reconnect_on_crash"));
		}
		throw ServerError("AsyncErr: " + async_err);
	}

#ifdef __EMSCRIPTEN__
	// Single-threaded replacement for ServerThread::run(): run one server
	// slice and drain incoming local-link packets on the main thread.
	if (async_err.empty()) {
		try {
			bool initial = !g_wasm_server_initial_step_done;
			g_wasm_server_initial_step_done = true;
			wasm_trace("Server::step: AsyncRunStep begin");
			AsyncRunStep(initial);
			wasm_trace("Server::step: AsyncRunStep done");
			wasm_trace("Server::step: Receive begin");
			Receive();
			wasm_trace("Server::step: Receive done");
		} catch (con::PeerNotFoundException &e) {
			infostream << "Server: PeerNotFoundException" << std::endl;
		} catch (ClientNotFoundException &e) {
		} catch (con::ConnectionBindFailed &e) {
			setAsyncFatalError(e.what());
		} catch (LuaError &e) {
			setAsyncFatalError(e);
		} catch (SerializationError &e) {
			setAsyncFatalError("ServerThread::run: " + std::string(e.what()));
		} catch (DatabaseException &e) {
			setAsyncFatalError("ServerThread::run: " + std::string(e.what()));
		}
	}
#endif
}""",
    )

    t = replace(
        t,
        """	{
		float &counter = m_emergethread_trigger_timer;
		counter -= dtime;
		if (counter <= 0.0f) {
			counter = 2.0f;

			m_emerge->startThreads();
		}
	}""",
        """	{
		float &counter = m_emergethread_trigger_timer;
		counter -= dtime;
		if (counter <= 0.0f) {
			counter = 2.0f;

			m_emerge->startThreads();
		}
#ifdef __EMSCRIPTEN__
		wasm_trace("Server::AsyncRunStep: emerge begin");
		m_emerge->step();
		wasm_trace("Server::AsyncRunStep: emerge done");
#endif
	}""",
    )

    t = replace(
        t,
        """			// Save environment metadata
			m_env->saveMeta();
		}
	}

	m_shutdown_state.tick(dtime, this);""",
        """			// Save environment metadata
			m_env->saveMeta();
#ifdef __EMSCRIPTEN__
			EM_ASM({
				if (window.MultiCraftSync)
					window.MultiCraftSync();
			});
#endif
		}
	}

	m_shutdown_state.tick(dtime, this);""",
    )

    t = replace(
        t,
        """	{
		// Send blocks to clients
		SendBlocks(dtime);
	}

	if((dtime < 0.001) && !initial_step)
		return;""",
        """	{
		// Send blocks to clients
		wasm_trace("Server::AsyncRunStep: SendBlocks begin");
		SendBlocks(dtime);
		wasm_trace("Server::AsyncRunStep: SendBlocks done");
	}

	if((dtime < 0.001) && !initial_step) {
		wasm_trace("Server::AsyncRunStep: early return");
		return;
	}""",
    )

    t = replace(
        t,
        """		// Step environment
		m_env->step(dtime);
	}""",
        """		// Step environment
		wasm_trace("Server::AsyncRunStep: env step begin");
		m_env->step(dtime);
		wasm_trace("Server::AsyncRunStep: env step done");
	}""",
    )
    return t


# ---------------------------------------------------------------------------
# emerge.h / emerge.cpp: cooperative single-threaded map generation
# ---------------------------------------------------------------------------

def patch_emerge_h(t: str) -> str:
    t = replace(
        t,
        """	void startThreads();
	void stopThreads();
	bool isRunning();""",
        """	void startThreads();
	void stopThreads();
	void step();
	bool isRunning();""",
    )
    return t


def patch_emerge_cpp(t: str) -> str:
    t = replace(
        t,
        """	Event m_queue_event;
	std::queue<v3s16> m_block_queue;

	bool popBlockEmerge(v3s16 *pos, BlockEmergeData *bedata);""",
        """	Event m_queue_event;
	std::queue<v3s16> m_block_queue;

#ifdef __EMSCRIPTEN__
	void initForWasm();
	bool runOne();
#endif

	bool popBlockEmerge(v3s16 *pos, BlockEmergeData *bedata);""",
    )

    t = replace(
        t,
        """Mapgen *EmergeManager::getCurrentMapgen()
{
	if (!m_threads_active)
		return nullptr;

	for (u32 i = 0; i != m_threads.size(); i++) {
		EmergeThread *t = m_threads[i];
		if (t->isRunning() && t->isCurrentThread())
			return t->m_mapgen;
	}

	return nullptr;
}""",
        """Mapgen *EmergeManager::getCurrentMapgen()
{
#ifdef __EMSCRIPTEN__
	if (m_threads_active && !m_mapgens.empty())
		return m_mapgens[0];
	return nullptr;
#else
	if (!m_threads_active)
		return nullptr;

	for (u32 i = 0; i != m_threads.size(); i++) {
		EmergeThread *t = m_threads[i];
		if (t->isRunning() && t->isCurrentThread())
			return t->m_mapgen;
	}

	return nullptr;
#endif
}""",
    )

    t = replace(
        t,
        """void EmergeManager::startThreads()
{
	if (m_threads_active)
		return;

	for (u32 i = 0; i != m_threads.size(); i++)
		m_threads[i]->start();

	m_threads_active = true;
}


void EmergeManager::stopThreads()
{
	if (!m_threads_active)
		return;

	// Request thread stop in parallel
	for (u32 i = 0; i != m_threads.size(); i++) {
		m_threads[i]->stop();
		m_threads[i]->signal();
	}

	// Then do the waiting for each
	for (u32 i = 0; i != m_threads.size(); i++)
		m_threads[i]->wait();

	m_threads_active = false;
}""",
        """void EmergeManager::startThreads()
{
	if (m_threads_active)
		return;

#ifdef __EMSCRIPTEN__
	// Single-threaded: initialize the emerge worker(s) and process them from
	// EmergeManager::step() on the main thread.
	for (u32 i = 0; i != m_threads.size(); i++)
		m_threads[i]->initForWasm();
	m_threads_active = true;
	return;
#else
	for (u32 i = 0; i != m_threads.size(); i++)
		m_threads[i]->start();

	m_threads_active = true;
#endif
}


void EmergeManager::stopThreads()
{
	if (!m_threads_active)
		return;

#ifdef __EMSCRIPTEN__
	for (u32 i = 0; i != m_threads.size(); i++)
		m_threads[i]->stop();
	m_threads_active = false;
	return;
#else
	// Request thread stop in parallel
	for (u32 i = 0; i != m_threads.size(); i++) {
		m_threads[i]->stop();
		m_threads[i]->signal();
	}

	// Then do the waiting for each
	for (u32 i = 0; i < m_threads.size(); i++)
		m_threads[i]->wait();

	m_threads_active = false;
#endif
}


void EmergeManager::step()
{
#ifdef __EMSCRIPTEN__
	if (!m_threads_active)
		return;
	// Bounded work per server step so the browser frame stays responsive.
	for (int n = 0; n < 1; n++) {
		bool did = false;
		for (u32 i = 0; i != m_threads.size(); i++) {
			if (m_threads[i]->runOne())
				did = true;
		}
		if (!did)
			break;
	}
#endif
}""",
    )

    t = replace(
        t,
        """void EmergeThread::signal()
{
	m_queue_event.signal();
}""",
        """void EmergeThread::signal()
{
	m_queue_event.signal();
}


#ifdef __EMSCRIPTEN__
void EmergeThread::initForWasm()
{
	m_map = &m_server->m_env->getServerMap();
	m_emerge = m_server->m_emerge;
	if (id < (int)m_emerge->m_mapgens.size())
		m_mapgen = m_emerge->m_mapgens[id];
	enable_mapgen_debug_info = m_emerge->enable_mapgen_debug_info;
}


bool EmergeThread::runOne()
{
	if (stopRequested())
		return false;
	if (!m_map || !m_emerge || !m_mapgen)
		initForWasm();

	v3s16 pos;
	BlockEmergeData bedata;
	BlockMakeData bmdata;
	if (!popBlockEmerge(&pos, &bedata))
		return false;
	if (blockpos_over_max_limit(pos))
		return true;

	EmergeAction action;
	MapBlock *block = nullptr;
	std::map<v3s16, MapBlock *> modified_blocks;
	bool allow_gen = bedata.flags & BLOCK_EMERGE_ALLOW_GEN;

	try {
		action = getBlockOrStartGen(pos, allow_gen, &block, &bmdata);
		if (action == EMERGE_GENERATED) {
			{
				ScopeProfiler sp(g_profiler,
					"EmergeThread: Mapgen::makeChunk", SPT_AVG);
				m_mapgen->makeChunk(&bmdata);
			}
			block = finishGen(pos, &bmdata, &modified_blocks);
			if (!block)
				action = EMERGE_ERRORED;
		}
		runCompletionCallbacks(pos, action, bedata.callbacks);
		if (block) {
			modified_blocks[pos] = block;
			if (!modified_blocks.empty())
				m_server->SetBlocksNotSent(modified_blocks);
		}
	} catch (VersionMismatchException &e) {
		std::ostringstream err;
		err << "World data version mismatch in MapBlock " << PP(pos)
			<< std::endl << "\\"" << e.what() << "\\"" << std::endl;
		m_server->setAsyncFatalError(err.str());
	} catch (SerializationError &e) {
		m_server->setAsyncFatalError(
			std::string("EmergeThread::runOne: ") + e.what());
	} catch (DatabaseException &e) {
		m_server->setAsyncFatalError(
			std::string("EmergeThread::runOne: ") + e.what());
	}
	return true;
}
#endif""",
    )
    return t


# ---------------------------------------------------------------------------
# guiEngine.cpp: menu bypassed in this milestone; keep its waits non-blocking
# ---------------------------------------------------------------------------

def patch_l_http_h(t: str) -> str:
    t = replace(
        t,
        """public:
	static void Initialize(lua_State *L, int top);
	static void InitializeAsync(lua_State *L, int top);
	static void read_http_fetch_request(lua_State *L, HTTPFetchRequest &req);""",
        """public:
	static void Initialize(lua_State *L, int top);
	static void InitializeAsync(lua_State *L, int top);
	static void read_http_fetch_request(lua_State *L, HTTPFetchRequest &req);
#if !USE_CURL
	static int l_set_http_api_lua(lua_State *L);
	static int l_request_http_api(lua_State *L);
#endif""",
    )
    return t


def patch_l_http(t: str) -> str:
    t = replace(
        t,
        """#endif

void ModApiHttp::Initialize(lua_State *L, int top)""",
        """#else
void ModApiHttp::read_http_fetch_request(lua_State *L, HTTPFetchRequest &req)
{
	// ENABLE_CURL=OFF: the main menu still links its download_file helper.
	(void)L;
	(void)req;
}

int ModApiHttp::l_set_http_api_lua(lua_State *L)
{
	NO_MAP_LOCK_REQUIRED;
	luaL_checktype(L, 1, LUA_TFUNCTION);
	lua_rawseti(L, LUA_REGISTRYINDEX, CUSTOM_RIDX_HTTP_API_LUA);
	return 0;
}

int ModApiHttp::l_request_http_api(lua_State *L)
{
	NO_MAP_LOCK_REQUIRED;
	// ENABLE_CURL=OFF: no HTTP backend, so mods get nil.
	lua_pushnil(L);
	return 1;
}
#endif

void ModApiHttp::Initialize(lua_State *L, int top)""",
    )
    t = replace(
        t,
        """	if (isMainmenu) {
		API_FCT(get_http_api);
	} else {
		API_FCT(request_http_api);
		API_FCT(set_http_api_lua);
	}

#endif
}""",
        """	if (isMainmenu) {
		API_FCT(get_http_api);
	} else {
		API_FCT(request_http_api);
		API_FCT(set_http_api_lua);
	}

#else
	// Keep the builtin HTTP API hooks available with ENABLE_CURL=OFF.
	API_FCT(request_http_api);
	API_FCT(set_http_api_lua);
#endif
}""",
    )
    return t


def patch_shader_cpp(t: str) -> str:
    t = replace(
        t,
        """	if (use_gles) {
		shaders_header << R"(
			#version 100
		)";""",
        """	if (use_gles) {
		// Irrlicht's COGLES3Driver looks for #version at the very start of the
		// program and inserts its main() wrapper after that line.
		shaders_header << "#version 100\\n";""",
    )
    t = replace(
        t,
        """	// Only the nodes read the lights around them
	const bool lights = name == "nodes_shader" && smooth_lighting && point_lights;
	// The name a driver without a shader compiler picks its prebuilt program by, branch included
	vertex_shader = "//SHADER:" + name + shaderVariant(name, material_type,
			shaderinfo.base_material, lights) + "\\n" + vertex_shader;""",
        """	// Only the nodes read the lights around them
	const bool lights = name == "nodes_shader" && smooth_lighting && point_lights;
	// The name a driver without a shader compiler picks its prebuilt program by, branch included
	std::string shader_marker = "//SHADER:" + name + shaderVariant(name, material_type,
			shaderinfo.base_material, lights) + "\\n";
#ifdef __EMSCRIPTEN__
	// Irrlicht's COGLES3Driver recognises #version only as the very first token
	// and inserts its main() wrapper right after that line. Keep the marker below it.
	if (use_gles && !vertex_shader.empty() && vertex_shader[0] == '#') {
		size_t version_end = vertex_shader.find('\\n');
		if (version_end != std::string::npos)
			vertex_shader.insert(version_end + 1, shader_marker);
		else
			vertex_shader += shader_marker;
	} else
#endif
		vertex_shader = shader_marker + vertex_shader;""",
    )
    t = replace(
        t,
        """#ifndef NDEBUG
		dumpShaderProgram(warningstream, "Vertex", vertex_shader);""",
        """#if !defined(NDEBUG) || defined(__EMSCRIPTEN__)
		dumpShaderProgram(warningstream, "Vertex", vertex_shader);""",
    )
    return t


def patch_inputhandler_cpp(t: str) -> str:
    t = replace(
        t,
        """#include "settings.h"
""",
        """#include "settings.h"
#include "log.h"
""",
    )
    t = replace(
        t,
        """	} else if (event.EventType == irr::EET_LOG_TEXT_EVENT) {
		if (event.LogEvent.Level == irr::ELL_ERROR)
			RenderingEngine::noteEngineError(event.LogEvent.Text);
#ifndef NDEBUG""",
        """	} else if (event.EventType == irr::EET_LOG_TEXT_EVENT) {
		if (event.LogEvent.Level == irr::ELL_ERROR)
			RenderingEngine::noteEngineError(event.LogEvent.Text);
#ifdef __EMSCRIPTEN__
		{
			static const LogLevel irr_loglev_conv[] = {
					LL_VERBOSE, // ELL_DEBUG
					LL_INFO,    // ELL_INFORMATION
					LL_WARNING, // ELL_WARNING
					LL_ERROR,   // ELL_ERROR
					LL_NONE,    // ELL_NONE
			};
			if ((int)event.LogEvent.Level < (int)(sizeof(irr_loglev_conv) / sizeof(irr_loglev_conv[0])))
				g_logger.log(irr_loglev_conv[event.LogEvent.Level],
						std::string("Irrlicht: ") + event.LogEvent.Text);
		}
#endif
#ifndef NDEBUG""",
    )
    return t


def patch_render_core(t: str) -> str:
    t = replace(
        t,
        """#include "client/shadows/dynamicshadowsrender.h"
""",
        """#include "client/shadows/dynamicshadowsrender.h"
#ifdef __EMSCRIPTEN__
void wasm_trace(const char *msg);
#endif
""",
    )
    t = replace(
        t,
        """void RenderingCore::draw3D()
{
	smgr->drawAll();
	if (shadow_renderer)
		shadow_renderer->drawDebug();

	driver->setTransform(video::ETS_WORLD, core::IdentityMatrix);
	if (!show_hud)
		return;
	hud->drawBlockBounds();
	hud->drawSelectionMesh();
	if (draw_wield_tool)
		camera->drawWieldedTool();
}""",
        """void RenderingCore::draw3D()
{
	wasm_trace("draw3D: smgr->drawAll begin");
	smgr->drawAll();
	wasm_trace("draw3D: smgr->drawAll done");
	if (shadow_renderer)
		shadow_renderer->drawDebug();

	driver->setTransform(video::ETS_WORLD, core::IdentityMatrix);
	if (!show_hud)
		return;
	wasm_trace("draw3D: hud overlays begin");
	hud->drawBlockBounds();
	hud->drawSelectionMesh();
	if (draw_wield_tool)
		camera->drawWieldedTool();
	wasm_trace("draw3D: done");
}""",
    )
    t = replace(
        t,
        """void RenderingCore::drawHUD()
{
	if (show_hud && draw_crosshair)
		hud->drawCrosshair();
	
	hud->drawLuaElements(camera->getOffset(), show_hud);

	if (show_hud) {
		if (draw_nametags)
			camera->drawNametags();
		if (mapper && show_minimap)
			mapper->drawMinimap();
	}
	guienv->drawAll();""",
        """void RenderingCore::drawHUD()
{
	wasm_trace("drawHUD: begin");
	if (show_hud && draw_crosshair)
		hud->drawCrosshair();
	
	wasm_trace("drawHUD: lua elements begin");
	hud->drawLuaElements(camera->getOffset(), show_hud);
	wasm_trace("drawHUD: lua elements done");

	if (show_hud) {
		if (draw_nametags)
			camera->drawNametags();
		if (mapper && show_minimap)
			mapper->drawMinimap();
	}
	wasm_trace("drawHUD: guienv drawAll begin");
	guienv->drawAll();
	wasm_trace("drawHUD: guienv drawAll done");""",
    )
    t = replace(
        t,
        """void RenderingCore::drawPostFx()
{
	client->getEnv().getClientMap().renderPostFx(camera->getCameraMode());
}""",
        """void RenderingCore::drawPostFx()
{
	wasm_trace("drawPostFx: begin");
	client->getEnv().getClientMap().renderPostFx(camera->getCameraMode());
	wasm_trace("drawPostFx: done");
}""",
    )
    return t


def patch_render_plain(t: str) -> str:
    t = replace(
        t,
        """#include "plain.h"
#include "settings.h"
""",
        """#include "plain.h"
#include "settings.h"
#ifdef __EMSCRIPTEN__
void wasm_trace(const char *msg);
#endif
""",
    )
    t = replace(
        t,
        """void RenderingCorePlain::drawAll()
{
	draw3D();
	drawPostFx();
	upscale();
	drawHUD();
}""",
        """void RenderingCorePlain::drawAll()
{
	wasm_trace("drawAll: begin");
	draw3D();
	wasm_trace("drawAll: draw3D done");
	drawPostFx();
	wasm_trace("drawAll: drawPostFx done");
	upscale();
	wasm_trace("drawAll: upscale done");
	drawHUD();
	wasm_trace("drawAll: done");
}""",
    )
    return t


def patch_guiengine(t: str) -> str:
    t = replace(
        t,
        """		{
			m_sound_manager->setListenerGain(0.0f);
			sleep_ms(50);
			continue;
		}""",
        """		{
			m_sound_manager->setListenerGain(0.0f);
#ifndef __EMSCRIPTEN__
			sleep_ms(50);
#endif
			continue;
		}""",
    )
    t = replace(
        t,
        """		if (m_clouds_enabled)
			cloudPostProcess(frametime_min, device);
		else
			sleep_ms(frametime_min);""",
        """		if (m_clouds_enabled)
			cloudPostProcess(frametime_min, device);
		else {
#ifndef __EMSCRIPTEN__
			sleep_ms(frametime_min);
#endif
		}""",
    )
    return t


def patch_sound_openal_cpp(t: str) -> str:
    t = replace(
        t,
        """size_t buffer_sound_read_func(void *ptr, size_t size, size_t nmemb, void *datasource)
{
	BufferSource *s = (BufferSource *)datasource;
	size_t copied_size = MYMIN(s->len - s->cur_offset, size);
	memcpy(ptr, s->buf + s->cur_offset, copied_size);
	s->cur_offset += copied_size;
	return copied_size;
}""",
        """size_t buffer_sound_read_func(void *ptr, size_t size, size_t nmemb, void *datasource)
{
	BufferSource *s = (BufferSource *)datasource;
	if (size == 0 || nmemb == 0)
		return 0;
	size_t request_size = size * nmemb;
	size_t copied_size = MYMIN(s->len - s->cur_offset, request_size);
	memcpy(ptr, s->buf + s->cur_offset, copied_size);
	s->cur_offset += copied_size;
	return copied_size / size;
}""",
    )
    return t


def patch_tile_cpp(t: str) -> str:
    t = replace(
        t,
        """		else
		{
			errorstream << "generateImagePart(): Invalid "
""",
        """		/*
			[hsl:<hue>:<saturation>:<lightness>
			Adjust hue, saturation and lightness of the base image.
		*/
		else if (str_starts_with(part_of_name, "[hsl:")) {
			if (baseimg == NULL) {
				errorstream << "generateImagePart(): baseimg == NULL for [hsl, cancelling." << std::endl;
				return false;
			}
			Strfnd sf(part_of_name);
			sf.next(":");
			int hue_deg = stoi(sf.next(":"));
			std::string sat_str = sf.next(":");
			std::string light_str = sf.next(":");
			int sat_pct = is_number(sat_str) ? stoi(sat_str) : 0;
			int light_pct = is_number(light_str) ? stoi(light_str) : 0;
			float hue_off = hue_deg / 360.0f;
			float sat_mul = 1.0f + sat_pct / 100.0f;
			float light_off = light_pct / 100.0f;
			core::dimension2d<u32> dim = baseimg->getDimension();
			applyPerPixel(baseimg, v2u32(0, 0), v2u32(dim.Width, dim.Height), [=](video::SColor c) {
				float r = c.getRed() / 255.0f;
				float g = c.getGreen() / 255.0f;
				float b = c.getBlue() / 255.0f;
				float mx = r > g ? (r > b ? r : b) : (g > b ? g : b);
				float mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
				float l = (mx + mn) * 0.5f;
				float h = 0.0f;
				float s = 0.0f;
				if (mx != mn) {
					float d = mx - mn;
					s = l > 0.5f ? d / (2.0f - mx - mn) : d / (mx + mn);
					if (mx == r)
						h = (g - b) / d + (g < b ? 6.0f : 0.0f);
					else if (mx == g)
						h = (b - r) / d + 2.0f;
					else
						h = (r - g) / d + 4.0f;
					h /= 6.0f;
				}
				h += hue_off;
				while (h < 0.0f) h += 1.0f;
				while (h >= 1.0f) h -= 1.0f;
				s *= sat_mul;
				if (s < 0.0f) s = 0.0f;
				if (s > 1.0f) s = 1.0f;
				l += light_off;
				if (l < 0.0f) l = 0.0f;
				if (l > 1.0f) l = 1.0f;
				float q = l < 0.5f ? l * (1.0f + s) : l + s - l * s;
				float p = 2.0f * l - q;
				auto h2r = [](float p, float q, float t) {
					if (t < 0.0f) t += 1.0f;
					if (t > 1.0f) t -= 1.0f;
					if (t < 1.0f / 6.0f) return p + (q - p) * 6.0f * t;
					if (t < 1.0f / 2.0f) return q;
					if (t < 2.0f / 3.0f) return p + (q - p) * (2.0f / 3.0f - t) * 6.0f;
					return p;
				};
				float nr = s == 0.0f ? l : h2r(p, q, h + 1.0f / 3.0f);
				float ng = s == 0.0f ? l : h2r(p, q, h);
				float nb = s == 0.0f ? l : h2r(p, q, h - 1.0f / 3.0f);
				if (nr < 0.0f) nr = 0.0f; else if (nr > 1.0f) nr = 1.0f;
				if (ng < 0.0f) ng = 0.0f; else if (ng > 1.0f) ng = 1.0f;
				if (nb < 0.0f) nb = 0.0f; else if (nb > 1.0f) nb = 1.0f;
				c.setRed((u32)floor(nr * 255.0f + 0.5f));
				c.setGreen((u32)floor(ng * 255.0f + 0.5f));
				c.setBlue((u32)floor(nb * 255.0f + 0.5f));
				return c;
			});
		}
		else
		{
			errorstream << "generateImagePart(): Invalid "
""",
    )
    return t


patch("src/CMakeLists.txt", patch_src_cmake)
patch("src/porting.h", patch_porting_h)
patch("src/porting.cpp", patch_porting)
patch("src/main.cpp", patch_main)
patch("src/client/clientlauncher.h", patch_clientlauncher_h)
patch("src/client/clientlauncher.cpp", patch_clientlauncher_cpp)
patch("src/client/renderingengine.cpp", patch_renderingengine)
patch("src/client/game.h", patch_game_h)
patch("src/client/game.cpp", patch_game_cpp)
patch("src/client/sound_openal.cpp", patch_sound_openal_cpp)
patch("src/client/tile.cpp", patch_tile_cpp)
patch("src/client/client.cpp", patch_client_cpp)
patch("src/client/mesh_generator_thread.h", patch_mesh_h)
patch("src/client/mesh_generator_thread.cpp", patch_mesh_cpp)
patch("src/threading/sdl_thread.h", patch_sdl_thread_h)
patch("src/threading/sdl_thread.cpp", patch_sdl_thread_cpp)
patch("src/threading/sdl_semaphore.h", patch_sdl_semaphore_h)
patch("src/threading/sdl_semaphore.cpp", patch_sdl_semaphore_cpp)
patch("src/server.cpp", patch_server_cpp)
patch("src/emerge.h", patch_emerge_h)
patch("src/emerge.cpp", patch_emerge_cpp)
patch("src/script/lua_api/l_http.h", patch_l_http_h)
patch("src/script/lua_api/l_http.cpp", patch_l_http)
patch("src/client/shader.cpp", patch_shader_cpp)
patch("src/client/inputhandler.cpp", patch_inputhandler_cpp)
patch("src/client/render/core.cpp", patch_render_core)
patch("src/client/render/plain.cpp", patch_render_plain)
patch("src/gui/guiEngine.cpp", patch_guiengine)

print("All MultiCraft patches applied successfully.")
