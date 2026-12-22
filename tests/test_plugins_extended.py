"""Extended plugins (plan Task 1): command/data-source/widget API with permission gating."""
import json

import pytest

from nexus.core.database import Database
from nexus.core.event_bus import EventBus
from nexus.core.plugin_manager import PluginError, PluginManager


class Ctx:
    def __init__(self, tmp_path):
        self.data_dir = tmp_path
        self.db = Database(tmp_path / "n.db")
        self.bus = EventBus()
        self.notifier = None


PLUGIN_BODY = '''
def _hello(pctx):
    return "hello from plugin"

def _write(pctx):
    return "written"

def _time_data(pctx):
    return {"now": "2026-12-20"}

def _status_widget(pctx):
    return [("label", "value")]

def activate(ctx):
    ctx.register_command("hello", "Привет", _hello)
    ctx.register_command("write", "Запись", _write, permission="WRITE_FILES")
    ctx.register_data_source("time", _time_data)
    ctx.register_widget("status", _status_widget)

def deactivate(ctx):
    pass
'''


def make_plugin(root, pid="extplug", perms=("WRITE_FILES",), body=PLUGIN_BODY):
    d = root / pid
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": pid, "name": "Ext Plug", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "extended plugin", "permissions": list(perms)}), encoding="utf-8")
    (d / "plugin.py").write_text(body, encoding="utf-8")
    return d


@pytest.fixture
def mgr(tmp_path):
    ctx = Ctx(tmp_path)
    yield PluginManager(ctx, plugins_dir=tmp_path / "plugins"), ctx, tmp_path
    ctx.db.close()


def _activate(mgr, grant=()):
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins")
    m.discover_and_register()
    m.activate("extplug")                       # confirm=None → EXECUTE_PLUGIN granted (journal-only)
    for p in grant:
        row = ctx.db.query("SELECT id FROM plugins WHERE plugin_id='extplug'")[0]["id"]
        ctx.db.execute("UPDATE plugin_permissions SET granted=1 WHERE plugin_row_id=? AND permission=?", (row, p))
    return m, ctx


def test_migration_7(mgr):
    _, ctx, _ = mgr
    assert ctx.db.version() == 7
    for t in ("plugin_commands", "plugin_providers"):
        assert ctx.db.query(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{t}'")


def test_commands_and_providers_registered(mgr):
    m, ctx = _activate(mgr)
    cmds = {c["command_id"]: c for c in m.commands_for("extplug")}
    assert "hello" in cmds and cmds["hello"]["title"] == "Привет"
    assert cmds["write"]["permission"] == "WRITE_FILES"
    provs = {(p["kind"], p["name"]) for p in m.providers_for("extplug")}
    assert ("data", "time") in provs and ("widget", "status") in provs


def test_run_command_requires_active(mgr):
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins")
    m.discover_and_register()
    # not activated yet
    res = m.run_command("extplug", "hello")
    assert res["ok"] is False and "не активен" in res["error"]


def test_run_command_permission_gating(mgr):
    m, ctx = _activate(mgr, grant=())
    res = m.run_command("extplug", "write")          # WRITE_FILES не выдано
    assert res["ok"] is False and "WRITE_FILES" in res["error"]
    # grant and retry
    row = ctx.db.query("SELECT id FROM plugins WHERE plugin_id='extplug'")[0]["id"]
    ctx.db.execute("UPDATE plugin_permissions SET granted=1 WHERE plugin_row_id=? AND permission='WRITE_FILES'", (row,))
    res2 = m.run_command("extplug", "write")
    assert res2["ok"] is True and res2["result"] == "written"


def test_run_command_no_permission_runs(mgr):
    m, ctx = _activate(mgr)
    res = m.run_command("extplug", "hello")           # permission=None → runs when active
    assert res["ok"] is True and res["result"] == "hello from plugin"


def test_run_command_handler_exception_is_caught(mgr):
    body = '''
def _boom(pctx):
    raise RuntimeError("boom")
def activate(ctx):
    ctx.register_command("boom", "Бум", _boom)
'''
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins", body=body)
    m.discover_and_register()
    m.activate("extplug")
    res = m.run_command("extplug", "boom")
    assert res["ok"] is False and "boom" in res["error"]     # ядро живо, ошибка честная


def test_read_provider(mgr):
    m, ctx = _activate(mgr)
    res = m.read_provider("extplug", "time")
    assert res["ok"] is True and res["data"] == {"now": "2026-12-20"} and res["kind"] == "data"
    w = m.read_provider("extplug", "status")
    assert w["ok"] is True and w["kind"] == "widget"


def test_read_provider_requires_active(mgr):
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins")
    m.discover_and_register()
    res = m.read_provider("extplug", "time")
    assert res["ok"] is False


def test_deactivate_clears_in_memory(mgr):
    m, ctx = _activate(mgr)
    assert m.run_command("extplug", "hello")["ok"] is True
    m.deactivate("extplug")
    assert m.run_command("extplug", "hello")["ok"] is False     # cleared
    # DB metadata remains (registered), but not executable
    assert m.commands_for("extplug")


def test_active_commands_only_active(mgr):
    m, ctx = _activate(mgr)
    active = {c["command_id"] for c in m.active_commands()}
    assert "hello" in active and "write" in active
    m.deactivate("extplug")
    assert m.active_commands() == []


# ================= Task 2: router + run_search_action + palette =================
from nexus.core.application import AppContext
from nexus.core.control import CommandRouter
from nexus.ui.main_window import MainWindow

import pytest as _pytest


@pytest.fixture
def app_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(app_ctx, qapp):
    w = MainWindow(app_ctx)
    w.show()
    yield w
    w.close()


def _activate_plugin_cmd(ctx):
    d = ctx.data_dir / "plugins" / "extplug"
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": "extplug", "name": "Ext Plug", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "ext", "permissions": ["WRITE_FILES"]}), encoding="utf-8")
    (d / "plugin.py").write_text(PLUGIN_BODY, encoding="utf-8")
    ctx.plugins.discover_and_register()
    ctx.plugins.activate("extplug")


def _activate_plugin_in(ctx, pid, body, perms=("WRITE_FILES",)):
    """Create+register+activate a plugin with a custom body in ctx's plugins dir."""
    d = ctx.data_dir / "plugins" / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": pid, "name": "P", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "x", "permissions": list(perms)}), encoding="utf-8")
    (d / "plugin.py").write_text(body, encoding="utf-8")
    ctx.plugins.discover_and_register()
    ctx.plugins.activate(pid)


def test_router_plugin_command(window, app_ctx):
    _activate_plugin_cmd(app_ctx)
    r = CommandRouter(app_ctx, None)
    res = r.route("Привет")
    assert res["status"] == "DONE" and res["action"] == ("plugin_command", "extplug:hello")


def test_router_unknown_unaffected(window, app_ctx):
    r = CommandRouter(app_ctx, None)
    assert r.route("квантовый самоцвет")["status"] == "UNKNOWN"


def test_run_search_action_plugin_command(window, app_ctx, qtbot):
    _activate_plugin_cmd(app_ctx)
    window.run_search_action({"action": ("plugin_command", "extplug:hello")})
    qtbot.waitUntil(lambda: "hello from plugin" in window.status.text(), timeout=5000)


def test_run_search_action_plugin_not_active(window, app_ctx, qtbot):
    window.run_search_action({"action": ("plugin_command", "extplug:hello")})
    qtbot.waitUntil(lambda: "не активен" in window.status.text(), timeout=5000)


def test_palette_shows_and_runs_plugin_command(window, app_ctx, qtbot):
    _activate_plugin_cmd(app_ctx)
    p = window.palette
    qtbot.addWidget(p)
    p.open_()
    p.filter_input.setText("привет")
    assert p.matches_count() >= 1
    p.select_command("plugin:extplug:hello")
    p.execute_current()
    qtbot.waitUntil(lambda: "hello from plugin" in window.status.text(), timeout=5000)


# ================= Task 3: plugin manager page — commands/data/widgets =================
def _register_only(ctx):
    d = ctx.data_dir / "plugins" / "extplug"
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": "extplug", "name": "Ext Plug", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "ext", "permissions": ["WRITE_FILES"]}), encoding="utf-8")
    (d / "plugin.py").write_text(PLUGIN_BODY, encoding="utf-8")
    ctx.plugins.discover_and_register()


def _select_provides(page, name):
    for r in range(page.provides_t.rowCount()):
        if page.provides_t.item(r, 1).text() == name:
            page.provides_t.selectRow(r)
            return True
    return False


def test_plugin_page_lists_provides(window, app_ctx, qtbot):
    _activate_plugin_cmd(app_ctx)
    page = window.pages["plugin_manager"]
    page.reload()
    page.table.selectRow(0)
    qtbot.waitUntil(lambda: page.provides_t.rowCount() >= 3, timeout=5000)
    ids = {page.provides_t.item(r, 1).text() for r in range(page.provides_t.rowCount())}
    assert {"hello", "write", "time", "status"} <= ids


def test_plugin_page_run_command(window, app_ctx, qtbot):
    _activate_plugin_cmd(app_ctx)
    page = window.pages["plugin_manager"]
    page.reload()
    page.table.selectRow(0)
    qtbot.waitUntil(lambda: page.provides_t.rowCount() >= 1, timeout=5000)
    assert _select_provides(page, "hello")
    page.run_or_show()
    qtbot.waitUntil(lambda: "hello from plugin" in page.provides_out.toPlainText(), timeout=5000)


def test_plugin_page_show_data(window, app_ctx, qtbot):
    _activate_plugin_cmd(app_ctx)
    page = window.pages["plugin_manager"]
    page.reload()
    page.table.selectRow(0)
    qtbot.waitUntil(lambda: page.provides_t.rowCount() >= 1, timeout=5000)
    assert _select_provides(page, "time")
    page.run_or_show()
    qtbot.waitUntil(lambda: "2026-12-20" in page.provides_out.toPlainText(), timeout=5000)


def test_plugin_page_inactive_command_blocked(window, app_ctx, qtbot):
    # активировали (метаданные команд попали в БД) → деактивировали → команда видна, но запуск заблокирован
    _activate_plugin_cmd(app_ctx)
    app_ctx.plugins.deactivate("extplug")
    page = window.pages["plugin_manager"]
    page.reload()
    page.table.selectRow(0)
    qtbot.waitUntil(lambda: page.provides_t.rowCount() >= 1, timeout=5000)
    assert _select_provides(page, "hello")        # метаданные из БД видны даже когда плагин неактивен
    page.run_or_show()
    qtbot.waitUntil(lambda: "не активен" in page.provides_out.toPlainText(), timeout=5000)


# ================= Fix-pass (final review findings 1-10) =================
from datetime import datetime

from nexus.core.plugin_manager import PluginError as _PE


def test_fmt_data_non_serializable_and_ragged():
    """Finding 1: _fmt_data не падает на не-сериализуемом/кривых данных → repr/str честно."""
    from nexus.ui.pages.plugin_manager_page import PluginManagerPage
    out = PluginManagerPage._fmt_data({"ts": datetime.now()})
    assert isinstance(out, str) and out                       # datetime → repr, не TypeError
    out2 = PluginManagerPage._fmt_data([("a", "b"), ("c",)])  # кривые строки виджета
    assert isinstance(out2, str) and out2


def test_router_plugin_command_shadowed_by_zapusti(window, app_ctx):
    """Finding 2: команда плагина с title «запусти …» достижима через роутер (не «программа не найдена»)."""
    from nexus.core.control import CommandRouter
    body = '''
def _srv(pctx):
    return "server started"
def activate(ctx):
    ctx.register_command("srv", "запусти сервер отчётов", _srv)
'''
    _activate_plugin_in(app_ctx, "srvplug", body)
    res = CommandRouter(app_ctx, None).route("запусти сервер отчётов")
    assert res["status"] == "DONE" and res["action"] == ("plugin_command", "srvplug:srv")


def test_activate_failure_leaves_no_orphans(mgr):
    """Finding 3: плагин падает посреди activate после register_command → state=failed, команд нет, PluginError."""
    body = '''
def activate(ctx):
    ctx.register_command("ghost", "Призрак", lambda pctx: "x")
    raise RuntimeError("mid-activate boom")
'''
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins", pid="badplug", body=body)
    m.discover_and_register()
    with pytest.raises(_PE):
        m.activate("badplug")
    assert m.commands_for("badplug") == []            # метаданные очищены
    assert "badplug" not in m.loaded


def test_rescan_purges_stale_commands(mgr):
    """Finding 5: повторное сканирование после удаления команды из плагина чистит устаревшие метаданные."""
    m, ctx, tmp_path = mgr
    make_plugin(tmp_path / "plugins", pid="p1")
    m.discover_and_register(); m.activate("p1")
    assert any(c["command_id"] == "hello" for c in m.commands_for("p1"))
    # правим плагин: убираем команду hello
    (tmp_path / "plugins" / "p1" / "plugin.py").write_text(
        "def activate(ctx):\n    ctx.register_command('other', 'Other', lambda p: 1)\n", encoding="utf-8")
    m.deactivate("p1")
    m.discover_and_register()                          # register() вычищает старые команды
    assert not any(c["command_id"] == "hello" for c in m.commands_for("p1"))
    m.activate("p1")                                    # повторная активация регистрирует 'other'
    cmds = {c["command_id"] for c in m.commands_for("p1")}
    assert "hello" not in cmds and "other" in cmds


def test_reactivate_reregisters(mgr):
    """Finding 6: деактивация → повторная активация → команда снова исполняется."""
    m, ctx = _activate(mgr)
    assert m.run_command("extplug", "hello")["ok"] is True
    m.deactivate("extplug")
    assert m.run_command("extplug", "hello")["ok"] is False
    m.activate("extplug")
    assert m.run_command("extplug", "hello")["ok"] is True


def test_delete_plugin_cascades(mgr):
    """Finding 6: удаление строки плагина каскадно убирает команды/провайдеры."""
    m, ctx = _activate(mgr)
    row = ctx.db.query("SELECT id FROM plugins WHERE plugin_id='extplug'")[0]["id"]
    ctx.db.execute("DELETE FROM plugins WHERE id=?", (row,))
    assert ctx.db.query("SELECT * FROM plugin_commands") == []
    assert ctx.db.query("SELECT * FROM plugin_providers") == []


def test_manifest_rejects_colon_in_id(mgr):
    """Finding 7: id плагина с «:» отклоняется (иначе partition в run_search_action маршрутизирует неверно)."""
    m, ctx, tmp_path = mgr
    d = tmp_path / "plugins" / "badid"                  # валидное имя каталога (":" недопустим в именах на Windows)
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": "bad:id", "name": "Bad", "version": "1.0.0", "entry": "plugin.py",
        "author": "qa", "description": "x", "permissions": []}), encoding="utf-8")
    (d / "plugin.py").write_text("def activate(ctx): pass\n", encoding="utf-8")
    items = m.discover()
    bad = next(i for i in items if i["manifest"] and i["manifest"].get("id") == "bad:id")
    assert any("id" in e for e in bad["errors"])


def test_router_plugin_title_with_yo(window, app_ctx):
    """Finding 9: title плагина с «ё» матчит нормализованный запрос («отчёт» == «отчет»)."""
    from nexus.core.control import CommandRouter
    body = '''
def activate(ctx):
    ctx.register_command("rep", "отчёт", lambda pctx: "ok")
'''
    _activate_plugin_in(app_ctx, "repplug", body)
    assert CommandRouter(app_ctx, None).route("отчет")["action"] == ("plugin_command", "repplug:rep")
