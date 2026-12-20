import json
import os
import subprocess
from pathlib import Path

import pytest

from nexus.core.config import Config
from nexus.core.database import Database
from nexus.modules.application_hub import discovery as disc
from nexus.modules.application_hub.store import AppStore
from nexus.modules.project_station import scanner
from nexus.modules.project_station.store import ProjectStore


def mk(p: Path, *files):
    p.mkdir(parents=True, exist_ok=True)
    for f in files:
        (p / f).parent.mkdir(parents=True, exist_ok=True)
        (p / f).write_text("x")


# ---- Application Hub
def test_dedupe_by_path_and_name():
    apps = [disc.FoundApp("Firefox", r"C:\A\firefox.exe", "registry"), disc.FoundApp("Firefox ", None, "uwp"),
            disc.FoundApp("Other", r"C:\a\FIREFOX.exe", "desktop"), disc.FoundApp("Tool", None, "uwp")]
    if os.name == "nt":
        assert len(disc.dedupe(apps)) == 2
    res = disc.dedupe([disc.FoundApp("Firefox", "/a/f", "registry"), disc.FoundApp("firefox", "/b/f", "desktop"), disc.FoundApp("Tool", None, "x")])
    assert [a.name for a in res] == ["Firefox", "Tool"]


def test_shortcuts_scan_and_categorize(tmp_path):
    mk(tmp_path / "sm", "Blender.lnk", "Uninstall Blender.lnk", "VS Code.lnk")
    found = disc.dedupe(disc.from_shortcuts([tmp_path / "sm"], "startmenu"))
    assert sorted(a.name for a in found) == ["Blender", "VS Code"]
    assert disc.categorize("Blender") == "Графика" and disc.categorize("Ollama") == "AI" and disc.categorize("zzz") == "Прочее"


def test_registry_discovery_with_fake_winreg():
    class K:
        def __init__(s, d): s.d = d
        def __enter__(s): return s
        def __exit__(s, *a): pass
    tree = {"Uninstall": ["a", "b", "c"], "a": {"DisplayName": "App A", "DisplayIcon": r"C:\x\a.exe,0"},
            "b": {"DisplayName": "Hidden", "SystemComponent": 1}, "c": {"NoName": 1}}

    class W:
        HKEY_LOCAL_MACHINE = HKEY_CURRENT_USER = 0
        def OpenKey(s, base, sub=None):
            if isinstance(base, K): return K(tree[sub])
            if sub.endswith("Uninstall") and "WOW" not in sub and base == 0 and not getattr(s, "used", False):
                s.used = True; return K(tree["Uninstall"])
            raise OSError
        def EnumKey(s, k, i):
            if i < len(k.d): return k.d[i]
            raise OSError
        def QueryValueEx(s, k, n):
            if n in k.d: return (k.d[n], 1)
            raise OSError
    apps = disc.from_registry(W())
    assert [a.name for a in apps] == ["App A"] and apps[0].path.endswith("a.exe")


def test_app_store_sync_favorites_launch(tmp_path):
    db = Database(tmp_path / "n.db"); cfg = Config(tmp_path / "c.json")
    script = tmp_path / "run.sh"; script.write_text("#!/bin/sh\nexit 0\n"); script.chmod(0o755)
    st = AppStore(db, cfg)
    r = st.sync([disc.FoundApp("Blender", str(script), "t", "id1"), disc.FoundApp("Ghost", str(tmp_path / "nope"), "t", "id2")])
    assert r["added"] == 2
    apps = {a["name"]: a for a in st.list()}
    assert apps["Ghost"]["available"] == 0 and apps["Blender"]["category"] == "Графика"
    st.set_favorite(apps["Blender"]["id"], True)
    st.launch(apps["Blender"]["id"])
    assert st.list(favorites=True)[0]["launches"] == 1
    cfg.set("launch_history_enabled", False); st.launch(apps["Blender"]["id"])
    assert st.list()[0]["launches"] == 1
    from nexus.adapters.platform_utils import Unavailable
    with pytest.raises(Unavailable): st.launch(apps["Ghost"]["id"])
    r2 = st.sync([disc.FoundApp("Blender", str(script), "t", "id1")])   # Ghost no longer found
    assert r2["added"] == 0
    g = st.add_group("Work"); st.set_group(apps["Blender"]["id"], g)
    assert st.list(group_id=g)[0]["grp"] == "Work"


# ---- Project Station
def test_project_detection_monorepo_and_nested_repo(tmp_path):
    mk(tmp_path / "mono", ".git/HEAD", "package.json", "packages/a/package.json", "packages/b/Cargo.toml")
    mk(tmp_path / "mono/vendor/lib", ".git/HEAD", "go.mod")      # nested repo -> separate project
    mk(tmp_path / "py", "pyproject.toml", "app/requirements.txt")
    mk(tmp_path / "plain", "readme.txt")
    mk(tmp_path / "web/node_modules/dep", "package.json")
    mk(tmp_path / "cpp", "App.sln")
    found = {Path(d.path).name: d for d in scanner.scan([str(tmp_path)])}
    assert set(found) == {"mono", "lib", "py", "cpp"}
    assert found["mono"].type == "JavaScript" and "Rust" in found["mono"].techs and len(found["mono"].components) == 2
    assert found["py"].components == ["app"] and found["cpp"].type == "C++"


def test_exclusion_and_stats(tmp_path):
    mk(tmp_path / "p1", "package.json", "src/a.js"); mk(tmp_path / "p2", "go.mod")
    assert [Path(d.path).name for d in scanner.scan([str(tmp_path)], {str(tmp_path / "p2")})] == ["p1"]
    s = scanner.project_stats(str(tmp_path / "p1"))
    assert s["files"] == 2 and s["size"] == 2


def test_project_store_flow(tmp_path):
    db = Database(tmp_path / "n.db"); cfg = Config(tmp_path / "c.json")
    root = tmp_path / "root"; mk(root / "proj", "package.json")
    subprocess.run(["git", "init", "-q", str(root / "proj")], check=False)
    st = ProjectStore(db, cfg)
    assert st.refresh([str(root)])["added"] == 1
    assert st.refresh([str(root)])["added"] == 0
    c = st.list()[0]
    assert c["type"] == "JavaScript" and c["files"] >= 1
    st.set_note(c["id"], "hello"); st.set_favorite(c["id"], True)
    assert st.list(favorites=True)[0]["note"] == "hello"
    st.set_excluded(c["id"], True); assert st.list() == []
    st.refresh([str(root)]); assert st.list() == []           # excluded stays excluded
    st.set_excluded(c["id"], False)
    st.remove(c["id"]); assert (root / "proj" / "package.json").exists() and st.list() == []
    pid = st.add_manual(str(root / "proj")); assert st.list()[0]["state"] == "manual"
    import shutil; shutil.rmtree(root / "proj")
    assert st.list()[0]["state"] == "unavailable"
    with pytest.raises(FileNotFoundError): st.add_manual(str(tmp_path / "missing"))
