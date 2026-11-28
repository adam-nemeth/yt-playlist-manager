@echo off
REM Sync several source playlists into one target playlist, then sort it by title.
REM WARNING: the target playlist ends up with exactly the videos of the source playlists below.
REM A video that is in none of them is removed from the target, even one you added to the
REM target by hand. To keep such a video, put it into one of the source playlists.
REM To only add the missing videos and never remove any, change "sync" to "merge" below.
REM Tip: run it once with OPTIONS=--dry-run to see what would change.
chcp 65001 >nul
setlocal

REM Target playlist (replace with your own ID), e.g. "All trips"
set TARGET=PLtttttttttttttttttttttttttttttttt

REM Source playlists, one per line with a comment, so the list stays readable
set SOURCES=
REM Italy trip
set SOURCES=%SOURCES% PLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
REM Japan trip
set SOURCES=%SOURCES% PLbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
REM Portugal trip
set SOURCES=%SOURCES% PLcccccccccccccccccccccccccccccccc

REM Optional: new source playlists to sort A to Z first (leave empty for none)
set SORT_FIRST=

REM Optional extra options: --reverse (sort the target Z to A) and/or --dry-run
set OPTIONS=
REM set OPTIONS=--dry-run

set SORT_FIRST_ARG=
if not "%SORT_FIRST%"=="" set SORT_FIRST_ARG=--sort-first %SORT_FIRST%

cd /d "%~dp0"
python "%~dp0..\src\PlaylistManager.py" sync --target %TARGET% %SORT_FIRST_ARG% --sources %SOURCES% %OPTIONS%

endlocal
pause
