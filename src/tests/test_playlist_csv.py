# -*- coding: UTF-8 -*-

# Tests of youtube-to-csv / csv-to-youtube (yt_playlist_manager/playlist_csv.py), run against a FakeYouTube.

import csv
import os
import shutil
import tempfile
import unittest

from googleapiclient.errors import HttpError

from helpers import FakeYouTubeTestCase
from yt_playlist_manager import youtube_common
from yt_playlist_manager.playlist_csv import (CsvValidationError, parseVideoId, savePlaylistToCsv, loadCsvToPlaylist,
                                              readCsvRows, parseDelimiter)
# The real detection (FakeYouTubeTestCase replaces it with a fixed separator during each test).
from yt_playlist_manager.playlist_csv import excelDelimiter

NEW_VIDEO = "newVideo001"     # 11 characters, like a real video ID
OTHER_VIDEO = "newVideo002"


class ExcelDelimiterTest(unittest.TestCase):

    def detect(self, platform, windowsSeparator=None, macDecimal=None):
        return excelDelimiter(platform, windowsSeparator=lambda: windowsSeparator, macDecimal=lambda: macDecimal)

    def test_windows_uses_the_list_separator_of_the_region_settings(self):
        self.assertEqual(self.detect("win32", windowsSeparator=";"), ";")
        self.assertEqual(self.detect("win32", windowsSeparator=","), ",")
        self.assertEqual(self.detect("win32", windowsSeparator="|"), "|")

    def test_windows_falls_back_to_comma_when_the_setting_is_missing_or_unusable(self):
        self.assertEqual(self.detect("win32", windowsSeparator=None), ",")
        self.assertEqual(self.detect("win32", windowsSeparator=""), ",")
        self.assertEqual(self.detect("win32", windowsSeparator=";;"), ",")
        self.assertEqual(self.detect("win32", windowsSeparator='"'), ",")

    def test_mac_follows_the_decimal_separator_of_the_region(self):
        self.assertEqual(self.detect("darwin", macDecimal=","), ";")
        self.assertEqual(self.detect("darwin", macDecimal="."), ",")
        self.assertEqual(self.detect("darwin", macDecimal=None), ",")

    def test_linux_uses_comma(self):
        self.assertEqual(self.detect("linux", windowsSeparator=";", macDecimal=","), ",")

    def test_detection_on_this_computer_gives_one_usable_character(self):
        separator = excelDelimiter()
        self.assertEqual(len(separator), 1)
        self.assertNotIn(separator, "\"\r\n")


class ParseDelimiterTest(unittest.TestCase):

    def test_names_and_characters(self):
        for text, expected in [("comma", ","), ("Semicolon", ";"), ("tab", "\t"), ("pipe", "|"),
                               (",", ","), (";", ";"), ("\\t", "\t"), ("\t", "\t"), ("|", "|")]:
            self.assertEqual(parseDelimiter(text), expected, text)

    def test_auto_is_the_excel_separator(self):
        self.assertEqual(len(parseDelimiter("auto")), 1)

    def test_rejects_what_cannot_separate_cells(self):
        for text in ["", "ab", "x", "1", '"', "-", " "]:
            with self.assertRaises(ValueError, msg=repr(text)):
                parseDelimiter(text)


class ParseVideoIdTest(unittest.TestCase):

    def test_accepts_ids_and_links(self):
        for text in ["dQw4w9WgXcQ",
                     " dQw4w9WgXcQ ",
                     "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                     "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
                     "https://www.youtube.com/watch?list=PLx&v=dQw4w9WgXcQ",
                     "https://youtu.be/dQw4w9WgXcQ",
                     "https://youtu.be/dQw4w9WgXcQ?si=abc",
                     "https://www.youtube.com/shorts/dQw4w9WgXcQ",
                     "https://www.youtube.com/embed/dQw4w9WgXcQ",
                     "https://www.youtube.com/live/dQw4w9WgXcQ"]:
            self.assertEqual(parseVideoId(text), "dQw4w9WgXcQ", text)

    def test_rejects_other_text(self):
        for text in ["", "abc", "not a video", "https://www.youtube.com/", "dQw4w9WgXcQdQw"]:
            self.assertIsNone(parseVideoId(text), text)


class CsvTestCase(FakeYouTubeTestCase):

    def setUp(self):
        FakeYouTubeTestCase.setUp(self)
        self.folder = tempfile.mkdtemp()
        self.csvFile = os.path.join(self.folder, "playlist.csv")
        self.titles = ["Első videó", "Second; with separator", 'Third "quoted"', "Negyedik ű"]
        self.videoIds = self.addVideos(self.titles)
        self.api.addPlaylist("PL", self.videoIds)
        self.api.addVideo(NEW_VIDEO, "Brand new video")
        self.api.addVideo(OTHER_VIDEO, "Another new video")

    def tearDown(self):
        shutil.rmtree(self.folder)
        FakeYouTubeTestCase.tearDown(self)

    def readRows(self):
        with open(self.csvFile, encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f, delimiter=";"))

    def writeRows(self, rows, delimiter=";", header=("title", "videoId", "playlistItemId")):
        with open(self.csvFile, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=delimiter)
            writer.writerow(header)
            writer.writerows(rows)

    def savedRows(self):
        savePlaylistToCsv("PL", self.csvFile)
        return self.readRows()[1:]

    def assertRejected(self, rows, expectedMessage, **writeOptions):
        self.writeRows(rows, **writeOptions)
        with self.assertRaises(CsvValidationError) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertTrue(any(expectedMessage in error for error in raised.exception.errors),
                        "'" + expectedMessage + "' not in " + str(raised.exception.errors))
        self.assertEqual(self.api.calls, [], "nothing may change when the CSV is invalid")


class YoutubeToCsvTest(CsvTestCase):

    def test_one_row_per_video_in_playlist_order(self):
        savePlaylistToCsv("PL", self.csvFile)
        rows = self.readRows()
        self.assertEqual(rows[0], ["title", "videoId", "playlistItemId"])
        self.assertEqual([r[0] for r in rows[1:]], self.titles)
        self.assertEqual([r[1] for r in rows[1:]], self.videoIds)
        self.assertEqual([r[2] for r in rows[1:]], self.api.itemIdsIn("PL"))

    def test_file_has_bom_for_excel(self):
        savePlaylistToCsv("PL", self.csvFile)
        with open(self.csvFile, "rb") as f:
            self.assertTrue(f.read().startswith(b"\xef\xbb\xbf"))

    def test_existing_file_is_kept_as_bak(self):
        with open(self.csvFile, "w", encoding="utf-8") as f:
            f.write("my edits")
        savePlaylistToCsv("PL", self.csvFile)
        with open(self.csvFile + ".bak", encoding="utf-8") as f:
            self.assertEqual(f.read(), "my edits")


class CsvToYoutubeTest(CsvTestCase):

    def test_saved_csv_loads_back_without_changes(self):
        savePlaylistToCsv("PL", self.csvFile)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.api.calls, [])

    def test_row_order_sets_video_order(self):
        rows = self.savedRows()
        self.writeRows(list(reversed(rows)))
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"), list(reversed(self.titles)))

    def test_edited_title_renames_the_video(self):
        rows = self.savedRows()
        rows[1][0] = "Renamed; second"
        self.writeRows(rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL")[1], "Renamed; second")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)

    def test_spaces_around_titles_are_not_a_change(self):
        rows = self.savedRows()
        rows[0][0] = "  " + rows[0][0] + " "
        rows[1][0] = rows[1][0] + "\t"
        self.writeRows(rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.api.calls, [])

    def test_renamed_title_is_saved_without_surrounding_spaces(self):
        rows = self.savedRows()
        rows[0][0] = " New title  "
        rows.append(["  Own title ", NEW_VIDEO, ""])
        self.writeRows(rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL")[0], "New title")
        self.assertEqual(self.titlesIn("PL")[-1], "Own title")

    def test_new_row_adds_the_video_at_that_place(self):
        rows = self.savedRows()
        rows.insert(2, ["", "https://youtu.be/" + NEW_VIDEO, ""])
        self.writeRows(rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"),
                         self.titles[:2] + ["Brand new video"] + self.titles[2:])
        self.assertEqual(self.api.countCalls("insert"), 1)
        self.assertEqual(self.api.countCalls("videoUpdate"), 0, "empty title must not rename")

    def test_new_row_with_title_renames_the_new_video(self):
        rows = self.savedRows()
        rows.append(["My own title", NEW_VIDEO, ""])
        self.writeRows(rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL")[-1], "My own title")

    def test_several_new_videos_at_the_front(self):
        rows = self.savedRows()
        self.writeRows([["", OTHER_VIDEO, ""], ["", NEW_VIDEO, ""]] + rows)
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"), ["Another new video", "Brand new video"] + self.titles)

    def test_comma_separated_file_is_accepted(self):
        rows = self.savedRows()
        self.writeRows(list(reversed(rows)), delimiter=",")
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"), list(reversed(self.titles)))

    def test_every_separator_round_trips_and_is_detected(self):
        for delimiter in [",", ";", "\t", "|"]:
            savePlaylistToCsv("PL", self.csvFile, delimiter=delimiter)
            with open(self.csvFile, encoding="utf-8-sig") as f:
                self.assertTrue(f.readline().startswith("title" + delimiter + "videoId"), repr(delimiter))
            rows = readCsvRows(self.csvFile)
            self.assertEqual([row["title"] for row in rows], self.titles, repr(delimiter))

    def test_given_separator_overrides_detection(self):
        # A header without any separator cannot be detected: with the right --delimiter it loads.
        savePlaylistToCsv("PL", self.csvFile, delimiter="|")
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile, delimiter="|"))
        with self.assertRaises(CsvValidationError) as raised:
            readCsvRows(self.csvFile, delimiter=",")
        self.assertIn("--delimiter", str(raised.exception))

    def test_dry_run_changes_nothing(self):
        rows = self.savedRows()
        rows[0][0] = "Renamed"
        rows.append(["", NEW_VIDEO, ""])
        self.writeRows(list(reversed(rows)))
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile, dryRun=True))
        self.assertEqual(self.api.calls, [])
        self.assertIn("[dry-run] Would add 'Brand new video'", self.output.getvalue())

    def test_failed_add_is_reported_and_the_rest_is_done(self):
        self.api.failInsertFor.add(NEW_VIDEO)
        rows = self.savedRows()
        rows = list(reversed(rows))
        rows.insert(0, ["", NEW_VIDEO, ""])
        self.writeRows(rows)
        self.assertFalse(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"), list(reversed(self.titles)))
        self.assertIn("add: Brand new video", self.output.getvalue())

    def test_interrupted_run_continues_when_run_again(self):
        # The quota runs out after the first new video is added; the same CSV is loaded again.
        rows = self.savedRows()
        rows = [["", NEW_VIDEO, ""], ["Own title", OTHER_VIDEO, ""]] + list(reversed(rows))
        self.writeRows(rows)
        self.api.writesLeft = 1
        with self.assertRaises(HttpError):  # quotaExceeded
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertEqual(self.api.countCalls("insert"), 1)
        self.api.writesLeft = None
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.titlesIn("PL"),
                         ["Brand new video", "Own title"] + list(reversed(self.titles)))
        self.assertEqual(self.api.countCalls("insert"), 2, "the first video must not be added twice")

    def test_quota_error_stops_instead_of_failing_every_change(self):
        rows = self.savedRows()
        for row in rows:
            row[0] = row[0] + " renamed"
        self.writeRows(rows)
        self.api.writesLeft = 0
        with self.assertRaises(Exception) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertIn("quotaExceeded", str(raised.exception))

    def test_failed_rename_is_reported(self):
        self.api.failRenameFor.add(self.videoIds[0])
        rows = self.savedRows()
        rows[0][0] = "Not my video"
        self.writeRows(rows)
        self.assertFalse(loadCsvToPlaylist("PL", self.csvFile))
        self.assertIn("rename: Első videó", self.output.getvalue())


class CsvToYoutubeValidationTest(CsvTestCase):

    def test_row_listed_twice(self):
        rows = self.savedRows()
        self.assertRejected(rows + [rows[0]], "already appears on line 2")

    def test_unknown_playlist_item(self):
        rows = self.savedRows()
        rows[0][2] = "UNKNOWN"
        self.assertRejected(rows, "is not in the playlist")

    def test_video_missing_from_csv(self):
        self.assertRejected(self.savedRows()[1:], "missing from the CSV")
        self.assertRejected(self.savedRows()[1:], "use --allow-remove")


class CsvRemoveTest(CsvTestCase):

    def loadWithRemove(self, rows, dryRun=False):
        self.writeRows(rows)
        return loadCsvToPlaylist("PL", self.csvFile, dryRun=dryRun, allowRemove=True)

    def test_deleted_rows_remove_the_videos(self):
        rows = self.savedRows()
        self.assertTrue(self.loadWithRemove([rows[3], rows[0]]))   # keep the 4th and 1st, in that order
        self.assertEqual(self.titlesIn("PL"), [self.titles[3], self.titles[0]])
        self.assertEqual(self.api.countCalls("delete"), 2)
        self.assertIn("2 to remove", self.output.getvalue())

    def test_remove_add_and_reorder_together(self):
        # Removing shifts the positions of the others: the new video and the moves must still
        # land where the rows say.
        rows = self.savedRows()
        self.assertTrue(self.loadWithRemove([rows[2], ["", NEW_VIDEO, ""], rows[0]]))
        self.assertEqual(self.titlesIn("PL"), [self.titles[2], "Brand new video", self.titles[0]])

    def test_dry_run_changes_nothing(self):
        rows = self.savedRows()
        self.assertTrue(self.loadWithRemove(rows[1:], dryRun=True))
        self.assertEqual(self.api.calls, [])
        self.assertIn("[dry-run] Would remove '" + self.titles[0] + "' from the playlist", self.output.getvalue())

    def test_failed_removal_is_reported_and_the_rest_is_done(self):
        rows = self.savedRows()
        self.api.failDeleteFor.add(rows[0][2])
        self.assertFalse(self.loadWithRemove([rows[3], rows[2], rows[1]]))
        # The video that could not be removed stays, after the videos of the CSV.
        self.assertEqual(self.titlesIn("PL"), [self.titles[3], self.titles[2], self.titles[1], self.titles[0]])
        self.assertIn("remove: " + self.titles[0], self.output.getvalue())

    def test_without_the_option_nothing_is_removed(self):
        rows = self.savedRows()
        self.writeRows(rows[1:])
        with self.assertRaises(CsvValidationError):
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertEqual(self.api.calls, [])

    def test_empty_title(self):
        rows = self.savedRows()
        rows[0][0] = " "
        self.assertRejected(rows, "Line 2: title is empty")

    def test_title_too_long(self):
        rows = self.savedRows()
        rows[0][0] = "x" * 101
        self.assertRejected(rows, "longer than 100")

    def test_title_with_angle_brackets(self):
        rows = self.savedRows()
        rows[0][0] = "a <b>"
        self.assertRejected(rows, "'<' or '>'")

    def test_video_id_does_not_match_row(self):
        rows = self.savedRows()
        rows[0][1] = self.videoIds[1]
        self.assertRejected(rows, "does not belong to playlistItemId")

    def test_new_row_without_video(self):
        self.assertRejected(self.savedRows() + [["Title only", "", ""]], "both empty")

    def test_new_row_with_invalid_video(self):
        self.assertRejected(self.savedRows() + [["", "not a video", ""]], "not a YouTube video ID or link")

    def test_new_video_already_in_playlist(self):
        self.assertRejected(self.savedRows() + [["", self.videoIds[0], ""]], "already in the playlist")

    def test_new_video_added_twice(self):
        self.assertRejected(self.savedRows() + [["", NEW_VIDEO, ""], ["", "https://youtu.be/" + NEW_VIDEO, ""]],
                            "already added on line")

    def test_new_video_that_does_not_exist(self):
        self.assertRejected(self.savedRows() + [["", "doesNotExst", ""]], "does not exist or is not available")

    def test_unquoted_separator_in_title(self):
        savePlaylistToCsv("PL", self.csvFile)
        with open(self.csvFile, encoding="utf-8-sig") as f:
            content = f.read()
        with open(self.csvFile, "w", encoding="utf-8-sig") as f:
            f.write(content.replace('"Second; with separator"', "Second; with separator"))
        with self.assertRaises(CsvValidationError) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertIn("too many cells", str(raised.exception))

    def test_missing_column(self):
        self.writeRows([["a", "b"]], header=("title", "videoId"))
        with self.assertRaises(CsvValidationError) as raised:
            readCsvRows(self.csvFile)
        self.assertIn("Missing column(s) in CSV header: playlistItemId", str(raised.exception))

    def test_old_csv_with_index_column(self):
        self.writeRows([["1", "a", "b", "c", "1"]],
                       header=("index", "title", "videoId", "playlistItemId", "currentPosition"))
        with self.assertRaises(CsvValidationError) as raised:
            readCsvRows(self.csvFile)
        self.assertIn("old 'index' column", str(raised.exception))

    def test_file_that_is_not_utf8(self):
        with open(self.csvFile, "w", encoding="cp1250") as f:
            f.write("title;videoId;playlistItemId\nŐrült ű;x;y\n")
        with self.assertRaises(CsvValidationError) as raised:
            readCsvRows(self.csvFile)
        self.assertIn("CSV UTF-8", str(raised.exception))

    def test_error_line_numbers_match_the_file(self):
        rows = self.savedRows()
        rows[2][0] = ""
        self.writeRows(rows)
        with open(self.csvFile, encoding="utf-8-sig") as f:
            content = f.read()
        with open(self.csvFile, "w", encoding="utf-8-sig") as f:
            f.write(content.replace("\r\n", "\n", 1) + "\n")   # an extra empty line at the end
        with self.assertRaises(CsvValidationError) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertIn("Line 4: title is empty", str(raised.exception))

    def test_empty_file(self):
        open(self.csvFile, "w").close()
        with self.assertRaises(CsvValidationError):
            readCsvRows(self.csvFile)

    def test_all_problems_are_reported_at_once(self):
        rows = self.savedRows()
        rows[0][0] = ""
        rows[1][2] = "UNKNOWN"
        self.writeRows(rows + [["", "bad", ""]])
        with self.assertRaises(CsvValidationError) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertGreaterEqual(len(raised.exception.errors), 4)


class CsvDescriptionTest(CsvTestCase):

    HEADER = ("title", "videoId", "playlistItemId", "description")

    def setUp(self):
        CsvTestCase.setUp(self)
        self.descriptions = ["Első sor\nMásodik sor; with, separators", 'Says "hi"\n\nhttps://example.com',
                             "", "- 00:00 Intro\n- 01:00 Rome"]
        for videoId, description in zip(self.videoIds, self.descriptions, strict=True):
            self.api.videoSnippets[videoId]["description"] = description

    def savedRows(self):
        savePlaylistToCsv("PL", self.csvFile, descriptions=True)
        return self.readRows()[1:]

    def load(self, rows, **options):
        self.writeRows(rows, header=self.HEADER)
        return loadCsvToPlaylist("PL", self.csvFile, **options)

    def descriptionsIn(self):
        return [self.api.videoSnippets[v]["description"] for v in self.api.videoIdsIn("PL")]

    def test_export_writes_descriptions_only_when_asked(self):
        savePlaylistToCsv("PL", self.csvFile)
        self.assertEqual(self.readRows()[0], ["title", "videoId", "playlistItemId"])
        rows = self.savedRows()
        self.assertEqual(self.readRows()[0], list(self.HEADER))
        self.assertEqual([r[3] for r in rows], self.descriptions)
        self.assertIn("with descriptions", self.output.getvalue())

    def test_saved_descriptions_load_back_without_changes_with_every_separator(self):
        for delimiter in [",", ";", "\t", "|"]:
            savePlaylistToCsv("PL", self.csvFile, delimiter=delimiter, descriptions=True)
            self.assertTrue(loadCsvToPlaylist("PL", self.csvFile), repr(delimiter))
        self.assertEqual(self.api.calls, [])
        self.assertIn("0 descriptions to change", self.output.getvalue())

    def test_windows_line_breaks_and_spaces_at_the_ends_are_not_a_change(self):
        rows = self.savedRows()
        for row in rows:
            row[3] = " " + row[3].replace("\n", "\r\n") + "  \r\n"
        self.assertTrue(self.load(rows))
        self.assertEqual(self.api.calls, [])

    def test_edited_description_is_changed(self):
        rows = self.savedRows()
        rows[0][3] = "New first line\r\nNew second line\r\n"
        self.assertTrue(self.load(rows))
        self.assertEqual(self.descriptionsIn()[0], "New first line\nNew second line")
        self.assertEqual(self.titlesIn("PL"), self.titles)
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)
        self.assertIn("0 to rename, 1 descriptions to change", self.output.getvalue())

    def test_new_title_and_description_of_a_video_are_one_update(self):
        rows = self.savedRows()
        rows[1][0] = "New title"
        rows[1][3] = "New text"
        self.assertTrue(self.load(rows))
        self.assertEqual(self.titlesIn("PL")[1], "New title")
        self.assertEqual(self.descriptionsIn()[1], "New text")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)

    def test_empty_cell_keeps_the_description(self):
        rows = self.savedRows()
        for row in rows:
            row[3] = " "
        self.assertTrue(self.load(rows))
        self.assertEqual(self.api.calls, [])
        self.assertEqual(self.descriptionsIn(), self.descriptions)

    def test_without_the_column_descriptions_are_not_read_or_changed(self):
        savePlaylistToCsv("PL", self.csvFile)
        youtube_common.quotaUsed = 0
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.api.calls, [])
        self.assertNotIn("descriptions to change", self.output.getvalue())
        self.assertEqual(youtube_common.quotaUsed, 1, "only the playlist may be read")

    def test_reading_the_descriptions_costs_one_unit_per_50_videos(self):
        self.savedRows()
        youtube_common.quotaUsed = 0
        loadCsvToPlaylist("PL", self.csvFile)
        self.assertEqual(youtube_common.quotaUsed, 2)   # the playlist, then the descriptions

    def test_new_video_with_a_description(self):
        rows = self.savedRows()
        rows.append(["", NEW_VIDEO, "", "Description of the new video"])
        rows.append(["", OTHER_VIDEO, "", ""])
        self.assertTrue(self.load(rows))
        self.assertEqual(self.api.videoSnippets[NEW_VIDEO]["description"], "Description of the new video")
        self.assertEqual(self.api.videoSnippets[NEW_VIDEO]["title"], "Brand new video")
        self.assertEqual(self.api.countCalls("videoUpdate"), 1)

    def test_new_video_with_its_own_description_is_not_updated(self):
        self.api.videoSnippets[NEW_VIDEO]["description"] = "Already this"
        self.assertTrue(self.load(self.savedRows() + [["", NEW_VIDEO, "", "Already this\r\n"]]))
        self.assertEqual(self.api.countCalls("videoUpdate"), 0)

    def test_dry_run_changes_nothing(self):
        rows = self.savedRows()
        rows[0][3] = "Changed"
        self.assertTrue(self.load(rows, dryRun=True))
        self.assertEqual(self.api.calls, [])
        self.assertIn("[dry-run] Would change the description of '" + self.titles[0] + "'", self.output.getvalue())

    def test_failed_description_change_is_reported(self):
        self.api.failRenameFor.add(self.videoIds[0])
        rows = self.savedRows()
        rows[0][3] = "Not my video"
        self.assertFalse(self.load(rows))
        output = self.output.getvalue()
        self.assertIn("ERROR changing the description of '" + self.titles[0] + "'", output)
        self.assertIn("description: " + self.titles[0], output)

    def test_interrupted_run_continues_when_run_again(self):
        rows = self.savedRows()
        for row in rows:
            row[3] = "Changed: " + row[0]
        self.writeRows(rows, header=self.HEADER)
        self.api.writesLeft = 2
        with self.assertRaises(HttpError):  # quotaExceeded
            loadCsvToPlaylist("PL", self.csvFile)
        self.api.writesLeft = None
        self.assertTrue(loadCsvToPlaylist("PL", self.csvFile))
        self.assertEqual(self.descriptionsIn(), ["Changed: " + title for title in self.titles])
        self.assertEqual(self.api.countCalls("videoUpdate"), 4, "no video may be updated twice")

    def assertDescriptionRejected(self, rows, expectedMessage):
        self.writeRows(rows, header=self.HEADER)
        with self.assertRaises(CsvValidationError) as raised:
            loadCsvToPlaylist("PL", self.csvFile)
        self.assertTrue(any(expectedMessage in error for error in raised.exception.errors),
                        "'" + expectedMessage + "' not in " + str(raised.exception.errors))
        self.assertEqual(self.api.calls, [], "nothing may change when the CSV is invalid")

    def test_too_long_description(self):
        rows = self.savedRows()
        rows[0][3] = "ű" * 2501
        self.assertDescriptionRejected(rows, "Line 2: description is longer than 5,000 bytes")

    def test_description_with_angle_brackets(self):
        rows = self.savedRows()
        rows[0][3] = "a <b>"
        self.assertDescriptionRejected(rows, "description must not contain '<' or '>'")

    def test_excel_error_instead_of_a_description(self):
        rows = self.savedRows()
        rows[3][3] = "#NAME?"     # what Excel makes of "- 00:00 Intro ..."
        # The descriptions above it span 2 + 3 + 1 lines, so the row starts on line 8.
        self.assertDescriptionRejected(rows, "Line 8: description is '#NAME?', an error of the spreadsheet program")

    def test_excel_error_instead_of_a_title(self):
        rows = self.savedRows()
        rows[0][0] = "#name?"
        self.assertDescriptionRejected(rows, "Line 2: title is '#name?'")
        rows = self.savedRows()
        rows.append(["Err:508", NEW_VIDEO, "", ""])
        self.assertDescriptionRejected(rows, "title is 'Err:508'")

    def test_excel_error_value_that_is_the_real_title_is_kept(self):
        self.api.videoSnippets[self.videoIds[0]]["title"] = "#N/A"
        self.assertTrue(self.load(self.savedRows()))
        self.assertEqual(self.api.calls, [])

    def test_description_of_an_unavailable_video(self):
        self.api.addPlaylist("PL", self.videoIds + ["gone0000001"])
        rows = self.savedRows()
        self.assertEqual(rows[-1][3], "")
        rows[-1][3] = "Text"
        self.assertDescriptionRejected(rows, "the video is deleted or not available")


if __name__ == "__main__":
    unittest.main()
