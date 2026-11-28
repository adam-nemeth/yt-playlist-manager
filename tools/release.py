#!/usr/bin/env python3
# -*- coding: UTF-8 -*-

# Makes a release: sets the next version in src/yt_playlist_manager/version.py, commits it and tags it.
#
# Versions are vYYYY.MM.DD.N. YYYY.MM.DD is today's date. N is the build number: one more
# than the highest N of any earlier release (git tags and src/yt_playlist_manager/version.py),
# so it never resets and keeps growing across days.
# Examples: v2026.11.28.1, v2026.11.28.2, v2026.12.03.3.
#
# Usage (from anywhere in the repository; the working tree must be clean):
#   python tools/release.py              make the release commit and tag
#   python tools/release.py --dry-run    only print the next version
#   python tools/release.py --date 2026-12-01
#
# Nothing is pushed. To publish the release, push the commit and the tag:
#   git push origin HEAD vYYYY.MM.DD.N
# Pushing the tag starts the "Release" GitHub workflow, which creates the GitHub release with
# the built package (wheel and source archive) attached.

import argparse
import datetime
import os
import re
import subprocess
import sys

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_FILE = os.path.join(REPO_DIR, "src", "yt_playlist_manager", "version.py")

VERSION_PATTERN = re.compile(r"^v?(\d{4})\.(\d{2})\.(\d{2})\.(\d+)$")
VERSION_LINE_PATTERN = re.compile(r'^__version__ = "([^"]*)"$', re.MULTILINE)


def buildNumber(version):
    # Returns N of a version (with or without the "v"), or None if it is not a release version.
    match = VERSION_PATTERN.match(version.strip())
    return int(match.group(4)) if match else None


def nextVersion(existingVersions, date):
    # Returns the next version (without "v") for the given date: N is one more than the
    # highest N of all existing versions, whatever their date.
    numbers = [n for n in (buildNumber(v) for v in existingVersions) if n is not None]
    return date.strftime("%Y.%m.%d") + "." + str(max(numbers, default=0) + 1)


def readVersionFile():
    with open(VERSION_FILE, encoding="utf-8") as f:
        content = f.read()
    match = VERSION_LINE_PATTERN.search(content)
    if not match:
        raise ValueError("No __version__ line found in " + VERSION_FILE)
    return content, match.group(1)


def writeVersionFile(content, version):
    content = VERSION_LINE_PATTERN.sub('__version__ = "' + version + '"', content, count=1)
    with open(VERSION_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def git(*arguments):
    result = subprocess.run(["git"] + list(arguments), cwd=REPO_DIR, check=True,
                            stdout=subprocess.PIPE, universal_newlines=True)
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description="Make a vYYYY.MM.DD.N release.")
    parser.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today(),
                        help="Release date as YYYY-MM-DD (default: today)")
    parser.add_argument("--dry-run", action="store_true", dest="dryRun",
                        help="Only print the next version, do not change anything")
    args = parser.parse_args()

    content, currentVersion = readVersionFile()
    tags = git("tag", "--list", "v*").split()
    version = nextVersion(tags + [currentVersion], args.date)
    tag = "v" + version

    if args.dryRun:
        print("Next version: " + tag)
        return

    if git("status", "--porcelain").strip():
        print("ERROR: the working tree has uncommitted changes. Commit or stash them first.")
        sys.exit(1)

    writeVersionFile(content, version)
    git("add", VERSION_FILE)
    git("commit", "--quiet", "-m", "Release " + tag)
    git("tag", "-a", tag, "-m", "Release " + tag)

    print("Made release " + tag + " (commit and tag). To publish it:")
    print("  git push origin HEAD " + tag)


if __name__ == "__main__":
    main()
