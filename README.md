# yt-playlist-manager

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://github.com/adam-nemeth/yt-playlist-manager/actions/workflows/tests.yml/badge.svg)](https://github.com/adam-nemeth/yt-playlist-manager/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/adam-nemeth/yt-playlist-manager/blob/main/LICENSE)

**Sort YouTube playlists alphabetically, merge or sync many playlists into one, bulk-edit
video titles and descriptions, retitle playlists, and edit a whole playlist in Excel, from
the command line.**

YouTube can't sort a playlist by title: YouTube Studio only offers date added, date
published, popularity, or dragging videos one by one. That is painful once a playlist has
hundreds of videos. yt-playlist-manager does it with one command, and handles the other
playlist chores that YouTube Studio makes slow.

**Who it's for:** YouTube channel owners and anyone who curates their own playlists, for
example travel videos in the order of the trip, or videos that need consistent titles.

**What it is not:** it does not download videos, and it only changes playlists you own.
Renaming and editing descriptions only work for videos you uploaded. It uses the official
[YouTube Data API v3](https://developers.google.com/youtube/v3) with your own Google
credentials, and nothing is sent anywhere else.

## What it does

| Command | What it does |
| --- | --- |
| `sort` | **Sort a YouTube playlist alphabetically** by video title, in a natural order (`Part 2` before `Part 10`). |
| `merge` | **Merge several playlists into one:** add the videos of the source playlists that are missing from the target, then sort it. Nothing is removed. |
| `sync` | **Keep a playlist in sync with several others:** like `merge`, but the target ends up with *exactly* the videos of the sources, each once. Videos in none of the sources are removed from the target. |
| `youtube-to-csv` | **Export a YouTube playlist to CSV** (Excel, LibreOffice, Google Sheets), one row per video, in playlist order. |
| `csv-to-youtube` | **Edit a playlist in a spreadsheet:** reorder rows, rename titles, edit descriptions or add videos, and apply it all back to YouTube at once. |
| `replace` | **Bulk-edit video titles or descriptions:** find and replace a piece of text in the titles (or descriptions) of a playlist's videos. Only the matching text changes, the rest stays. |
| `edit-playlist` | **Change a playlist's title and description,** also a description of several lines from a text file. |
| `clean` | **Remove "Deleted video" and "Private video" entries** from a playlist. |
| `list` | List your playlists with their IDs and video counts. |

- **IDs or links.** Wherever a playlist is expected, paste its ID or its YouTube link.
- **Dry run.** `--dry-run` prints exactly what would change, and how much of the daily API quota the real run needs, without changing anything.
- **Saves your API quota.** Moves are planned first. Each video is moved at most once, and videos already in place are not touched. Every run ends with the quota it used.
- **Safe to run again.** Temporary YouTube errors are retried automatically. If a run still stops halfway (quota used up, network down), run the same command again and it carries on. The one exception is a `replace` whose new text contains the old text; it warns you (see [`replace`](#replace-bulk-edit-video-titles-or-descriptions)).
- **Checks before it changes anything.** `csv-to-youtube` checks the whole file first, and `replace` checks every new title or description first.
- **Natural sort order.** Sorting ignores case, puts accented letters next to their base letter (`a, á, b`), and compares numbers by value.

## Example

Sorting the videos of a trip:

```console
$ yt-playlist-manager sort PLitalyTrip --dry-run
Sorting PLitalyTrip
Loaded 5 videos of PLitalyTrip
1 of 5 items in order, 4 to move.
[dry-run] Move 1/4: would move 'Arrival in Italy' to 0
[dry-run] Move 2/4: would move 'day 1 - Rome' to 1
[dry-run] Move 3/4: would move 'Day 2 - Florence' to 2
[dry-run] Move 4/4: would move 'Day 3 - Pisa' to 3
Quota: the real run needs about 201 units (1 to read, 200 for the changes). The daily quota is 10,000 units per Google Cloud project.
END
```

`Day 10 - Venice` was already last, so it is not moved.

Merging two trip playlists into an "all trips" playlist that also has a video added by
hand. `merge` only adds the missing videos and keeps the one added by hand:

```console
$ yt-playlist-manager merge --target PLallTrips --sources PLitaly PLjapan --dry-run
Loaded 2 videos of PLitaly
Loaded 2 videos of PLjapan
Loaded 2 videos of PLallTrips
to add: 3
  + Italy - Day 2
  + Japan - Day 1
  + Japan - Day 2
[dry-run] Sorting PLallTrips after the merge:
2 of 5 items in order, 3 to move.
[dry-run] Move 1/3: would move 'Italy - Day 2' to 1
[dry-run] Move 2/3: would move 'Japan - Day 1' to 2
[dry-run] Move 3/3: would move 'Japan - Day 2' to 3
Quota: the real run needs about 303 units (3 to read, 300 for the changes). The daily quota is 10,000 units per Google Cloud project.
END
```

`sync` makes the target match the trip playlists exactly, so it also removes the video
added by hand:

```console
$ yt-playlist-manager sync --target PLallTrips --sources PLitaly PLjapan --dry-run
Loaded 2 videos of PLitaly
Loaded 2 videos of PLjapan
Loaded 2 videos of PLallTrips
to add: 3
  + Italy - Day 2
  + Japan - Day 1
  + Japan - Day 2
to delete: 1
  - Trip planning (added by hand)
[dry-run] Sorting PLallTrips after the sync:
Already in order (4 items).
Quota: the real run needs about 203 units (3 to read, 200 for the changes). The daily quota is 10,000 units per Google Cloud project.
END
```

## Quick start

You need Python 3.11 or newer. There is also a **one-time Google setup, which takes
about 10 minutes and is free**: Google requires every app that changes YouTube playlists
to have its own API credentials. The steps are in [Setup](#setup) below.

```bash
git clone https://github.com/adam-nemeth/yt-playlist-manager.git
pip install ./yt-playlist-manager
# Google setup (one time): save client_secret.json in the credentials folder, see Setup step 2
yt-playlist-manager list                                # first run: sign in in the browser
yt-playlist-manager sort PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx --dry-run
yt-playlist-manager sort PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Works on Windows, macOS and Linux.

## Setup

### 1. Install

Clone the repository and install it into a virtual environment:

```bash
git clone https://github.com/adam-nemeth/yt-playlist-manager.git
cd yt-playlist-manager
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows (PowerShell)
source .venv/bin/activate         # macOS / Linux (run only the line for your system)
pip install -e .
```

This gives you the `yt-playlist-manager` command. Each
[GitHub release](https://github.com/adam-nemeth/yt-playlist-manager/releases) also has a
ready-built wheel (`.whl`), which you can install with `pip install <file>.whl`. In a clone you can also run
`python src/PlaylistManager.py` without installing, after
`pip install -r src/requirements.txt`.

### 2. Create your Google API credentials (one time, about 10 minutes)

The tool signs in with an OAuth client that **you** own, so you need to create one:

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a project (any name).
2. Go to **APIs & Services → Library**, search for **YouTube Data API v3** and click **Enable**.
3. Go to **APIs & Services → OAuth consent screen** (called *Google Auth Platform* in newer consoles):
   - User type: **External**.
   - Fill in the app name and your email address. Nothing else is required.
   - Under **Test users** (or **Audience**), add the Google account that owns your YouTube channel.
4. Go to **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Click **Download JSON** and save the file as **`client_secret.json`** in the credentials folder:

| System | Credentials folder |
| --- | --- |
| Windows | `%APPDATA%\yt-playlist-manager` (paste it into the Explorer address bar) |
| macOS, Linux | `~/.config/yt-playlist-manager` |

`yt-playlist-manager --help` prints the folder at the bottom. To use another folder, set the
`YT_PLAYLIST_MANAGER_HOME` environment variable. In a clone, a `client_secret.json` in
`src/` is also found.

> **Note:** While the consent screen is in *Testing* status, Google ends the saved sign-in
> after 7 days. The tool notices this and opens the browser so you can sign in again. To
> stay signed in longer, set the app's publishing status to *In production*. You do not need
> Google's verification for an app that only you use. Google shows an "unverified app"
> warning, which you can click through.

### 3. Sign in (first run)

Run any command, for example:

```bash
yt-playlist-manager list
```

A browser window opens. Sign in with the account that owns the playlists and allow access.
The sign-in is saved as `youtube-token.json` in the credentials folder, so later runs do
not ask again. To switch accounts, delete that file.

## Usage

```text
yt-playlist-manager <command> [arguments] [--dry-run]
yt-playlist-manager <command> --help
yt-playlist-manager --version
```

### Playlist IDs and links

Every command takes a playlist ID, or the playlist's whole YouTube link. A playlist ID is
the `list=` part of the link:

```text
https://www.youtube.com/playlist?list=PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                                      └──────────── playlist ID ───────┘
```

So these two commands do the same thing. Put a link in quotes, because it can contain
`&`, which the shell would otherwise treat as a command separator:

```bash
yt-playlist-manager sort PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
yt-playlist-manager sort "https://www.youtube.com/playlist?list=PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

A video link that was opened from a playlist (`watch?v=...&list=PL...`) works too.

To find the IDs, list your own playlists, optionally filtered by title:

```bash
yt-playlist-manager list
yt-playlist-manager list "trip"
```

### `sort`: sort a playlist alphabetically

```bash
yt-playlist-manager sort PLaaaa... PLbbbb...
yt-playlist-manager sort PLaaaa... --reverse      # Z to A
yt-playlist-manager sort PLaaaa... --dry-run      # only show the moves
```

The playlist must be set to **manual** ordering in YouTube Studio
(*Playlist settings → Ordering → Manual*). Otherwise YouTube rejects the moves.

Entries of deleted and private videos are sorted by their title, "Deleted video" or
"Private video", like any other video. Run [`clean`](#clean-remove-deleted-and-private-videos) first to remove them.

### `merge` and `sync`: combine several playlists into one

```bash
yt-playlist-manager merge --target PLtarget... --sources PLsrc1... PLsrc2... PLsrc3...
yt-playlist-manager sync  --target PLtarget... --sources PLsrc1... PLsrc2... PLsrc3...
```

Both add the videos of the source playlists that are missing from the target (each video
once, even if it is in several sources), then sort the target by title. Run the same
command again whenever the sources change. The difference is what happens to the videos
the target already has:

| | `merge` | `sync` |
| --- | --- | --- |
| Adds the missing videos of the sources | yes | yes |
| A video in the target but in none of the sources | kept | **removed** |
| The same video in the target more than once | kept | extra copies **removed** |

Use `merge` if you also add videos to the target by hand. Use `sync` if the target should
always be an exact combination of the sources.

> **Warning:** `sync` removes every video from the target that is in none of the source
> playlists, even one you added to the target by hand. To keep such a video, add it to one
> of the source playlists, or use `merge`. Use `--dry-run` first to see what would be added
> and removed.

Options (the same for both):

- `--reverse`: sort the target playlist in descending order.
- `--sort-first PLxxx... [PLyyy...]`: sort these playlists (for example newly created source playlists) A to Z first.
- `--dry-run`: print the videos that would be added, removed and moved, then stop.

### `youtube-to-csv` and `csv-to-youtube`: edit a playlist in Excel

1. Export the playlist:

   ```bash
   yt-playlist-manager youtube-to-csv PLxxxx... my-playlist.csv
   ```

   If `my-playlist.csv` already exists, the old copy is kept as `my-playlist.csv.bak`.

2. Open the CSV in Excel, LibreOffice or a text editor and edit it:
   - **Reorder:** move rows up or down. The order of the rows becomes the order of the playlist.
   - **Rename:** change the `title`. This only works for videos you uploaded.
   - **Edit a description:** export with `--descriptions` (see [Descriptions](#descriptions-in-the-csv)), then change the `description`.
   - **Add a video:** insert a row where the video should go. Put the video ID or any YouTube link
     (`https://www.youtube.com/watch?v=…`, `https://youtu.be/…`, `/shorts/…`) in `videoId` and leave `playlistItemId` empty.
     The title can stay empty.
   - **Remove a video:** delete its row, and add `--allow-remove` in step 3. Without it, a
     missing row is an error and nothing changes, so a row deleted by mistake does no harm.
   - Do **not** edit `videoId` or `playlistItemId` of existing rows.

3. Check it with a dry run, then apply it:

   ```bash
   yt-playlist-manager csv-to-youtube PLxxxx... my-playlist.csv --dry-run
   yt-playlist-manager csv-to-youtube PLxxxx... my-playlist.csv
   ```

   If you deleted rows to remove videos, add `--allow-remove` to both commands. The dry run
   then also lists the videos it would remove. Removing an entry only takes the video out
   of the playlist; the video itself is not touched.

The file format (UTF-8 with BOM, so Excel shows accented letters correctly):

```csv
title,videoId,playlistItemId
Arrival in Italy,dQw4w9WgXcQ,UExhYmNkZWYxMjM0NTY3ODkwLjAxMjM0NTY3ODk
Day 1 - Rome,aBcDeFgHiJk,UExhYmNkZWYxMjM0NTY3ODkwLjU2Qjg5RTIzNDU
,https://youtu.be/xYz123AbC_d,
```

#### Descriptions in the CSV

To edit video descriptions as well, export with `--descriptions`:

```bash
yt-playlist-manager youtube-to-csv PLxxxx... my-playlist.csv --descriptions
```

This adds a `description` column. A description with several lines stays in one cell
(in Excel, *Alt+Enter* starts a new line within a cell). `csv-to-youtube` then changes every
description you edited, in the same update as a new title of the same video. It also works
for a new video's row.

- **No `description` column:** descriptions are not touched, as before.
- **An empty cell keeps the description as it is.** So a description can't be cleared
  through the CSV, but a column emptied by mistake does no harm.
- Line endings and spaces at the start or end don't count as a change.
- A description can be at most 5,000 bytes (about 5,000 characters; accented letters count
  as 2 bytes, emoji as 4) and can't contain `<` or `>`.

> **Excel warning:** when Excel opens a CSV file, it treats a cell that starts with `=`,
> `+`, `-` or `@` as a formula. A description that starts with a list (`- 00:00 Intro`) or
> a mention (`@channel`) then shows as `#NAME?`, and the real text is no longer in the
> file. `csv-to-youtube` refuses a file with such error values (`#NAME?`, `#VALUE!` and
> the like) instead of sending them to YouTube. To edit such descriptions in Excel, open
> the file with **Data → From Text/CSV** and set the `description` and `title` columns to
> *Text*. You can also use LibreOffice or a text editor.

#### The separator (`--delimiter`)

`youtube-to-csv` separates the cells with **the separator Excel uses on your computer**, so
a double-click opens the file in proper columns:

- **Windows:** the *List separator* of your region settings (*Settings → Time & language →
  Language & region → Regional format*). With many European formats this is `;`.
- **macOS:** `;` if your region writes decimals with a comma (for example `3,5`), else `,`.
- **Otherwise,** or if it can't be detected, the standard `,`.

The command prints which separator it used. To choose one yourself:

```bash
yt-playlist-manager youtube-to-csv PLxxxx... my-playlist.csv --delimiter comma
```

`--delimiter` takes `auto` (the default described above), `comma`, `semicolon`, `tab`,
`pipe`, or any single character such as `";"`.

`csv-to-youtube` detects `,`, `;`, tab and `|` by itself, so files saved by Excel with any
of them work. For another separator, give it the same way: `--delimiter ...`. In Excel, use
**Save As → CSV UTF-8**. Plain "CSV" in Excel is not UTF-8 and is rejected with a clear
message.

Before changing anything, `csv-to-youtube` refuses the file if a row belongs to another
playlist or appears twice, a video of the playlist is missing from the file, a new video
does not exist or is already in the playlist, a title is longer than 100 characters or
contains `<` or `>`, a description would be rejected by YouTube, or a changed title or
description is a spreadsheet error value such as `#NAME?`. The error names the line in
the file where the row starts.

### `replace`: bulk-edit video titles or descriptions

```bash
yt-playlist-manager replace PLxxxx... "2025" "2026" --dry-run
yt-playlist-manager replace PLxxxx... " (draft)" ""
yt-playlist-manager replace PLxxxx... "old-shop.example" "new-shop.example" --field description --dry-run
```

This is find and replace, not a new title: every place the text appears in a title is
replaced, and the rest of the title stays. For example, with the second command
`Day 1 - Rome (draft)` becomes `Day 1 - Rome`. Titles that don't contain the text are not
touched.

With `--field description`, the same happens in the video **descriptions** instead, for
example to update a link in every video of a playlist. The title stays as it is. The dry
run shows each description that would change, with the text around the first match.

Every new title or description is checked before anything changes. If YouTube would reject
one (a title over 100 characters, an empty title, a description over 5,000 bytes, or `<` or
`>` anywhere), the command lists them and stops with exit code 1, without changing anything.
5,000 bytes are about 5,000 characters; accented letters count as 2 bytes, and emoji as 4.

This changes the **videos**, not the playlist entries, so only videos you uploaded can be
changed. Videos from other channels are skipped and listed at the end.

> **Warning:** if the new text contains the old text, for example `"2025"` → `"2025/2026"`,
> each run replaces it again: a second run makes `2025/2026/2026`. The command warns you
> when this is the case. If such a run stops halfway (for example, the quota is used up),
> don't just run it again. Finish the rest by hand, or with a CSV file.

### `edit-playlist`: change a playlist's title and description

```bash
yt-playlist-manager edit-playlist PLxxxx... --title "Italy 2026" --dry-run
yt-playlist-manager edit-playlist PLxxxx... --description "Every video of our trip, day by day."
yt-playlist-manager edit-playlist PLxxxx... --title "Italy 2026" --description-file italy.txt
```

Give `--title`, a description, or both; whatever you leave out stays as it is. Both are
sent in one update. For a description of several lines, put it in a text file (saved as
UTF-8) and use `--description-file`. `--description ""` clears the description.

The new values are checked before signing in. A playlist title can have at most 150
characters, a description at most 5,000 bytes, and neither can contain `<` or `>`. Spaces
and empty lines at the start or end are removed. The dry run shows the new title and
description. If the playlist already has them, nothing is sent.

Only your own playlists can be changed. Its privacy setting, its videos and their order
are not touched.

### `clean`: remove deleted and private videos

Over time, playlists collect entries of videos that can't be watched anymore. YouTube shows
them as "Deleted video" or "Private video". `clean` removes them:

```console
$ yt-playlist-manager clean PLjapanTrip --dry-run
Loaded 4 videos of PLjapanTrip
2 of 4 videos are unavailable (deleted or private).
  - Deleted video (Xk3gone0001)
  - Deleted video (Pr1vate0002)
Quota: the real run needs about 102 units (2 to read, 100 for the changes). The daily quota is 10,000 units per Google Cloud project.
END
```

A video counts as unavailable when YouTube doesn't return it for you: it was deleted, or
it is private (or otherwise hidden) and belongs to someone else. **Your own private videos
are kept**, because you can still watch them. Removing an entry only takes it out of the
playlist; the video itself is not touched.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Done. |
| `1` | Invalid arguments, an invalid CSV file, a `replace` or `edit-playlist` whose result YouTube would reject, or a playlist that was not found by `edit-playlist`. Nothing was changed. |
| `2` | Some videos, or the playlist of `edit-playlist`, could not be changed (listed in the output). Everything else is done. |
| `3` | YouTube API error (for example, the daily quota is used up). Run the same command again later to continue. |

## Saving your settings in launcher scripts

If you run the same commands again and again (for example, a sync of 30 playlists),
put them in a script. The [`examples/`](https://github.com/adam-nemeth/yt-playlist-manager/tree/main/examples)
folder has templates for each command. Copy one, fill in your playlist IDs, and double-click
it (Windows) or run it from a terminal (macOS/Linux). The templates call
`src/PlaylistManager.py` of a clone. If you installed with pip, replace that call with
`yt-playlist-manager`.

## API quota

The YouTube Data API gives every Google Cloud project **10,000 units per day**, which
resets at midnight Pacific Time. Approximate cost per operation:

| Operation | Units |
| --- | --- |
| Reading a playlist (per 50 videos) | 1 |
| Moving, adding or removing one video | 50 |
| Renaming one video or changing its description (both at once also count once) | 51 |
| Reading the descriptions (per 50 videos; `replace --field description`, CSV with descriptions) | 1 |
| Changing a playlist's title and/or description | 51 |

So about **200 changes fit into one day**. Sorting a playlist that is already almost in
order is cheap, because only the videos that are out of place are moved.

You don't have to work it out yourself:

- A **dry run** ends with what the real run needs, for example
  `Quota: the real run needs about 201 units (1 to read, 200 for the changes)`, and warns
  when that is more than one day's quota.
- A **real run** ends with what it used: `Quota used: about 201 units`.

The numbers are estimates: they don't know how much of today's quota you have already used,
for example in an earlier run. If the quota runs out mid-run, the tool stops with exit
code 3. Run the same command the next day to finish.

Temporary YouTube errors (server errors and short rate limits) are retried automatically,
up to 5 times with a growing wait. A used-up daily quota is not retried.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `client_secret.json is missing` | Follow [Setup step 2](#2-create-your-google-api-credentials-one-time-about-10-minutes). The error shows the folder where the file is expected. |
| *Access blocked: app has not completed the Google verification process* | Add your account as a **test user** on the OAuth consent screen. |
| `quotaExceeded` | The daily quota is used up. Run the same command again after midnight Pacific Time. |
| `manualSortRequired` | Set the playlist's ordering to **Manual** in YouTube Studio. |
| `invalid_grant` / sign-in no longer valid | Delete `youtube-token.json` in the credentials folder and run again to sign in. |
| Renaming fails with `403 forbidden` | You can only rename videos you uploaded, or change their descriptions. |
| `description is '#NAME?', an error of the spreadsheet program` | Excel read a cell that starts with `-`, `+`, `=` or `@` as a formula. See the [Excel warning](#descriptions-in-the-csv). |
| Garbled accented letters in Excel | Use **Save As → CSV UTF-8**, not plain CSV. |
| The whole row is in one Excel column | Excel expects another separator. Export again with `--delimiter semicolon` (or `comma`). |

## Security

`client_secret.json` and `youtube-token.json` together give **full access to your YouTube
account**. Keep them private and never commit them; in a clone, both are listed in
`.gitignore`. If they leak, delete the OAuth client in the Google Cloud Console and revoke
the app at <https://myaccount.google.com/permissions>. See
[SECURITY.md](https://github.com/adam-nemeth/yt-playlist-manager/blob/main/SECURITY.md).

## Development

The tests run against an in-memory fake of the YouTube API. They need no sign-in, use
no quota and change nothing on YouTube.

```bash
pip install -r src/requirements.txt
cd src/tests
python -m unittest discover -s . -p "test_*.py"
cd ../../tools
python -m unittest test_release
```

On Windows you can also double-click `src/RunTests.cmd`, which runs both.

The code is checked with [ruff](https://docs.astral.sh/ruff/) for real mistakes such as
unused or undefined names (the rules are in `pyproject.toml`):

```bash
pip install -r src/requirements-lint.txt
ruff check .
```

GitHub runs the tests and the ruff check on every push. Once a month, Dependabot opens a
pull request when a new version of a pinned package or GitHub Action is out, so the tests
check each update before it is merged.

Project layout:

```text
src/
  yt_playlist_manager/
    cli.py             command line: argument parsing, commands, exit codes
    youtube_common.py  sign-in and YouTube API helpers: loading, sorting, merging, renaming
    playlist_csv.py    CSV export, import and checks
    version.py         the version (set by tools/release.py)
  PlaylistManager.py   runs the command line from a clone without installing
  requirements.txt     pinned dependencies for development and tests
  requirements-lint.txt  the pinned ruff version for the code check
  tests/               unit and end-to-end tests with a fake YouTube API
examples/              launcher script templates
tools/release.py       makes a vYYYY.MM.DD.N release commit and tag
pyproject.toml         package metadata (for pip install)
```

See [CONTRIBUTING.md](https://github.com/adam-nemeth/yt-playlist-manager/blob/main/CONTRIBUTING.md) to contribute.

## Versioning

Releases are numbered **`vYYYY.MM.DD.N`**. The first part is the release date. **N** is the
build number, which counts every release ever made and never resets. So `v2026.11.28.1` and
`v2026.11.28.2` are two releases on the same day, and the next one, a week later, is
`v2026.12.05.3`. The highest N is always the newest release. (pip drops leading zeros, so
the wheel of `v2026.12.05.3` is named `2026.12.5.3`.)

To make a release (maintainers), commit your work, then run:

```bash
python tools/release.py --dry-run            # show the next version
python tools/release.py                      # commit the version and tag it
git push origin HEAD v2026.11.28.1           # use the tag it printed
```

Pushing the tag runs the tests, creates the
[GitHub release](https://github.com/adam-nemeth/yt-playlist-manager/releases) with notes
generated from the changes since the last release and the built wheel attached. See
[CHANGELOG.md](https://github.com/adam-nemeth/yt-playlist-manager/blob/main/CHANGELOG.md) for
the history.

## Support

There is no support for this project. It is provided as-is, without any warranty or promise
of help, fixes or updates. You're welcome to open issues and pull requests, but they may not
get an answer. Use `--dry-run` before changing a playlist, and use the tool at your own risk.

## License

[MIT](https://github.com/adam-nemeth/yt-playlist-manager/blob/main/LICENSE)

This project is not affiliated with, endorsed by or sponsored by YouTube or Google.
