"""Real hardware information queries (spec 2.0 §15). Sources: Windows registry (BIOS/board),
ctypes EnumDisplayDevices (monitors), PowerShell Get-CimInstance (memory modules, disk drives,
printers — one-shot local queries, no network), pycaw (audio endpoints), psutil (CPU/RAM/volumes
via adapters.system). Data Windows does not provide stays None/'UNKNOWN' — never invented."""
import json
import locale
import logging
import subprocess
import sys
import tempfile
import time

log = logging.getLogger("nexus.hardware")

_CIM_CACHE: dict[str, tuple[float, list]] = {}
_CIM_TTL_S = 600

MEM_TYPE_CODES = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 34: "DDR5", 0: None}


def _ps(script: str, timeout: int = 20) -> str | None:
    """Run a local PowerShell one-liner with output redirected to temp FILES, not pipes:
    after TimeoutExpired we kill the parent, but a grandchild (WMI provider host) may keep
    a pipe open and block communicate() forever — files make the wait bounded (flaky-hang fix)."""
    if sys.platform != "win32":
        return None
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
    enc = locale.getpreferredencoding(False) or "utf-8"
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                p = subprocess.Popen(["powershell", "-NoProfile", "-Command", script],
                                     stdout=out, stderr=err, **kw)
            except OSError as e:
                log.warning("powershell spawn failed: %s", e)
                return None
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                log.warning("powershell query timed out after %ss", timeout)
                return None
            if p.returncode != 0:
                return None
            out.seek(0)
            return out.read().decode(enc, errors="replace")
    except OSError as e:
        log.warning("powershell query failed: %s", e)
        return None


def cim(class_name: str, props: list[str], namespace: str | None = None) -> list[dict]:
    """Query a local WMI/CIM class; cached for 10 minutes to avoid repeated process spawns."""
    key = f"{namespace or 'root/cimv2'}:{class_name}:{','.join(props)}"
    hit = _CIM_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < _CIM_TTL_S:
        return hit[1]
    ns = f"-Namespace {namespace} " if namespace else ""
    script = (f"Get-CimInstance {ns}-ClassName {class_name} | Select-Object -Property {','.join(props)} | "
              "ConvertTo-Json -Compress -Depth 2")
    raw = _ps(script)
    data: list = []
    if raw and raw.strip():
        try:
            parsed = json.loads(raw)
            data = parsed if isinstance(parsed, list) else [parsed]
        except ValueError:
            log.warning("cim %s: unparsable output", class_name)
    _CIM_CACHE[key] = (time.monotonic(), data)
    return data


def bios_board() -> dict:
    out = {"bios_vendor": None, "bios_version": None, "system_vendor": None, "system_model": None,
           "board_vendor": None, "board_model": None, "board_version": None, "source": "UNKNOWN"}
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
                for vname, key_ in (("BIOSVendor", "bios_vendor"), ("BIOSVersion", "bios_version"),
                                    ("SystemManufacturer", "system_vendor"), ("SystemProductName", "system_model"),
                                    ("BaseBoardManufacturer", "board_vendor"), ("BaseBoardProduct", "board_model"),
                                    ("BaseBoardVersion", "board_version")):
                    try:
                        out[key_] = winreg.QueryValueEx(k, vname)[0]
                    except OSError:
                        pass
            out["source"] = r"HKLM\HARDWARE\DESCRIPTION\System\BIOS"
        except OSError as e:
            log.warning("BIOS registry read failed: %s", e)
    return out


def _to_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def memory_modules() -> list[dict]:
    rows = cim("Win32_PhysicalMemory", ["DeviceLocator", "Manufacturer", "PartNumber", "Capacity",
                                       "Speed", "ConfiguredClockSpeed", "SMBIOSMemoryType"])
    out = []
    for r in rows:
        code = r.get("SMBIOSMemoryType")
        out.append({"slot": r.get("DeviceLocator"), "manufacturer": r.get("Manufacturer"),
                    "part": (r.get("PartNumber") or "").strip() or None,
                    "size_bytes": _to_int(r.get("Capacity")), "speed_mts": _to_int(r.get("Speed")),
                    "configured_mts": _to_int(r.get("ConfiguredClockSpeed")),
                    "type": MEM_TYPE_CODES.get(_to_int(code), f"код {code}" if code else None)})
    return out


def disk_drives() -> list[dict]:
    rows = cim("Win32_DiskDrive", ["Model", "InterfaceType", "Size", "MediaType", "Index"])
    out = []
    for r in rows:
        out.append({"model": r.get("Model"), "interface": r.get("InterfaceType"),
                    "size_bytes": _to_int(r.get("Size")), "media_type": r.get("MediaType"),
                    "index": r.get("Index")})
    return sorted(out, key=lambda d: (d["index"] is None, d["index"]))


def printers() -> list[dict]:
    rows = cim("Win32_Printer", ["Name", "Default", "PortName", "WorkOffline"])
    return [{"name": r.get("Name"), "default": bool(r.get("Default")), "port": r.get("PortName"),
             "offline": bool(r.get("WorkOffline"))} for r in rows]


def monitors() -> list[dict]:
    """Active displays via EnumDisplayDevicesW: adapter + monitor strings. [] outside Windows."""
    out = []
    if sys.platform != "win32":
        return out
    try:
        import ctypes
        from ctypes import wintypes

        class DISPLAY_DEVICEW(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                        ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                        ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

        dev = DISPLAY_DEVICEW()
        dev.cb = ctypes.sizeof(dev)
        i = 0
        while ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(dev), 0):
            if dev.StateFlags & 1:  # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
                mon = DISPLAY_DEVICEW()
                mon.cb = ctypes.sizeof(mon)
                monitor = mon.DeviceString if ctypes.windll.user32.EnumDisplayDevicesW(dev.DeviceName, 0, ctypes.byref(mon), 1) else None
                out.append({"adapter": dev.DeviceString, "monitor": monitor})
            i += 1
    except Exception as e:
        log.warning("EnumDisplayDevices failed: %s", e)
    return out


def audio_endpoints() -> list[dict] | None:
    """Audio output devices via pycaw; None when pycaw is unavailable (honest 'UNKNOWN')."""
    if sys.platform != "win32":
        return None
    try:
        from pycaw.pycaw import AudioUtilities
    except ImportError:
        return None
    try:
        return [{"name": d.FriendlyName, "state": "active"} for d in AudioUtilities.GetAllDevices()]
    except Exception as e:
        log.warning("audio enumeration failed: %s", e)
        return None


def smart_status() -> list[dict] | None:
    """SMART failure-predict status via root\\wmi MSStorageDriver_FailurePredictStatus.
    Returns None when the source is unavailable (often requires admin rights) — the UI then
    shows UNKNOWN instead of inventing data (NEX-6)."""
    rows = cim("MSStorageDriver_FailurePredictStatus", ["InstanceName", "PredictFailure", "Reason"],
               namespace="root\\wmi")
    if not rows:
        return None
    return [{"device": r.get("InstanceName"), "predict_failure": bool(r.get("PredictFailure")),
             "reason": r.get("Reason")} for r in rows]
