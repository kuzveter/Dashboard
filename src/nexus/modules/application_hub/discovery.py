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
    """Dedup by resolved path, then by identifier, then by normalized name. Entries with the same
    display name but different identifiers (e.g. desktop app + UWP with the same name) are kept apart."""
    by_path: dict[str, FoundApp] = {}
    by_name: dict[str, FoundApp] = {}
    seen_ident: set[str] = set()
    out = []
    for a in apps:
        np_, nn = normalize_path(a.path), normalize_name(a.name)
        if not nn:
            continue
        if np_ and np_ in by_path:
            continue
        if a.identifier and a.identifier in seen_ident:
            continue
        if nn in by_name:
            ex = by_name[nn]
            if a.identifier and ex.identifier and a.identifier != ex.identifier:
                pass  # distinct apps sharing a display name
            elif not ex.path and a.path:   # prefer entry that has a path
                ex.path, ex.source = a.path, ex.source + "+" + a.source
                by_path[np_] = ex
                if a.identifier:
                    seen_ident.add(a.identifier)
                continue
            elif not a.identifier:
                continue
        a.identifier = a.identifier or (f"path:{np_}" if np_ else f"name:{nn}")
        seen_ident.add(a.identifier)
        by_name.setdefault(nn, a)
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


def resolve_lnk_dirs(dirs: list[Path]) -> dict[str, str]:
    """Resolve .lnk shortcut targets in one WScript.Shell COM batch (Windows only).
    Returns {lnk_path: target_path}. Missing/broken shortcuts are simply absent."""
    if sys.platform != "win32" or not dirs:
        return {}
    path_list = ";".join(f"'{d}'" for d in dirs)
    ps = ("$sh = New-Object -ComObject WScript.Shell; "
          f"Get-ChildItem -Path {path_list} -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {{ "
          "try { $t = $sh.CreateShortcut($_.FullName).TargetPath } catch { $t = '' }; "
          "if ($t) { \"{0}`t{1}\" -f $_.FullName, $t } }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("lnk resolution failed: %s", e)
        return {}
    out: dict[str, str] = {}
    for line in (r.stdout or "").splitlines():
        if "\t" in line:
            lnk, target = line.split("\t", 1)
            out[lnk] = target
    return out


def from_shortcuts(dirs: list[Path], source: str, exts=(".lnk", ".url", ".desktop", ".exe"),
                   lnk_targets: dict[str, str] | None = None) -> list[FoundApp]:
    out = []
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for root, _, files in os.walk(d):
                for f in files:
                    p = Path(root) / f
                    if p.suffix.lower() in exts and "uninstall" not in f.lower():
                        if p.suffix.lower() == ".lnk" and lnk_targets:
                            target = lnk_targets.get(str(p))
                            if target and Path(target).suffix.lower() == ".exe":
                                # resolved: dedup works on the real exe path (NEX-2)
                                out.append(FoundApp(p.stem, normalize_path(target), source))
                                continue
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
    """UWP/MSIX via Get-AppxPackage + Get-StartApps: identifier keeps the full AUMID so the app can
    be launched through shell:AppsFolder (NEX-3)."""
    if sys.platform != "win32":
        return []
    ps = ("$pkgs = @(Get-AppxPackage | Where-Object {$_.IsFramework -eq $false -and $_.SignatureKind -ne 'System'} | "
          "Select-Object -ExpandProperty PackageFamilyName); "
          "$apps = @(Get-StartApps | Where-Object { $_.AppID -like '*!*' }); "
          "@{pkgs=$pkgs; apps=$apps} | ConvertTo-Json -Compress -Depth 3")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=45,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        log.warning("UWP discovery failed: %s", e)
        return []
    fams = set(data.get("pkgs") or [])
    out = []
    for a in data.get("apps") or []:
        appid = a.get("AppID") or ""
        name = a.get("Name") or ""
        if not name or "!" not in appid or appid.split("!")[0] not in fams:
            continue
        out.append(FoundApp(name, None, "uwp", f"uwp:{appid}"))
    return out


def default_sources(extra_dirs: list[str] | None = None) -> list[FoundApp]:
    home = Path.home()
    apps: list[FoundApp] = []
    if sys.platform == "win32":
        apps += from_registry()
        appdata, progdata = os.environ.get("APPDATA", ""), os.environ.get("PROGRAMDATA", "")
        menu_dirs = [Path(appdata) / r"Microsoft\Windows\Start Menu\Programs",
                     Path(progdata) / r"Microsoft\Windows\Start Menu\Programs"]
        desktop_dirs = [home / "Desktop", Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop"]
        lnk_dirs = [d for d in (*menu_dirs, *desktop_dirs) if d.is_dir()]
        targets = resolve_lnk_dirs(lnk_dirs)
        apps += from_shortcuts(menu_dirs, "startmenu", lnk_targets=targets)
        apps += from_shortcuts(desktop_dirs, "desktop", lnk_targets=targets)
        apps += from_uwp()
    else:
        apps += from_shortcuts([Path("/usr/share/applications"), home / ".local/share/applications"], "desktop-entry", (".desktop",))
    apps += from_shortcuts([Path(d) for d in (extra_dirs or [])], "user-dir", (".exe", ".lnk", ".desktop"))
    return dedupe(apps)
