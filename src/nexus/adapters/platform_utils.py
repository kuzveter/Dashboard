"""OS helpers: open/reveal paths, launch, terminal. Windows-first, Linux fallbacks for dev/test."""
import os
import shutil
import subprocess
import sys

IS_WIN = sys.platform == "win32"


class Unavailable(Exception):
    """Feature not available on this system (reason is user-facing)."""


def open_path(path: str) -> None:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if IS_WIN:
        os.startfile(path)  # noqa: S606 - user-initiated
    else:
        _spawn(["xdg-open", path])


def reveal(path: str) -> None:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        _spawn(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)])


def _spawn(cmd, cwd=None):
    if not shutil.which(cmd[0]):
        raise Unavailable(f"команда не найдена: {cmd[0]}")
    subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch(path: str, cwd: str | None = None) -> None:
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if IS_WIN:
        os.startfile(path)  # noqa: S606
    else:
        _spawn([path], cwd=cwd)


def open_vscode(folder: str) -> None:
    exe = shutil.which("code") or shutil.which("code.cmd")
    if not exe:
        raise Unavailable("VS Code (команда `code`) не найден в PATH")
    subprocess.Popen([exe, folder])


def open_terminal(folder: str) -> None:
    if IS_WIN:
        if shutil.which("wt"):
            subprocess.Popen(["wt", "-d", folder])
        else:
            subprocess.Popen(["cmd", "/k"], cwd=folder, creationflags=subprocess.CREATE_NEW_CONSOLE)
        return
    for t in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        if shutil.which(t):
            _spawn([t], cwd=folder)
            return
    raise Unavailable("терминал не найден")


def open_git_tool(folder: str) -> None:
    if not shutil.which("git"):
        raise Unavailable("git не найден в PATH")
    _spawn(["git", "gui"], cwd=folder)
