# -*- coding: UTF-8 -*-

# Tests of the version numbering in release.py (run from the tools folder).

import datetime
import unittest

from release import buildNumber, nextVersion


class ReleaseVersionTest(unittest.TestCase):

    def test_first_release_is_build_1(self):
        self.assertEqual(nextVersion(["dev"], datetime.date(2026, 11, 28)), "2026.11.28.1")

    def test_second_release_on_the_same_day(self):
        self.assertEqual(nextVersion(["v2026.11.28.1"], datetime.date(2026, 11, 28)), "2026.11.28.2")

    def test_build_number_never_resets_on_a_new_day(self):
        versions = ["v2026.11.28.1", "v2026.11.28.2", "2026.11.28.2"]
        self.assertEqual(nextVersion(versions, datetime.date(2026, 12, 3)), "2026.12.03.3")

    def test_highest_build_number_wins_whatever_the_tag_order(self):
        versions = ["v2026.12.01.7", "v2026.11.30.12", "v2026.12.02.9"]
        self.assertEqual(nextVersion(versions, datetime.date(2026, 12, 5)), "2026.12.05.13")

    def test_other_tags_are_ignored(self):
        self.assertEqual(nextVersion(["v1.0", "vnext", "v2026.11.28.4"], datetime.date(2027, 1, 2)),
                         "2027.01.02.5")

    def test_build_number(self):
        self.assertEqual(buildNumber("v2026.11.28.42"), 42)
        self.assertEqual(buildNumber("2026.11.28.42"), 42)
        self.assertIsNone(buildNumber("dev"))
        self.assertIsNone(buildNumber("v1.2.3"))


if __name__ == "__main__":
    unittest.main()
