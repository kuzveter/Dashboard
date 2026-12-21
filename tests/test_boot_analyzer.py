"""Boot Analyzer adapter (plan Task 1): startup analysis + honest boot performance."""
import os

from nexus.adapters import boot_analyzer as ba

import pytest


def test_analyze_startup_classes_and_exe(tmp_path):
    real_exe = tmp_path / "app.exe"
    real_exe.write_bytes(b"")
    entries = [
        {"name": "Good", "path": str(real_exe), "source": "HKCU Run", "enabled": True, "publisher": None},
        {"name": "Missing", "path": str(tmp_path / "gone.exe"), "source": "HKLM Run", "enabled": True, "publisher": None},
        {"name": "Suspicious", "path": str(tmp_path / "Downloads" / "x.exe"), "source": "HKCU Run", "enabled": False, "publisher": None},
    ]
    (tmp_path / "Downloads").mkdir()
    items = ba.analyze_startup(entries)
    by_name = {i["name"]: i for i in items}
    assert by_name["Good"]["exe_exists"] is True and by_name["Good"]["confidence"] == "high"
    assert by_name["Missing"]["exe_exists"] is False and by_name["Missing"]["confidence"] == "low"
    assert by_name["Suspicious"]["location_class"] == "suspicious"


def test_analyze_startup_location_system():
    entries = [{"name": "Sys", "path": r"C:\Windows\System32\things.exe", "source": "HKLM Run", "enabled": True, "publisher": None}]
    item = ba.analyze_startup(entries)[0]
    assert item["location_class"] == "system"


def test_boot_performance_with_events():
    # формат строк, которые выдаёт наша PowerShell-команда: id;app;ms
    out = "100;;15000\n102;Code;800\n101;Teams;1200\n"
    res = ba.boot_performance(runner=lambda *a, **k: (0, out, ""))
    assert res["available"] is True
    assert res["boot_time_ms"] == 15000
    apps = {s["app"]: s["degradation_ms"] for s in res["slow_startups"]}
    assert apps == {"Code": 800, "Teams": 1200}


def test_boot_performance_unavailable_is_honest():
    res = ba.boot_performance(runner=lambda *a, **k: (1, "", "Access is denied"))
    assert res["available"] is False and res["reason"]
    assert res["boot_time_ms"] is None and res["slow_startups"] == []


def test_boot_performance_empty_output():
    res = ba.boot_performance(runner=lambda *a, **k: (0, "", ""))
    assert res["available"] is True and res["boot_time_ms"] is None  # есть log, но событий нет


def test_recommendations_for_suspicious():
    entries = [{"name": "Sus", "path": r"C:\Users\x\Downloads\x.exe", "source": "HKCU Run", "enabled": True, "publisher": None}]
    recs = ba.recommendations(ba.analyze_startup(entries))
    assert recs and any("Sus" in r for r in recs)


def test_boot_performance_localized_unparsed_is_honest():
    """Finding 4: rc==0, журнал непуст, но ничего не распознано → честная reason, не «не найдено»."""
    res = ba.boot_performance(runner=lambda *a, **k: (0, "100;;\n102;;\n", ""))
    assert res["available"] is True
    assert res["boot_time_ms"] is None and res["slow_startups"] == []
    assert "не распознан" in res["reason"] or "локаliz" in res["reason"].lower() or "распознан" in res["reason"]


def test_boot_performance_empty_log():
    res = ba.boot_performance(runner=lambda *a, **k: (0, "", ""))
    assert res["available"] is True and "не найдено" in res["reason"]
