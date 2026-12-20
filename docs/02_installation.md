# Установка (Windows)
1. Установите Python 3.12 (python.org); подходит `%LOCALAPPDATA%\Programs\Python\Python312`, `py -3.12` или `python` версии 3.12.
2. Запустите `run.bat`: создаст `.venv`, поставит `requirements.txt`, запустит приложение. `run_debug.bat` — с консолью и подробным журналом.
3. Сборка EXE: `build_exe.bat` (PyInstaller, spec `dashboard.spec`) → `dist\NexusDesk\NexusDesk.exe`.
Ограничение: скрипты и сборка проверены только по коду; на Windows в среде разработки (Linux) не запускались.
