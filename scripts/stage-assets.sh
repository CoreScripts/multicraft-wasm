#!/usr/bin/env bash
set -euo pipefail

# Stages the read-only filesystem image that --preload-file maps to /game.
# Usage: scripts/stage-assets.sh [path-to-multicraft] [path-to-irrlicht] [output-dir]
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/versions.env
source "$ROOT/scripts/versions.env"
MULTICRAFT_SRC="${1:-$ROOT/src/multicraft}"
IRRLICHT_SRC="${2:-$ROOT/deps/irrlicht}"
OUT="${3:-$ROOT/web-assets}"
VOXELIBRE_REPO="${VOXELIBRE_REPO:-https://github.com/VoxeLibre/VoxeLibre.git}"

if [ ! -d "$MULTICRAFT_SRC/builtin" ]; then
	echo "MultiCraft source not found at $MULTICRAFT_SRC" >&2
	exit 1
fi

size_h() {
	du -sh "$1" 2>/dev/null | cut -f1
}

rm -rf "$OUT"
mkdir -p "$OUT/games" "$OUT/textures/base" "$OUT/client/shaders/Irrlicht/Common" "$OUT/locale"

echo "==> Staging /game/builtin"
cp -a "$MULTICRAFT_SRC/builtin" "$OUT/builtin"

# VoxeLibre's mods call a couple of Luanti APIs added after this MultiCraft
# engine fork. Provide compatible implementations in Lua before mods load.
cat > "$OUT/builtin/common/wasm_compat.lua" <<'LUA'
if not core.get_mapgen_edges then
	function core.get_mapgen_edges(mapgen_limit, chunksize)
		local blocksize = core.MAP_BLOCKSIZE or 16
		local max_limit = core.MAX_MAP_GENERATION_LIMIT or core.MAP_GENERATION_LIMIT or 31000
		local limit = tonumber(mapgen_limit) or
			tonumber(core.get_mapgen_setting("mapgen_limit")) or 31000
		if limit < 0 then
			limit = 0
		elseif limit > max_limit then
			limit = max_limit
		end
		local limit_b = math.floor(limit / blocksize)
		local limit_min = -limit_b * blocksize
		local limit_max = (limit_b + 1) * blocksize - 1
		local default_cs = tonumber(core.get_mapgen_setting("chunksize")) or 5
		local cs = {x = default_cs, y = default_cs, z = default_cs}
		if type(chunksize) == "number" then
			cs.x, cs.y, cs.z = chunksize, chunksize, chunksize
		elseif type(chunksize) == "table" then
			cs.x = tonumber(chunksize.x) or default_cs
			cs.y = tonumber(chunksize.y) or default_cs
			cs.z = tonumber(chunksize.z) or default_cs
		end
		local function calculate(csize)
			local ccoff_b = -math.floor(csize / 2)
			local csize_n = csize * blocksize
			local ccmin = ccoff_b * blocksize
			local ccmax = ccmin + csize_n - 1
			local ccfmin = ccmin - blocksize
			local ccfmax = ccmax + blocksize
			local numcmin = math.max(math.floor((ccfmin - limit_min) / csize_n), 0)
			local numcmax = math.max(math.floor((limit_max - ccfmax) / csize_n), 0)
			return ccmin - numcmin * csize_n, ccmax + numcmax * csize_n
		end
		local minx, maxx = calculate(cs.x)
		local miny, maxy = calculate(cs.y)
		local minz, maxz = calculate(cs.z)
		return {x = minx, y = miny, z = minz}, {x = maxx, y = maxy, z = maxz}
	end
end
if not core.get_mapgen_chunksize then
	function core.get_mapgen_chunksize()
		local cs = tonumber(core.get_mapgen_setting("chunksize")) or 5
		return {x = cs, y = cs, z = cs}
	end
end
if not core.get_game_info then
	function core.get_game_info()
		local id = ""
		local worldpath = core.get_worldpath and core.get_worldpath() or nil
		if worldpath then
			local world_mt = Settings(worldpath .. DIR_DELIM .. "world.mt")
			id = world_mt:get("gameid") or ""
		end
		if id == "" then
			id = core.settings:get("default_game") or ""
		end
		local share = core.get_builtin_path():gsub("builtin[/\\]*$", "")
		local path = share .. "games" .. DIR_DELIM .. id
		local conf = Settings(path .. DIR_DELIM .. "game.conf")
		return {
			id = id,
			path = path,
			title = conf:get("title") or id,
			description = conf:get("description") or "",
			author = conf:get("author") or "",
			version = conf:get("version") or "",
			release = tonumber(conf:get("release")) or 0,
		}
	end
end
LUA
printf '\ndofile(core.get_builtin_path() .. "common" .. DIR_DELIM .. "wasm_compat.lua")\n' \
	>> "$OUT/builtin/game/init.lua"

echo "==> Staging /game/fonts"
cp -a "$MULTICRAFT_SRC/fonts" "$OUT/fonts"

echo "==> Staging /game/textures/base/pack"
cp -a "$MULTICRAFT_SRC/textures/base/pack" "$OUT/textures/base/pack"

echo "==> Staging /game/client/shaders"
cp -a "$MULTICRAFT_SRC/client/shaders/." "$OUT/client/shaders/"

# COGLES3Driver loads Common/CDriverCommon.{vert,frag} from OGLES2ShaderPath
# which is path_share/client/shaders/Irrlicht/.
if [ -d "$IRRLICHT_SRC/media/Shaders/Common" ]; then
	cp -a "$IRRLICHT_SRC/media/Shaders/Common/." "$OUT/client/shaders/Irrlicht/Common/"
else
	echo "Irrlicht media/Shaders/Common not found at $IRRLICHT_SRC" >&2
	exit 1
fi

echo "==> Cloning VoxeLibre into /game/games/voxelibre"
VOXELIBRE_DIR="$OUT/games/voxelibre"
git clone --depth 1 "$VOXELIBRE_REPO" "$VOXELIBRE_DIR"
rm -rf "$VOXELIBRE_DIR/.git"

# Keep game.conf and mods/ intact; drop development, documentation and test
# folders/files that the engine never reads at runtime.
find "$VOXELIBRE_DIR" -type d \( -name .git -o -name .forgejo -o -name .gitea \
	-o -name tests -o -name test -o -name docs -o -name doc \) \
	-prune -exec rm -rf {} +
rm -rf "$VOXELIBRE_DIR/tools" "$VOXELIBRE_DIR/releasenotes" "$VOXELIBRE_DIR/README_locale"
rm -f "$VOXELIBRE_DIR/.editorconfig" "$VOXELIBRE_DIR/.gitignore" \
	"$VOXELIBRE_DIR/.luacheckrc" "$VOXELIBRE_DIR/.luarc.json" \
	"$VOXELIBRE_DIR/.mailmap" "$VOXELIBRE_DIR/screenshot.png"
find "$VOXELIBRE_DIR" -maxdepth 1 -type f -name '*.md' -delete

# The main menu is skipped in singleplayer, so menu backgrounds and theme music
# are dead weight in the preloaded asset bundle.
rm -f "$VOXELIBRE_DIR"/menu/background*.png \
	"$VOXELIBRE_DIR"/menu/header*.png \
	"$VOXELIBRE_DIR/menu/HeaderTemplate.png" \
	"$VOXELIBRE_DIR/menu/footer.png" \
	"$VOXELIBRE_DIR/menu/theme.ogg"

# Strip heavy background music tracks (jukebox records and the in-game music
# playlist) while keeping all core SFX: block break/place, footsteps, mobs, UI.
BEFORE_MUSIC_KB="$(du -sk "$VOXELIBRE_DIR" | cut -f1)"
find "$VOXELIBRE_DIR" -type f \( \
	-path '*/mcl_music/sounds/*.ogg' -o \
	-path '*/mcl_jukebox/sounds/*.ogg' -o \
	-path '*/menu/theme.ogg' \) -delete
AFTER_MUSIC_KB="$(du -sk "$VOXELIBRE_DIR" | cut -f1)"
REMOVED_MUSIC_KB=$((BEFORE_MUSIC_KB - AFTER_MUSIC_KB))
echo "==> Stripped background music: $((REMOVED_MUSIC_KB / 1024)) MB (VoxeLibre now $(size_h "$VOXELIBRE_DIR"))"

if [ ! -f "$VOXELIBRE_DIR/game.conf" ] || [ ! -d "$VOXELIBRE_DIR/mods" ]; then
	echo "VoxeLibre staging is incomplete (missing game.conf or mods/)" >&2
	exit 1
fi

printf 'voxelibre\n' > "$OUT/.default_game"

echo "==> Staged $(find "$OUT" -type f | wc -l) files into $OUT (default game: voxelibre, total $(size_h "$OUT"))"
