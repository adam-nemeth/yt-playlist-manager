# Changelog

Versions are `vYYYY.MM.DD.N`: the release date, then a build number that counts every
release ever made and never resets (see [Versioning](README.md#versioning)).

## v2026.11.29.1 (2026-11-29)

- First release: the `sort`, `merge`, `sync`, `youtube-to-csv`, `csv-to-youtube`, `replace`
  and `list` commands, `--dry-run`, launcher templates in `examples/`, and tests against a
  fake YouTube API.
- Installable with pip from a clone (`pip install .`) or from the wheel attached to each
  GitHub release, which provides the `yt-playlist-manager` command. `python -m yt_playlist_manager` and
  `python src/PlaylistManager.py` in a clone work too.
- The credentials (`client_secret.json`, `youtube-token.json`) are kept in the user's config
  folder (`%APPDATA%\yt-playlist-manager` or `~/.config/yt-playlist-manager`), or in the
  folder given by `YT_PLAYLIST_MANAGER_HOME`. Existing files in a clone's `src/` folder are
  still used.
- The old `merge` command, which also removed videos from the target, is now called
  `sync`. The new `merge` only adds videos and never removes any. Scripts that used `merge`
  to remove videos must switch to `sync`.
- `youtube-to-csv` writes the CSV separator Excel uses on the computer (the Windows list
  separator, or `;` on a Mac whose region writes decimals with a comma), and the standard
  `,` if it can't be detected; it used to always write `;`. `--delimiter` (on both CSV
  commands) chooses another separator: `comma`, `semicolon`, `tab`, `pipe` or any single
  character. `csv-to-youtube` also detects `|` now, besides `,`, `;` and tab.
- New `clean` command: removes "Deleted video" and "Private video" entries (videos that are
  deleted, or private videos of other channels) from playlists. Your own private videos stay.
- Every command takes a YouTube playlist link as well as a playlist ID.
- Dry runs end with how much of the daily API quota the real run needs, and warn when it is
  more than one day's quota. Real runs end with the quota they used.
- Temporary YouTube errors (server errors, short rate limits) are retried automatically,
  up to 5 times, instead of stopping the run.
- `csv-to-youtube --allow-remove` removes the videos whose rows were deleted from the CSV.
  Without it, a missing row is still an error and nothing changes.
- `RunTests.cmd` runs the release-script tests too. GitHub checks the code with ruff, and
  Dependabot proposes updates of the pinned packages and Actions once a month.
- Requires Python 3.11 or newer and is tested up to Python 3.15. The Google API packages
  are updated to their latest versions.
