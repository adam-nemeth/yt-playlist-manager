# -*- coding: UTF-8 -*-

# End-to-end tests of the command line (yt_playlist_manager/cli.py and the src/PlaylistManager.py launcher), run against a FakeYouTube
# (the sign-in is skipped, everything else runs as with a real YouTube account).

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import httplib2
from googleapiclient.errors import HttpError
from google.auth.exceptions import RefreshError

from helpers import FakeYouTubeTestCase
from yt_playlist_manager import youtube_common
from yt_playlist_manager import cli as PlaylistManager


class PlaylistManagerTest(FakeYouTubeTestCase):

    def setUp(self):
        FakeYouTubeTestCase.setUp(self)
        self.folder = tempfile.mkdtemp()
        self.signIn = mock.patch.object(youtube_common, "authenticate")
        self.authenticate = self.signIn.start()

    def tearDown(self):
        self.signIn.stop()
        shutil.rmtree(self.folder)
        FakeYouTubeTestCase.tearDown(self)

    def runCommand(self, *arguments):
        # Runs PlaylistManager.py with the given arguments; returns the exit code.
        with mock.patch.object(sys, "argv", ["PlaylistManager.py"] + list(arguments)):
            try:
                PlaylistManager.main()
            except SystemExit as e:
                return e.code
        return 0

    def test_sort(self):
        self.api.addPlaylist("PL", self.addVideos(["b", "c", "a"]))
        self.assertEqual(self.runCommand("sort", "PL"), 0)
        self.assertEqual(self.titlesIn("PL"), ["a", "b", "c"])
        self.assertIn("END", self.output.getvalue())

    def test_sort_reverse_several_playlists(self):
        self.api.addPlaylist("P1", self.addVideos(["b", "a"], prefix="one"))
        self.api.addPlaylist("P2", self.addVideos(["y", "z"], prefix="two"))
        self.assertEqual(self.runCommand("sort", "P1", "P2", "--reverse"), 0)
        self.assertEqual(self.titlesIn("P1"), ["b", "a"])
        self.assertEqual(self.titlesIn("P2"), ["z", "y"])

    def test_sync(self):
        a, b, c = self.addVideos(["a", "b", "c"])
        self.api.addPlaylist("NEW", [c, a])
        self.api.addPlaylist("OLD", [b])
        self.api.addPlaylist("T", [])
        code = self.runCommand("sync", "--target", "T", "--sources", "NEW", "OLD",
                               "--sort-first", "NEW", "--reverse")
        self.assertEqual(code, 0)
        self.assertEqual(self.titlesIn("NEW"), ["a", "c"])
        self.assertEqual(self.titlesIn("T"), ["c", "b", "a"])

    def test_sort_dry_run_changes_nothing(self):
        self.api.addPlaylist("PL", self.addVideos(["b", "c", "a"]))
        self.assertEqual(self.runCommand("sort", "PL", "--dry-run"), 0)
        self.assertEqual(self.titlesIn("PL"), ["b", "c", "a"])
        self.assertEqual(self.api.calls, [])
        self.assertIn("[dry-run] Move 1/1: would move 'a' to 0", self.output.getvalue())

    def test_sync_dry_run_shows_everything_and_changes_nothing(self):
        a, b, c, x = self.addVideos(["a", "b", "c", "x"])
        self.api.addPlaylist("NEW", [c, a])
        self.api.addPlaylist("OLD", [b])
        self.api.addPlaylist("T", [x, a])
        code = self.runCommand("sync", "--target", "T", "--sources", "NEW", "OLD",
                               "--sort-first", "NEW", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.api.calls, [])
        self.assertEqual(self.titlesIn("NEW"), ["c", "a"])
        self.assertEqual(self.titlesIn("T"), ["x", "a"])
        output = self.output.getvalue()
        self.assertIn("  + c", output)
        self.assertIn("  + b", output)
        self.assertIn("  - x", output)
        # After the sync T would be: a, c, b -> sorted a, b, c: one move ("b" to position 1).
        self.assertIn("2 of 3 items in order, 1 to move.", output)
        self.assertIn("would move 'b' to 1", output)

    def test_merge_adds_missing_videos_and_deletes_nothing(self):
        a, b, c, handAdded = self.addVideos(["a", "b", "c", "hand added"])
        self.api.addPlaylist("S1", [c, a])
        self.api.addPlaylist("S2", [b, a])
        # The target has a video in no source, and a repeated entry: merge keeps both.
        self.api.addPlaylist("T", [handAdded, a, a])
        self.assertEqual(self.runCommand("merge", "--target", "T", "--sources", "S1", "S2"), 0)
        self.assertEqual(self.titlesIn("T"), ["a", "a", "b", "c", "hand added"])
        self.assertEqual(self.api.countCalls("delete"), 0)
        self.assertNotIn("to delete", self.output.getvalue())

    def test_merge_dry_run_changes_nothing(self):
        a, b, handAdded = self.addVideos(["a", "b", "hand added"])
        self.api.addPlaylist("S", [b, a])
        self.api.addPlaylist("T", [handAdded])
        self.assertEqual(self.runCommand("merge", "--target", "T", "--sources", "S", "--dry-run"), 0)
        self.assertEqual(self.api.calls, [])
        output = self.output.getvalue()
        self.assertIn("  + a", output)
        self.assertIn("  + b", output)
        self.assertIn("[dry-run] Sorting T after the merge:", output)
        # After the merge T would be: hand added, b, a -> sorted a, b, hand added.
        self.assertIn("would move 'a' to 0", output)

    def test_second_merge_changes_nothing(self):
        a, b = self.addVideos(["a", "b"])
        self.api.addPlaylist("S", [b, a])
        self.api.addPlaylist("T", [])
        self.runCommand("merge", "--target", "T", "--sources", "S")
        callsAfterFirstMerge = len(self.api.calls)
        self.assertEqual(self.runCommand("merge", "--target", "T", "--sources", "S"), 0)
        writes = [call for call in self.api.calls[callsAfterFirstMerge:] if call[0] in ("insert", "delete", "update")]
        self.assertEqual(writes, [])

    def test_playlist_links_work_like_ids(self):
        self.api.addPlaylist("PLlinked", self.addVideos(["b", "a"]))
        link = "https://www.youtube.com/playlist?list=PLlinked&si=xyz"
        self.assertEqual(self.runCommand("sort", link), 0)
        self.assertEqual(self.titlesIn("PLlinked"), ["a", "b"])

    def test_text_that_is_no_playlist_is_rejected_before_signing_in(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(self.runCommand("sort", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"), 2)
        self.authenticate.assert_not_called()

    def test_clean(self):
        a = self.addVideos(["a"])[0]
        self.api.addPlaylist("PL", [a, "gone0000001"])
        self.assertEqual(self.runCommand("clean", "PL", "--dry-run"), 0)
        self.assertEqual(self.api.calls, [])
        self.assertEqual(self.runCommand("clean", "PL"), 0)
        self.assertEqual(self.api.videoIdsIn("PL"), [a])

    def test_dry_run_shows_the_quota_the_real_run_needs(self):
        self.api.addPlaylist("PL", self.addVideos(["c", "b", "a"]))
        self.assertEqual(self.runCommand("sort", "PL", "--dry-run"), 0)
        output = self.output.getvalue()
        # One read of the playlist, two moves of 50 units.
        self.assertIn("the real run needs about 101 units (1 to read, 100 for the changes)", output)
        self.assertNotIn("WARNING", output)

    def test_sync_and_merge_dry_runs_count_the_videos_to_add_and_delete(self):
        a, b, extra = self.addVideos(["a", "b", "extra"])
        self.api.addPlaylist("S", [a, b])
        self.api.addPlaylist("T", [a, extra])
        # sync: add b, delete extra (2 changes), then nothing to move: a, b.
        self.assertEqual(self.runCommand("sync", "--target", "T", "--sources", "S", "--dry-run"), 0)
        self.assertIn("(2 to read, 100 for the changes)", self.output.getvalue())
        # merge: add b (1 change), then move b before extra (1 move).
        self.output.truncate(0)
        self.assertEqual(self.runCommand("merge", "--target", "T", "--sources", "S", "--dry-run"), 0)
        self.assertIn("(2 to read, 100 for the changes)", self.output.getvalue())

    def test_dry_run_warns_when_one_day_is_not_enough(self):
        self.api.addPlaylist("PL", self.addVideos(["Video %03d" % n for n in reversed(range(210))]))
        self.assertEqual(self.runCommand("sort", "PL", "--dry-run"), 0)
        self.assertIn("WARNING: that is more than one day's quota", self.output.getvalue())

    def test_real_run_shows_the_quota_it_used_also_when_it_stops_early(self):
        self.api.addPlaylist("PL", self.addVideos(["b", "a"]))
        self.assertEqual(self.runCommand("sort", "PL"), 0)
        self.assertIn("Quota used: about 51 units", self.output.getvalue())
        a, b = self.addVideos(["a", "b"], prefix="new")
        self.api.addPlaylist("S", [a, b])
        self.api.addPlaylist("T", [])
        self.api.writesLeft = 1
        self.assertEqual(self.runCommand("sync", "--target", "T", "--sources", "S"), 3)
        self.assertIn("Quota used: about", self.output.getvalue().split("quota is used up")[-1])

    def test_list_prints_no_quota_line(self):
        with mock.patch.object(youtube_common, "loadMyPlaylists", return_value=[{"id": "PL", "itemCount": 2, "title": "t"}]):
            self.assertEqual(self.runCommand("list"), 0)
        self.assertNotIn("Quota", self.output.getvalue())

    def test_help_explains_sync_and_merge(self):
        helpText = " ".join(PlaylistManager.createParser().format_help().split())
        self.assertIn("like merge, but the target ends up with exactly the videos", helpText)
        self.assertIn("nothing is deleted", helpText)

    def test_sync_dry_run_plan_matches_the_real_sync(self):
        videoIds = self.addVideos(["Video %02d" % n for n in range(20)])
        self.api.addPlaylist("S1", videoIds[0:12:2])
        self.api.addPlaylist("S2", videoIds[5:20:3])
        self.api.addPlaylist("T", videoIds[10:20] + videoIds[3:6])
        self.runCommand("sync", "--target", "T", "--sources", "S1", "S2", "--dry-run")
        plannedMoves = self.output.getvalue().count("[dry-run] Move ")
        self.runCommand("sync", "--target", "T", "--sources", "S1", "S2")
        self.assertEqual(self.api.countCalls("update"), plannedMoves)

    def test_sync_continues_past_a_deleted_video_and_exits_with_2(self):
        a, b, gone = self.addVideos(["a", "b", "gone"])
        self.api.addPlaylist("S", [a, gone, b])
        self.api.addPlaylist("T", [])
        self.api.failInsertFor.add(gone)
        self.assertEqual(self.runCommand("sync", "--target", "T", "--sources", "S"), 2)
        self.assertEqual(self.titlesIn("T"), ["a", "b"])
        self.assertIn("could not be added or deleted", self.output.getvalue())

    def test_sync_stops_when_the_quota_is_used_up(self):
        a, b = self.addVideos(["a", "b"])
        self.api.addPlaylist("S", [a, b])
        self.api.addPlaylist("T", [])
        self.api.writesLeft = 1
        self.assertEqual(self.runCommand("sync", "--target", "T", "--sources", "S"), 3)
        self.assertIn("quota is used up", self.output.getvalue())
        self.api.writesLeft = None
        self.assertEqual(self.runCommand("sync", "--target", "T", "--sources", "S"), 0)
        self.assertEqual(sorted(self.titlesIn("T")), ["a", "b"])

    def test_save_edit_load(self):
        self.api.addPlaylist("PL", self.addVideos(["a", "b", "c"]))
        csvFile = os.path.join(self.folder, "pl.csv")
        self.assertEqual(self.runCommand("youtube-to-csv", "PL", csvFile), 0)
        with open(csvFile, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        with open(csvFile, "w", encoding="utf-8-sig") as f:
            f.write("\n".join([lines[0]] + list(reversed(lines[1:]))) + "\n")
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile, "--dry-run"), 0)
        self.assertEqual(self.titlesIn("PL"), ["a", "b", "c"])
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile), 0)
        self.assertEqual(self.titlesIn("PL"), ["c", "b", "a"])

    def test_youtube_to_csv_uses_the_excel_separator_by_default(self):
        self.api.addPlaylist("PL", self.addVideos(["a"]))
        csvFile = os.path.join(self.folder, "pl.csv")
        self.assertEqual(self.runCommand("youtube-to-csv", "PL", csvFile), 0)
        with open(csvFile, encoding="utf-8-sig") as f:
            self.assertEqual(f.readline().strip(), "title;videoId;playlistItemId")
        self.assertIn("(separator: semicolon)", self.output.getvalue())

    def test_delimiter_option(self):
        self.api.addPlaylist("PL", self.addVideos(["a", "b"]))
        csvFile = os.path.join(self.folder, "pl.csv")
        self.assertEqual(self.runCommand("youtube-to-csv", "PL", csvFile, "--delimiter", "tab"), 0)
        with open(csvFile, encoding="utf-8-sig") as f:
            self.assertEqual(f.readline().strip("\r\n"), "title\tvideoId\tplaylistItemId")
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile, "--delimiter", "tab"), 0)
        self.assertEqual(self.runCommand("youtube-to-csv", "PL", csvFile, "--delimiter", "comma"), 0)
        with open(csvFile, encoding="utf-8-sig") as f:
            self.assertEqual(f.readline().strip(), "title,videoId,playlistItemId")

    def test_allow_remove_option(self):
        self.api.addPlaylist("PL", self.addVideos(["a", "b", "c"]))
        csvFile = os.path.join(self.folder, "pl.csv")
        self.runCommand("youtube-to-csv", "PL", csvFile)
        with open(csvFile, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        with open(csvFile, "w", encoding="utf-8-sig") as f:
            f.write("\n".join([lines[0], lines[3], lines[1]]) + "\n")   # c, a; b deleted
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile), 1)
        self.assertEqual(self.titlesIn("PL"), ["a", "b", "c"])
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile, "--allow-remove"), 0)
        self.assertEqual(self.titlesIn("PL"), ["c", "a"])

    def test_bad_delimiter_is_rejected_before_signing_in(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(self.runCommand("youtube-to-csv", "PL", "x.csv", "--delimiter", "xy"), 2)
        self.authenticate.assert_not_called()

    def test_load_invalid_csv_exits_with_1_and_changes_nothing(self):
        self.api.addPlaylist("PL", self.addVideos(["a", "b"]))
        csvFile = os.path.join(self.folder, "pl.csv")
        self.runCommand("youtube-to-csv", "PL", csvFile)
        with open(csvFile, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        with open(csvFile, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(lines[:2]) + "\n")   # second video missing
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile), 1)
        self.assertIn("nothing was changed", self.output.getvalue())
        self.assertEqual(self.api.calls, [])

    def test_load_missing_file_fails_before_signing_in(self):
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", os.path.join(self.folder, "none.csv")), 1)
        self.authenticate.assert_not_called()

    def test_failed_change_exits_with_2(self):
        a, b = self.addVideos(["a", "b"])
        self.api.addPlaylist("PL", [a, b])
        self.api.failRenameFor.add(a)
        csvFile = os.path.join(self.folder, "pl.csv")
        self.runCommand("youtube-to-csv", "PL", csvFile)
        with open(csvFile, encoding="utf-8-sig") as f:
            content = f.read()
        with open(csvFile, "w", encoding="utf-8-sig") as f:
            f.write(content.replace("a;", "renamed;", 1))
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile), 2)

    def test_api_error_exits_with_3_and_explains(self):
        error = HttpError(httplib2.Response({"status": 403}), b'{"error": {"message": "quotaExceeded"}}')
        with mock.patch.object(youtube_common, "loadItemsInPlayList", side_effect=error):
            self.assertEqual(self.runCommand("sort", "PL"), 3)
        self.assertIn("Run the same command again to continue", self.output.getvalue())

    def test_sign_in_lost_during_the_run_exits_with_3_and_explains(self):
        error = RefreshError("invalid_grant: Token has been expired or revoked.")
        with mock.patch.object(youtube_common, "loadItemsInPlayList", side_effect=error):
            self.assertEqual(self.runCommand("sort", "PL"), 3)
        self.assertIn("youtube-token.json and run the same command again", self.output.getvalue())

    def test_replace(self):
        self.api.addPlaylist("PL", self.addVideos(["x.mp4", "y"]))
        self.assertEqual(self.runCommand("replace", "PL", ".mp4", ""), 0)
        self.assertEqual(sorted(self.titlesIn("PL")), ["x", "y"])

    def test_replace_with_a_foreign_video_exits_with_2_and_renames_the_rest(self):
        mine, foreign, mine2 = self.addVideos(["mine.mp4", "foreign.mp4", "mine2.mp4"])
        self.api.addPlaylist("PL", [mine, foreign, mine2])
        self.api.failRenameFor.add(foreign)
        self.assertEqual(self.runCommand("replace", "PL", ".mp4", ""), 2)
        self.assertEqual(self.titlesIn("PL"), ["mine", "foreign.mp4", "mine2"])
        self.assertIn("1 video(s) could not be renamed", self.output.getvalue())
        # Running it again only retries the video that failed.
        renamesBefore = self.api.countCalls("videoUpdate")
        self.assertEqual(self.runCommand("replace", "PL", ".mp4", ""), 2)
        self.assertEqual(self.api.countCalls("videoUpdate"), renamesBefore)

    def test_replace_with_empty_search_text_exits_with_1_before_signing_in(self):
        self.api.addPlaylist("PL", self.addVideos(["Video 1"]))
        self.assertEqual(self.runCommand("replace", "PL", "", "x"), 1)
        self.authenticate.assert_not_called()
        self.assertEqual(self.titlesIn("PL"), ["Video 1"])

    def test_replace_in_descriptions(self):
        a, b = self.addVideos(["a", "b"])
        self.api.videoSnippets[a]["description"] = "Old channel link"
        self.api.addPlaylist("PL", [a, b])
        self.assertEqual(self.runCommand("replace", "PL", "Old", "New", "--field", "description", "--dry-run"), 0)
        self.assertEqual(self.api.calls, [])
        self.assertIn("(2 to read, 51 for the changes)", self.output.getvalue())
        self.assertEqual(self.runCommand("replace", "PL", "Old", "New", "--field", "description"), 0)
        self.assertEqual(self.api.videoSnippets[a]["description"], "New channel link")
        self.assertEqual(self.titlesIn("PL"), ["a", "b"])

    def test_replace_that_youtube_would_reject_exits_with_1_and_changes_nothing(self):
        self.api.addPlaylist("PL", self.addVideos(["Video 1", "Video 2"]))
        self.assertEqual(self.runCommand("replace", "PL", "Video", "<Video>"), 1)
        self.assertEqual(self.api.calls, [])
        output = self.output.getvalue()
        self.assertIn("YouTube would reject these changes, nothing was changed:", output)
        self.assertIn("'Video 2': the new title must not contain '<' or '>'", output)
        self.assertIn("Quota used:", output)

    def test_descriptions_in_excel(self):
        a, b = self.addVideos(["a", "b"])
        self.api.videoSnippets[a]["description"] = "Line 1\nLine 2"
        self.api.addPlaylist("PL", [a, b])
        csvFile = os.path.join(self.folder, "pl.csv")
        self.assertEqual(self.runCommand("youtube-to-csv", "PL", csvFile, "--descriptions"), 0)
        with open(csvFile, encoding="utf-8-sig") as f:
            content = f.read()
        self.assertTrue(content.startswith("title;videoId;playlistItemId;description"))
        with open(csvFile, "w", encoding="utf-8-sig", newline="") as f:
            f.write(content.replace("Line 2", "Line 2 changed"))
        self.assertEqual(self.runCommand("csv-to-youtube", "PL", csvFile), 0)
        self.assertEqual(self.api.videoSnippets[a]["description"], "Line 1\nLine 2 changed")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)

    def test_help_explains_the_description_options(self):
        parser = PlaylistManager.createParser()
        subparsers = parser._subparsers._group_actions[0].choices
        self.assertIn("--field {title,description}", subparsers["replace"].format_help())
        self.assertIn("--descriptions", subparsers["youtube-to-csv"].format_help())

    def test_edit_playlist(self):
        self.api.addPlaylist("PL", [], title="Old", description="Old text")
        descriptionFile = os.path.join(self.folder, "leírás.txt")
        with open(descriptionFile, "w", encoding="utf-8-sig", newline="") as f:
            f.write("Első sor\r\nMásodik sor\r\n")
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--title", "Új cím",
                                         "--description-file", descriptionFile, "--dry-run"), 0)
        self.assertEqual(self.api.calls, [])
        self.assertIn("(1 to read, 50 for the changes)", self.output.getvalue())
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--title", "Új cím",
                                         "--description-file", descriptionFile), 0)
        snippet = self.api.playlistSnippets["PL"]
        self.assertEqual((snippet["title"], snippet["description"]), ("Új cím", "Első sor\nMásodik sor"))

    def test_edit_playlist_description_from_the_command_line(self):
        self.api.addPlaylist("PL", [], title="Title", description="Old text")
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--description", "New text"), 0)
        self.assertEqual(self.api.playlistSnippets["PL"]["description"], "New text")
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--description", ""), 0)
        self.assertEqual(self.api.playlistSnippets["PL"]["description"], "")
        self.assertEqual(self.api.playlistSnippets["PL"]["title"], "Title")

    def test_edit_playlist_mistakes_fail_before_signing_in(self):
        self.api.addPlaylist("PL", [])
        self.assertEqual(self.runCommand("edit-playlist", "PL"), 1)
        self.assertIn("give the new title", self.output.getvalue())
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--title", "x" * 151), 1)
        self.assertIn("title is longer than 150 characters", self.output.getvalue())
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--description-file",
                                         os.path.join(self.folder, "none.txt")), 1)
        notUtf8 = os.path.join(self.folder, "ansi.txt")
        with open(notUtf8, "w", encoding="cp1250") as f:
            f.write("Őrült ű")
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--description-file", notUtf8), 1)
        self.assertIn("not UTF-8", self.output.getvalue())
        with mock.patch("sys.stderr"):
            self.assertEqual(self.runCommand("edit-playlist", "PL", "--description", "a",
                                             "--description-file", notUtf8), 2)
        self.authenticate.assert_not_called()
        self.assertEqual(self.api.calls, [])

    def test_edit_playlist_not_found_or_not_yours(self):
        self.api.addPlaylist("PL", [])
        self.assertEqual(self.runCommand("edit-playlist", "PLnone", "--title", "x"), 1)
        self.assertIn("was not found", self.output.getvalue())
        self.api.failPlaylistUpdateFor.add("PL")
        self.assertEqual(self.runCommand("edit-playlist", "PL", "--title", "x"), 2)
        self.assertIn("You can only edit your own playlists", self.output.getvalue())

    def test_hungarian_output_to_a_file_or_pipe_does_not_crash(self):
        # Run the real script in a new process with its output going to a pipe, without
        # PYTHONIOENCODING, like "MyPlaylists.cmd > log.txt". The error message
        # contains the (missing) file name, which has Hungarian letters.
        environment = dict(os.environ)
        environment.pop("PYTHONIOENCODING", None)
        environment.pop("PYTHONUTF8", None)
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "PlaylistManager.py")
        missingFile = os.path.join(self.folder, "Árvíztűrő tükörfúrógép.csv")
        result = subprocess.run([sys.executable, script, "csv-to-youtube", "PL", missingFile],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment)
        self.assertEqual(result.returncode, 1, result.stderr.decode("utf-8", "replace"))
        self.assertIn("Árvíztűrő tükörfúrógép.csv", result.stdout.decode("utf-8"))

    def test_unknown_mode_is_rejected(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(self.runCommand("export", "PL", "x.csv"), 2)

    def test_version(self):
        from yt_playlist_manager import __version__
        self.assertEqual(self.runCommand("--version"), 0)
        self.assertEqual(self.output.getvalue().strip(), "yt-playlist-manager " + __version__)

    def test_runs_as_python_module(self):
        srcFolder = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        result = subprocess.run([sys.executable, "-m", "yt_playlist_manager", "--version"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=srcFolder)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertTrue(result.stdout.decode("utf-8").startswith("yt-playlist-manager "))


if __name__ == "__main__":
    unittest.main()
