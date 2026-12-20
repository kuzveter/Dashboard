"""Plugin system (Release 2.0 Module 14 core): discovery, validation, registration, activation,
permission default-deny and grant, deactivation."""
import json

import pytest

from nexus.core.database import Database
from nexus.core.event_bus import EventBus
from nexus.core.plugin_manager import PluginError, PluginManager


class Ctx:  # minimal AppContext stand-in (no Qt, no notifier)
    def __init__(self, tmp_path):
        self.data_dir = tmp_path
        self.db = Database(tmp_path / "n.db")
        self.bus = EventBus()
        self.notifier = None


def make_plugin(root, pid="testplug", perms=("WRITE_FILES",), body=None):
    d = root / pid
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": pid, "name": "Test Plug", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "test plugin", "permissions": list(perms)}), encoding="utf-8")
    (d / "plugin.py").write_text(body or (
        "STATE = {}\n"
        "def activate(ctx):\n"
        "    STATE['active'] = True\n"
        "    STATE['can_write'] = ctx.has('WRITE_FILES')\n"
        "def deactivate(ctx):\n"
        "    STATE['active'] = False\n"), encoding="utf-8")
    return d


@pytest.fixture
def mgr(tmp_path):
    ctx = Ctx(tmp_path)
    yield PluginManager(ctx, plugins_dir=tmp_path / "plugins"), ctx
    ctx.db.close()


def test_discover_missing_dir(mgr):
    assert mgr[0].discover() == []


def test_validate_rejects_unknown_permission_and_missing_entry(mgr, tmp_path):
    m, _ = mgr
    d = make_plugin(tmp_path / "plugins", pid="bad")
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    manifest["permissions"] = ["NOT_A_PERM"]
    assert any("unknown permissions" in e for e in m.validate_manifest(manifest, d))
    manifest["permissions"] = []
    manifest["entry"] = "nope.py"
    assert any("entry file not found" in e for e in m.validate_manifest(manifest, d))


def test_register_requires_valid_manifest(mgr, tmp_path):
    m, _ = mgr
    with pytest.raises(PluginError):
        m.register({"dir": tmp_path, "manifest": {}, "errors": ["missing field id"]})


def test_activate_denied_without_confirmation(mgr, tmp_path):
    m, ctx = mgr
    make_plugin(tmp_path / "plugins")
    item = m.discover()[0]
    m.register(item)
    assert m.activate("testplug", confirm=lambda desc: False) == "blocked"
    assert m._row("testplug")["state"] == "blocked"
    assert m.loaded.get("testplug") is None
    denied = ctx.db.query("SELECT result FROM activity_log WHERE action='permission:EXECUTE_PLUGIN'")[0]["result"]
    assert denied.startswith("denied")


def test_full_lifecycle_permissions_default_deny_then_grant(mgr, tmp_path):
    m, ctx = mgr
    make_plugin(tmp_path / "plugins")
    items = m.discover()
    assert len(items) == 1 and items[0]["errors"] == []
    assert m.register(items[0]) >= 1
    # activation allowed, permission grant denied: plugin runs without WRITE_FILES
    answers = iter([True, False])
    assert m.activate("testplug", confirm=lambda d: next(answers)) == "active"
    assert m.loaded["testplug"].STATE["active"] is True
    assert m.loaded["testplug"].STATE["can_write"] is False
    # unload
    assert m.deactivate("testplug") == "registered"
    assert m._row("testplug")["state"] == "registered"
    assert m.loaded.get("testplug") is None
    # re-activate with permission grant
    assert m.activate("testplug", confirm=lambda d: True) == "active"
    assert m.loaded["testplug"].STATE["can_write"] is True
    st = m.status()[0]
    assert st["state"] == "active" and st["loaded"] and "WRITE_FILES" in st["permissions"]


def test_activate_unregistered_raises(mgr):
    with pytest.raises(PluginError):
        mgr[0].activate("ghost")


def test_discover_and_register_skips_invalid_manifests(mgr, tmp_path):
    m, ctx = mgr
    root = tmp_path / "plugins"
    make_plugin(root, pid="good")
    bad = root / "bad"
    bad.mkdir()
    (bad / "manifest.json").write_text("{broken", encoding="utf-8")
    assert m.discover_and_register() == "зарегистрировано плагинов: 1"
    assert m._row("good") is not None and m._row("bad") is None


def test_plugin_manager_page_flow(tmp_path, monkeypatch):
    import nexus.ui.pages.plugin_manager_page as pmp
    monkeypatch.setattr(pmp, "info", lambda *a, **k: None)
    monkeypatch.setattr(pmp, "error", lambda *a, **k: None)
    monkeypatch.setattr(pmp, "confirm", lambda *a, **k: True)
    from PySide6.QtWidgets import QApplication

    from nexus.ui.pages.plugin_manager_page import PluginManagerPage

    ctx = Ctx(tmp_path)
    m = PluginManager(ctx, plugins_dir=tmp_path / "plugins")
    ctx.plugins = m
    make_plugin(tmp_path / "plugins", pid="pageplug")
    QApplication.instance() or QApplication([])
    page = PluginManagerPage(ctx)
    assert page.table.rowCount() == 0
    page.scan()
    assert page.table.rowCount() == 1
    page.table.selectRow(0)
    page.activate()
    assert m.loaded.get("pageplug") is not None and m.status()[0]["state"] == "active"
    assert m.granted_permissions(m._row("pageplug")["id"]) == ["WRITE_FILES"]
    page.deactivate()
    assert "pageplug" not in m.loaded and m.status()[0]["state"] == "registered"
    ctx.db.close()
