# -*- coding: UTF-8 -*-

# CSV functions, used by the "youtube-to-csv" and "csv-to-youtube" modes (see cli.py).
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
#   description     - optional, written by youtube-to-csv --descriptions: the video description
#                     (edit this to change it). An empty cell changes nothing, so a description
#                     cannot be cleared this way. Without this column descriptions are not touched.
#
# Adding a new video: insert a row where the video should be, with a videoId (the
# 11 character ID or a YouTube link such as https://www.youtube.com/watch?v=... or
# https://youtu.be/...), and leave playlistItemId empty. The title can be left empty;
# if it is filled in and differs from the video's title, the video is renamed (only
# works for your own videos).
#   Example:  ,https://youtu.be/dQw4w9WgXcQ,
#
# The separator between the cells: youtube-to-csv writes the one Excel uses on this computer
# (the Windows "List separator", or ';' on a Mac whose region writes decimals with a comma),
# and the standard ',' if that cannot be detected. --delimiter chooses another one.
# csv-to-youtube detects ',', ';', tab and '|' by itself, or takes --delimiter as well.
#
# Removing a video: delete its row and run csv-to-youtube with --allow-remove. Without it, a
# video of the playlist that has no row is an error (so a row deleted by mistake changes nothing).
#
# The csv-to-youtube mode validates the whole CSV before changing anything. It stops with an
# error if a row does not belong to the playlist or appears twice, a video of the
# playlist is missing from the CSV (unless --allow-remove), a new video does not exist or
# is already in the playlist, or a title or description would be rejected by YouTube or is an
# error value of the spreadsheet program (such as Excel's #NAME?).

import csv
import io
import os
import re
import shutil
import sys

from . import youtube_common
from .youtube_common import (loadItemsInPlayList, modifyVideo, reorderPlaylist, deleteItemsFromPlaylist,
                             insertVideoToPlaylist, loadVideoSnippets, isQuotaError, titleError, descriptionError,
                             normalizeDescription)

COLUMNS = ["title", "videoId", "playlistItemId"]
REQUIRED_COLUMNS = ["title", "videoId", "playlistItemId"]
DESCRIPTION_COLUMN = "description"   # optional: only with it are descriptions changed

# Columns of the old CSV format. The row order now sets the position, so a CSV that
# still has an index column is rejected instead of silently ignoring edited indexes.
OBSOLETE_COLUMNS = ["index"]

# The standard CSV separator, used when the one Excel expects cannot be detected.
DEFAULT_DELIMITER = ","

# Names accepted by --delimiter, besides the separator character itself.
DELIMITER_NAMES = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}

# --delimiter auto (the default of youtube-to-csv): the separator Excel uses on this computer,
# so a double-click opens the file in columns. Excel with many European regional settings
# expects ';' instead of ','.
AUTO_DELIMITER = "auto"

# The separators csv-to-youtube recognizes by itself when no --delimiter is given.
DETECTED_DELIMITERS = ",;\t|"

# What Excel or LibreOffice writes instead of a cell it could not show as text. When Excel opens a
# CSV file, it takes a cell that starts with =, +, - or @ for a formula, so a description such as
# "- 00:00 Intro" or "@channel" becomes #NAME?. Saved back to YouTube it would replace the real
# text, so a changed title or description with such a value is refused.
SPREADSHEET_ERROR_PATTERN = re.compile(r"^(#NAME\?|#VALUE!|#REF!|#DIV/0!|#N/A|#NULL!|#NUM!|#SPILL!|#CALC!|Err:\d{3})$",
                                       re.IGNORECASE)

LINE_BREAK_PATTERN = re.compile(r"\r\n|\r|\n")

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


def windowsListSeparator():
    # Excel for Windows separates CSV cells with the "List separator" of the Windows region
    # settings. Returns it, or None if it cannot be read.
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as key:
            return winreg.QueryValueEx(key, "sList")[0]
    except (ImportError, OSError):
        return None


def macDecimalSeparator():
    # Excel for Mac has no list separator setting: it uses ';' where the region writes decimals
    # with a comma (e.g. 3,5), else ','. Returns the decimal separator of the user's region
    # (from "defaults read -g AppleLocale", e.g. de_DE), or None if it cannot be found.
    import locale
    import subprocess
    try:
        appleLocale = subprocess.run(["defaults", "read", "-g", "AppleLocale"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not appleLocale:
        return None
    previous = locale.setlocale(locale.LC_NUMERIC)
    try:
        locale.setlocale(locale.LC_NUMERIC, appleLocale.split("@")[0] + ".UTF-8")
        return locale.localeconv()["decimal_point"]
    except locale.Error:
        return None
    finally:
        locale.setlocale(locale.LC_NUMERIC, previous)


def excelDelimiter(platform=None, windowsSeparator=windowsListSeparator, macDecimal=macDecimalSeparator):
    # The separator Excel expects on this computer, or the standard ',' if it cannot be detected
    # (also on Linux, where LibreOffice asks for the separator when it opens a CSV file).
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        separator = windowsSeparator()
        if separator and len(separator) == 1 and separator not in "\"\r\n":
            return separator
    elif platform == "darwin":
        decimal = macDecimal()
        if decimal == ",":
            return ";"
        if decimal == ".":
            return ","
    return DEFAULT_DELIMITER


def parseDelimiter(text):
    # Returns the separator character for a --delimiter value: auto (what Excel uses on this
    # computer, else ','), a name (comma, semicolon, tab, pipe), "\t" for a tab, or any single
    # character that cannot be part of the data.
    if text.strip().lower() == AUTO_DELIMITER:
        return excelDelimiter()
    if text.strip().lower() in DELIMITER_NAMES:
        return DELIMITER_NAMES[text.strip().lower()]
    if text == "\\t":
        return "\t"
    if len(text) == 1 and not text.isalnum() and text not in "\"'\r\n -_":
        return text
    raise ValueError("'" + text + "' cannot be a CSV separator. Use auto, comma, semicolon, tab, pipe"
                     " or a single character such as ','")


def delimiterName(delimiter):
    # The readable name of a separator, for messages ("tab" instead of an invisible character).
    for name, character in DELIMITER_NAMES.items():
        if character == delimiter:
            return name
    return "'" + delimiter + "'"


def spreadsheetError(value, column):
    # Returns the problem if a cell holds an error value of the spreadsheet program instead of text.
    if not SPREADSHEET_ERROR_PATTERN.match(value.strip()):
        return None
    return (column + " is '" + value.strip() + "', an error of the spreadsheet program, not text. Excel shows it for"
            " a cell that starts with =, +, - or @, and the real text is no longer in the file. Export the playlist"
            " again, then open it in Excel with Data > From Text/CSV and set this column to Text, or edit it in"
            " LibreOffice or a text editor")


# ------------------------------------------------
# youtube-to-csv

def savePlaylistToCsv(playlistId, csvFile, delimiter=None, descriptions=False):
    # delimiter=None: the separator Excel uses on this computer, else ','.
    # descriptions=True adds a description column (the cell of a deleted or unavailable video is empty).
    if delimiter is None:
        delimiter = excelDelimiter()
    items = loadItemsInPlayList(playlistId)
    items = sorted(items, key=lambda x: x["position"])
    snippets = loadVideoSnippets(item["resourceId"].get("videoId", "") for item in items) if descriptions else {}

    # Keep the previous file (it may contain edits that were not loaded yet).
    if os.path.exists(csvFile):
        shutil.copyfile(csvFile, csvFile + ".bak")
        print("Previous " + csvFile + " kept as " + csvFile + ".bak")

    # utf-8-sig writes a BOM, so Excel shows accented characters correctly.
    with open(csvFile, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(COLUMNS + ([DESCRIPTION_COLUMN] if descriptions else []))
        for item in items:
            videoId = item["resourceId"].get("videoId", "")
            row = [item["title"], videoId, item["id"]]
            if descriptions:
                # The csv module quotes a description with line breaks, so it stays one cell.
                row.append(snippets.get(videoId, {}).get("description", ""))
            writer.writerow(row)

    print("Saved " + str(len(items)) + " videos of " + playlistId + " to " + csvFile
          + " (separator: " + delimiterName(delimiter) + (", with descriptions" if descriptions else "") + ")")


# ------------------------------------------------
# csv-to-youtube

def readCsvRows(csvFile, delimiter=None):
    # delimiter=None: detect the separator from the header line.
    try:
        with open(csvFile, "r", newline="", encoding="utf-8-sig") as f:
            content = f.read()
    except UnicodeDecodeError:
        # Typically Excel's plain "CSV (Comma delimited)" format, which is not UTF-8.
        raise CsvValidationError(["The CSV file is not UTF-8: " + csvFile
                                  + " (in Excel use Save As > 'CSV UTF-8 (Comma delimited)')"]) from None

    if not content.strip():
        raise CsvValidationError(["The CSV file is empty: " + csvFile])

    if delimiter is None:
        # Accept the file whether it was saved with ',', ';', tab or '|' separators.
        try:
            dialect = csv.Sniffer().sniff(content.splitlines()[0], delimiters=DETECTED_DELIMITERS)
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = DEFAULT_DELIMITER

    reader = csv.DictReader(io.StringIO(content, newline=""), delimiter=delimiter)
    header = [(name or "").strip() for name in (reader.fieldnames or [])]
    missingColumns = [c for c in REQUIRED_COLUMNS if c not in header]
    if missingColumns:
        raise CsvValidationError(["Missing column(s) in CSV header: " + ", ".join(missingColumns)
                                  + " (found: " + ", ".join(header) + "; separator: "
                                  + delimiterName(delimiter) + ". If the file uses another separator,"
                                  + " give it with --delimiter)"])
    obsoleteColumns = [c for c in OBSOLETE_COLUMNS if c in header]
    if obsoleteColumns:
        raise CsvValidationError(["The CSV has an old '" + "', '".join(obsoleteColumns) + "' column. "
                                  + "The row order now sets the position: save the playlist to CSV again, "
                                  + "or delete the column after ordering the rows by it."])

    rows = []
    for raw in reader:
        # line_num is the file line the row ends on (the header is line 1). A cell with line
        # breaks (typically a description) spans several lines: errors name the line the row
        # starts on.
        lineBreaks = 0
        for value in raw.values():
            for text in (value if isinstance(value, list) else [value]):
                lineBreaks += len(LINE_BREAK_PATTERN.findall(text or ""))
        lineNumber = reader.line_num - lineBreaks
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


def hasDescriptionColumn(rows):
    return any(DESCRIPTION_COLUMN in row for row in rows)


def rowDescription(row, item, currentDescriptions):
    # The new description a row asks for, normalized, or None if it changes nothing: the file has
    # no description column (currentDescriptions is None), the cell is empty, or it is the video's
    # current description. Returns (description, problem).
    if currentDescriptions is None:
        return None, None
    description = normalizeDescription(row.get(DESCRIPTION_COLUMN, ""))
    if not description:
        return None, None
    if item is not None:
        videoId = item["resourceId"].get("videoId", "")
        if videoId not in currentDescriptions:
            return None, "the video is deleted or not available, so its description cannot be changed"
        if description == normalizeDescription(currentDescriptions[videoId]):
            return None, None
    problem = descriptionError(description) or spreadsheetError(description, "description")
    if problem:
        return None, problem
    return description, None


def validateRows(rows, playlistItems, allowRemove=False, currentDescriptions=None):
    # Checks every row and returns the entries in the order of the rows, the changes of existing
    # videos, and the playlist items to remove. Collects all problems before failing.
    # Each entry is a dict: item (the existing playlist item, or None for a new video),
    # videoId, title, description (the new one, or None to keep it), line. Each change is a dict:
    # item, title and description (the new ones, or None to keep it). A video of the playlist
    # without a row is an error, unless allowRemove is set: then it is removed from the playlist.
    # currentDescriptions ({videoId: description}) is given when the CSV has a description column.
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
            problem = titleError(title)
            if not problem and title != item["title"].strip():
                problem = spreadsheetError(title, "title")
            if problem:
                errors.append(prefix + problem)
                continue
            description, problem = rowDescription(row, item, currentDescriptions)
            if problem:
                errors.append(prefix + problem)
                continue
            entries.append({"item": item, "videoId": itemVideoId, "title": title, "description": description,
                            "line": line})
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
                problem = titleError(title) or spreadsheetError(title, "title")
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
                description, problem = rowDescription(row, item, currentDescriptions)
                if problem:
                    errors.append(prefix + problem)
                    continue
                entries.append({"item": item, "videoId": videoId, "title": title if title.strip() else item["title"],
                                "description": description, "line": line})
                continue
            if videoId in playlistVideoIds:
                errors.append(prefix + "video " + videoId + " is already in the playlist")
                continue
            # A new video's description is compared with its current one once the video is loaded.
            description, problem = rowDescription(row, None, currentDescriptions)
            if problem:
                errors.append(prefix + problem)
                continue
            entries.append({"item": None, "videoId": videoId, "title": title, "description": description,
                            "line": line})

    missingItems = sorted([item for item in playlistItems if item["id"] not in seenItemIds],
                          key=lambda x: x["position"])
    if not allowRemove:
        for item in missingItems:
            errors.append("Video '" + str(item["title"]) + "' (playlistItemId " + item["id"]
                          + ") is in the playlist but missing from the CSV - save the playlist to CSV again,"
                          + " or use --allow-remove to remove the videos without a row from the playlist")

    if errors:
        raise CsvValidationError(errors)

    changes = []
    for e in entries:
        if e["item"] is None:
            continue
        newTitle = e["title"] if e["title"] != e["item"]["title"].strip() else None
        if newTitle is not None or e["description"] is not None:
            changes.append({"item": e["item"], "title": newTitle, "description": e["description"]})
    removals = missingItems if allowRemove else []
    return entries, changes, removals


def checkNewVideosExist(newEntries, newVideos):
    # Fails if a new video does not exist (or is private / not visible to you).
    errors = []
    for entry in newEntries:
        if entry["videoId"] not in newVideos:
            errors.append("Line " + str(entry["line"]) + ": video " + entry["videoId"]
                          + " does not exist or is not available")
    if errors:
        raise CsvValidationError(errors)


def updateVideo(item, newTitle, newDescription, dryRun, failures):
    # Renames the video and/or changes its description (None: keep it), in one update.
    videoId = item["resourceId"].get("videoId", "")
    title = str(item["title"])
    if dryRun:
        if newTitle is not None:
            print("[dry-run] Would rename '" + title + "' to '" + newTitle + "'")
        if newDescription is not None:
            print("[dry-run] Would change the description of '" + title + "'")
        youtube_common.planChanges(1, youtube_common.VIDEO_UPDATE_COST)
        return
    try:
        modifyVideo(videoId, title=newTitle, description=newDescription)
        if newTitle is not None:
            item["title"] = newTitle
    except Exception as e:
        if isQuotaError(e):
            raise
        # Typically: the video belongs to another channel, or it is private/deleted.
        action = " and ".join(([] if newTitle is None else ["renaming"])
                              + ([] if newDescription is None else ["changing the description of"]))
        print("ERROR " + action + " '" + title + "': " + str(e))
        if newTitle is not None:
            failures.append("rename: " + title)
        if newDescription is not None:
            failures.append("description: " + title)


def removeVideos(playlistId, playlistItems, removals, dryRun, failures):
    # Removes the playlist entries without a row (--allow-remove) and returns the entries that
    # are still in the playlist, numbered 0, 1, 2 ... in their order, as YouTube numbers them now.
    failedItems = []
    if dryRun:
        for item in removals:
            print("[dry-run] Would remove '" + str(item["title"]) + "' from the playlist")
        youtube_common.planChanges(len(removals))
    elif removals:
        for title in deleteItemsFromPlaylist(playlistId, removals, failedItems):
            failures.append("remove: " + title)
    removedIds = {item["id"] for item in removals} - {item["id"] for item in failedItems}
    remaining = sorted([item for item in playlistItems if item["id"] not in removedIds], key=lambda x: x["position"])
    for position, item in enumerate(remaining):
        item["position"] = position
    return remaining


def loadCsvToPlaylist(playlistId, csvFile, dryRun=False, delimiter=None, allowRemove=False):
    rows = readCsvRows(csvFile, delimiter)
    playlistItems = loadItemsInPlayList(playlistId)

    # With a description column, the current descriptions show which ones the file changes.
    currentDescriptions = None
    if hasDescriptionColumn(rows):
        snippets = loadVideoSnippets(item["resourceId"].get("videoId", "") for item in playlistItems)
        currentDescriptions = dict((videoId, snippet.get("description", "")) for videoId, snippet in snippets.items())

    entries, changes, removals = validateRows(rows, playlistItems, allowRemove, currentDescriptions)
    newEntries = [e for e in entries if e["item"] is None]
    newVideos = loadVideoSnippets([e["videoId"] for e in newEntries]) if newEntries else {}
    checkNewVideosExist(newEntries, newVideos)

    renameCount = sum(1 for change in changes if change["title"] is not None)
    descriptionCount = sum(1 for change in changes if change["description"] is not None)
    print("CSV is valid: " + str(len(entries)) + " videos, " + str(len(newEntries)) + " to add, "
          + str(renameCount) + " to rename"
          + (", " + str(descriptionCount) + " descriptions to change" if currentDescriptions is not None else "")
          + (", " + str(len(removals)) + " to remove" if allowRemove else ""))

    failures = []

    # Remove the videos whose rows were deleted (only with --allow-remove). A video that could
    # not be removed stays in the playlist, after the videos of the CSV.
    playlistItems = removeVideos(playlistId, playlistItems, removals, dryRun, failures)

    # Rename videos and change descriptions (one update per video)
    for change in changes:
        updateVideo(change["item"], change["title"], change["description"], dryRun, failures)

    # Add new videos to the end of the playlist; the reorder below moves them to their row's position.
    nextPosition = len(playlistItems)
    for entry in newEntries:
        videoId = entry["videoId"]
        videoTitle = newVideos[videoId]["title"]
        if dryRun:
            print("[dry-run] Would add '" + videoTitle + "' (" + videoId + ")")
            youtube_common.planChanges(1)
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

        newTitle = entry["title"] if entry["title"] and entry["title"] != videoTitle.strip() else None
        newDescription = entry["description"]
        if newDescription == normalizeDescription(newVideos[videoId].get("description", "")):
            newDescription = None
        if newTitle is not None or newDescription is not None:
            updateVideo(item, newTitle, newDescription, dryRun, failures)

    # Move videos to their new positions (videos that could not be added are left out)
    orderedItems = [e["item"] for e in entries if e["item"] is not None]
    reorderPlaylist(playlistItems, orderedItems, dryRun=dryRun)

    if failures:
        print(str(len(failures)) + " change(s) failed:")
        for failure in failures:
            print("  " + failure)
        return False
    return True
