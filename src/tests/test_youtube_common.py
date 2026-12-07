# -*- coding: UTF-8 -*-

# Tests of the playlist functions in yt_playlist_manager/youtube_common.py, run against a FakeYouTube.

import contextlib
import datetime
import io
import os
import random
import shutil
import tempfile
import unittest
from unittest import mock

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials

from helpers import FakeYouTubeTestCase
from fake_youtube import FakeYouTube
from yt_playlist_manager import youtube_common
from yt_playlist_manager.youtube_common import (getSortKeyOfVideo, planReorder, reorderPlaylist, sortPlaylist,
                            syncToTargetPlaylist, modifyVideoTitle, replaceInTitle,
                            loadItemsInPlayList, modifyVideo, replaceText, descriptionError,
                            normalizeDescription, InvalidChangesError, DESCRIPTION, editPlaylist,
                            checkPlaylistChanges, PlaylistNotFoundError)


def sortedTitles(titles):
    return sorted(titles, key=lambda t: getSortKeyOfVideo({"title": t}))


class SortKeyTest(unittest.TestCase):

    def test_case_insensitive(self):
        self.assertEqual(sortedTitles(["b", "A", "a", "B"]), ["A", "a", "B", "b"])

    def test_accented_letters_next_to_base_letter(self):
        self.assertEqual(sortedTitles(["Zebra", "Ádám", "alma", "ablak", "Ágnes", "b"]),
                         ["ablak", "Ádám", "Ágnes", "alma", "b", "Zebra"])

    def test_numbers_by_value(self):
        self.assertEqual(sortedTitles(["10 hét", "2 hét", "1 hét"]), ["1 hét", "2 hét", "10 hét"])
        self.assertEqual(sortedTitles(["Part 10", "Part 9", "Part 1"]), ["Part 1", "Part 9", "Part 10"])

    def test_same_order_every_time(self):
        titles = ["a", "A", "á", "Á"]
        self.assertEqual(sortedTitles(titles), sortedTitles(list(reversed(titles))))


class ParsePlaylistIdTest(unittest.TestCase):

    def test_accepts_ids_and_links(self):
        playlistId = "PLabcdefghijklmnopqrstuvwxyz012345"
        for text in [playlistId,
                     " " + playlistId + " ",
                     "https://www.youtube.com/playlist?list=" + playlistId,
                     "https://youtube.com/playlist?list=" + playlistId + "&si=abc123",
                     "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=" + playlistId + "&index=3",
                     "https://music.youtube.com/playlist?list=" + playlistId]:
            self.assertEqual(youtube_common.parsePlaylistId(text), playlistId, text)

    def test_rejects_other_text(self):
        for text in ["", "not a playlist", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "PL/abc"]:
            with self.assertRaises(ValueError, msg=text):
                youtube_common.parsePlaylistId(text)


class ApiRequestTest(FakeYouTubeTestCase):

    def test_requests_retry_temporary_errors_and_count_quota(self):
        class Request(object):
            def execute(self, num_retries=0):
                self.numRetries = num_retries
                return "response"
        request = Request()
        self.assertEqual(youtube_common.execute(request, youtube_common.WRITE_COST), "response")
        self.assertEqual(request.numRetries, youtube_common.API_RETRIES)
        self.assertEqual(youtube_common.quotaUsed, 50)

    def test_reading_a_long_playlist_costs_one_unit_per_50_videos(self):
        self.api.addPlaylist("PL", self.addVideos(["Video %d" % n for n in range(120)]))
        loadItemsInPlayList("PL")
        self.assertEqual(youtube_common.quotaUsed, 3)

    def test_dry_run_counts_the_quota_of_the_changes(self):
        self.api.addPlaylist("PL", self.addVideos(["c", "b", "a"]))
        sortPlaylist("PL", reverse=False, dryRun=True)
        self.assertEqual(youtube_common.quotaPlanned, 2 * 50)
        self.assertEqual(self.api.calls, [])


class CleanTest(FakeYouTubeTestCase):

    def test_removes_only_unavailable_videos(self):
        a, b = self.addVideos(["a", "b"])
        # "gone" and "hidden" are not returned by videos.list: deleted, or private videos of others.
        self.api.addPlaylist("PL", [a, "gone0000001", b, "hidden00001", "gone0000001"])
        failures = youtube_common.cleanPlaylist("PL")
        self.assertEqual(failures, [])
        self.assertEqual(self.api.videoIdsIn("PL"), [a, b])
        self.assertEqual(self.api.countCalls("delete"), 3)
        self.assertIn("3 of 5 videos are unavailable", self.output.getvalue())

    def test_dry_run_lists_them_and_changes_nothing(self):
        a = self.addVideos(["a"])[0]
        self.api.addPlaylist("PL", [a, "gone0000001"])
        youtube_common.cleanPlaylist("PL", dryRun=True)
        self.assertEqual(self.api.calls, [])
        self.assertIn("  - Deleted video (gone0000001)", self.output.getvalue())
        self.assertEqual(youtube_common.quotaPlanned, 50)

    def test_playlist_without_unavailable_videos_is_left_alone(self):
        self.api.addPlaylist("PL", self.addVideos(["a", "b"]))
        youtube_common.cleanPlaylist("PL")
        self.assertEqual(self.api.calls, [])
        self.assertIn("0 of 2 videos are unavailable", self.output.getvalue())


class ReorderTest(FakeYouTubeTestCase):

    def makePlaylist(self, count):
        videoIds = self.addVideos(["Video %d" % n for n in range(count)])
        self.api.addPlaylist("PL", videoIds)
        return loadItemsInPlayList("PL")

    def test_random_orders_end_up_correct(self):
        random.seed(1)
        for _ in range(100):
            self.api = FakeYouTube()
            youtube_common.youtube = self.api
            items = self.makePlaylist(random.randint(1, 25))
            target = items[:]
            random.shuffle(target)
            reorderPlaylist(items, target)
            self.assertEqual(self.api.itemIdsIn("PL"), [i["id"] for i in target])

    def test_already_in_order_sends_nothing(self):
        items = self.makePlaylist(10)
        self.assertEqual(reorderPlaylist(items, items), 0)
        self.assertEqual(self.api.calls, [])
        self.assertIn("Already in order (10 items).", self.output.getvalue())

    def test_one_item_from_the_end_to_the_front_is_one_move(self):
        items = self.makePlaylist(500)
        self.assertEqual(reorderPlaylist(items, [items[-1]] + items[:-1]), 1)
        self.assertEqual(self.api.countCalls("update"), 1)
        self.assertIn("499 of 500 items in order, 1 to move.", self.output.getvalue())

    def test_dry_run_sends_nothing(self):
        items = self.makePlaylist(5)
        self.assertEqual(reorderPlaylist(items, list(reversed(items)), dryRun=True), 4)
        self.assertEqual(self.api.calls, [])
        self.assertEqual(self.api.itemIdsIn("PL"), [i["id"] for i in items])

    def test_plan_moves_each_item_at_most_once(self):
        random.seed(2)
        items = self.makePlaylist(40)
        target = items[:]
        random.shuffle(target)
        movedIds = [item["id"] for (item, position) in planReorder(items, target)]
        self.assertEqual(len(movedIds), len(set(movedIds)))


class SortPlaylistTest(FakeYouTubeTestCase):

    def test_sorts_a_multi_page_playlist(self):
        # 120 items = 3 pages of 50, so paging is exercised too.
        random.seed(3)
        titles = ["Video %03d" % n for n in range(120)]
        random.shuffle(titles)
        self.api.addPlaylist("PL", self.addVideos(titles))
        sortPlaylist("PL", reverse=False)
        self.assertEqual(self.titlesIn("PL"), sortedTitles(titles))

    def test_reverse(self):
        titles = ["b", "c", "a"]
        self.api.addPlaylist("PL", self.addVideos(titles))
        sortPlaylist("PL", reverse=True)
        self.assertEqual(self.titlesIn("PL"), ["c", "b", "a"])

    def test_sorting_again_sends_nothing(self):
        self.api.addPlaylist("PL", self.addVideos(["c", "a", "b"]))
        sortPlaylist("PL", reverse=False)
        callsAfterFirstSort = len(self.api.calls)
        sortPlaylist("PL", reverse=False)
        self.assertEqual(len(self.api.calls), callsAfterFirstSort)

    def test_one_new_item_in_a_sorted_playlist_is_one_move(self):
        titles = ["Video %03d" % n for n in range(1, 200)]
        videoIds = self.addVideos(titles)
        newVideo = self.addVideos(["Video 000"], prefix="new")[0]
        self.api.addPlaylist("PL", videoIds + [newVideo])
        sortPlaylist("PL", reverse=False)
        self.assertEqual(self.api.countCalls("update"), 1)
        self.assertEqual(self.titlesIn("PL")[0], "Video 000")


class SyncTest(FakeYouTubeTestCase):

    def test_adds_missing_once_and_removes_stale_and_duplicates(self):
        a, b, c, x = self.addVideos(["a", "b", "c", "x"])
        self.api.addPlaylist("S1", [a, b])
        self.api.addPlaylist("S2", [b, c])              # b is in both sources
        self.api.addPlaylist("T", [a, a, x])            # a twice, x not in any source
        syncToTargetPlaylist(["S1", "S2", "S1"], "T")  # S1 listed twice
        self.assertEqual(sorted(self.api.videoIdsIn("T")), sorted([a, b, c]))
        self.assertEqual(self.api.countCalls("insert"), 2)
        self.assertEqual(self.api.countCalls("delete"), 2)

    def test_second_sync_changes_nothing(self):
        a, b = self.addVideos(["a", "b"])
        self.api.addPlaylist("S1", [a, b])
        self.api.addPlaylist("T", [])
        syncToTargetPlaylist(["S1"], "T")
        callsAfterFirstSync = len(self.api.calls)
        syncToTargetPlaylist(["S1"], "T")
        self.assertEqual(len(self.api.calls), callsAfterFirstSync)


class RenameTest(FakeYouTubeTestCase):

    def test_rename_keeps_description_and_tags(self):
        self.api.addVideo("abcdefghijk", "Old", description="Long description", tags=["x", "y"])
        modifyVideoTitle("abcdefghijk", "New")
        snippet = self.api.videoSnippets["abcdefghijk"]
        self.assertEqual(snippet["title"], "New")
        self.assertEqual(snippet["description"], "Long description")
        self.assertEqual(snippet["tags"], ["x", "y"])
        self.assertEqual(snippet["categoryId"], "22")

    def test_rename_keeps_languages(self):
        self.api.addVideo("abcdefghijk", "Old")
        self.api.videoSnippets["abcdefghijk"].update(defaultLanguage="hu", defaultAudioLanguage="hu")
        modifyVideoTitle("abcdefghijk", "New")
        snippet = self.api.videoSnippets["abcdefghijk"]
        self.assertEqual(snippet["defaultLanguage"], "hu")
        self.assertEqual(snippet["defaultAudioLanguage"], "hu")

    def test_rename_of_missing_video_fails_clearly(self):
        with self.assertRaises(ValueError):
            modifyVideoTitle("nosuchvideo", "New")

    def test_replace_in_title_only_touches_changed_videos(self):
        self.api.addPlaylist("PL", self.addVideos(["clip.mp4", "other", "x.mp4"]))
        replaceInTitle("PL", ".mp4", "")
        self.assertEqual(sorted(self.titlesIn("PL")), ["clip", "other", "x"])
        self.assertEqual(self.api.countCalls("videoUpdate"), 2)

    def test_replace_in_title_skips_videos_it_cannot_rename(self):
        mine, foreign, mine2 = self.addVideos(["mine.mp4", "foreign.mp4", "mine2.mp4"])
        self.api.addPlaylist("PL", [mine, foreign, mine2])
        self.api.failRenameFor.add(foreign)
        failures = replaceInTitle("PL", ".mp4", "")
        self.assertEqual(failures, ["foreign.mp4"])
        self.assertEqual(self.titlesIn("PL"), ["mine", "foreign.mp4", "mine2"])

    def test_replace_in_title_stops_when_the_quota_is_used_up(self):
        self.api.addPlaylist("PL", self.addVideos(["a.mp4", "b.mp4"]))
        self.api.writesLeft = 0
        with self.assertRaises(Exception) as raised:
            replaceInTitle("PL", ".mp4", "")
        self.assertIn("quotaExceeded", str(raised.exception))

    def test_replace_in_title_rejects_empty_search_text(self):
        self.api.addPlaylist("PL", self.addVideos(["Video 1"]))
        with self.assertRaises(ValueError):
            replaceInTitle("PL", "", "x")
        self.assertEqual(self.titlesIn("PL"), ["Video 1"])

    def test_replace_in_title_dry_run_sends_nothing(self):
        self.api.addPlaylist("PL", self.addVideos(["clip.mp4"]))
        replaceInTitle("PL", ".mp4", "", dryRun=True)
        self.assertEqual(self.api.calls, [])

    def test_replace_in_title_refuses_too_long_titles_before_changing_anything(self):
        self.api.addPlaylist("PL", self.addVideos(["short x", "x" * 60]))
        with self.assertRaises(InvalidChangesError) as raised:
            replaceInTitle("PL", "x", "xx")
        self.assertEqual(len(raised.exception.errors), 1)
        self.assertIn("the new title is longer than 100 characters", raised.exception.errors[0])
        self.assertEqual(self.api.calls, [], "the short title must not be renamed either")

    def test_replace_in_title_refuses_empty_titles_and_angle_brackets(self):
        self.api.addPlaylist("PL", self.addVideos(["draft", "a draft"]))
        with self.assertRaises(InvalidChangesError) as raised:
            replaceInTitle("PL", "draft", "")
        self.assertIn("'draft': the new title is empty", raised.exception.errors)
        with self.assertRaises(InvalidChangesError):
            replaceInTitle("PL", "draft", "<b>")
        self.assertEqual(self.api.calls, [])

    def test_replace_warns_when_a_second_run_would_change_the_videos_again(self):
        self.api.addPlaylist("PL", self.addVideos(["Trip 2025"]))
        replaceInTitle("PL", "2025", "2025/2026", dryRun=True)
        self.assertIn("after two runs, '2025' becomes '2025/2026/2026'", self.output.getvalue())
        self.output.truncate(0)
        replaceInTitle("PL", "2025", "2026", dryRun=True)
        self.assertNotIn("WARNING", self.output.getvalue())


class DescriptionTest(FakeYouTubeTestCase):

    def addVideo(self, videoId, title, description, **options):
        self.api.addVideo(videoId, title, description=description, **options)
        return videoId

    def test_change_description_keeps_title_tags_and_category(self):
        self.addVideo("abcdefghijk", "Title", "Old text", tags=["x"])
        modifyVideo("abcdefghijk", description="New text")
        snippet = self.api.videoSnippets["abcdefghijk"]
        self.assertEqual(snippet["description"], "New text")
        self.assertEqual(snippet["title"], "Title")
        self.assertEqual(snippet["tags"], ["x"])
        self.assertEqual(snippet["categoryId"], "22")

    def test_title_and_description_are_one_update(self):
        self.addVideo("abcdefghijk", "Old", "Old text")
        modifyVideo("abcdefghijk", title="New", description="New text")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)
        self.assertEqual(youtube_common.quotaUsed, 51)
        snippet = self.api.videoSnippets["abcdefghijk"]
        self.assertEqual((snippet["title"], snippet["description"]), ("New", "New text"))

    def test_description_limits(self):
        self.assertIsNone(descriptionError("é" * 2500))           # 5,000 bytes
        self.assertIn("longer than 5,000 bytes", descriptionError("é" * 2501))
        self.assertIn("'<' or '>'", descriptionError("a <b> c"))
        self.assertIsNone(descriptionError(""))

    def test_normalize_description(self):
        self.assertEqual(normalizeDescription("  a\r\nb\rc \n\n"), "a\nb\nc")

    def test_replace_in_descriptions(self):
        a = self.addVideo("aaaaaaaaaaa", "A 2025", "Filmed in 2025.\nMore in 2025.")
        b = self.addVideo("bbbbbbbbbbb", "B", "Nothing to change")
        self.api.addPlaylist("PL", [a, b, a])    # a twice: changed once
        self.assertEqual(replaceText("PL", "2025", "2026", field=DESCRIPTION), [])
        self.assertEqual(self.api.videoSnippets[a]["description"], "Filmed in 2026.\nMore in 2026.")
        self.assertEqual(self.api.videoSnippets[a]["title"], "A 2025", "the title must not change")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)
        # Read the playlist (1) and the descriptions (1), then read and update one video (51).
        self.assertEqual(youtube_common.quotaUsed, 53)

    def test_replace_in_descriptions_dry_run(self):
        a = self.addVideo("aaaaaaaaaaa", "A", "x" * 50 + " Filmed in 2025 in Rome, 2025 " + "y" * 50)
        self.api.addPlaylist("PL", [a])
        replaceText("PL", "2025", "2026", field=DESCRIPTION, dryRun=True)
        self.assertEqual(self.api.calls, [])
        self.assertEqual(youtube_common.quotaPlanned, 51)
        output = self.output.getvalue()
        self.assertIn("[dry-run] Would change the description of 'A' in 2 place(s): '...", output)
        self.assertIn("Filmed in 2025 in Rome, 2025", output)
        self.assertIn("Filmed in 2026 in Rome, 2026", output)

    def test_replace_in_descriptions_skips_foreign_and_unavailable_videos(self):
        mine = self.addVideo("mine0000001", "Mine", "Old link")
        foreign = self.addVideo("foreign0001", "Foreign", "Old link")
        self.api.addPlaylist("PL", [mine, foreign, "gone0000001"])
        self.api.failRenameFor.add(foreign)
        self.assertEqual(replaceText("PL", "Old", "New", field=DESCRIPTION), ["Foreign"])
        self.assertEqual(self.api.videoSnippets[mine]["description"], "New link")

    def test_replace_in_descriptions_refuses_invalid_results_before_changing_anything(self):
        a = self.addVideo("aaaaaaaaaaa", "A", "link")
        b = self.addVideo("bbbbbbbbbbb", "B", "x" * 4990 + " link")
        self.api.addPlaylist("PL", [a, b])
        with self.assertRaises(InvalidChangesError) as raised:
            replaceText("PL", "link", "a longer link", field=DESCRIPTION)
        self.assertEqual(raised.exception.errors,
                         ["'B': the new description is longer than 5,000 bytes (about 5,000 characters;"
                          " accented letters and emoji count as 2-4)"])
        with self.assertRaises(InvalidChangesError):
            replaceText("PL", "link", "<a>", field=DESCRIPTION)
        self.assertEqual(self.api.calls, [])

    def test_replace_that_only_changes_spaces_at_the_end_is_no_change(self):
        a = self.addVideo("aaaaaaaaaaa", "A", "Text")
        self.api.addPlaylist("PL", [a])
        replaceText("PL", "Text", "Text  \n", field=DESCRIPTION)
        self.assertEqual(self.api.calls, [])


class EditPlaylistTest(FakeYouTubeTestCase):

    def setUp(self):
        FakeYouTubeTestCase.setUp(self)
        self.api.addPlaylist("PL", [], title="Italy", description="Our trip\nin 2025")
        self.api.playlistSnippets["PL"]["defaultLanguage"] = "hu"

    def snippet(self):
        return self.api.playlistSnippets["PL"]

    def test_new_title_keeps_description_and_language(self):
        self.assertTrue(editPlaylist("PL", title="Italy 2025"))
        self.assertEqual(self.snippet()["title"], "Italy 2025")
        self.assertEqual(self.snippet()["description"], "Our trip\nin 2025")
        self.assertEqual(self.snippet()["defaultLanguage"], "hu")
        self.assertEqual(self.api.countCalls("playlistUpdate"), 1)
        self.assertEqual(youtube_common.quotaUsed, 51)

    def test_new_description_keeps_title(self):
        self.assertTrue(editPlaylist("PL", description="New text"))
        self.assertEqual((self.snippet()["title"], self.snippet()["description"]), ("Italy", "New text"))

    def test_title_and_description_are_one_update(self):
        self.assertTrue(editPlaylist("PL", title="New", description="New text"))
        self.assertEqual((self.snippet()["title"], self.snippet()["description"]), ("New", "New text"))
        self.assertEqual(self.api.countCalls("playlistUpdate"), 1)

    def test_empty_description_clears_it(self):
        self.assertTrue(editPlaylist("PL", description=""))
        self.assertEqual(self.snippet()["description"], "")
        self.assertIn("Clearing the playlist description", self.output.getvalue())

    def test_same_title_and_description_send_nothing(self):
        self.assertTrue(editPlaylist("PL", title="Italy", description="Our trip\nin 2025"))
        self.assertEqual(self.api.calls, [])
        self.assertIn("nothing to change", self.output.getvalue())

    def test_dry_run_shows_the_change_and_sends_nothing(self):
        self.assertTrue(editPlaylist("PL", title="Italy 2025", description="Line 1\nLine 2", dryRun=True))
        self.assertEqual(self.api.calls, [])
        self.assertEqual(youtube_common.quotaPlanned, 50)
        output = self.output.getvalue()
        self.assertIn("[dry-run] Would rename the playlist to 'Italy 2025'", output)
        self.assertIn("[dry-run] Would change the playlist description to:\n  | Line 1\n  | Line 2", output)

    def test_playlist_that_is_not_found(self):
        with self.assertRaises(PlaylistNotFoundError):
            editPlaylist("PLnone", title="x")

    def test_playlist_of_another_channel_is_reported(self):
        self.api.failPlaylistUpdateFor.add("PL")
        self.assertFalse(editPlaylist("PL", title="Mine now"))
        self.assertEqual(self.snippet()["title"], "Italy")
        self.assertIn("ERROR changing playlist PL", self.output.getvalue())

    def test_quota_error_is_raised(self):
        self.api.writesLeft = 0
        with self.assertRaises(Exception) as raised:
            editPlaylist("PL", title="New")
        self.assertIn("quotaExceeded", str(raised.exception))

    def test_check_playlist_changes(self):
        self.assertEqual(checkPlaylistChanges("  Title ", " a\r\nb \r\n"), ("Title", "a\nb"))
        self.assertEqual(checkPlaylistChanges(None, None), (None, None))
        self.assertEqual(checkPlaylistChanges("x" * 150, ""), ("x" * 150, ""))
        for title, description, expected in [("x" * 151, None, "title is longer than 150 characters"),
                                             (" ", None, "title is empty"),
                                             ("a <b>", None, "title must not contain '<' or '>'"),
                                             (None, "é" * 2501, "description is longer than 5,000 bytes"),
                                             (None, "<b>", "description must not contain")]:
            with self.assertRaises(InvalidChangesError, msg=expected) as raised:
                checkPlaylistChanges(title, description)
            self.assertIn(expected, raised.exception.errors[0])


def utcNow():
    # google-auth keeps the expiry as a naive UTC time (datetime.utcnow() is deprecated).
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def makeCredentials(expired=False):
    # Real google-auth credentials (nothing is sent to Google in these tests).
    expiry = utcNow() + datetime.timedelta(hours=-1 if expired else 1)
    return Credentials(token="access-token", refresh_token="refresh-token",
                       token_uri="https://oauth2.googleapis.com/token",
                       client_id="client-id", client_secret="client-secret",
                       scopes=youtube_common.SCOPES, expiry=expiry)


class AuthenticateTest(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.tokenFile = os.path.join(self.folder, "youtube-token.json")
        self.patches = [mock.patch.object(youtube_common, "TOKEN_FILE", self.tokenFile),
                        mock.patch.object(youtube_common, "build")]
        for patch in self.patches:
            patch.start()
        self.output = io.StringIO()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        shutil.rmtree(self.folder)

    def saveToken(self, credentials):
        with open(self.tokenFile, "w", encoding="utf-8") as f:
            f.write(credentials.to_json())

    def authenticate(self, refreshError=None):
        # Runs authenticate(); a new sign-in is faked. Returns the mocks of the sign-in and refresh.
        def refresh(credentials, request):
            if refreshError:
                raise refreshError
            credentials.token = "renewed-token"
            credentials.expiry = utcNow() + datetime.timedelta(hours=1)
        with mock.patch.object(youtube_common, "signIn", return_value=makeCredentials()) as signIn, \
                mock.patch.object(Credentials, "refresh", autospec=True, side_effect=refresh) as refreshMock, \
                contextlib.redirect_stdout(self.output):
            youtube_common.authenticate()
        return signIn, refreshMock

    def test_valid_saved_sign_in_is_used(self):
        self.saveToken(makeCredentials())
        signIn, refresh = self.authenticate()
        signIn.assert_not_called()
        refresh.assert_not_called()

    def test_expired_access_token_is_renewed_and_saved(self):
        self.saveToken(makeCredentials(expired=True))
        signIn, refresh = self.authenticate()
        signIn.assert_not_called()
        refresh.assert_called_once()
        with open(self.tokenFile, encoding="utf-8") as f:
            self.assertIn("renewed-token", f.read())

    def test_revoked_sign_in_signs_in_again(self):
        self.saveToken(makeCredentials(expired=True))
        signIn, refresh = self.authenticate(refreshError=RefreshError("invalid_grant"))
        signIn.assert_called_once()
        self.assertIn("expired or was revoked", self.output.getvalue())

    def test_no_saved_sign_in_signs_in_and_saves_it(self):
        signIn, refresh = self.authenticate()
        signIn.assert_called_once()
        self.assertTrue(os.path.exists(self.tokenFile))
        saved = Credentials.from_authorized_user_file(self.tokenFile, youtube_common.SCOPES)
        self.assertEqual(saved.refresh_token, "refresh-token")

    def test_unreadable_token_file_signs_in_again(self):
        with open(self.tokenFile, "w", encoding="utf-8") as f:
            f.write('{"not": "a token"}')
        signIn, refresh = self.authenticate()
        signIn.assert_called_once()
        self.assertIn("cannot be used", self.output.getvalue())

    def test_missing_client_secret_explains_and_exits(self):
        with mock.patch.object(youtube_common, "CLIENT_SECRETS_FILE", os.path.join(self.folder, "none.json")), \
                contextlib.redirect_stdout(self.output):
            with self.assertRaises(SystemExit) as raised:
                youtube_common.signIn()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("none.json is missing", self.output.getvalue())

    def test_sign_in_creates_the_credentials_folder(self):
        newFolderToken = os.path.join(self.folder, "new", "folder", "youtube-token.json")
        with mock.patch.object(youtube_common, "TOKEN_FILE", newFolderToken):
            self.authenticate()
        self.assertTrue(os.path.exists(newFolderToken))


class ConfigDirTest(unittest.TestCase):

    def setUp(self):
        # An empty stand-in for the old src folder, so a real client_secret.json there does not count.
        self.legacyFolder = tempfile.mkdtemp()
        self.patch = mock.patch.object(youtube_common, "LEGACY_CONFIG_DIR", self.legacyFolder)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.legacyFolder)

    def test_environment_variable_wins(self):
        folder = youtube_common.findConfigDir({"YT_PLAYLIST_MANAGER_HOME": self.legacyFolder + "/mine",
                                               "APPDATA": "C:/AppData"}, "nt")
        self.assertEqual(folder, os.path.abspath(self.legacyFolder + "/mine"))

    def test_windows_uses_appdata(self):
        folder = youtube_common.findConfigDir({"APPDATA": "C:/Users/me/AppData/Roaming"}, "nt")
        self.assertEqual(folder, os.path.join("C:/Users/me/AppData/Roaming", "yt-playlist-manager"))

    def test_macos_and_linux_use_xdg_config_home_or_dot_config(self):
        self.assertEqual(youtube_common.findConfigDir({"XDG_CONFIG_HOME": "/xdg"}, "posix"),
                         os.path.join("/xdg", "yt-playlist-manager"))
        self.assertEqual(youtube_common.findConfigDir({}, "posix"),
                         os.path.join(os.path.expanduser("~"), ".config", "yt-playlist-manager"))

    def test_old_src_folder_is_kept_when_the_credentials_are_there(self):
        with open(os.path.join(self.legacyFolder, "client_secret.json"), "w") as f:
            f.write("{}")
        self.assertEqual(youtube_common.findConfigDir({"APPDATA": "C:/AppData"}, "nt"), self.legacyFolder)


if __name__ == "__main__":
    unittest.main()
