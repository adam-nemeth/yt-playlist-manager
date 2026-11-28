@echo off
REM Sort YouTube playlists by video title.
REM Usage:
REM   SortPlaylists.cmd                      -> sorts the PLAYLIST_IDS set below
REM   SortPlaylists.cmd <playlistId> [...]   -> sorts the given playlist(s)
REM   SortPlaylists.cmd <playlistId> --reverse
chcp 65001 >nul
setlocal

REM Default playlists when no argument is given (replace with your own IDs)
set PLAYLIST_IDS=
REM My first playlist
set PLAYLIST_IDS=%PLAYLIST_IDS% PLxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
REM My second playlist
set PLAYLIST_IDS=%PLAYLIST_IDS% PLyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyyy

set "ARGS=%*"
if "%~1"=="" set "ARGS=%PLAYLIST_IDS%"

cd /d "%~dp0"
python "%~dp0..\src\PlaylistManager.py" sort %ARGS%

endlocal
pause
