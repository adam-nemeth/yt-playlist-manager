@echo off
REM Rename, add and reorder the videos of a playlist exactly as the edited CSV file says.
REM Run PlaylistToCsv.cmd first, then edit the CSV file.
REM Usage:
REM   CsvToPlaylist.cmd             -> applies the changes
REM   CsvToPlaylist.cmd --dry-run   -> only shows what would change
chcp 65001 >nul
setlocal

REM Replace with your own playlist ID and file name (the same as in PlaylistToCsv.cmd)
set PLAYLIST=PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
set CSV_FILE=MyPlaylist.csv

cd /d "%~dp0"
python "%~dp0..\src\PlaylistManager.py" csv-to-youtube %PLAYLIST% "%CSV_FILE%" %*

endlocal
pause
