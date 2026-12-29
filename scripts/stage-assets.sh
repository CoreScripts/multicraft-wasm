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

# Keep game.conf and mods/ intact (including the doc mod under mods/HELP/doc);
# drop root-level development, documentation and test folders/files.
rm -rf "$VOXELIBRE_DIR/.git" "$VOXELIBRE_DIR/.forgejo" "$VOXELIBRE_DIR/.gitea" \
	"$VOXELIBRE_DIR/tools" "$VOXELIBRE_DIR/releasenotes" \
	"$VOXELIBRE_DIR/README_locale" "$VOXELIBRE_DIR/docs" \
	"$VOXELIBRE_DIR/doc" "$VOXELIBRE_DIR/tests" "$VOXELIBRE_DIR/test"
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

# Trim other non-runtime bulk so the preloaded data file loads faster on mobile:
# Blender source models and non-English translation catalogs (game text defaults
# to English when a .tr file is absent).
find "$VOXELIBRE_DIR" -type f \( -name '*.blend' -o -name '*.tr' \) -delete
echo "==> Stripped background music and optional assets: $((REMOVED_MUSIC_KB / 1024)) MB music (VoxeLibre now $(size_h "$VOXELIBRE_DIR"))"

if [ ! -f "$VOXELIBRE_DIR/game.conf" ] || [ ! -d "$VOXELIBRE_DIR/mods" ]; then
	echo "VoxeLibre staging is incomplete (missing game.conf or mods/)" >&2
	exit 1
fi

# VoxeLibre's mods call a couple of Luanti APIs added after this MultiCraft
# engine fork, and read game.conf outside any mod path (which this engine's
# mod security blocks). Provide compatible Lua implementations before mods load.
GAME_TITLE="$(sed -n 's/^[[:space:]]*title[[:space:]]*=[[:space:]]*//p' "$VOXELIBRE_DIR/game.conf" | head -n 1 | tr -d '\r')"
GAME_DESCRIPTION="$(sed -n 's/^[[:space:]]*description[[:space:]]*=[[:space:]]*//p' "$VOXELIBRE_DIR/game.conf" | head -n 1 | tr -d '\r')"
GAME_VERSION="$(sed -n 's/^[[:space:]]*version[[:space:]]*=[[:space:]]*//p' "$VOXELIBRE_DIR/game.conf" | head -n 1 | tr -d '\r')"
lua_escape() {
	sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'
}
cat > "$OUT/builtin/common/voxelibre_game_conf.lua" <<LUA
return {
	title = "$(printf '%s' "$GAME_TITLE" | lua_escape)",
	description = "$(printf '%s' "$GAME_DESCRIPTION" | lua_escape)",
	version = "$(printf '%s' "$GAME_VERSION" | lua_escape)",
}
LUA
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
local game_conf_values = dofile(core.get_builtin_path() .. "common" .. DIR_DELIM ..
	"voxelibre_game_conf.lua")
local share = core.get_builtin_path():gsub("builtin[/\\]*$", "")
local game_id = core.settings:get("default_game") or "voxelibre"
if game_id == "" then game_id = "voxelibre" end
local game_path = share .. "games" .. DIR_DELIM .. game_id
local game_conf_path = game_path .. DIR_DELIM .. "game.conf"
local function game_conf_view()
	return {
		get = function(_, key) return game_conf_values[key] end,
		get_bool = function(_, key, default)
			local value = game_conf_values[key]
			if value == nil then return default end
			return value == "true" or value == "1" or value == "yes"
		end,
		get_names = function(_)
			local names = {}
			for key in pairs(game_conf_values) do names[#names + 1] = key end
			return names
		end,
		to_table = function(_)
			local result = {}
			for key, value in pairs(game_conf_values) do result[key] = value end
			return result
		end,
	}
end
if not core.get_game_info then
	function core.get_game_info()
		return {
			id = game_id,
			path = game_path,
			title = game_conf_values.title or game_id,
			description = game_conf_values.description or "",
			author = game_conf_values.author or "",
			version = game_conf_values.version or "",
			release = 0,
		}
	end
end
if type(Settings) == "function" then
	local NativeSettings = Settings
	Settings = function(filename, ...)
		if filename == game_conf_path then
			return game_conf_view()
		end
		return NativeSettings(filename, ...)
	end
end
local native_get_mod_storage = core.get_mod_storage
if type(native_get_mod_storage) == "function" then
	local function add_storage_methods(storage)
		if not storage then return storage end
		local ok, mt = pcall(getmetatable, storage)
		if ok and type(mt) == "table" and not mt.get_keys then
			mt.get_keys = function(self)
				local keys = {}
				local ok_tab, tab = pcall(self.to_table, self)
				if ok_tab and type(tab) == "table" then
					local fields = tab.fields
					if type(fields) == "table" then
						for key in pairs(fields) do keys[#keys + 1] = key end
					else
						for key in pairs(tab) do
							if key ~= "fields" then keys[#keys + 1] = key end
						end
					end
				end
				return keys
			end
		end
		return storage
	end
	core.get_mod_storage = function(...)
		return add_storage_methods(native_get_mod_storage(...))
	end
end
if type(VoxelArea) == "table" and type(VoxelArea.new) == "function" then
	setmetatable(VoxelArea, {
		__call = function(self, a, b)
			if b == nil and type(a) == "table" and a.MinEdge then
				return self:new(a)
			end
			return self:new({MinEdge = a, MaxEdge = b})
		end,
	})
end
if not core.fourdir_to_dir then
	function core.fourdir_to_dir(fourdir)
		local dir = math.floor(tonumber(fourdir) or 0) % 4
		if dir == 0 then
			return vector.new(0, 0, 1)
		elseif dir == 1 then
			return vector.new(1, 0, 0)
		elseif dir == 2 then
			return vector.new(0, 0, -1)
		end
		return vector.new(-1, 0, 0)
	end
end
if not core.dir_to_fourdir then
	function core.dir_to_fourdir(dir)
		if not dir then return 0 end
		local x = dir.x or 0
		local z = dir.z or 0
		if math.abs(x) > math.abs(z) then
			return x >= 0 and 1 or 3
		end
		return z >= 0 and 0 or 2
	end
end
if not core.objects_inside_radius then
	function core.objects_inside_radius(pos, radius)
		local objs = core.get_objects_inside_radius(pos, radius) or {}
		local i = 0
		return function()
			i = i + 1
			return objs[i]
		end
	end
end
if core.register_lbm then
	local register_lbm_orig = core.register_lbm
	function core.register_lbm(def)
		if type(def) == "table" and type(def.action) == "function" then
			local action = def.action
			def.action = function(pos, node, dtime_s, ...)
				if dtime_s == nil then
					dtime_s = 0
				end
				return action(pos, node, dtime_s, ...)
			end
		end
		return register_lbm_orig(def)
	end
end
LUA
printf '\ndofile(core.get_builtin_path() .. "common" .. DIR_DELIM .. "wasm_compat.lua")\n' \
	>> "$OUT/builtin/game/init.lua"

printf 'voxelibre\n' > "$OUT/.default_game"

echo "==> Staged $(find "$OUT" -type f | wc -l) files into $OUT (default game: voxelibre, total $(size_h "$OUT"))"
