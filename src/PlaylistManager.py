#!/usr/bin/env python3
# -*- coding: UTF-8 -*-

# Runs yt-playlist-manager from a clone without installing it:
#   python src/PlaylistManager.py <mode> [arguments]
# It works exactly like the installed "yt-playlist-manager" command. The launcher scripts in
# examples/ use this file. The code itself is in the yt_playlist_manager package next to it.

from yt_playlist_manager.cli import main

if __name__ == "__main__":
    main()
