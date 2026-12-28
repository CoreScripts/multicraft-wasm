#!/usr/bin/env bash
set -euo pipefail

# Clones MultiCraft at the tested commit into src/multicraft.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/versions.env
source "$ROOT/scripts/versions.env"

DEST="$ROOT/src/multicraft"
if [ ! -d "$DEST/.git" ]; then
	mkdir -p "$DEST"
	git -C "$DEST" init -q
	git -C "$DEST" remote add origin "$MULTICRAFT_REPO"
fi
git -C "$DEST" fetch --depth 1 origin "$MULTICRAFT_COMMIT"
git -C "$DEST" checkout -q --force FETCH_HEAD
echo "MultiCraft checked out at $MULTICRAFT_COMMIT"
