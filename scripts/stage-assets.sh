#!/usr/bin/env bash
set -euo pipefail

# Stages the read-only filesystem image that --preload-file maps to /game.
# Usage: scripts/stage-assets.sh [path-to-multicraft] [path-to-irrlicht] [output-dir]
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MULTICRAFT_SRC="${1:-$ROOT/src/multicraft}"
IRRLICHT_SRC="${2:-$ROOT/deps/irrlicht}"
OUT="${3:-$ROOT/web-assets}"

if [ ! -d "$MULTICRAFT_SRC/builtin" ]; then
	echo "MultiCraft source not found at $MULTICRAFT_SRC" >&2
	exit 1
fi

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

found_game=""
for game in devtest minetest_game; do
	if [ -d "$MULTICRAFT_SRC/games/$game" ]; then
		echo "==> Staging /game/games/$game"
		cp -a "$MULTICRAFT_SRC/games/$game" "$OUT/games/$game"
		if [ -z "$found_game" ]; then
			found_game="$game"
		fi
	fi
done
if [ -z "$found_game" ]; then
	echo "No game found in $MULTICRAFT_SRC/games (expected devtest and/or minetest_game)" >&2
	exit 1
fi

printf '%s\n' "$found_game" > "$OUT/.default_game"

echo "==> Staged $(find "$OUT" -type f | wc -l) files into $OUT (default game: $found_game)"
