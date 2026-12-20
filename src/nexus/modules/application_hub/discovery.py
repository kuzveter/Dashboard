"""Program discovery. Sources: registry Uninstall keys, Start Menu shortcuts, Desktop, UWP (Get-AppxPackage),
user directories; on Linux (dev/test) .desktop files. Dedup by normalized path, then normalized name."""
import json
import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("nexus.apps")

CATEGORIES = ["Разработка", "Графика", "Видео", "Аудио", "Интернет", "Офис", "Игры", "AI", "Системные", "Прочее"]
KEYWORDS = {
    "Разработка": ["visual studio", "code", "pycharm", "intellij", "git", "python", "node", "docker", "cmake", "android studio", "sublime", "notepad++", "terminal", "powershell"],
    "Графика": ["photoshop", "gimp", "blender", "krita", "inkscape", "figma", "illustrator", "paint", "affinity"],
    "Видео": ["vlc", "premiere", "davinci", "obs", "handbrake", "kdenlive", "after effects", "mpv"],
    "Аудио": ["audacity", "spotify", "fl studio", "ableton", "foobar", "reaper"],
    "Интернет": ["chrome", "firefox", "edge", "opera", "brave", "telegram", "discord", "zoom", "teams", "thunderbird", "skype", "qbittorrent"],
    "Офис": ["word", "excel", "powerpoint", "outlook", "libreoffice", "onenote", "acrobat", "notion", "obsidian"],
    "Игры": ["steam", "epic games", "gog", "battle.net", "minecraft", "origin", "ubisoft"],
    "AI": ["ollama", "lm studio", "comfyui", "gpt4all", "koboldcpp", "stable diffusion", "chatgpt", "copilot"],
    "Системные": ["control panel", "task manager", "registry", "device manager", "windows", "driver", "nvidia", "intel", "amd", "settings", "uninstall"],
}


@dataclass
class FoundApp:
    name: str
    path: str | None
    source: str
    identifier: str = ""


def normalize_path(p: str | None) -> str:
    if not p:
        return ""
    p = os.path.expandvars(p.strip().strip('"'))
    p = re.split(r",\s*-?\d+$", p)[0]  # "C:\x.exe,0" icon suffix
    return os.path.normcase(os.path.normpath(p))


def normalize_name(n: str) -> str:
    return re.sub(r"[^a-z0-9а-я]+", " ", n.lower()).strip()


def categorize(name: str, path: str | None = None) -> str:
    low = f"{name} {path or ''}".lower()
    for cat in ("AI", "Игры", "Разработка", "Графика", "Видео", "Аудио", "Интернет", "Офис", "Системные"):
        if any(k in low for k in KEYWORDS[cat]):
            return cat
    return "Прочее"


def dedupe(apps: list[FoundApp]) -> list[FoundApp]:
    by_path: dict[str, FoundApp] = {}
    by_name: dict[str, FoundApp] = {}
    out = []
    for a in apps:
        np_, nn = normalize_path(a.path), normalize_name(a.name)
        if not nn:
            continue
        if np_ and np_ in by_path:
            continue
        if nn in by_name:
            ex = by_name[nn]
            if not ex.path and a.path:   # prefer entry that has a path
                ex.path, ex.source = a.path, ex.source + "+" + a.source
                by_path[np_] = ex
            continue
        a.identifier = a.identifier or (f"path:{np_}" if np_ else f"name:{nn}")
        by_name[nn] = a
        if np_:
            by_path[np_] = a
        out.append(a)
    return out


def from_registry(winreg_mod=None) -> list[FoundApp]:
    if winreg_mod is None:
        if sys.platform != "win32":
            return []
        import winreg as winreg_mod
    w = winreg_mod
    roots = [(w.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
             (w.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
             (w.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
    out = []
    for hive, sub in roots:
        try:
            key = w.OpenKey(hive, sub)
        except OSError as e:
            log.warning("registry %s unavailable: %s", sub, e)
            continue
        with key:
            i = 0
            while True:
                try:
                    name = w.EnumKey(key, i)
                except OSError:
                    break
                i += 1
                try:
                    with w.OpenKey(key, name) as k:
                        def val(n):
                            try:
                                return w.QueryValueEx(k, n)[0]
                            except OSError:
                                return None
                        dn = val("DisplayName")
                        if not dn or val("SystemComponent") == 1 or val("ParentKeyName"):
                            continue
                        exe = val("DisplayIcon") or None
                        if exe and not re.search(r"\.exe", str(exe), re.I):
                            exe = None
                        if not exe and val("InstallLocation"):
                            exe = None
                        out.append(FoundApp(str(dn), normalize_path(exe) if exe else None, "registry", f"reg:{name}"))
                except OSError:
                    continue
    return out


def from_shortcuts(dirs: list[Path], source: str, exts=(".lnk", ".url", ".desktop", ".exe")) -> list[FoundApp]:
    out = []
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for root, _, files in os.walk(d):
                for f in files:
                    p = Path(root) / f
                    if p.suffix.lower() in exts and "uninstall" not in f.lower():
                        out.append(FoundApp(_desktop_name(p) if p.suffix == ".desktop" else p.stem, str(p), source))
        except OSError as e:
            log.warning("cannot scan %s: %s", d, e)
    return out


def _desktop_name(p: Path) -> str:
    try:
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("Name="):
                return line[5:].strip()
    except OSError:
        pass
    return p.stem


def from_uwp() -> list[FoundApp]:
    if sys.platform != "win32":
        return []
    ps = "Get-AppxPackage | Where-Object {$_.IsFramework -eq $false -and $_.SignatureKind -ne 'System'} | Select-Object Name,PackageFamilyName,InstallLocation | ConvertTo-Json -Compress"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        log.warning("UWP discovery failed: %s", e)
        return []
    if isinstance(data, dict):
        data = [data]
    return [FoundApp(d["Name"].split(".")[-1], None, "uwp", f"uwp:{d['PackageFamilyName']}") for d in data if d.get("Name")]


def default_sources(extra_dirs: list[str] | None = None) -> list[FoundApp]:
    home = Path.home()
    apps: list[FoundApp] = []
    if sys.platform == "win32":
        apps += from_registry()
        appdata, progdata = os.environ.get("APPDATA", ""), os.environ.get("PROGRAMDATA", "")
        apps += from_shortcuts([Path(appdata) / r"Microsoft\Windows\Start Menu\Programs", Path(progdata) / r"Microsoft\Windows\Start Menu\Programs"], "startmenu")
        apps += from_shortcuts([home / "Desktop", Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop"], "desktop")
        apps += from_uwp()
    else:
        apps += from_shortcuts([Path("/usr/share/applications"), home / ".local/share/applications"], "desktop-entry", (".desktop",))
    apps += from_shortcuts([Path(d) for d in (extra_dirs or [])], "user-dir", (".exe", ".lnk", ".desktop"))
    return dedupe(apps)
