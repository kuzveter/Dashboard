"""Boot Analyzer (spec 3.0 §6.3; plan increment 5 Task 1) — analysis of autostart items and
boot/startup impact. READ-ONLY: never enables/disables anything here (that stays in Windows
Control with explicit confirm). Windows does not always expose per-app startup time — we never
invent it; unavailable sources are reported honestly (available=False + reason)."""
import logging
import os
import re

from nexus.adapters import platform_utils as pu

log = logging.getLogger("nexus.boot")

_SYSTEM_PREFIXES = (r"C:\Windows", r"C:\Program Files", r"%ProgramFiles%")
_SUSPICIOUS_SEGMENTS = {"downloads", "temp", "tmp"}   # сегменты пути (не подстроки — иначе «\template» ложно)


def _expand(path: str) -> str:
    try:
        return os.path.expandvars(path.strip().strip('"'))
    except Exception:
        return path


def _location_class(path: str) -> str:
    low = _expand(path).lower().replace("/", "\\")
    parts = [p for p in low.split("\\") if p]
    # suspicious-сегменты проверяются ПЕРВЫМИ: C:\Windows\Temp не должен классифицироваться как «system»
    # (review cleanup); сегментный матчинг избегает ложных срабатываний «\template»
    if any(p in _SUSPICIOUS_SEGMENTS for p in parts) or "appdata\\local\\temp" in low:
        return "suspicious"
    # startswith для реальных префиксов; подстрока — только для нераскрытого %ProgramFiles%
    expanded = tuple(s.lower().replace("/", "\\") for s in _SYSTEM_PREFIXES if not s.startswith("%"))
    if low.startswith(expanded) or "%programfiles%" in low:
        return "system"
    return "user"


def analyze_startup(entries=None) -> list:
    """Analyze autostart entries: does the exe exist, where does it live, how confident are we.
    exe_exists=None when the path cannot be checked (e.g. non-Windows)."""
    if entries is None:
        from nexus.adapters import windows as win
        try:
            entries = win.startup_entries()
        except Exception as e:
            log.warning("startup_entries unavailable: %s", e)
            entries = []
    out = []
    for e in entries:
        path = _expand(e.get("path") or "")
        exe_exists = None
        if pu.IS_WIN and path:
            try:
                exe_exists = os.path.exists(path)
            except OSError:
                exe_exists = None
        loc = _location_class(e.get("path") or "")
        confidence = "high" if exe_exists else "low"
        out.append({"name": e.get("name"), "path": e.get("path"), "source": e.get("source"),
                    "enabled": e.get("enabled"), "publisher": e.get("publisher"),
                    "exe_exists": exe_exists, "location_class": loc, "confidence": confidence})
    return out


_PS_BOOT = (
    "$ErrorActionPreference='Stop';"
    "Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Diagnostics-Performance';Id=100,101,102,103} -MaxEvents 100 |"
    " ForEach-Object { $m=$_.Message; if($_.Id -eq 100){ if($m -match '(\\d+)\\s*(?:ms|мс)'){\"100;;$($Matches[1])\"}else{\"100;;\"} }"
    " elseif($m -match '^([^\\r\\n]+)[\\r\\n].*?(\\d+)\\s*(?:ms|мс)'){ \"$($_.Id);$($Matches[1].Trim());$($Matches[2])\" } }"
)


def boot_performance(runner=None) -> dict:
    """Best-effort boot/startup impact from the Windows Diagnostics-Performance event log.
    Honest: if the log is inaccessible (no rights / not Windows) → available=False + reason,
    never invented numbers."""
    res = {"available": False, "boot_time_ms": None, "slow_startups": [], "reason": ""}
    if not pu.IS_WIN:
        res["reason"] = "Boot-анализ доступен только в Windows (event log Diagnostics-Performance)."
        return res
    if runner is None:
        from nexus.adapters.development import run_cli
        runner = run_cli
    try:
        rc, out, err = runner(["powershell", "-NoProfile", "-Command", _PS_BOOT], timeout=30)
    except Exception as e:
        res["reason"] = f"Не удалось прочитать event log: {e}"
        return res
    if rc != 0:
        res["reason"] = (err or "event log Diagnostics-Performance недоступен (обычно требуются права администратора)").strip()
        return res
    res["available"] = True
    parsed = False
    for line in (out or "").splitlines():
        parts = line.split(";")
        if len(parts) < 3:
            continue
        try:
            eid = int(parts[0])
        except ValueError:
            continue
        if eid == 100:
            if parts[2].strip().isdigit():
                res["boot_time_ms"] = int(parts[2]); parsed = True
        elif eid in (101, 102, 103):
            app, ms = parts[1].strip(), parts[2].strip()
            if app and ms.isdigit():
                res["slow_startups"].append({"app": app, "degradation_ms": int(ms)}); parsed = True
    if not parsed:
        # честный исход: журнал прочитан, но ничего не распознано (локализация) или событий нет
        res["reason"] = ("журнал прочитан, но формат сообщений не распознан (возможна локализация Windows)"
                         if (out or "").strip() else "событий деградации не найдено в журнале")
    return res


def recommendations(items: list) -> list:
    """Honest, non-automatic suggestions. Nothing is changed here."""
    recs = []
    for it in items:
        if it.get("location_class") == "suspicious":
            recs.append(f"«{it['name']}» запускается из подозрительного расположения — проверьте и при необходимости отключите (Windows Control → Автозагрузка).")
        elif it.get("exe_exists") is False:
            recs.append(f"«{it['name']}» указывает на отсутствующий файл — запись, вероятно, устарела.")
    return recs
