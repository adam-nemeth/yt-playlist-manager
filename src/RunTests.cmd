@echo off
REM Run the automated tests. They use a fake YouTube, so nothing on YouTube is changed
REM and no sign-in or quota is needed.
chcp 65001 >nul
cd /d "%~dp0tests"

python -m unittest discover -s . -p "test_*.py"

pause
