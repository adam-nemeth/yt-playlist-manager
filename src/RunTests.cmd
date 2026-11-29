@echo off
REM Run the automated tests. They use a fake YouTube, so nothing on YouTube is changed
REM and no sign-in or quota is needed.
chcp 65001 >nul
setlocal

echo Tests of the tool:
cd /d "%~dp0tests"
python -m unittest discover -s . -p "test_*.py"
set TOOL_RESULT=%ERRORLEVEL%

echo.
echo Tests of the release script:
cd /d "%~dp0..\tools"
python -m unittest test_release
set RELEASE_RESULT=%ERRORLEVEL%

echo.
if %TOOL_RESULT%==0 if %RELEASE_RESULT%==0 (
    echo All tests passed.
    pause
    exit /b 0
)
echo SOME TESTS FAILED, see above.
pause
exit /b 1
