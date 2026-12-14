# Changelog

Versions are `vYYYY.MM.DD.N`: the release date, then a build number that counts every
release ever made and never resets (see [Versioning](README.md#versioning)).

## v2026.12.14.2 (2026-12-14)

- New `edit-playlist` command: changes the title and/or the description of a playlist, in
  one update (51 quota units). A description of several lines can come from a UTF-8 text
  file (`--description-file`), and `--description ""` clears it. The new values are checked
  (titles at most 150 characters) before signing in.
- Video descriptions can be edited:
  - `replace --field description` finds and replaces text in the descriptions of a
    playlist's videos, for example to update a link in all of them. The dry run shows the
    text around each match.
  - `youtube-to-csv --descriptions` adds a `description` column, and `csv-to-youtube` applies
    the edited descriptions. Without the column, descriptions are not touched, and an empty
    cell keeps the description. A video whose title and description both change is updated
    once (51 quota units).
- `replace` checks every new title or description before changing anything. If YouTube
  would reject any of them (too long, empty title, `<` or `>`), it lists them and stops
  with exit code 1. Before, such titles failed one by one during the run.
- `replace` warns when the new text contains the old text (`2025` → `2025/2026`), because
  running it again would change the videos a second time. It also changes a video that is
  in the playlist twice only once.
- `csv-to-youtube` refuses a changed title or description that is a spreadsheet error value
  such as `#NAME?`. This is what Excel shows for a cell that starts with `-`, `+`, `=` or
  `@`, and it used to be sent to YouTube as the new text.
- CSV errors now name the line where the row starts, also when a cell spans several lines.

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
