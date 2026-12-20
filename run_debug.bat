@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY (
  py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
)
if not defined PY (
  python -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.12 not found. Install it from python.org and retry.
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv || (echo venv creation failed & pause & exit /b 1)
)
if not exist ".venv\.deps_ok" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo dependency install failed & pause & exit /b 1)
  echo ok> ".venv\.deps_ok"
)
".venv\Scripts\python.exe" src\main.py --debug
pause
