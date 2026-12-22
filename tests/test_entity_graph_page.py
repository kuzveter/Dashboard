"""Entity graph page (plan Task 2): visual graph + connections table + related lookup + router.
Runtime rendering is tested with a fixed graph (deterministic); the real knowledge/sync path is
tested with build_graph forced to include_runtime=False (no slow machine-dependent detect_all)."""
from nexus.core.application import AppContext
from nexus.modules.nexus_memory.store import KnowledgeStore
from nexus.ui.main_window import MainWindow

import pytest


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


@pytest.fixture
def no_runtime(monkeypatch):
    """Force build_graph to knowledge-only (include_runtime=False, no tools/procs) — deterministic,
    avoids slow machine-dependent detect_all in page rendering tests."""
    from nexus.modules.entity_graph import service as eg
    real = eg.build_graph
    monkeypatch.setattr(eg, "build_graph",
                        lambda ctx, **kw: real(ctx, include_runtime=False, tools=[], procs=[]))


def _seed(store):
    a = store.add_item("project", "Proj A", ref="project:1")
    b = store.add_item("app", "App B", ref="app:2")
    c = store.add_item("note", "Note C")
    store.link(a, b)
    store.set_tags(a, ["python"]); store.set_tags(b, ["python"]); store.set_tags(c, ["python"])
    return a, b, c


def test_entity_graph_page_builds_and_renders(window, app_ctx, qtbot, no_runtime):
    from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsTextItem
    store = KnowledgeStore(app_ctx.db)
    _seed(store)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Узлов: 3" in page.status_l.text(), timeout=8000)
    assert page.conn_t.rowCount() == 3
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsTextItem)]) == 3
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsLineItem)]) == 3


def test_entity_graph_empty(window, app_ctx, qtbot, no_runtime):
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Граф пуст" in page.status_l.text() or "Узлов: 0" in page.status_l.text(), timeout=8000)
    assert page.conn_t.rowCount() == 0


def test_entity_graph_related_lookup(window, app_ctx, qtbot, no_runtime):
    store = KnowledgeStore(app_ctx.db)
    a, b, c = _seed(store)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: page.related_combo.count() == 3, timeout=8000)
    for i in range(page.related_combo.count()):
        if page.related_combo.itemData(i) == a:
            page.related_combo.setCurrentIndex(i)
            break
    qtbot.waitUntil(lambda: "App B" in page.related_l.text(), timeout=5000)


def test_entity_graph_relation_filter(window, app_ctx, qtbot, no_runtime):
    store = KnowledgeStore(app_ctx.db)
    a = store.add_item("note", "A"); b = store.add_item("note", "B"); c = store.add_item("note", "C")
    store.link(a, b)
    store.set_tags(a, ["x"]); store.set_tags(b, ["x"]); store.set_tags(c, ["x"])
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: page.conn_t.rowCount() == 3, timeout=8000)
    page.relation_filter.setCurrentIndex(1)
    assert page.conn_t.rowCount() == 1
    page.relation_filter.setCurrentIndex(2)
    assert page.conn_t.rowCount() == 2


def test_entity_graph_syncs_catalog_to_nodes(window, app_ctx, qtbot, no_runtime):
    app_ctx.db.execute("INSERT INTO applications(name, path, source, discovered_at) VALUES(?,?,?,?)",
                       ("MyApp", r"C:\apps\myapp.exe", "test", "2026-12-20T00:00:00"))
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: bool(page._graph.get("nodes")), timeout=8000)
    titles = [n["title"] for n in page._graph["nodes"]]
    assert "MyApp" in titles


def test_entity_graph_navigable(window, app_ctx, no_runtime):
    window.show_page("entity_graph")
    assert window.stack.currentWidget() is window.pages["entity_graph"]
    from nexus.ui.pages.base import NotImplementedPage
    assert not isinstance(window.pages["entity_graph"], NotImplementedPage)


# ---- router (no graph build) ----
def test_entity_graph_router(app_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("граф сущностей")["action"] == ("page", "entity_graph")
    assert r.route("связи данных")["action"] == ("page", "entity_graph")
    assert r.route("открой граф")["action"] == ("page", "entity_graph")


def test_router_grafik_not_entity_graph(app_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("график")["action"] is None
    assert r.route("график загрузки")["action"] is None
    assert r.route("граф сущностей")["action"] == ("page", "entity_graph")


# ---- runtime rendering (fixed graph with runtime nodes; deterministic) ----
_RUNTIME_GRAPH = {
    "nodes": [
        {"id": 1, "kind": "project", "title": "Proj", "ref": "project:1"},
        {"id": "tool:python", "kind": "tool", "title": "Python", "ref": "tool:python"},
        {"id": "proc:100", "kind": "process", "title": "python.exe", "ref": "proc:100"},
        {"id": "event:5", "kind": "event", "title": "launch MyApp", "ref": "event:5"},
    ],
    "edges": [
        {"from": 1, "to": "tool:python", "relation": "requires", "detail": ""},
        {"from": "proc:100", "to": 1, "relation": "in", "detail": ""},
    ],
    "stats": {"nodes": 4, "edges": 2, "links": 0, "tag_edges": 0, "skipped_tag_groups": 0,
              "by_kind": {"project": 1, "tool": 1, "process": 1, "event": 1},
              "relations": {"requires": 1, "in": 1}},
}


def test_page_requests_include_runtime(window, app_ctx, qtbot, monkeypatch):
    """Страница действительно запрашивает include_runtime=True (иначе runtime-узлы не появятся)."""
    from nexus.modules.entity_graph import service as eg
    real = eg.build_graph
    captured = {}

    def spy(ctx, **kw):
        captured.update(kw)
        return real(ctx, include_runtime=False, tools=[], procs=[])

    monkeypatch.setattr(eg, "build_graph", spy)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: bool(captured), timeout=8000)
    assert captured.get("include_runtime") is True


def test_entity_graph_runtime_render(window, app_ctx, qtbot, monkeypatch):
    """Runtime-узлы (tool/process/event) рендерятся: статус по kind, визуал, related-combo."""
    from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsTextItem
    from nexus.modules.entity_graph import service as eg
    monkeypatch.setattr(eg, "build_graph", lambda ctx, **kw: _RUNTIME_GRAPH)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Узлов: 4" in page.status_l.text(), timeout=8000)
    st = page.status_l.text()
    assert "инструментов: 1" in st and "процессов: 1" in st and "событий: 1" in st and "знаний: 1" in st
    assert "requires: 1" in st and "in: 1" in st
    # визуал: 4 узла + 2 ребра
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsTextItem)]) == 4
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsLineItem)]) == 2
    # related-combo содержит runtime-узлы
    combo_titles = [page.related_combo.itemText(i) for i in range(page.related_combo.count())]
    assert any("Инструмент" in t for t in combo_titles) and any("Процесс" in t for t in combo_titles)


def test_entity_graph_kind_filter(window, app_ctx, qtbot, monkeypatch):
    """Фильтр kind фокусирует визуал (только узлы выбранного kind)."""
    from PySide6.QtWidgets import QGraphicsTextItem
    from nexus.modules.entity_graph import service as eg
    monkeypatch.setattr(eg, "build_graph", lambda ctx, **kw: _RUNTIME_GRAPH)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Узлов: 4" in page.status_l.text(), timeout=8000)
    # фильтр «инструменты» → только 1 tool-узел в визуале
    for i in range(page.kind_filter.count()):
        if page.kind_filter.itemData(i) == "tool":
            page.kind_filter.setCurrentIndex(i)
            break
    qtbot.waitUntil(lambda: len([i for i in page.scene.items() if isinstance(i, QGraphicsTextItem)]) == 1,
                    timeout=5000)
