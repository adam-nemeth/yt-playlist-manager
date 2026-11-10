#!/usr/bin/python
# -*- coding: UTF-8 -*-

# CSV functions, used by the "youtube-to-csv" and "csv-to-youtube" modes of PlaylistManager.py.
# Saves the videos of a YouTube playlist to a CSV file, or loads an edited
# CSV file back to the playlist (renames videos, adds new videos and moves them to new positions).
#
# The order of the rows in the CSV file is the order of the videos in the playlist:
# move a row up or down to move the video.
#
# CSV columns:
#   title           - the video title (edit this to rename the video)
#   videoId         - YouTube video ID (do not edit for existing rows)
#   playlistItemId  - ID of the playlist entry, used to match the rows (do not edit)
#
# Adding a new video: insert a row where the video should be, with a videoId (the
# 11 character ID or a YouTube link such as https://www.youtube.com/watch?v=... or
# https://youtu.be/...), and leave playlistItemId empty. The title can be left empty;
# if it is filled in and differs from the video's title, the video is renamed (only
# works for your own videos).
#   Example:  ;https://youtu.be/dQw4w9WgXcQ;
#
# The csv-to-youtube mode validates the whole CSV before changing anything. It stops with an
# error if a row does not belong to the playlist or appears twice, a video of the
# playlist is missing from the CSV, or a new video does not exist or is already in
# the playlist.

import csv
import io
import os
import re
import shutil

from youtube_common import (loadItemsInPlayList, modifyVideoTitle, reorderPlaylist,
                            insertVideoToPlaylist, loadVideoTitles, isQuotaError)

COLUMNS = ["title", "videoId", "playlistItemId"]
REQUIRED_COLUMNS = ["title", "videoId", "playlistItemId"]

# Columns of the old CSV format. The row order now sets the position, so a CSV that
# still has an index column is rejected instead of silently ignoring edited indexes.
OBSOLETE_COLUMNS = ["index"]

# Semicolon is what Excel expects with Hungarian (and most European) regional settings.
DEFAULT_DELIMITER = ";"

# YouTube rejects titles longer than 100 characters or containing '<' or '>'.
MAX_TITLE_LENGTH = 100
FORBIDDEN_TITLE_CHARS = "<>"

# A YouTube video ID is 11 characters: letters, digits, '-' and '_'.
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
VIDEO_URL_PATTERN = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})")


class CsvValidationError(Exception):
    def __init__(self, errors):
        Exception.__init__(self, "\n".join(errors))
        self.errors = errors


def parseVideoId(text):
    # Accepts a bare video ID or a YouTube link; returns None if neither.
    text = text.strip()
    if VIDEO_ID_PATTERN.match(text):
        return text
    match = VIDEO_URL_PATTERN.search(text)
    if match:
        return match.group(1)
    return None


def titleError(title):
    # Returns the problem with a title, or None if YouTube accepts it.
    if len(title) > MAX_TITLE_LENGTH:
        return "title is longer than " + str(MAX_TITLE_LENGTH) + " characters"
    if any(c in title for c in FORBIDDEN_TITLE_CHARS):
        return "title must not contain '<' or '>'"
    return None


# ------------------------------------------------
# youtube-to-csv

def savePlaylistToCsv(playlistId, csvFile, delimiter=DEFAULT_DELIMITER):
    items = loadItemsInPlayList(playlistId)
    items = sorted(items, key=lambda x: x["position"])

    # Keep the previous file (it may contain edits that were not loaded yet).
    if os.path.exists(csvFile):
        shutil.copyfile(csvFile, csvFile + ".bak")
        print("Previous " + csvFile + " kept as " + csvFile + ".bak")

    # utf-8-sig writes a BOM, so Excel shows accented characters correctly.
    with open(csvFile, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(COLUMNS)
        for item in items:
            writer.writerow([
                item["title"],
                item["resourceId"].get("videoId", ""),
                item["id"],
            ])

    print("Saved " + str(len(items)) + " videos of " + playlistId + " to " + csvFile)


# ------------------------------------------------
# csv-to-youtube

def readCsvRows(csvFile):
    try:
        with open(csvFile, "r", newline="", encoding="utf-8-sig") as f:
            content = f.read()
    except UnicodeDecodeError:
        # Typically Excel's plain "CSV (Comma delimited)" format, which is not UTF-8.
        raise CsvValidationError(["The CSV file is not UTF-8: " + csvFile
                                  + " (in Excel use Save As > 'CSV UTF-8 (Comma delimited)')"])

    if not content.strip():
        raise CsvValidationError(["The CSV file is empty: " + csvFile])

    # Accept the file whether Excel saved it with ';', ',' or tab separators.
    try:
        dialect = csv.Sniffer().sniff(content.splitlines()[0], delimiters=";,\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = DEFAULT_DELIMITER

    reader = csv.DictReader(io.StringIO(content, newline=""), delimiter=delimiter)
    header = [(name or "").strip() for name in (reader.fieldnames or [])]
    missingColumns = [c for c in REQUIRED_COLUMNS if c not in header]
    if missingColumns:
        raise CsvValidationError(["Missing column(s) in CSV header: " + ", ".join(missingColumns)
                                  + " (found: " + ", ".join(header) + ")"])
    obsoleteColumns = [c for c in OBSOLETE_COLUMNS if c in header]
    if obsoleteColumns:
        raise CsvValidationError(["The CSV has an old '" + "', '".join(obsoleteColumns) + "' column. "
                                  + "The row order now sets the position: save the playlist to CSV again, "
                                  + "or delete the column after ordering the rows by it."])

    rows = []
    for raw in reader:
        # line_num is the file line the row ends on (the header is line 1).
        lineNumber = reader.line_num
        row = {}
        for key, value in raw.items():
            if key is None:
                # Extra cells without a header (e.g. an unquoted separator in a title).
                row["__extra__"] = value
            else:
                row[key.strip()] = value if value is not None else ""
        if all(not str(v).strip() for k, v in row.items() if k != "__extra__") and "__extra__" not in row:
            continue  # skip completely empty lines
        row["__line__"] = lineNumber
        rows.append(row)
    return rows


def validateRows(rows, playlistItems):
    # Checks every row and returns the entries in the order of the rows, together with
    # the list of renames of existing videos. Collects all problems before failing.
    # Each entry is a dict: item (the existing playlist item, or None for a new video),
    # videoId, title, line.
    errors = []
    itemsById = dict((item["id"], item) for item in playlistItems)
    playlistVideoIds = set(item["resourceId"].get("videoId", "") for item in playlistItems)

    # Playlist entries that a row refers to by playlistItemId. A "new" row whose video is
    # already in the playlist, in an entry that no row refers to, is matched to that entry:
    # this happens when an earlier run added the video but stopped (e.g. quota) before the end,
    # so running the same CSV again simply continues.
    claimedItemIds = set(row.get("playlistItemId", "").strip() for row in rows)

    seenItemIds = {}
    seenNewVideoIds = {}
    entries = []

    for row in rows:
        line = row["__line__"]
        prefix = "Line " + str(line) + ": "

        if "__extra__" in row:
            errors.append(prefix + "too many cells; a title containing the separator must be quoted")
            continue

        itemId = row.get("playlistItemId", "").strip()
        # YouTube trims titles, so a stray space at the start or end must not count as a
        # change (otherwise the video would be renamed again on every run).
        title = row.get("title", "").strip()
        videoIdText = row.get("videoId", "").strip()

        if itemId:
            # Existing video of the playlist
            if itemId in seenItemIds:
                errors.append(prefix + "playlistItemId " + itemId + " already appears on line " + str(seenItemIds[itemId]))
                continue
            seenItemIds[itemId] = line
            if itemId not in itemsById:
                errors.append(prefix + "playlistItemId " + itemId + " is not in the playlist (was the video removed?)")
                continue
            item = itemsById[itemId]
            itemVideoId = item["resourceId"].get("videoId", "")
            if videoIdText and parseVideoId(videoIdText) != itemVideoId:
                errors.append(prefix + "videoId " + videoIdText + " does not belong to playlistItemId " + itemId
                              + " (to add a new video, leave playlistItemId empty)")
                continue
            if not title.strip():
                errors.append(prefix + "title is empty")
                continue
            problem = titleError(title)
            if problem:
                errors.append(prefix + problem)
                continue
            entries.append({"item": item, "videoId": itemVideoId, "title": title, "line": line})
        else:
            # New video to add
            if not videoIdText:
                errors.append(prefix + "playlistItemId and videoId are both empty (a new video needs a videoId)")
                continue
            videoId = parseVideoId(videoIdText)
            if videoId is None:
                errors.append(prefix + "'" + videoIdText + "' is not a YouTube video ID or link")
                continue
            if videoId in seenNewVideoIds:
                errors.append(prefix + "video " + videoId + " is already added on line " + str(seenNewVideoIds[videoId]))
                continue
            seenNewVideoIds[videoId] = line
            if title.strip():
                problem = titleError(title)
                if problem:
                    errors.append(prefix + problem)
                    continue
            unclaimed = [item for item in playlistItems
                         if item["resourceId"].get("videoId", "") == videoId
                         and item["id"] not in claimedItemIds and item["id"] not in seenItemIds]
            if unclaimed:
                # Added by an earlier, interrupted run: treat it as the existing entry.
                item = unclaimed[0]
                seenItemIds[item["id"]] = line
                entries.append({"item": item, "videoId": videoId,
                                "title": title if title.strip() else item["title"], "line": line})
                continue
            if videoId in playlistVideoIds:
                errors.append(prefix + "video " + videoId + " is already in the playlist")
                continue
            entries.append({"item": None, "videoId": videoId, "title": title, "line": line})

    missingItems = [item for item in playlistItems if item["id"] not in seenItemIds]
    for item in sorted(missingItems, key=lambda x: x["position"]):
        errors.append("Video '" + str(item["title"]) + "' (playlistItemId " + item["id"]
                      + ") is in the playlist but missing from the CSV - save the playlist to CSV again")

    if errors:
        raise CsvValidationError(errors)

    renames = [(e["item"], e["title"]) for e in entries
               if e["item"] is not None and e["title"] != e["item"]["title"].strip()]
    return entries, renames


def checkNewVideosExist(newEntries, videoTitles):
    # Fails if a new video does not exist (or is private / not visible to you).
    errors = []
    for entry in newEntries:
        if entry["videoId"] not in videoTitles:
            errors.append("Line " + str(entry["line"]) + ": video " + entry["videoId"]
                          + " does not exist or is not available")
    if errors:
        raise CsvValidationError(errors)


def renameVideo(item, newTitle, dryRun, failures):
    videoId = item["resourceId"].get("videoId", "")
    if dryRun:
        print("[dry-run] Would rename '" + str(item["title"]) + "' to '" + newTitle + "'")
        return
    try:
        modifyVideoTitle(videoId, newTitle)
        item["title"] = newTitle
    except Exception as e:
        if isQuotaError(e):
            raise
        # Typically: the video belongs to another channel, or it is private/deleted.
        print("ERROR renaming '" + str(item["title"]) + "': " + str(e))
        failures.append("rename: " + str(item["title"]))


def loadCsvToPlaylist(playlistId, csvFile, dryRun=False):
    rows = readCsvRows(csvFile)
    playlistItems = loadItemsInPlayList(playlistId)

    entries, renames = validateRows(rows, playlistItems)
    newEntries = [e for e in entries if e["item"] is None]
    videoTitles = loadVideoTitles([e["videoId"] for e in newEntries]) if newEntries else {}
    checkNewVideosExist(newEntries, videoTitles)

    print("CSV is valid: " + str(len(entries)) + " videos, " + str(len(newEntries)) + " to add, "
          + str(len(renames)) + " to rename")

    failures = []

    # Rename videos
    for item, newTitle in renames:
        renameVideo(item, newTitle, dryRun, failures)

    # Add new videos to the end of the playlist; the reorder below moves them to their row's position.
    nextPosition = len(playlistItems)
    for entry in newEntries:
        videoId = entry["videoId"]
        videoTitle = videoTitles[videoId]
        if dryRun:
            print("[dry-run] Would add '" + videoTitle + "' (" + videoId + ")")
            item = {"id": "new:" + videoId, "title": videoTitle, "position": nextPosition,
                    "resourceId": {"kind": "youtube#video", "videoId": videoId}, "playlistId": playlistId}
        else:
            print("Adding '" + videoTitle + "' (" + videoId + ") to " + playlistId)
            try:
                item = insertVideoToPlaylist(playlistId, videoId)
            except Exception as e:
                if isQuotaError(e):
                    raise
                print("ERROR adding '" + videoTitle + "' (" + videoId + "): " + str(e))
                failures.append("add: " + videoTitle + " (" + videoId + ")")
                continue
        entry["item"] = item
        playlistItems.append(item)
        nextPosition += 1

        if entry["title"] and entry["title"] != videoTitle.strip():
            renameVideo(item, entry["title"], dryRun, failures)

    # Move videos to their new positions (videos that could not be added are left out)
    orderedItems = [e["item"] for e in entries if e["item"] is not None]
    reorderPlaylist(playlistItems, orderedItems, dryRun=dryRun)

    if failures:
        print(str(len(failures)) + " change(s) failed:")
        for failure in failures:
            print("  " + failure)
        return False
    return True
