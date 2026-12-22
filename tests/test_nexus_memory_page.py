"""NEXUS MEMORY page (plan Tasks 4–5): knowledge tab, indexing tab, export."""
import json

from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow
from nexus.ui.pages.nexus_memory_page import NexusMemoryPage

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    ctx = AppContext(base=tmp_path / "ctxdata")
    ctx.config.set("close_to_tray", False)
    return ctx


@pytest.fixture
def window(mini_ctx):
    w = MainWindow(mini_ctx)
    w.show()
    yield w
    w.close()


def pump(n=3):
    from PySide6.QtWidgets import QApplication
    import time
    for _ in range(n):
        QApplication.processEvents(); time.sleep(0.15)


def test_page_builds_and_shows(mini_ctx, qtbot):
    page = NexusMemoryPage(mini_ctx)
    qtbot.addWidget(page)
    page.on_show()
    qtbot.waitUntil(lambda: "пусто" in page.stats_l.text() or "Заметка" in page.stats_l.text(), timeout=5000)


def test_add_note_and_search(mini_ctx, qtbot, monkeypatch):
    page = NexusMemoryPage(mini_ctx)
    qtbot.addWidget(page)
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText",
                        staticmethod(lambda *a, **k: ("Как сбросить кеш nvidia", True)))
    page.add_note()
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText",
                        staticmethod(lambda *a, **k: ("Совсем другое", True)))
    page.add_note()
    assert page.items_t.rowCount() == 2
    page.search.setText("nvidia")
    page.refresh_items()
    assert page.items_t.rowCount() == 1
    page.search.setText("")
    page.refresh_items()
    assert page.items_t.rowCount() == 2


def test_note_editing_writes_history(mini_ctx, qtbot):
    page = NexusMemoryPage(mini_ctx)
    qtbot.addWidget(page)
    iid = page.store.add_item("note", "Заметка про диск")
    page.refresh_items()
    page._select(iid)
    page.note_edit.setPlainText("диск C заполнен на 91%")
    page.tags_edit.setText("диски, контроль")
    page.save_detail()
    it = page.store.item(iid)
    assert it["note"] == "диск C заполнен на 91%"
    assert sorted(it["tags"]) == ["диски", "контроль"]
    assert len(it["changes"]) >= 1


def test_mainwindow_has_memory_page(window, mini_ctx, qtbot):
    assert "nexus_memory" in window.pages
    window.show_page("nexus_memory")
    pump(2)
    assert window.stack.currentWidget() is window.pages["nexus_memory"]
    assert not window.pages["nexus_memory"].__class__.__name__ == "NotImplementedPage"


def test_index_tab_add_scan_search_export(window, mini_ctx, qtbot, tmp_path):
    work = tmp_path / "docs"
    (work / "sub").mkdir(parents=True)
    (work / "nvidia_setup.md").write_text("x")
    (work / "sub" / "deep.csv").write_text("x")
    page = window.pages["nexus_memory"]
    page.tabs.setCurrentIndex(1)
    page.add_location_ui(str(work))
    assert page.loc_t.rowCount() == 1
    page.loc_t.selectRow(0)                     # без выбора rescan покажет модальный info
    page.rescan()
    qtbot.waitUntil(lambda: "завершён" in page.index_status.text().lower(), timeout=10000)
    assert "2 файлов" in page.index_status.text()
    page.search_files_ui.__self__  # method exists
    page.index_status.setText("")
    rows = page.fileindex.search_files("nvidia")
    assert rows and rows[0]["ext"] == ".md"
    out = tmp_path / "export.json"
    page.export_ui(str(out))
    qtbot.waitUntil(lambda: "Экспортировано" in page.index_status.text(), timeout=8000)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "items" in data and "tags" in data and "exported_at" in data


def test_export_ui_non_blocking(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    """deferred-minor fix: экспорт вне GUI-потока — export_ui возвращает до записи файла."""
    import time
    page = window.pages["nexus_memory"]
    out = tmp_path / "export.json"
    called = []
    def slow_export():
        called.append(1)
        time.sleep(0.4)
        return {"items": [], "tags": []}
    monkeypatch.setattr(page.store, "export_json", slow_export)
    page.export_ui(str(out))
    assert not out.exists()          # export_ui не заблокировал GUI — файл ещё не записан
    qtbot.waitUntil(lambda: out.exists(), timeout=5000)
    assert called


def test_clear_keeps_locations(window, mini_ctx, qtbot, monkeypatch, tmp_path):
    work = tmp_path / "docs2"
    work.mkdir()
    (work / "a.txt").write_text("x")
    page = window.pages["nexus_memory"]
    page.add_location_ui(str(work))
    page.store.add_item("note", "заметка")
    monkeypatch.setattr("nexus.ui.pages.nexus_memory_page.confirm", lambda *a, **k: True)
    page.clear_ui()
    assert page.store.items() == []
    assert len(page.fileindex.locations()) == 1
    assert "очищена" in page.index_status.text()
