import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from nexus.adapters import windows as win
from nexus.adapters.platform_utils import Unavailable
from nexus.core.config import Config
from nexus.core.database import Database
from nexus.modules.ai_center import detector
from nexus.modules.ai_center.store import AiStore
from nexus.modules.application_hub import discovery as disc
from nexus.modules.digital_analytics import reports
from nexus.modules.file_commander import service as fc


def mk(p: Path, data=b"x"):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)


# ---------- AI
def test_model_scan_formats_and_shards(tmp_path):
    mk(tmp_path / "a/llama-3-8b-Q4_K_M.gguf", b"1" * 100)
    mk(tmp_path / "a/big-00001-of-00002.gguf", b"1" * 10); mk(tmp_path / "a/big-00002-of-00002.gguf", b"1" * 10)
    for i in (1, 2, 3): mk(tmp_path / f"hf/qwen/model-0000{i}-of-00003.safetensors", b"1" * 5)
    mk(tmp_path / "x/m.onnx"); mk(tmp_path / "x/readme.txt"); mk(tmp_path / "t/pytorch_model.bin"); mk(tmp_path / "t/other.bin")
    ms = {m["name"]: m for m in detector.scan_models([str(tmp_path)])}
    assert ms["llama-3-8b-Q4_K_M"]["quant"].startswith("Q4_K_M") and ms["llama-3-8b-Q4_K_M"]["format"] == "GGUF"
    assert ms["big"]["files"] == 2 and ms["big"]["size"] == 20
    assert ms["qwen"]["format"] == "Safetensors" and ms["qwen"]["files"] == 3 and ms["qwen"]["quant"] is None and ms["qwen"]["engine"] is None
    assert ms["m"]["format"] == "ONNX" and ms["t"]["format"] == "PyTorch" and "other" not in ms


def test_ollama_manifest(tmp_path):
    m = tmp_path / "manifests/registry.ollama.ai/library/llama3/8b"
    m.parent.mkdir(parents=True); m.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model", "size": 4000}, {"mediaType": "x.params", "size": 10}]}))
    r = detector.ollama_models(tmp_path)[0]
    assert r["name"] == "llama3:8b" and r["size"] == 4010


def test_tool_detection(tmp_path, monkeypatch):
    if sys.platform == "win32":  # .bat is resolvable via PATHEXT and runnable by CreateProcess
        exe = tmp_path / "ollama.bat"; exe.write_text("@echo ollama version is 0.5.1\r\n")
    else:
        exe = tmp_path / "ollama"; exe.write_text("#!/bin/sh\necho 'ollama version is 0.5.1'\n"); exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    comfy = tmp_path / "ComfyUI"; mk(comfy / "main.py"); (comfy / "comfy").mkdir()
    monkeypatch.setattr(detector.SPECS[5], "dirs", [str(comfy)])
    tools = {t["name"]: t for t in detector.detect_tools()}
    assert tools["Ollama"]["version"] == "0.5.1" and tools["Ollama"]["source"] == "PATH" and tools["Ollama"]["launchable"]
    assert tools["ComfyUI"]["status"] == "DETECTED" and tools["ComfyUI"]["path"] == str(comfy)
    assert "KoboldCpp" not in tools and "pytest" not in str(list(tools))


def test_ai_store_projects_and_models(tmp_path):
    db = Database(tmp_path / "n.db"); cfg = Config(tmp_path / "c.json")
    mk(tmp_path / "models/a.gguf"); cfg.set("model_dirs", [str(tmp_path / "models")])
    st = AiStore(db, cfg); assert st.refresh_models() >= 1
    mid = st.models()[0]["id"]
    pid = st.add_project("P", str(tmp_path), model_id=mid, notes="n")
    st.update_project(pid, state="paused")
    assert st.projects()[0]["model"] == "a" and st.projects()[0]["state"] == "paused" and len(st.project_history(pid)) == 2
    (tmp_path / "models/a.gguf").unlink(); st.refresh_models()
    assert st.models() == [] and st.projects()[0]["model_id"] is None
    with pytest.raises(ValueError): st.update_project(pid, bogus=1)


def test_ai_process_match():
    rows = [{"pid": 1, "name": "ollama.exe"}, {"pid": 2, "name": "chrome.exe"}]
    r = detector.ai_processes(rows, {1: 2048.0})
    assert len(r) == 1 and r[0]["vram_mb"] == 2048.0


# ---------- Files
def test_search_filters_and_limits(tmp_path):
    mk(tmp_path / "a.py", b"1" * 10); mk(tmp_path / "d1/b.py", b"1" * 1000); mk(tmp_path / "d1/d2/d3/c.txt"); mk(tmp_path / "pic.PNG")
    names = lambda **k: sorted(r["name"] for r in fc.search(fc.SearchQuery(str(tmp_path), **k)))
    assert names(pattern="*.py") == ["a.py", "b.py"]
    assert names(extensions=("py",), min_size=100) == ["b.py"]
    assert names(file_type="Изображения") == ["pic.PNG"]
    assert "c.txt" in names() and "c.txt" not in names(max_depth=1)
    assert len(names(max_results=2)) == 2
    assert names(pattern="B.P") == ["b.py"]
    ev = threading.Event(); ev.set()
    assert list(fc.search(fc.SearchQuery(str(tmp_path)), ev)) == []


def test_file_ops_require_confirmation_and_protect(tmp_path):
    mk(tmp_path / "f.txt"); (tmp_path / "dst").mkdir()
    pl = fc.plan("delete", [str(tmp_path / "f.txt")])
    assert pl.items == [str(tmp_path / "f.txt")] and pl.total_files == 1
    with pytest.raises(fc.FileOpError): fc.execute(pl)
    assert (tmp_path / "f.txt").exists()
    mv = fc.plan("move", [str(tmp_path / "f.txt")], target=str(tmp_path / "dst")); fc.execute(mv, confirm=True)
    assert (tmp_path / "dst/f.txt").exists()
    rn = fc.plan("rename", [str(tmp_path / "dst/f.txt")], new_name="g.txt"); fc.execute(rn, confirm=True)
    assert (tmp_path / "dst/g.txt").exists()
    fc.execute(fc.plan("delete", [str(tmp_path / "dst")]), confirm=True); assert not (tmp_path / "dst").exists()
    for bad in ("/", str(Path.home()), "/etc"):
        with pytest.raises(fc.FileOpError): fc.plan("delete", [bad])
    with pytest.raises(fc.FileOpError): fc.plan("rename", [str(tmp_path)], new_name="a/b")


def test_bookmarks(tmp_path):
    b = fc.Bookmarks(Database(tmp_path / "n.db"))
    a, c = b.add(str(tmp_path / "a")), b.add(str(tmp_path / "c"))
    b.move(c, -1); assert [r["id"] for r in b.list()] == [c, a]
    g = b.add_group("G"); b.set_group(a, g); assert [r["grp"] for r in b.list()] == [None, "G"]
    b.remove(a); assert len(b.list()) == 1


# ---------- Windows adapter (non-Windows behaviour + pure parts)
def test_windows_unavailable_on_linux():
    if os.name == "nt": pytest.skip("windows")
    for fn in (win.startup_entries, win.services, lambda: win.power("lock"), win.audio_state):
        with pytest.raises(Unavailable): fn()


def test_windows_pure_helpers():
    assert win.approved_bytes(False)[0] == 3 and win.approved_bytes(True)[0] == 2 and len(win.approved_bytes(True)) == 12
    assert win.is_enabled_blob(win.approved_bytes(True)) and not win.is_enabled_blob(win.approved_bytes(False))
    assert "wuauserv" in win.CRITICAL_SERVICES and set(win.POWER_CMDS) >= {"lock", "sleep", "restart", "shutdown"}


# ---------- Analytics
def test_reports_and_exports(tmp_path):
    db = Database(tmp_path / "n.db")
    cat = db.execute("INSERT INTO application_categories(name) VALUES('Игры')").lastrowid
    a = db.execute("INSERT INTO applications(name,identifier,category_id,discovered_at) VALUES('G','g',?,'x')", (cat,)).lastrowid
    b = db.execute("INSERT INTO applications(name,identifier,discovered_at) VALUES('B','b','x')").lastrowid
    now = datetime.now()
    for app, delta in ((a, 1), (a, 2), (b, 3), (a, 24 * 40)):
        db.execute("INSERT INTO application_launches(application_id,launched_at) VALUES(?,?)", (app, (now - timedelta(hours=delta)).isoformat(timespec="seconds")))
    rng = reports.period_range("week")
    assert reports.top_apps(db, rng)["rows"] == [("G", 2), ("B", 1)]
    assert dict(reports.by_category(db, rng)["rows"]) == {"Игры": 2, "Без категории": 1}
    assert len(reports.by_hour(db, rng)["rows"]) == 24 and sum(n for _, n in reports.by_hour(db, rng)["rows"]) == 3
    assert reports.top_apps(db, reports.period_range("quarter"))["rows"][0] == ("G", 3)
    assert reports.top_apps(db, rng)["source"] and reports.top_apps(db, rng)["confidence"]
    db.execute("INSERT INTO system_metrics(ts,metric,value) VALUES(?, 'cpu', 40)", (now.isoformat(timespec="seconds"),))
    assert reports.load_dynamics(db, rng)["rows"][0][1] == 40
    csvp = reports.export(db, "top_apps", tmp_path / "o.csv", "csv", rng)
    assert "G,2" in csvp.read_text(encoding="utf-8-sig")
    j = json.loads(reports.export(db, "top_apps", tmp_path / "o.json", "json", rng).read_text(encoding="utf-8"))
    assert j["rows"][0] == ["G", 2] and j["source"]
    reports.clear_history(db); assert reports.top_apps(db, rng)["rows"] == []
    assert reports.load_dynamics(db, rng)["rows"] == []


# ---------- Application Hub fixes (NEX-2 lnk, NEX-3 uwp launch)
def test_dedupe_keeps_same_name_different_identifiers():
    apps = [disc.FoundApp("Telegram", None, "uwp", "uwp:TelegramM!App"),
            disc.FoundApp("Telegram", "C:/apps/telegram.exe", "registry", "reg:t1")]
    out = disc.dedupe(apps)
    assert len(out) == 2 and {a.identifier for a in out} == {"uwp:TelegramM!App", "reg:t1"}


def test_dedupe_merges_shortcut_without_identifier():
    apps = [disc.FoundApp("Ollama", None, "registry", "reg:o"),
            disc.FoundApp("Ollama", "C:/lnk/Ollama.lnk", "desktop")]
    out = disc.dedupe(apps)
    assert len(out) == 1 and out[0].path == "C:/lnk/Ollama.lnk" and "desktop" in out[0].source


def test_from_shortcuts_resolves_lnk_targets(tmp_path):
    lnk = tmp_path / "MyApp.lnk"; lnk.write_bytes(b"LNK")
    real = tmp_path / "MyApp.exe"; real.write_bytes(b"MZ")
    out = disc.from_shortcuts([tmp_path], "user-dir", lnk_targets={str(lnk): str(real)})
    norm = disc.normalize_path(str(real))
    assert any(a.path == norm for a in out)   # resolved lnk carries the real exe path (NEX-2)
    assert any(a.path == str(real) for a in out)  # the raw .exe file is collected as its own entry
    out2 = disc.from_shortcuts([tmp_path], "user-dir", lnk_targets={})
    assert any(a.path == str(lnk) for a in out2)  # unresolved lnk keeps its own path


@pytest.mark.skipif(sys.platform != "win32", reason="COM WScript.Shell")
def test_resolve_lnk_dirs_real(tmp_path):
    import subprocess
    exe = tmp_path / "target.exe"; exe.write_bytes(b"MZ")
    lnk = tmp_path / "link.lnk"
    ps = f"$sh = New-Object -ComObject WScript.Shell; $s = $sh.CreateShortcut('{lnk}'); $s.TargetPath = '{exe}'; $s.Save()"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30, creationflags=0x08000000)
    targets = disc.resolve_lnk_dirs([tmp_path])
    assert targets.get(str(lnk)) == str(exe)


def test_uwp_launch_by_aumid(tmp_path, monkeypatch):
    import nexus.modules.application_hub.store as store_mod
    from nexus.modules.application_hub.store import AppStore
    db = Database(tmp_path / "n.db"); cfg = Config(tmp_path / "c.json")
    st = AppStore(db, cfg)
    db.execute("INSERT INTO applications(name,source,identifier,discovered_at) "
               "VALUES('Calc','uwp','uwp:Microsoft.Calc_8wekyb3d8bbwe!App','2026-01-01')")
    aid = db.query("SELECT id FROM applications")[0]["id"]
    launched = []
    monkeypatch.setattr(store_mod.pu, "launch", lambda p: launched.append(p))
    assert st.launch(aid) == "Calc"
    assert launched == ["shell:AppsFolder\\Microsoft.Calc_8wekyb3d8bbwe!App"]
    assert db.query("SELECT COUNT(*) c FROM application_launches")[0]["c"] == 1
