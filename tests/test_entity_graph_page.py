"""Entity graph page (plan Task 2): visual graph + connections table + related lookup + router."""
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


def _seed(store):
    a = store.add_item("project", "Proj A", ref="project:1")
    b = store.add_item("app", "App B", ref="app:2")
    c = store.add_item("note", "Note C")
    store.link(a, b)
    store.set_tags(a, ["python"]); store.set_tags(b, ["python"]); store.set_tags(c, ["python"])
    return a, b, c


def test_entity_graph_page_builds_and_renders(window, app_ctx, qtbot):
    from PySide6.QtWidgets import QGraphicsLineItem, QGraphicsTextItem
    store = KnowledgeStore(app_ctx.db)
    a, b, c = _seed(store)
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Узлов: 3" in page.status_l.text(), timeout=8000)
    # связи: A-B (link, дедуп с тегом), A-C (tag), B-C (tag) → 3 ребра
    assert page.conn_t.rowCount() == 3
    # визуальный граф: 3 узла (текст) + 3 рёбра (линии)
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsTextItem)]) == 3
    assert len([i for i in page.scene.items() if isinstance(i, QGraphicsLineItem)]) == 3


def test_entity_graph_empty(window, app_ctx, qtbot):
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: "Граф пуст" in page.status_l.text() or "Узлов: 0" in page.status_l.text(), timeout=8000)
    assert page.conn_t.rowCount() == 0


def test_entity_graph_related_lookup(window, app_ctx, qtbot):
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


def test_entity_graph_router(app_ctx):
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("граф сущностей")["action"] == ("page", "entity_graph")
    assert r.route("связи данных")["action"] == ("page", "entity_graph")
    assert r.route("открой граф")["action"] == ("page", "entity_graph")


def test_entity_graph_navigable(window, app_ctx):
    window.show_page("entity_graph")
    assert window.stack.currentWidget() is window.pages["entity_graph"]
    from nexus.ui.pages.base import NotImplementedPage
    assert not isinstance(window.pages["entity_graph"], NotImplementedPage)


def test_router_grafik_not_entity_graph(app_ctx):
    """Finding #1: «график…» не должен误解маршрутизироваться в Entity Graph (word boundary)."""
    from nexus.core.control import CommandRouter
    r = CommandRouter(app_ctx, None)
    assert r.route("график")["action"] is None
    assert r.route("график загрузки")["action"] is None
    assert r.route("граф сущностей")["action"] == ("page", "entity_graph")   # позитив по-прежнему работает


def test_entity_graph_relation_filter(window, app_ctx, qtbot):
    store = KnowledgeStore(app_ctx.db)
    a = store.add_item("note", "A"); b = store.add_item("note", "B"); c = store.add_item("note", "C")
    store.link(a, b)                                            # link A-B
    store.set_tags(a, ["x"]); store.set_tags(b, ["x"]); store.set_tags(c, ["x"])   # tag A-B, A-C, B-C
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: page.conn_t.rowCount() == 3, timeout=8000)   # A-B(link дедуп), A-C, B-C
    page.relation_filter.setCurrentIndex(1)                    # только явные связи
    assert page.conn_t.rowCount() == 1
    page.relation_filter.setCurrentIndex(2)                    # только общие теги
    assert page.conn_t.rowCount() == 2


def test_entity_graph_syncs_catalog_to_nodes(window, app_ctx, qtbot):
    """Finding #7b: каталог программ → автосинк (on_show) → узел графа (end-to-end связь)."""
    app_ctx.db.execute("INSERT INTO applications(name, path, source, discovered_at) VALUES(?,?,?,?)",
                       ("MyApp", r"C:\apps\myapp.exe", "test", "2026-12-20T00:00:00"))
    page = window.pages["entity_graph"]
    page.on_show()
    qtbot.waitUntil(lambda: bool(page._graph.get("nodes")), timeout=8000)
    titles = [n["title"] for n in page._graph["nodes"]]
    kinds = {n["title"]: n["kind"] for n in page._graph["nodes"]}
    assert "MyApp" in titles and kinds["MyApp"] == "app"   # автосинк сделал приложение узлом графа
