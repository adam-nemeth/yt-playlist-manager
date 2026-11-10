#!/usr/bin/python
# -*- coding: UTF-8 -*-

# YouTube playlist manager. One script, several modes:
#
#   sort            Sort playlist(s) by video title
#                     python PlaylistManager.py sort <playlistId> [<playlistId> ...] [--reverse] [--dry-run]
#
#   merge           Synchronize all videos of several source playlists into a target
#                   playlist, then sort the target playlist by video title.
#                   The target ends up with exactly the videos of the sources: a video that is
#                   in none of the sources is DELETED from the target, also one you added to
#                   the target by hand. Repeated entries of the same video are deleted too.
#                     python PlaylistManager.py merge --target <targetPlaylistId> --sources <id1> <id2> ...
#                                                     [--sort-first <id> ...] [--reverse] [--dry-run]
#
# --dry-run (sort, merge, csv-to-youtube, replace) only prints what would change.
#
#   youtube-to-csv  Save the videos of a playlist to a CSV file, one row per video, in playlist
#                   order (an existing CSV file is kept as <csvFile>.bak)
#                     python PlaylistManager.py youtube-to-csv <playlistId> <csvFile>
#
#   csv-to-youtube  Rename videos, add new videos and move them to new positions exactly as an
#                   edited CSV file says (the order of the rows sets the order of the videos).
#                   To add a video, insert a row with a videoId or YouTube link where the video
#                   should be, and leave playlistItemId empty.
#                     python PlaylistManager.py csv-to-youtube <playlistId> <csvFile> [--dry-run]
#
#   replace         Replace a text in the title of every video of a playlist
#                     python PlaylistManager.py replace <playlistId> <fromText> <toText> [--dry-run]
#
#   list            List the playlists of your channel (ID, video count, title)
#                     python PlaylistManager.py list [<titleFilter>]
#
# Exit codes: 0 = done, 1 = invalid CSV file or arguments (nothing changed), 2 = some videos could not be
# changed (the rest is done), 3 = YouTube API error (e.g. daily quota used up; run again later).
#
# The .cmd files in this folder pass the playlist IDs to this script.

# Prerequisites:
#   1. Python 3 (tested with 3.11), available as "python" on the PATH
#      (the .cmd files call "python").
#   2. The Python packages in requirements.txt (the versions the script was tested with):
#        pip install -r requirements.txt
#   3. A Google Cloud project with the "YouTube Data API v3" enabled, and an OAuth 2.0
#      client ID of type "Desktop app". Download its JSON and save it next to this
#      script as client_secret.json.
#   4. On the first run a browser window opens to sign in to the YouTube account that
#      owns the playlists. The sign-in is then saved to youtube-token.json next to this
#      script, so later runs do not ask again. Delete that file to sign in again or
#      to switch accounts.
#   5. The YouTube API has a daily quota (10,000 units by default). Moving or adding one
#      video costs 50 units, so about 200 changes fit into one day.

import sys

from apiclient.errors import HttpError
from google.auth.exceptions import RefreshError

import youtube_common
from youtube_common import (sortPlaylist, sortItems, mergeToTargetPlaylist, planMerge, mergedTargetItems,
                            replaceInTitle)
from playlist_csv import CsvValidationError, readCsvRows, savePlaylistToCsv, loadCsvToPlaylist


# ------------------------------------------------
# modes

def runSort(args):
    for playlistId in args.playlistIds:
        sortPlaylist(playlistId, reverse=args.reverse, dryRun=args.dryRun)


def runMerge(args):
    for playlistId in args.sortFirst:
        sortPlaylist(playlistId, reverse=False, dryRun=args.dryRun)

    sourcePlaylistIds = args.sources
    targetPlaylistId = args.target

    if args.dryRun:
        # Show the additions, deletions and the sort that would follow, without changing anything.
        targetItems, itemsToAdd, itemsToDelete = planMerge(sourcePlaylistIds, targetPlaylistId)
        print("[dry-run] Sorting " + targetPlaylistId + " after the merge:")
        sortItems(mergedTargetItems(targetPlaylistId, targetItems, itemsToAdd, itemsToDelete),
                  reverse=args.reverse, dryRun=True)
        return

    failures = mergeToTargetPlaylist(sourcePlaylistIds, targetPlaylistId)
    sortPlaylist(targetPlaylistId, reverse=args.reverse)

    if failures:
        print(str(len(failures)) + " video(s) could not be added or deleted:")
        for title in failures:
            print("  " + title)
        sys.exit(2)


def runYoutubeToCsv(args):
    savePlaylistToCsv(args.playlistId, args.csvFile)


def runCsvToYoutube(args):
    try:
        ok = loadCsvToPlaylist(args.playlistId, args.csvFile, dryRun=args.dryRun)
    except CsvValidationError as e:
        print("ERROR: the CSV file is invalid, nothing was changed:")
        for error in e.errors:
            print("  " + error)
        sys.exit(1)
    if not ok:
        sys.exit(2)


def runReplace(args):
    failures = replaceInTitle(args.playlistId, args.fromText, args.toText, dryRun=args.dryRun)
    if failures:
        print(str(len(failures)) + " video(s) could not be renamed:")
        for title in failures:
            print("  " + title)
        sys.exit(2)


def runList(args):
    for playlist in youtube_common.loadMyPlaylists():
        if args.filter and args.filter.lower() not in playlist["title"].lower():
            continue
        print(playlist["id"] + "\t" + str(playlist["itemCount"]) + "\t" + playlist["title"])


# ------------------------------------------------

def createParser():
    parser = youtube_common.createArgumentParser("YouTube playlist manager.")
    subparsers = parser.add_subparsers(dest="mode", required=True, metavar="mode")

    sortParser = subparsers.add_parser("sort", help="Sort playlist(s) by video title")
    sortParser.add_argument("playlistIds", nargs="+", metavar="playlistId",
                            help="ID of the playlist(s) to sort")
    sortParser.add_argument("--reverse", action="store_true",
                            help="Sort in reverse (descending) order")
    sortParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                            help="Only print the moves, do not change anything")
    sortParser.set_defaults(func=runSort)

    mergeParser = subparsers.add_parser("merge", help="Make the target playlist contain exactly the videos of the source "
                                                      "playlists (videos in no source are deleted from it), then sort it")
    mergeParser.add_argument("--target", required=True,
                             help="ID of the target playlist")
    mergeParser.add_argument("--sources", nargs="+", required=True, metavar="playlistId",
                             help="IDs of the source playlists")
    mergeParser.add_argument("--sort-first", nargs="*", default=[], metavar="playlistId", dest="sortFirst",
                             help="Playlists (e.g. new ones) to sort in ascending order before merging")
    mergeParser.add_argument("--reverse", action="store_true",
                             help="Final sort of the target playlist in reverse (descending) order")
    mergeParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                             help="Only print what would be added, deleted and moved, do not change anything")
    mergeParser.set_defaults(func=runMerge)

    youtubeToCsvParser = subparsers.add_parser("youtube-to-csv", help="Save the playlist's videos to a CSV file, in playlist order")
    youtubeToCsvParser.add_argument("playlistId", help="ID of the playlist")
    youtubeToCsvParser.add_argument("csvFile", help="CSV file to write")
    youtubeToCsvParser.set_defaults(func=runYoutubeToCsv)

    csvToYoutubeParser = subparsers.add_parser("csv-to-youtube", help="Rename, add and reorder videos exactly as a CSV file says")
    csvToYoutubeParser.add_argument("playlistId", help="ID of the playlist")
    csvToYoutubeParser.add_argument("csvFile", help="CSV file to read")
    csvToYoutubeParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                                    help="Only print what would change, do not modify anything")
    csvToYoutubeParser.set_defaults(func=runCsvToYoutube)

    replaceParser = subparsers.add_parser("replace", help="Replace a text in the title of every video of a playlist")
    replaceParser.add_argument("playlistId", help="ID of the playlist")
    replaceParser.add_argument("fromText", help="Text to replace")
    replaceParser.add_argument("toText", help="Replacement text (can be \"\" to remove)")
    replaceParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                               help="Only print what would change, do not modify anything")
    replaceParser.set_defaults(func=runReplace)

    listParser = subparsers.add_parser("list", help="List the playlists of your channel (ID, video count, title)")
    listParser.add_argument("filter", nargs="?", default="",
                            help="Only show playlists whose title contains this text")
    listParser.set_defaults(func=runList)

    return parser


def useUtf8Output():
    # When the output goes to a file or a pipe (e.g. "MyPlaylists.cmd > log.txt"),
    # Windows Python writes cp1252, which has no 'ő' or 'ű': the first such title would crash
    # the run. UTF-8 can write every title; "replace" keeps any unexpected case from crashing.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main():
    useUtf8Output()
    args = createParser().parse_args()

    if args.mode == "replace" and not args.fromText:
        # An empty search text would insert toText between every character of every title.
        print("ERROR: the text to replace must not be empty.")
        sys.exit(1)

    if args.mode == "csv-to-youtube":
        # Read and check the CSV structure before logging in, so a broken file fails fast.
        try:
            readCsvRows(args.csvFile)
        except (CsvValidationError, OSError) as e:
            print("ERROR: " + str(e))
            sys.exit(1)

    youtube_common.authenticate(args)
    try:
        args.func(args)
    except HttpError as e:
        # E.g. the daily API quota is used up (quotaExceeded) or the playlist does not exist.
        # The work done so far stays on YouTube; running the same command again continues it.
        print("ERROR: YouTube API request failed: " + str(e))
        if "quotaExceeded" in str(e):
            print("The daily YouTube API quota is used up (it resets at midnight Pacific time).")
        if "manualSortRequired" in str(e):
            print("The playlist is sorted automatically by YouTube. In YouTube Studio set the"
                  " playlist's ordering to 'Manual', then try again.")
        print("The playlist may be partly updated. Run the same command again to continue.")
        sys.exit(3)
    except RefreshError as e:
        # The sign-in stopped working during the run (e.g. access was revoked meanwhile).
        print("ERROR: the YouTube sign-in is no longer valid: " + str(e))
        print("Delete " + youtube_common.TOKEN_FILE + " and run the same command again to sign in.")
        print("The playlist may be partly updated; the next run continues the work.")
        sys.exit(3)

    print("END")


if __name__ == "__main__":
    main()
