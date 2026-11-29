# -*- coding: UTF-8 -*-

# Shared YouTube playlist helper functions (used by cli.py and playlist_csv.py).

import os
import re
import sys
import unicodedata

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

APP_NAME = "yt-playlist-manager"

# Set this environment variable to keep the credentials in a folder of your choice.
CONFIG_DIR_VARIABLE = "YT_PLAYLIST_MANAGER_HOME"

CLIENT_SECRETS_NAME = "client_secret.json"
TOKEN_NAME = "youtube-token.json"

# Before the tool became a package, the credentials were kept in the src folder of a clone,
# next to the scripts. That folder is still used if the files are there.
LEGACY_CONFIG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def findConfigDir(environ=None, osName=None):
    # Returns the folder of client_secret.json and youtube-token.json, in this order:
    # the folder in YT_PLAYLIST_MANAGER_HOME, the old src folder of a clone if the files are
    # there, else the user's config folder (%APPDATA%\yt-playlist-manager on Windows,
    # ~/.config/yt-playlist-manager on macOS and Linux).
    environ = os.environ if environ is None else environ
    osName = os.name if osName is None else osName
    if environ.get(CONFIG_DIR_VARIABLE):
        return os.path.abspath(os.path.expanduser(environ[CONFIG_DIR_VARIABLE]))
    for name in (CLIENT_SECRETS_NAME, TOKEN_NAME):
        if os.path.exists(os.path.join(LEGACY_CONFIG_DIR, name)):
            return LEGACY_CONFIG_DIR
    if osName == "nt" and environ.get("APPDATA"):
        base = environ["APPDATA"]
    else:
        base = environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME)


CONFIG_DIR = findConfigDir()

# The OAuth client of your Google Cloud project (see "Setup" in README.md).
CLIENT_SECRETS_FILE = os.path.join(CONFIG_DIR, CLIENT_SECRETS_NAME)

# The saved sign-in, so later runs do not ask again.
TOKEN_FILE = os.path.join(CONFIG_DIR, TOKEN_NAME)

MISSING_CLIENT_SECRETS_MESSAGE = """
ERROR: %s is missing.

It is needed to sign in. Download the OAuth client ID ("Desktop app") of your Google Cloud
project from https://console.cloud.google.com/apis/credentials and save it under that name.
(To keep it in another folder, set the """ + CONFIG_DIR_VARIABLE + """ environment variable.)
"""

# Full read/write access to the signed-in user's YouTube account.
YOUTUBE_READ_WRITE_SCOPE = "https://www.googleapis.com/auth/youtube"
YOUTUBE_API_SERVICE_NAME = "youtube"
YOUTUBE_API_VERSION = "v3"
SCOPES = [YOUTUBE_READ_WRITE_SCOPE]

# The authenticated YouTube client, set by authenticate().
youtube = None

# Temporary errors (HTTP 5xx, 429 and the per-minute rate limit) are retried this many times,
# with a growing wait between the tries. quotaExceeded (the daily quota) is not retried.
API_RETRIES = 5

# Quota costs of the YouTube Data API, in units
# (https://developers.google.com/youtube/v3/determine_quota_cost).
READ_COST = 1          # one list request (up to 50 results)
WRITE_COST = 50        # one insert, update or delete
RENAME_COST = READ_COST + WRITE_COST   # renaming reads the video first, then updates it
DAILY_QUOTA = 10000    # the default daily quota of a Google Cloud project

# Quota units of the requests sent in this run, and of the changes a dry run only printed.
quotaUsed = 0
quotaPlanned = 0


def execute(request, cost):
    # Sends one API request: counts its quota cost and retries temporary errors.
    global quotaUsed
    quotaUsed += cost
    return request.execute(num_retries=API_RETRIES)


def planChanges(count, cost=WRITE_COST):
    # Counts the quota of changes a dry run printed but did not send.
    global quotaPlanned
    quotaPlanned += count * cost


# A playlist ID, or a link that contains one (".../playlist?list=PL...", "watch?v=...&list=PL...").
PLAYLIST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
PLAYLIST_URL_PATTERN = re.compile(r"[?&]list=([A-Za-z0-9_-]+)")


def parsePlaylistId(text):
    # Returns the playlist ID of a playlist ID or YouTube link; raises ValueError for other text.
    text = text.strip()
    match = PLAYLIST_URL_PATTERN.search(text)
    if match:
        return match.group(1)
    if PLAYLIST_ID_PATTERN.match(text):
        return text
    raise ValueError("'" + text + "' is not a playlist ID or a YouTube playlist link (with list=...)")


def loadSavedCredentials():
    # Returns the saved sign-in, or None if there is none or the file cannot be used.
    if not os.path.exists(TOKEN_FILE):
        return None
    try:
        return Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    except (ValueError, KeyError) as e:
        print("The saved sign-in in " + TOKEN_FILE + " cannot be used (" + str(e) + "); signing in again.")
        return None


def saveCredentials(credentials):
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    # The sign-in gives full access to the YouTube account: on macOS and Linux only the
    # user may read the file (Windows already limits the user's own folders to the user).
    fileDescriptor = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fileDescriptor, "w", encoding="utf-8") as f:
        f.write(credentials.to_json())


def signIn():
    # Opens the browser to sign in to the YouTube account; client_secret.json is only
    # needed here, not when a saved sign-in exists.
    if not os.path.exists(CLIENT_SECRETS_FILE):
        print(MISSING_CLIENT_SECRETS_MESSAGE % CLIENT_SECRETS_FILE)
        sys.exit(1)
    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRETS_FILE, SCOPES)
    # port=0: any free local port receives Google's answer after the sign-in.
    return flow.run_local_server(port=0)


def authenticate():
    global youtube

    credentials = loadSavedCredentials()

    if credentials is not None and credentials.expired and credentials.refresh_token:
        # Renew the access token now, so an expired or revoked sign-in is noticed here
        # (and fixed by signing in again) instead of failing in the middle of the work.
        try:
            credentials.refresh(Request())
            saveCredentials(credentials)
        except RefreshError as e:
            print("The saved sign-in has expired or was revoked (" + str(e) + "); signing in again.")
            credentials = None

    if credentials is None or not credentials.valid:
        credentials = signIn()
        saveCredentials(credentials)

    youtube = build(YOUTUBE_API_SERVICE_NAME, YOUTUBE_API_VERSION, credentials=credentials)

    return youtube


# ------------------------------------------------

def getPlaylistItemsJsonForPage(playlistId, pageToken):
    return execute(youtube.playlistItems().list(
        part="snippet",
        playlistId=playlistId,
        maxResults=50,
        pageToken=pageToken
    ), READ_COST)


def parsePlaylistItemResponse(response):
    items = []
    for item in response["items"]:
        resourceId = item["snippet"]["resourceId"]
        title = item["snippet"]["title"]
        position = item["snippet"]["position"]
        playlistId = item["snippet"]["playlistId"]
        id = item["id"]
        items.append({"resourceId": resourceId,
                      "title": title,
                      "id": id,
                      "position": position,
                      "playlistId": playlistId
                      }
                     )
    return items


# List all videos
def loadItemsInPlayList(playlistId):
    items = []
    pageToken = None
    while True:
        playlist_list_response = getPlaylistItemsJsonForPage(playlistId, pageToken)
        items = items + parsePlaylistItemResponse(playlist_list_response)
        if "nextPageToken" in playlist_list_response:
            pageToken = playlist_list_response["nextPageToken"]
        else:
            break
    print("Loaded " + str(len(items)) + " videos of " + playlistId)
    return items


# List the playlists of the authenticated user's channel
def loadMyPlaylists():
    playlists = []
    pageToken = None
    while True:
        response = execute(youtube.playlists().list(
            part="snippet,contentDetails",
            mine=True,
            maxResults=50,
            pageToken=pageToken
        ), READ_COST)
        for item in response["items"]:
            playlists.append({"id": item["id"],
                              "title": item["snippet"]["title"],
                              "itemCount": item["contentDetails"]["itemCount"]})
        if "nextPageToken" in response:
            pageToken = response["nextPageToken"]
        else:
            break
    return playlists


def getSortKeyOfVideo(video):
    # Human-friendly title order: case-insensitive, accented letters next to their
    # base letter (a, á, b, ...), and numbers compared by value ("2" before "10").
    # The original title is the tie-breaker, so the order is always the same.
    title = video["title"]
    decomposed = unicodedata.normalize("NFKD", title)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    parts = re.split(r"(\d+)", plain)
    key = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in parts if part != "")
    return (key, title)


def isQuotaError(error):
    # The daily quota is used up: every further request fails, so there is no point going on.
    return isinstance(error, HttpError) and "quotaExceeded" in str(error)


def deleteItemsFromPlaylist(playlistId, items, failedItems=None):
    # Returns the titles of the items that could not be deleted; the items themselves are
    # added to failedItems, if it is given.
    failures = []
    for number, item in enumerate(items, start=1):
        print("Deleting " + str(number) + "/" + str(len(items)) + " " + str(item["title"]) + " from " + playlistId)
        try:
            execute(youtube.playlistItems().delete(
                id=item["id"]
            ), WRITE_COST)
        except Exception as e:
            if isQuotaError(e):
                raise
            print("ERROR deleting '" + str(item["title"]) + "': " + str(e))
            failures.append(str(item["title"]))
            if failedItems is not None:
                failedItems.append(item)
    return failures


def addItemsToPlaylist(playlistId, items):
    # Returns the titles of the items that could not be added
    # (typically deleted or private videos of a source playlist).
    failures = []
    i = 0
    for item in items:
        print("Adding " + str(i + 1) + "/" + str(len(items)) + " '" + str(item["title"]) + "' to " + playlistId)
        # A playlist item has no privacy setting of its own (it follows the video),
        # so only the snippet is sent.
        try:
            execute(youtube.playlistItems().insert(
                part="snippet",
                body=dict(
                    snippet=dict(
                        playlistId=playlistId,
                        resourceId=item["resourceId"]
                    )
                )
            ), WRITE_COST)
        except Exception as e:
            if isQuotaError(e):
                raise
            print("ERROR adding '" + str(item["title"]) + "': " + str(e))
            failures.append(str(item["title"]))
        i = i + 1
    return failures


def insertVideoToPlaylist(playlistId, videoId):
    # Adds one video to the end of the playlist and returns the new playlist item.
    response = execute(youtube.playlistItems().insert(
        part="snippet",
        body=dict(
            snippet=dict(
                playlistId=playlistId,
                resourceId=dict(kind="youtube#video", videoId=videoId)
            )
        )
    ), WRITE_COST)
    return parsePlaylistItemResponse({"items": [response]})[0]


def loadVideoTitles(videoIds):
    # Returns {videoId: title} for the videos that exist and are visible to the user.
    titles = {}
    videoIds = list(videoIds)
    for start in range(0, len(videoIds), 50):
        response = execute(youtube.videos().list(
            part="snippet",
            id=",".join(videoIds[start:start + 50]),
            maxResults=50
        ), READ_COST)
        for item in response.get("items", []):
            titles[item["id"]] = item["snippet"]["title"]
    return titles


def setItemPositionInPlaylist(item, newPosition):
    execute(youtube.playlistItems().update(
        part="snippet",
        body=dict(
            id=item["id"],
            snippet=dict(
                playlistId=item["playlistId"],
                resourceId=item["resourceId"],
                position=newPosition
            )
        )
    ), WRITE_COST)


def modifyVideoTitle(videoId, newTitle):
    print("Renaming " + str(videoId) + " to '" + str(newTitle) + "'")

    response = execute(youtube.videos().list(
        part="snippet",
        id=videoId
    ), READ_COST)

    if not response.get("items"):
        raise ValueError("Video not found (deleted, private or not accessible): " + str(videoId))

    oldSnippet = response["items"][0]["snippet"]
    categoryId = oldSnippet["categoryId"]

    # videos.update with part="snippet" replaces the whole snippet, so the writable
    # fields (description, tags, ...) must be sent back, otherwise they get cleared.
    snippet = dict(
        title=newTitle,
        categoryId=categoryId
    )
    for key in ("description", "tags", "defaultLanguage", "defaultAudioLanguage"):
        if key in oldSnippet:
            snippet[key] = oldSnippet[key]

    execute(youtube.videos().update(
        part="snippet",
        body=dict(
            id=videoId,
            snippet=snippet
        )
    ), WRITE_COST)


def missingFromTarget(sourceItems, targetItems):
    # Every video is returned only once, even if it appears in several source playlists.
    targetVideoIds = set(item["resourceId"]["videoId"] for item in targetItems)
    missing = []
    for item in sourceItems:
        videoId = item["resourceId"]["videoId"]
        if videoId not in targetVideoIds:
            missing.append(item)
            targetVideoIds.add(videoId)
    return missing


def duplicatesInPlaylist(items):
    # Playlist entries whose video already appears earlier in the same playlist.
    seenVideoIds = set()
    duplicates = []
    for item in sorted(items, key=lambda x: x["position"]):
        videoId = item["resourceId"]["videoId"]
        if videoId in seenVideoIds:
            duplicates.append(item)
        else:
            seenVideoIds.add(videoId)
    return duplicates


def sortPlaylist(targetPlaylistId, reverse, dryRun=False):
    print("Sorting " + targetPlaylistId)
    targetItems = loadItemsInPlayList(targetPlaylistId)
    return sortItems(targetItems, reverse, dryRun)


def sortItems(items, reverse, dryRun=False):
    # Sorts the given playlist items by title; returns the number of moves.
    sortedItems = sorted(items, key=getSortKeyOfVideo, reverse=reverse)

    # reorderPlaylist keeps track of how every move shifts the other items,
    # so the result is correct and only the needed updates are sent.
    return reorderPlaylist(items, sortedItems, dryRun=dryRun)


def planReorder(items, orderedItems):
    # Returns the list of (item, newPosition) moves that put the playlist items into
    # the order given by orderedItems. A local copy of the current order is kept in
    # sync with every move (moving an item shifts the others), so only the needed
    # moves are planned, and every item is moved at most once.
    currentOrder = [item["id"] for item in sorted(items, key=lambda x: x["position"])]
    plan = []
    for newPosition, item in enumerate(orderedItems):
        if currentOrder[newPosition] == item["id"]:
            continue
        plan.append((item, newPosition))
        currentOrder.remove(item["id"])
        currentOrder.insert(newPosition, item["id"])
    return plan


def reorderPlaylist(items, orderedItems, dryRun=False):
    # Moves the playlist items into the order given by orderedItems, and logs
    # how many items are already in place and how many moves are needed.
    plan = planReorder(items, orderedItems)

    total = len(orderedItems)

    if not plan:
        print("Already in order (" + str(total) + " items).")
        return 0

    print(str(total - len(plan)) + " of " + str(total) + " items in order, " + str(len(plan)) + " to move.")
    if dryRun:
        planChanges(len(plan))

    for moveNumber, (item, newPosition) in enumerate(plan, start=1):
        if dryRun:
            print("[dry-run] Move " + str(moveNumber) + "/" + str(len(plan)) + ": would move '"
                  + str(item["title"]) + "' to " + str(newPosition))
        else:
            print("Move " + str(moveNumber) + "/" + str(len(plan)) + ": '"
                  + str(item["title"]) + "' to " + str(newPosition))
            setItemPositionInPlaylist(item, newPosition)
    return len(plan)


def replaceInTitle(playlistId, fromStr, toStr, dryRun=False):
    # Returns the titles of the videos that could not be renamed
    # (typically videos of other channels in the playlist).
    if not fromStr:
        # "abc".replace("", "x") gives "xaxbxcx", which would mangle every title.
        raise ValueError("The text to replace must not be empty")

    items = loadItemsInPlayList(playlistId)
    failures = []
    for item in items:
        newTitle = item["title"].replace(fromStr, toStr)
        # Only update the videos whose title actually changes.
        if newTitle == item["title"]:
            continue
        if dryRun:
            print("[dry-run] Would rename '" + str(item["title"]) + "' to '" + newTitle + "'")
            planChanges(1, RENAME_COST)
            continue
        try:
            modifyVideoTitle(item["resourceId"]["videoId"], newTitle)
        except Exception as e:
            if isQuotaError(e):
                raise
            # Skip this video and go on with the others.
            print("ERROR renaming '" + str(item["title"]) + "': " + str(e))
            failures.append(str(item["title"]))
    return failures


def planSync(sourcePlaylistIds, targetPlaylistId, deleteExtra=True):
    # Works out what syncing the source playlists into the target needs, without changing
    # anything. Returns (target items, items to add, items to delete) and prints the lists.
    # deleteExtra=False is the merge mode: videos are only added, nothing is deleted.
    # Load source playlists
    sourceItems = []
    for playListId in sourcePlaylistIds:
        sourceItems = sourceItems + loadItemsInPlayList(playListId)

    # Load target playlist
    targetItems = loadItemsInPlayList(targetPlaylistId)

    itemsToAdd = missingFromTarget(sourceItems, targetItems)
    itemsToDelete = []
    if deleteExtra:
        # Videos no longer in any source playlist, plus repeated entries of the same video.
        # missingFromTarget returns one entry per video, so the not-yet-selected
        # duplicates are added separately.
        itemsToDelete = missingFromTarget(targetItems, sourceItems)
        deleteIds = set(item["id"] for item in itemsToDelete)
        for item in duplicatesInPlaylist(targetItems):
            if item["id"] not in deleteIds:
                itemsToDelete.append(item)
                deleteIds.add(item["id"])

    print("to add: " + str(len(itemsToAdd)))
    for item in itemsToAdd:
        print("  + " + str(item["title"]))
    if deleteExtra:
        print("to delete: " + str(len(itemsToDelete)))
        for item in itemsToDelete:
            print("  - " + str(item["title"]))
    return targetItems, itemsToAdd, itemsToDelete


def syncedTargetItems(targetPlaylistId, targetItems, itemsToAdd, itemsToDelete):
    # What the target playlist will contain after the sync (deletions removed, additions at
    # the end), used by the dry run to show the sort that would follow.
    deleteIds = set(item["id"] for item in itemsToDelete)
    kept = [item for item in sorted(targetItems, key=lambda x: x["position"]) if item["id"] not in deleteIds]
    added = [dict(item, id="new:" + item["resourceId"]["videoId"], playlistId=targetPlaylistId)
             for item in itemsToAdd]
    return [dict(item, position=position) for position, item in enumerate(kept + added)]


def syncToTargetPlaylist(sourcePlaylistIds, targetPlaylistId, deleteExtra=True):
    # Makes the target playlist contain exactly the videos of the source playlists, once each:
    # missing videos are added, and videos that are in none of the sources (also ones added
    # to the target by hand) and repeated entries are deleted from the target.
    # With deleteExtra=False (the merge mode) the missing videos are only added: every video
    # already in the target stays.
    # Returns the titles of the videos that could not be added or deleted.
    targetItems, itemsToAdd, itemsToDelete = planSync(sourcePlaylistIds, targetPlaylistId, deleteExtra)

    failures = deleteItemsFromPlaylist(targetPlaylistId, itemsToDelete)
    failures = failures + addItemsToPlaylist(targetPlaylistId, itemsToAdd)

    # The target playlist is sorted once by the caller (the sync and merge modes in cli.py),
    # so it is not sorted here as well.
    return failures


def unavailableItems(items):
    # The playlist entries whose video cannot be watched: deleted videos, and private (or
    # otherwise hidden) videos of other channels. YouTube lists them as "Deleted video" or
    # "Private video". Your own private videos are available to you, so they are not included.
    videoIds = list(dict.fromkeys(item["resourceId"].get("videoId", "") for item in items))
    available = loadVideoTitles([videoId for videoId in videoIds if videoId])
    return [item for item in sorted(items, key=lambda x: x["position"])
            if item["resourceId"].get("videoId", "") not in available]


def cleanPlaylist(playlistId, dryRun=False):
    # Deletes the entries of unavailable videos from the playlist.
    # Returns the titles of the entries that could not be deleted.
    items = loadItemsInPlayList(playlistId)
    unavailable = unavailableItems(items)
    print(str(len(unavailable)) + " of " + str(len(items)) + " videos are unavailable (deleted or private).")
    for item in unavailable:
        print("  - " + str(item["title"]) + " (" + item["resourceId"].get("videoId", "") + ")")
    if dryRun:
        planChanges(len(unavailable))
        return []
    return deleteItemsFromPlaylist(playlistId, unavailable)
