"""Hardware Center (Release 2.0 Module 10): adapter queries, snapshot aggregation, audit store."""
import sys

from nexus.adapters.hardware import queries as hq
from nexus.core.database import Database
from nexus.modules.hardware_center.service import HardwareStore, snapshot


def test_bios_board_structure():
    b = hq.bios_board()
    assert {"bios_vendor", "board_model", "board_vendor", "source"} <= set(b)
    if sys.platform == "win32":
        assert b["bios_vendor"] or b["board_vendor"], "реестр Windows обязан дать данные на этой машине"
        assert b["source"].startswith("HKLM")


def test_memory_modules_structure():
    mods = hq.memory_modules()
    assert isinstance(mods, list)
    for m in mods:
        assert {"slot", "manufacturer", "part", "size_bytes", "speed_mts", "type"} <= set(m)
        assert m["size_bytes"] is None or int(m["size_bytes"]) > 0


def test_disk_drives_structure():
    for d in hq.disk_drives():
        assert d["model"], "модель диска обязана присутствовать у реальных устройств"


def test_cim_results_are_cached():
    hq._CIM_CACHE.clear()
    a = hq.disk_drives()
    assert hq._CIM_CACHE, "результат CIM-запроса должен кешироваться"
    assert hq.disk_drives() == a


def test_monitors_and_audio_types(caplog):
    with caplog.at_level("WARNING"):
        mons = hq.monitors()
    assert isinstance(mons, list)
    # Regression: missing `import ctypes` silently returned [] via NameError (release run 2026-12-20)
    assert "not defined" not in caplog.text
    if sys.platform == "win32" and mons:
        assert all({"adapter", "monitor"} <= set(m) for m in mons)
    audio = hq.audio_endpoints()
    assert audio is None or isinstance(audio, list)


def test_smart_status_structure():
    s = hq.smart_status()  # None when root\wmi is not accessible (no admin) — honest UNKNOWN (NEX-6)
    assert s is None or (isinstance(s, list) and all({"device", "predict_failure", "reason"} <= set(x) for x in s))


def test_snapshot_has_all_sections():
    s = snapshot()
    assert {"cpu", "gpu", "ram", "memory_modules", "volumes", "disk_drives",
            "board", "monitors", "audio", "printers", "network", "smart"} <= set(s)
    assert s["cpu"]["arch"]
    assert "available" in s["gpu"]
    if sys.platform == "win32":
        assert s["cpu"]["name"] and s["cpu"]["name"] != "UNKNOWN"


def test_store_save_and_history(tmp_path):
    db = Database(tmp_path / "n.db")
    st = HardwareStore(db)
    snap = {"cpu": {"name": "Test CPU", "arch": "AMD64"}, "gpu": {"gpus": []}, "memory_modules": [],
            "volumes": [], "disk_drives": [{"model": "FakeDisk"}], "board": {"board_model": "Board X"},
            "monitors": [], "audio": None, "printers": [], "network": []}
    n = st.save_snapshot(snap)
    assert n == 3  # cpu + disk_drive + board
    rows = st.history()
    assert len(rows) == 3
    kinds = {r["kind"] for r in rows}
    assert kinds == {"cpu", "disk_drive", "board"}
    assert st.history(kind="disk_drive")[0]["name"] == "FakeDisk"
    db.close()
