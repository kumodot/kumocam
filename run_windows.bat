@echo off
REM KumoCam launcher (Windows)
REM Creates a local virtual environment on first run and keeps its
REM dependencies in sync with requirements.txt on every launch.
cd /d "%~dp0"
if not exist .venv (
    echo First run: creating virtual environment...
    python -m venv .venv
)
echo Checking dependencies...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
".venv\Scripts\python.exe" -m kumocam.main
pause
