#!/usr/bin/env bash
# Sync several source playlists into one target playlist, then sort it by title.
# WARNING: the target playlist ends up with exactly the videos of the source playlists below.
# A video that is in none of them is removed from the target, even one you added by hand.
# To only add the missing videos and never remove any, change "sync" to "merge" below.
# Usage:
#   ./sync-playlists.sh             -> syncs
#   ./sync-playlists.sh --dry-run   -> only shows what would change
set -euo pipefail

# Target playlist (replace with your own ID), e.g. "All trips"
TARGET=PLtttttttttttttttttttttttttttttttt

# Source playlists
SOURCES=(
  PLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa   # Italy trip
  PLbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb   # Japan trip
  PLcccccccccccccccccccccccccccccccc   # Portugal trip
)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$SCRIPT_DIR/../src/PlaylistManager.py" sync --target "$TARGET" --sources "${SOURCES[@]}" "$@"
