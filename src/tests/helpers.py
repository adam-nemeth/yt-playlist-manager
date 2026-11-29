# -*- coding: UTF-8 -*-

# Shared test setup: makes the yt_playlist_manager package in src importable and connects it to a FakeYouTube.

import contextlib
import io
import os
import sys
import unittest

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from unittest import mock  # noqa: E402

from yt_playlist_manager import youtube_common, playlist_csv  # noqa: E402
from fake_youtube import FakeYouTube  # noqa: E402


# The separator the tests' "Excel" uses, so the CSV files do not depend on this computer's
# region settings.
TEST_EXCEL_DELIMITER = ";"


class FakeYouTubeTestCase(unittest.TestCase):
    # Every test gets a fresh FakeYouTube; the scripts' printing is captured in self.output.

    def setUp(self):
        self.api = FakeYouTube()
        self.previousClient = youtube_common.youtube
        youtube_common.youtube = self.api
        youtube_common.quotaUsed = 0
        youtube_common.quotaPlanned = 0
        self.excelDelimiter =mock.patch.object(playlist_csv, "excelDelimiter", return_value=TEST_EXCEL_DELIMITER)
        self.excelDelimiter.start()
        self.output = io.StringIO()
        self.redirect = contextlib.redirect_stdout(self.output)
        self.redirect.__enter__()

    def tearDown(self):
        self.redirect.__exit__(None, None, None)
        self.excelDelimiter.stop()
        youtube_common.youtube = self.previousClient

    def addVideos(self, titles, prefix="vid"):
        # Creates videos with 11 character IDs (like real ones) and returns their IDs.
        videoIds = []
        for number, title in enumerate(titles):
            videoId = (prefix + "%08d" % number)[:11].ljust(11, "x")
            self.api.addVideo(videoId, title)
            videoIds.append(videoId)
        return videoIds

    def titlesIn(self, playlistId):
        return [self.api.videoSnippets[v]["title"] for v in self.api.videoIdsIn(playlistId)]
