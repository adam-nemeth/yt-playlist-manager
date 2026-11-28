@echo off
REM Save a playlist to a CSV file (next to this script), one row per video, in playlist order.
REM Reorder the rows or edit the titles, then run CsvToPlaylist.cmd.
chcp 65001 >nul
setlocal

REM Replace with your own playlist ID and file name (keep them the same in CsvToPlaylist.cmd)
set PLAYLIST=PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
set CSV_FILE=MyPlaylist.csv

cd /d "%~dp0"
python "%~dp0..\src\PlaylistManager.py" youtube-to-csv %PLAYLIST% "%CSV_FILE%"

endlocal
pause
