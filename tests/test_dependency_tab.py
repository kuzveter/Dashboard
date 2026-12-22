"""Dependency Intelligence tab (plan Task 2): project stack ↔ tools, missing components."""
from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow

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


def _tools(**found):
    return [{"id": tid, "title": tid, "found": f, "version": "1.0" if f else None,
             "path": "x" if f else None, "source": "PATH", "status": "OK" if f else "UNAVAILABLE"}
            for tid, f in found.items()]


def test_dependency_tab_exists(window, mini_ctx):
    page = window.pages["developer_center"]
    assert "Зависимости" in [page.tabs.tabText(i) for i in range(page.tabs.count())]


def test_dependency_tab_analyzes_real_project(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    from nexus.adapters import development as dev
    proj = tmp_path / "pyproj"
    proj.mkdir()
    (proj / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    mini_ctx.projects.add_manual(str(proj))

    monkeypatch.setattr(dev, "detect_all", lambda: _tools(python=True, pip=True, git=True))
    monkeypatch.setattr(dev, "detect_msvc", lambda: {"id": "msvc", "found": False, "status": "UNAVAILABLE", "detail": ""})
    monkeypatch.setattr(dev, "path_conflicts", lambda: {"entries": [], "duplicates": []})

    page = window.pages["developer_center"]
    page.tabs.setCurrentIndex([page.tabs.tabText(i) for i in range(page.tabs.count())].index("Зависимости"))
    page.refresh_deps()
    qtbot.waitUntil(lambda: page.deps_t.rowCount() == 1, timeout=8000)
    row = [page.deps_t.item(0, col).text() for col in range(6)]
    assert row[1] == "Python"                 # стек
    assert row[3] == "Python, pip"            # требуется (titles, не id)
    assert row[4] == "нет"                    # ничего не falta
    assert row[5] == "всё есть"


def test_dependency_tab_missing_component(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    from nexus.adapters import development as dev
    proj = tmp_path / "rustproj"
    proj.mkdir()
    (proj / "Cargo.toml").write_text("[package]\nname='x'\n", encoding="utf-8")
    mini_ctx.projects.add_manual(str(proj))
    monkeypatch.setattr(dev, "detect_all", lambda: _tools(cargo=False, rustc=False))
    monkeypatch.setattr(dev, "detect_msvc", lambda: {"id": "msvc", "found": False, "status": "UNAVAILABLE", "detail": ""})
    monkeypatch.setattr(dev, "path_conflicts", lambda: {"entries": [], "duplicates": []})
    page = window.pages["developer_center"]
    page.refresh_deps()
    qtbot.waitUntil(lambda: page.deps_t.rowCount() == 1, timeout=8000)
    assert page.deps_t.item(0, 4).text() == "Rust Cargo, Rustc"     # недостающие компоненты (titles)
    assert page.deps_t.item(0, 5).text() == "не хватает"


def test_router_dependency_commands(mini_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(mini_ctx, None)
    assert r.route("зависимости проекта")["action"] == ("page", "developer_center")
    assert r.route("зависимости")["action"] == ("page", "developer_center")
    assert r.route("что нужно для проекта")["action"] == ("page", "developer_center")


def test_developer_center_still_builds(window, mini_ctx):
    window.show_page("developer_center")
    assert window.stack.currentWidget() is window.pages["developer_center"]


def test_router_open_dependencies(mini_ctx):
    """Finding 3: «открой зависимости» → developer_center (через алиас)."""
    from nexus.core.control import CommandRouter
    r = CommandRouter(mini_ctx, None)
    assert r.route("открой зависимости")["action"] == ("page", "developer_center")
