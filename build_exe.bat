@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run run.bat once first to create the virtual environment.
  pause & exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller || (pause & exit /b 1)
".venv\Scripts\python.exe" scripts\make_icon.py
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean dashboard.spec || (echo BUILD FAILED & pause & exit /b 1)
echo Built: dist\NEXUS_DESK\NEXUS_DESK.exe
echo User data stays in %%LOCALAPPDATA%%\NexusDesk (not touched by updates).
pause
