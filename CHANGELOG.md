# Changelog

Versions are `vYYYY.MM.DD.N`: the release date, then a build number that counts every
release ever made and never resets (see [Versioning](README.md#versioning)).

## Unreleased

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
- Requires Python 3.11 or newer and is tested up to Python 3.15. The Google API packages
  are updated to their latest versions.
