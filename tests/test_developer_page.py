"""Environment & Developer Center page (plan Task 2)."""
from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow
from nexus.ui.pages.developer_center_page import DeveloperCenterPage

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(mini_ctx, qapp):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


def test_tools_tab_populates(window, mini_ctx, qtbot, monkeypatch):
    from nexus.adapters import development as dev
    monkeypatch.setattr(dev, "detect_all", lambda runner=None, which=None, vswhere_path=None:
                        [{"id": "python", "title": "Python", "found": True, "version": "3.12.10",
                          "path": r"C:\py\python.exe", "source": "PATH", "status": "OK"}])
    page = window.pages["developer_center"]
    page.tabs.setCurrentIndex(0)
    page.refresh_tools()
    qtbot.waitUntil(lambda: page.tools_t.rowCount() == 1, timeout=5000)
    assert page.tools_t.item(0, 0).text() == "Python"
    assert page.tools_t.item(0, 1).text() == "3.12.10"


def test_projects_tab_and_git_status(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    from nexus.adapters import development as dev
    monkeypatch.setattr(dev, "git_status", lambda path, **k:
                        {"path": path, "is_repo": True, "branch": "main", "dirty": 2,
                         "ahead": 0, "behind": 0, "last_commit": "2026-12-20T12:00:00"})
    mini_ctx.db.execute("INSERT INTO projects(name, path) VALUES(?, ?)", ("Demo", str(tmp_path)))
    page = window.pages["developer_center"]
    page.tabs.setCurrentIndex(1)
    page.refresh_projects()
    qtbot.waitUntil(lambda: page.projects_t.rowCount() == 1, timeout=5000)
    page.projects_t.selectRow(0)
    page.refresh_git()
    qtbot.waitUntil(lambda: "main" in page.git_l.text(), timeout=5000)
    assert "2" in page.git_l.text()


def test_quick_launch_logs_activity(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    logged = []
    monkeypatch.setattr(mini_ctx.db, "log_activity", lambda action, result, source="ui": logged.append(action))
    monkeypatch.setattr("nexus.ui.pages.developer_center_page.pu.open_terminal", lambda folder: None)
    mini_ctx.db.execute("INSERT INTO projects(name, path) VALUES(?, ?)", ("Demo", str(tmp_path)))
    page = window.pages["developer_center"]
    page.tabs.setCurrentIndex(1)
    page.refresh_projects()
    qtbot.waitUntil(lambda: page.projects_t.rowCount() == 1, timeout=5000)
    page.projects_t.selectRow(0)
    page.launch_terminal()
    assert logged and "terminal" in logged[0]


def test_router_and_registry(mini_ctx):
    from nexus.core import module_registry as reg
    from nexus.core.control import CommandRouter
    assert reg.get("developer_center").implemented
    r = CommandRouter(mini_ctx, None).route("проверь окружение")
    assert r["action"] == ("page", "developer_center")
    assert CommandRouter(mini_ctx, None).route("открой инструменты")["action"] == ("page", "developer_center")


def test_mainwindow_page(window, mini_ctx, qtbot):
    window.show_page("developer_center")
    assert window.stack.currentWidget() is window.pages["developer_center"]


def test_router_gde_tool_vs_noise(mini_ctx):
    """Finding 4: «где git» → developer_center; «где бэкапы» → НЕ developer_center."""
    from nexus.core.control import CommandRouter
    assert CommandRouter(mini_ctx, None).route("где git")["action"] == ("page", "developer_center")
    r = CommandRouter(mini_ctx, None).route("где бэкапы")
    assert r["action"] != ("page", "developer_center")
