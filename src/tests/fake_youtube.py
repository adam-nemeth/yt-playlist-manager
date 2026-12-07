# -*- coding: UTF-8 -*-

# An in-memory stand-in for the YouTube Data API client, used by the tests.
# It behaves like the real API where the scripts depend on it:
#   - playlistItems.list returns pages of at most maxResults items with nextPageToken
#   - playlistItems.update with a new position moves the item and shifts the others
#   - playlistItems.insert appends to the end of the playlist
#   - videos.update and playlists.update with part="snippet" REPLACE the whole snippet (fields
#     not sent are cleared)
# Every write call is recorded in .calls, so tests can count API usage.

import copy

import httplib2
from googleapiclient.errors import HttpError


def quotaExceededError():
    content = b'{"error": {"code": 403, "message": "quotaExceeded", "errors": [{"reason": "quotaExceeded"}]}}'
    return HttpError(httplib2.Response({"status": 403}), content)


class FakeRequest(object):
    def __init__(self, action):
        self.action = action

    def execute(self, num_retries=0):
        # The real client retries temporary errors num_retries times; the fake never has them.
        self.numRetries = num_retries
        return self.action()


class FakeApiError(Exception):
    pass


class FakeYouTube(object):
    def __init__(self):
        self.videoSnippets = {}   # videoId -> snippet dict
        self.playlistEntries = {}  # playlistId -> list of [playlistItemId, videoId]
        self.playlistSnippets = {}  # playlistId -> snippet (title, description, ...) of the playlist
        self.calls = []           # ("insert" | "update" | "delete" | "videoUpdate" | "playlistUpdate", details)
        self.nextItemNumber = 1
        self.failInsertFor = set()   # videoIds whose insert should fail
        self.failRenameFor = set()   # videoIds whose rename should fail
        self.failDeleteFor = set()   # playlistItemIds whose delete should fail
        self.failPlaylistUpdateFor = set()   # playlistIds whose update should fail (e.g. not yours)
        self.writesLeft = None       # a number: write calls allowed before quotaExceeded

    def _useQuota(self):
        if self.writesLeft is not None:
            if self.writesLeft <= 0:
                raise quotaExceededError()
            self.writesLeft -= 1

    # ---- setup helpers

    def addVideo(self, videoId, title, description="", tags=None, categoryId="22"):
        snippet = {"title": title, "description": description, "categoryId": categoryId,
                   "channelId": "UCfake", "publishedAt": "2020-01-01T00:00:00Z"}
        if tags is not None:
            snippet["tags"] = tags
        self.videoSnippets[videoId] = snippet

    def addPlaylist(self, playlistId, videoIds, title=None, description=""):
        self.playlistSnippets[playlistId] = {"title": playlistId if title is None else title,
                                             "description": description, "channelId": "UCfake",
                                             "publishedAt": "2020-01-01T00:00:00Z"}
        self.playlistEntries[playlistId] = []
        for videoId in videoIds:
            self._appendItem(playlistId, videoId)

    def videoIdsIn(self, playlistId):
        return [videoId for (itemId, videoId) in self.playlistEntries[playlistId]]

    def itemIdsIn(self, playlistId):
        return [itemId for (itemId, videoId) in self.playlistEntries[playlistId]]

    def countCalls(self, kind):
        return sum(1 for (k, d) in self.calls if k == kind)

    def _appendItem(self, playlistId, videoId):
        itemId = "ITEM%04d" % self.nextItemNumber
        self.nextItemNumber += 1
        self.playlistEntries[playlistId].append([itemId, videoId])
        return itemId

    def _itemResource(self, playlistId, position):
        itemId, videoId = self.playlistEntries[playlistId][position]
        title = self.videoSnippets[videoId]["title"] if videoId in self.videoSnippets else "Deleted video"
        return {"id": itemId,
                "snippet": {"title": title, "position": position, "playlistId": playlistId,
                            "resourceId": {"kind": "youtube#video", "videoId": videoId}}}

    # ---- API surface

    def playlistItems(self):
        return _PlaylistItems(self)

    def videos(self):
        return _Videos(self)

    def playlists(self):
        return _Playlists(self)


class _Playlists(object):
    # Like the real API: playlists.update with part="snippet" REPLACES the whole snippet (fields
    # not sent are cleared), and the title is required.
    def __init__(self, api):
        self.api = api

    def list(self, part, id=None, mine=None, maxResults=5, pageToken=None):
        def action():
            ids = id.split(",") if id else list(self.api.playlistSnippets)
            return {"items": [{"id": playlistId, "snippet": copy.deepcopy(self.api.playlistSnippets[playlistId]),
                               "contentDetails": {"itemCount": len(self.api.playlistEntries[playlistId])}}
                              for playlistId in ids if playlistId in self.api.playlistSnippets]}
        return FakeRequest(action)

    def update(self, part, body):
        def action():
            self.api._useQuota()
            playlistId = body["id"]
            if playlistId in self.api.failPlaylistUpdateFor:
                raise FakeApiError("forbidden: " + playlistId)
            if not body["snippet"].get("title"):
                raise FakeApiError("playlistTitleRequired")
            old = self.api.playlistSnippets[playlistId]
            new = dict((k, old[k]) for k in ("channelId", "publishedAt") if k in old)
            new.update(copy.deepcopy(body["snippet"]))
            self.api.playlistSnippets[playlistId] = new
            self.api.calls.append(("playlistUpdate", (playlistId, new["title"])))
            return {"id": playlistId, "snippet": new}
        return FakeRequest(action)


class _PlaylistItems(object):
    def __init__(self, api):
        self.api = api

    def list(self, part, playlistId, maxResults=5, pageToken=None):
        def action():
            if playlistId not in self.api.playlistEntries:
                raise FakeApiError("playlistNotFound: " + playlistId)
            start = int(pageToken) if pageToken else 0
            items = self.api.playlistEntries[playlistId]
            response = {"items": [self.api._itemResource(playlistId, p)
                                  for p in range(start, min(start + maxResults, len(items)))]}
            if start + maxResults < len(items):
                response["nextPageToken"] = str(start + maxResults)
            return response
        return FakeRequest(action)

    def insert(self, part, body):
        def action():
            self.api._useQuota()
            snippet = body["snippet"]
            playlistId = snippet["playlistId"]
            videoId = snippet["resourceId"]["videoId"]
            if videoId in self.api.failInsertFor or videoId not in self.api.videoSnippets:
                raise FakeApiError("videoNotFound: " + videoId)
            self.api.calls.append(("insert", (playlistId, videoId)))
            self.api._appendItem(playlistId, videoId)
            return self.api._itemResource(playlistId, len(self.api.playlistEntries[playlistId]) - 1)
        return FakeRequest(action)

    def update(self, part, body):
        def action():
            self.api._useQuota()
            snippet = body["snippet"]
            playlistId = snippet["playlistId"]
            items = self.api.playlistEntries[playlistId]
            current = [i for i, (itemId, v) in enumerate(items) if itemId == body["id"]][0]
            entry = items.pop(current)
            items.insert(snippet["position"], entry)
            self.api.calls.append(("update", (body["id"], snippet["position"])))
            return self.api._itemResource(playlistId, snippet["position"])
        return FakeRequest(action)

    def delete(self, id):
        def action():
            self.api._useQuota()
            if id in self.api.failDeleteFor:
                raise FakeApiError("forbidden: " + id)
            for items in self.api.playlistEntries.values():
                for entry in items:
                    if entry[0] == id:
                        items.remove(entry)
                        self.api.calls.append(("delete", id))
                        return {}
            raise FakeApiError("playlistItemNotFound: " + id)
        return FakeRequest(action)


class _Videos(object):
    def __init__(self, api):
        self.api = api

    def list(self, part, id, maxResults=None):
        def action():
            ids = id.split(",")
            return {"items": [{"id": videoId, "snippet": copy.deepcopy(self.api.videoSnippets[videoId])}
                              for videoId in ids if videoId in self.api.videoSnippets]}
        return FakeRequest(action)

    def update(self, part, body):
        def action():
            self.api._useQuota()
            videoId = body["id"]
            if videoId in self.api.failRenameFor:
                raise FakeApiError("forbidden: " + videoId)
            old = self.api.videoSnippets[videoId]
            # Like the real API: the sent snippet replaces the old one; read-only fields stay.
            new = dict((k, old[k]) for k in ("channelId", "publishedAt") if k in old)
            new.update(copy.deepcopy(body["snippet"]))
            self.api.videoSnippets[videoId] = new
            self.api.calls.append(("videoUpdate", (videoId, new["title"])))
            return {"id": videoId, "snippet": new}
        return FakeRequest(action)
