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
