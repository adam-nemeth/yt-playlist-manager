# -*- coding: UTF-8 -*-

# Command line of yt-playlist-manager. One command, several modes:
#
#   sort            Sort playlist(s) by video title
#                     yt-playlist-manager sort <playlistId> [<playlistId> ...] [--reverse] [--dry-run]
#
#   sync            Synchronize all videos of several source playlists into a target
#                   playlist, then sort the target playlist by video title.
#                   The target ends up with exactly the videos of the sources: a video that is
#                   in none of the sources is DELETED from the target, also one you added to
#                   the target by hand. Repeated entries of the same video are deleted too.
#                     yt-playlist-manager sync --target <targetPlaylistId> --sources <id1> <id2> ...
#                                              [--sort-first <id> ...] [--reverse] [--dry-run]
#
#   merge           Like sync, but only adds: the videos of the source playlists that are missing
#                   from the target are added, every video already in the target stays (also
#                   repeated entries), then the target is sorted. Same options as sync.
#                     yt-playlist-manager merge --target <targetPlaylistId> --sources <id1> <id2> ...
#
#   youtube-to-csv  Save the videos of a playlist to a CSV file, one row per video, in playlist
#                   order (an existing CSV file is kept as <csvFile>.bak). --descriptions adds a
#                   description column.
#                     yt-playlist-manager youtube-to-csv <playlistId> <csvFile> [--descriptions]
#
#   csv-to-youtube  Rename videos, change descriptions, add new videos and move them to new
#                   positions exactly as an edited CSV file says (the order of the rows sets the
#                   order of the videos). To add a video, insert a row with a videoId or YouTube
#                   link where the video should be, and leave playlistItemId empty. To remove a
#                   video, delete its row and add --allow-remove. Descriptions only change if the
#                   file has a description column, and an empty description cell changes nothing.
#                     yt-playlist-manager csv-to-youtube <playlistId> <csvFile> [--allow-remove] [--dry-run]
#
#   replace         Find and replace a text in the titles (or, with --field description, the
#                   descriptions) of a playlist's videos: every place the text appears is
#                   replaced, the rest stays as it is. Every new text is checked before anything
#                   is changed.
#                     yt-playlist-manager replace <playlistId> <fromText> <toText> [--field title|description] [--dry-run]
#
#   edit-playlist   Change the title and/or the description of a playlist (the description from
#                   the command line, or from a UTF-8 text file for several lines)
#                     yt-playlist-manager edit-playlist <playlistId> [--title <title>]
#                                         [--description <text> | --description-file <file>] [--dry-run]
#
#   clean           Remove unavailable videos (deleted, or private videos of other channels)
#                     yt-playlist-manager clean <playlistId> [<playlistId> ...] [--dry-run]
#
#   list            List the playlists of your channel (ID, video count, title)
#                     yt-playlist-manager list [<titleFilter>]
#
# Wherever a playlist ID is expected, a YouTube link with list=... works too.
#
# --dry-run (sort, sync, merge, csv-to-youtube, replace, edit-playlist, clean) only prints what would change,
# and how much of the daily API quota the real run needs.
#
# Exit codes: 0 = done, 1 = invalid CSV file or arguments (nothing changed), 2 = some videos (or the playlist) could not be
# changed (the rest is done), 3 = YouTube API error (e.g. daily quota used up; run again later).
#
# The same command runs as "python -m yt_playlist_manager" or, in a clone without installing,
# as "python src/PlaylistManager.py". See README.md for the setup (Google API credentials) and
# the full guide.

import argparse
import sys

from googleapiclient.errors import HttpError
from google.auth.exceptions import RefreshError

from . import youtube_common
from .youtube_common import (sortPlaylist, sortItems, syncToTargetPlaylist, planSync, syncedTargetItems,
                             replaceText, InvalidChangesError)
from .playlist_csv import (CsvValidationError, readCsvRows, savePlaylistToCsv, loadCsvToPlaylist,
                           parseDelimiter, AUTO_DELIMITER)
from .version import __version__


# ------------------------------------------------
# modes

def runSort(args):
    for playlistId in args.playlistIds:
        sortPlaylist(playlistId, reverse=args.reverse, dryRun=args.dryRun)


def runSyncOrMerge(args):
    # sync and merge differ only in args.deleteExtra: sync also deletes the target's videos
    # that are in none of the sources, merge only adds.
    for playlistId in args.sortFirst:
        sortPlaylist(playlistId, reverse=False, dryRun=args.dryRun)

    sourcePlaylistIds = args.sources
    targetPlaylistId = args.target

    if args.dryRun:
        # Show the additions, deletions and the sort that would follow, without changing anything.
        targetItems, itemsToAdd, itemsToDelete = planSync(sourcePlaylistIds, targetPlaylistId, args.deleteExtra)
        youtube_common.planChanges(len(itemsToAdd) + len(itemsToDelete))
        print("[dry-run] Sorting " + targetPlaylistId + " after the " + args.mode + ":")
        sortItems(syncedTargetItems(targetPlaylistId, targetItems, itemsToAdd, itemsToDelete),
                  reverse=args.reverse, dryRun=True)
        return

    failures = syncToTargetPlaylist(sourcePlaylistIds, targetPlaylistId, args.deleteExtra)
    sortPlaylist(targetPlaylistId, reverse=args.reverse)

    if failures:
        print(str(len(failures)) + " video(s) could not be added or deleted:")
        for title in failures:
            print("  " + title)
        sys.exit(2)


def runYoutubeToCsv(args):
    savePlaylistToCsv(args.playlistId, args.csvFile, delimiter=args.delimiter, descriptions=args.descriptions)


def runCsvToYoutube(args):
    try:
        ok = loadCsvToPlaylist(args.playlistId, args.csvFile, dryRun=args.dryRun, delimiter=args.delimiter,
                               allowRemove=args.allowRemove)
    except CsvValidationError as e:
        print("ERROR: the CSV file is invalid, nothing was changed:")
        for error in e.errors:
            print("  " + error)
        sys.exit(1)
    if not ok:
        sys.exit(2)


def runReplace(args):
    try:
        failures = replaceText(args.playlistId, args.fromText, args.toText, field=args.field, dryRun=args.dryRun)
    except InvalidChangesError as e:
        print("ERROR: YouTube would reject these changes, nothing was changed:")
        for error in e.errors:
            print("  " + error)
        sys.exit(1)
    if failures:
        print(str(len(failures)) + " video(s) could not be "
              + ("renamed:" if args.field == youtube_common.TITLE else "changed:"))
        for title in failures:
            print("  " + title)
        sys.exit(2)


def runEditPlaylist(args):
    # args.newTitle and args.newDescription were read and checked in main(), before signing in.
    try:
        ok = youtube_common.editPlaylist(args.playlistId, title=args.newTitle, description=args.newDescription,
                                         dryRun=args.dryRun)
    except youtube_common.PlaylistNotFoundError as e:
        print("ERROR: " + str(e))
        sys.exit(1)
    if not ok:
        print("The playlist could not be changed. You can only edit your own playlists.")
        sys.exit(2)


def readDescriptionFile(path):
    # The text of a --description-file: UTF-8, with or without BOM.
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError:
        raise ValueError("The description file is not UTF-8: " + path + " (save it as UTF-8)") from None


def checkEditPlaylistArguments(args):
    # Reads and checks the new title and description of edit-playlist, so a mistake fails before
    # signing in. Sets args.newTitle and args.newDescription (None: keep it).
    if args.title is None and args.description is None and args.descriptionFile is None:
        raise ValueError("give the new title (--title) and/or description (--description or --description-file)")
    description = args.description
    if args.descriptionFile is not None:
        description = readDescriptionFile(args.descriptionFile)
    args.newTitle, args.newDescription = youtube_common.checkPlaylistChanges(args.title, description)


def runClean(args):
    failures = []
    for playlistId in args.playlistIds:
        failures = failures + youtube_common.cleanPlaylist(playlistId, dryRun=args.dryRun)
    if failures:
        print(str(len(failures)) + " video(s) could not be deleted:")
        for title in failures:
            print("  " + title)
        sys.exit(2)


def runList(args):
    for playlist in youtube_common.loadMyPlaylists():
        if args.filter and args.filter.lower() not in playlist["title"].lower():
            continue
        print(playlist["id"] + "\t" + str(playlist["itemCount"]) + "\t" + playlist["title"])


def printQuotaSummary(args):
    # How much of the daily API quota this run used, or, for a dry run, what the real run needs.
    if args.mode == "list":
        return   # one cheap request; its output stays plain ID / count / title lines
    used = youtube_common.quotaUsed
    daily = "{:,}".format(youtube_common.DAILY_QUOTA)
    if getattr(args, "dryRun", False):
        planned = youtube_common.quotaPlanned
        total = used + planned
        print("Quota: the real run needs about " + "{:,}".format(total) + " units (" + "{:,}".format(used)
              + " to read, " + "{:,}".format(planned) + " for the changes). The daily quota is " + daily
              + " units per Google Cloud project.")
        if total > youtube_common.DAILY_QUOTA:
            print("WARNING: that is more than one day's quota. The run will stop when the quota is used up;"
                  " run the same command again the next day to continue.")
    else:
        print("Quota used: about " + "{:,}".format(used) + " units (the daily quota is " + daily + ").")


# ------------------------------------------------

def playlistArgument(text):
    # argparse type of the playlist arguments: a playlist ID or a YouTube link that contains one.
    try:
        return youtube_common.parsePlaylistId(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def delimiterArgument(text):
    # argparse type of --delimiter: turns "semicolon", ";", "auto" ... into the separator character.
    try:
        return parseDelimiter(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def createParser():
    parser = argparse.ArgumentParser(
        prog="yt-playlist-manager",
        description="Sort, sync, bulk-edit and spreadsheet-edit your YouTube playlists.",
        epilog="Credentials folder: " + youtube_common.CONFIG_DIR
               + " (change it with the " + youtube_common.CONFIG_DIR_VARIABLE + " environment variable)")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    subparsers = parser.add_subparsers(dest="mode", required=True, metavar="mode")

    sortParser = subparsers.add_parser("sort", help="Sort playlist(s) by video title")
    sortParser.add_argument("playlistIds", nargs="+", metavar="playlist", type=playlistArgument,
                            help="ID or link of the playlist(s) to sort")
    sortParser.add_argument("--reverse", action="store_true",
                            help="Sort in reverse (descending) order")
    sortParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                            help="Only print the moves, do not change anything")
    sortParser.set_defaults(func=runSort)

    syncHelp = ("Keep a target playlist in sync with several source playlists: like merge, but the target "
                "ends up with exactly the videos of the sources (videos in no source are deleted from it), "
                "then it is sorted")
    mergeHelp = ("Merge several source playlists into a target playlist: add the videos that are missing "
                 "from it (nothing is deleted), then sort it")
    for mode, modeHelp, deleteExtra in (("sync", syncHelp, True), ("merge", mergeHelp, False)):
        modeParser = subparsers.add_parser(mode, help=modeHelp, description=modeHelp + ".")
        modeParser.add_argument("--target", required=True, metavar="playlist", type=playlistArgument,
                                help="ID or link of the target playlist")
        modeParser.add_argument("--sources", nargs="+", required=True, metavar="playlist", type=playlistArgument,
                                help="IDs or links of the source playlists")
        modeParser.add_argument("--sort-first", nargs="*", default=[], metavar="playlist", dest="sortFirst",
                                help="Playlists (e.g. new ones) to sort in ascending order before the " + mode)
        modeParser.add_argument("--reverse", action="store_true",
                                help="Final sort of the target playlist in reverse (descending) order")
        modeParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                                help="Only print what would be added" + (", deleted" if deleteExtra else "")
                                     + " and moved, do not change anything")
        modeParser.set_defaults(func=runSyncOrMerge, deleteExtra=deleteExtra)

    youtubeToCsvParser = subparsers.add_parser("youtube-to-csv", help="Save the playlist's videos to a CSV file, in playlist order")
    youtubeToCsvParser.add_argument("playlistId", metavar="playlist", type=playlistArgument, help="ID or link of the playlist")
    youtubeToCsvParser.add_argument("csvFile", help="CSV file to write")
    youtubeToCsvParser.add_argument("--delimiter", type=delimiterArgument, default=AUTO_DELIMITER,
                                    help="Separator between the cells: auto (default: the one Excel uses on this "
                                         "computer, or ',' if it cannot be detected), comma, semicolon, tab, pipe, "
                                         "or a single character")
    youtubeToCsvParser.add_argument("--descriptions", action="store_true",
                                    help="Also write the video descriptions, in a description column, to edit them "
                                         "(1 extra quota unit per 50 videos)")
    youtubeToCsvParser.set_defaults(func=runYoutubeToCsv)

    csvToYoutubeParser = subparsers.add_parser("csv-to-youtube", help="Rename, change descriptions, add and reorder "
                                                                      "videos exactly as a CSV file says")
    csvToYoutubeParser.add_argument("playlistId", metavar="playlist", type=playlistArgument, help="ID or link of the playlist")
    csvToYoutubeParser.add_argument("csvFile", help="CSV file to read")
    csvToYoutubeParser.add_argument("--delimiter", type=delimiterArgument, default=None,
                                    help="Separator between the cells: comma, semicolon, tab, pipe or a single "
                                         "character (default: detected from the file)")
    csvToYoutubeParser.add_argument("--allow-remove", action="store_true", dest="allowRemove",
                                    help="Remove the videos whose rows were deleted from the CSV from the playlist "
                                         "(without it, a missing row is an error and nothing changes)")
    csvToYoutubeParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                                    help="Only print what would change, do not modify anything")
    csvToYoutubeParser.set_defaults(func=runCsvToYoutube)

    replaceParser = subparsers.add_parser("replace", help="Find and replace a text in the video titles or descriptions of "
                                                          "a playlist (only the matching text changes, the rest stays)")
    replaceParser.add_argument("playlistId", metavar="playlist", type=playlistArgument, help="ID or link of the playlist")
    replaceParser.add_argument("fromText", help="Text to replace")
    replaceParser.add_argument("toText", help="Replacement text (can be \"\" to remove)")
    replaceParser.add_argument("--field", choices=[youtube_common.TITLE, youtube_common.DESCRIPTION],
                               default=youtube_common.TITLE,
                               help="Replace in the video titles (default) or in the video descriptions")
    replaceParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                               help="Only print what would change, do not modify anything")
    replaceParser.set_defaults(func=runReplace)

    editPlaylistHelp = "Change the title and/or the description of a playlist"
    editPlaylistParser = subparsers.add_parser("edit-playlist", help=editPlaylistHelp, description=editPlaylistHelp + ".")
    editPlaylistParser.add_argument("playlistId", metavar="playlist", type=playlistArgument,
                                    help="ID or link of the playlist")
    editPlaylistParser.add_argument("--title", help="New title of the playlist (at most 150 characters)")
    descriptionGroup = editPlaylistParser.add_mutually_exclusive_group()
    descriptionGroup.add_argument("--description",
                                  help="New description of the playlist (\"\" clears it)")
    descriptionGroup.add_argument("--description-file", dest="descriptionFile", metavar="FILE",
                                  help="Read the new description from this UTF-8 text file (for several lines)")
    editPlaylistParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                                    help="Only print what would change, do not modify anything")
    editPlaylistParser.set_defaults(func=runEditPlaylist)

    cleanParser = subparsers.add_parser("clean", help="Remove unavailable videos (deleted, or private videos of other "
                                                      "channels) from playlist(s)")
    cleanParser.add_argument("playlistIds", nargs="+", metavar="playlist", type=playlistArgument,
                             help="ID or link of the playlist(s) to clean")
    cleanParser.add_argument("--dry-run", action="store_true", dest="dryRun",
                             help="Only list the unavailable videos, do not remove them")
    cleanParser.set_defaults(func=runClean)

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

    if args.mode == "edit-playlist":
        try:
            checkEditPlaylistArguments(args)
        except InvalidChangesError as e:
            print("ERROR: YouTube would reject this, nothing was changed:")
            for error in e.errors:
                print("  " + error)
            sys.exit(1)
        except (ValueError, OSError) as e:
            print("ERROR: " + str(e))
            sys.exit(1)

    if args.mode == "csv-to-youtube":
        # Read and check the CSV structure before logging in, so a broken file fails fast.
        try:
            readCsvRows(args.csvFile, args.delimiter)
        except (CsvValidationError, OSError) as e:
            print("ERROR: " + str(e))
            sys.exit(1)

    youtube_common.quotaUsed = 0
    youtube_common.quotaPlanned = 0
    youtube_common.authenticate()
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
    finally:
        # Also when the run stops early (exit code 2 or 3), so it is clear how much quota went.
        printQuotaSummary(args)

    print("END")


if __name__ == "__main__":
    main()
