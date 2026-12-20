"""Windows-only adapters. On other OSes every function raises Unavailable (never returns fake data).
Registry/service/power/audio paths could not be exercised on Windows in the Linux dev environment: NOT TESTED there."""
import logging
import os
import subprocess
import sys

import psutil

from nexus.adapters.platform_utils import IS_WIN, Unavailable

log = logging.getLogger("nexus.windows")

CRITICAL_SERVICES = {"rpcss", "dcomlaunch", "lsm", "samss", "eventlog", "plugplay", "power", "profsvc", "schedule", "winmgmt",
                     "windefend", "mpssvc", "bfe", "dhcp", "dnscache", "lanmanserver", "lanmanworkstation", "cryptsvc", "wuauserv", "trustedinstaller"}
POWER_CMDS = {
    "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    "restart": ["shutdown", "/r", "/t", "15"],
    "shutdown": ["shutdown", "/s", "/t", "15"],
    "cancel": ["shutdown", "/a"],
}
RUN_KEYS = [("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"), ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run")]
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def _need_win(what: str):
    if not IS_WIN:
        raise Unavailable(f"{what}: доступно только в Windows")


def approved_bytes(enabled: bool) -> bytes:
    """StartupApproved value: first byte 02 = enabled, 03 = disabled, 12-byte structure."""
    return bytes([2 if enabled else 3]) + b"\x00" * 11


def is_enabled_blob(blob: bytes | None) -> bool:
    return not blob or blob[0] % 2 == 0


# ---------- startup
def startup_entries() -> list[dict]:
    _need_win("Автозагрузка")
    import winreg
    hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    out = []
    for hname, sub in RUN_KEYS:
        try:
            with winreg.OpenKey(hives[hname], sub) as k:
                i = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    out.append({"name": name, "path": str(val), "source": f"{hname} Run", "enabled": _approved(hives[hname], "Run", name), "publisher": None})
        except OSError as e:
            log.warning("cannot read %s Run: %s", hname, e)
    for label, d in _startup_folders():
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.lower() != "desktop.ini":
                    out.append({"name": f, "path": os.path.join(d, f), "source": f"Startup folder ({label})", "enabled": _approved(hives["HKCU"], "StartupFolder", f), "publisher": None})
    return out


def _startup_folders():
    return [("user", os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup")),
            ("all users", os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))]


def _approved(hive, kind: str, name: str) -> bool:
    import winreg
    try:
        with winreg.OpenKey(hive, f"{APPROVED}\\{kind}") as k:
            return is_enabled_blob(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return True


def set_startup_enabled(entry: dict, enabled: bool) -> None:
    """Uses the same StartupApproved mechanism as Task Manager; does not delete the entry. Caller confirms first."""
    _need_win("Автозагрузка")
    import winreg
    kind = "StartupFolder" if entry["source"].startswith("Startup folder") else "Run"
    hive = winreg.HKEY_LOCAL_MACHINE if "HKLM" in entry["source"] else winreg.HKEY_CURRENT_USER
    try:
        with winreg.CreateKeyEx(hive, f"{APPROVED}\\{kind}", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, entry["name"], 0, winreg.REG_BINARY, approved_bytes(enabled))
    except PermissionError as e:
        raise Unavailable("Недостаточно прав (HKLM требует запуска от администратора)") from e


# ---------- services
def services() -> list[dict]:
    _need_win("Службы")
    out = []
    for s in psutil.win_service_iter():
        try:
            d = s.as_dict()
            out.append({"name": d["display_name"], "id": d["name"], "status": d["status"], "start_type": d["start_type"],
                        "description": (d.get("description") or "")[:200], "critical": d["name"].lower() in CRITICAL_SERVICES})
        except Exception:
            continue
    return out


def _sc(args: list[str]) -> str:
    r = subprocess.run(args, capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    text = (r.stdout + r.stderr).strip()
    if r.returncode == 5 or "Access is denied" in text or "отказано" in text.lower():
        raise Unavailable("Нужны права администратора: перезапустите NEXUS DESK от имени администратора")
    if r.returncode not in (0, 1056, 1062):
        raise RuntimeError(text or f"код {r.returncode}")
    return text


def service_action(service_id: str, action: str) -> str:
    _need_win("Службы")
    if action == "start":
        return _sc(["sc", "start", service_id])
    if action == "stop":
        return _sc(["sc", "stop", service_id])
    if action == "restart":
        _sc(["sc", "stop", service_id]); return _sc(["sc", "start", service_id])
    raise ValueError(action)


def service_set_start_type(service_id: str, start_type: str) -> str:
    _need_win("Службы")
    mode = {"automatic": "auto", "manual": "demand", "disabled": "disabled"}[start_type]
    return _sc(["sc", "config", service_id, "start=", mode])


# ---------- power
def power(action: str) -> None:
    _need_win("Питание")
    subprocess.Popen(POWER_CMDS[action], creationflags=subprocess.CREATE_NO_WINDOW)


# ---------- audio (optional pycaw)
def _endpoint():
    _need_win("Звук")
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError as e:
        raise Unavailable("для управления звуком установите пакет pycaw (pip install pycaw)") from e
    return AudioUtilities.GetSpeakers().EndpointVolume


def audio_state() -> dict:
    v = _endpoint()
    return {"volume": round(v.GetMasterVolumeLevelScalar() * 100), "muted": bool(v.GetMute()), "device": "устройство по умолчанию",
            "switching": "переключение устройств недоступно (нет документированного API)"}


def set_volume(percent: int) -> None:
    _endpoint().SetMasterVolumeLevelScalar(max(0, min(100, percent)) / 100, None)


def set_mute(m: bool) -> None:
    _endpoint().SetMute(int(m), None)


def windows_components() -> list[dict]:
    """State of key services as 'components of Windows'."""
    _need_win("Компоненты Windows")
    out = []
    for sid, label in (("WinDefend", "Защитник Windows"), ("mpssvc", "Брандмауэр"), ("wuauserv", "Центр обновления"), ("EventLog", "Журнал событий")):
        try:
            out.append({"name": label, "status": psutil.win_service_get(sid).status()})
        except Exception as e:
            out.append({"name": label, "status": f"UNKNOWN ({type(e).__name__})"})
    return out


# ---------- autostart of NEXUS DESK itself (HKCU Run; Windows only; caller confirms)
AUTOSTART_NAME = "NexusDesk"


def autostart_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    py = sys.executable.replace("python.exe", "pythonw.exe")
    main = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "main.py"))
    return f'"{py}" "{main}"'


def autostart_enabled() -> bool:
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEYS[0][1]) as k:
            winreg.QueryValueEx(k, AUTOSTART_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    _need_win("Запуск вместе с Windows")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEYS[0][1], 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, AUTOSTART_NAME)
            except FileNotFoundError:
                pass
