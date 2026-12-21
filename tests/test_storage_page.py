"""Storage Intelligence page (plan Task 3): overview, large files, duplicates."""
from nexus.core.application import AppContext
from nexus.ui.main_window import MainWindow
from nexus.ui.pages.storage_intelligence_page import StoragePage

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


def pump(n=3):
    from PySide6.QtWidgets import QApplication
    import time
    for _ in range(n):
        QApplication.processEvents(); time.sleep(0.15)


def make_tree(tmp_path):
    root = tmp_path / "data"
    (root / "videos").mkdir(parents=True)
    (root / "videos" / "movie.bin").write_bytes(b"x" * 3000)
    (root / "videos" / "a.bin").write_bytes(b"same")
    (root / "videos" / "b.bin").write_bytes(b"same")
    return root


def test_overview_async(window, mini_ctx, qtbot, tmp_path):
    page = window.pages["storage_intelligence"]
    root = make_tree(tmp_path)
    page.dir_input.setText(str(root))
    page.refresh_overview()
    qtbot.waitUntil(lambda: page.overview_t.rowCount() >= 1, timeout=5000)
    assert page.overview_t.item(0, 0).text() == "videos"
    qtbot.waitUntil(lambda: "UNKNOWN" in page.growth_l.text(), timeout=3000)


def test_large_files_tab(window, mini_ctx, qtbot, tmp_path):
    page = window.pages["storage_intelligence"]
    root = make_tree(tmp_path)
    page.tabs.setCurrentIndex(1)
    page.large_dir.setText(str(root))
    page.large_min.setValue(0.001)
    page.refresh_large()
    qtbot.waitUntil(lambda: page.large_t.rowCount() == 1, timeout=5000)
    assert page.large_t.item(0, 0).text().endswith("movie.bin")


def test_duplicates_tab(window, mini_ctx, qtbot, tmp_path):
    page = window.pages["storage_intelligence"]
    root = make_tree(tmp_path)
    page.tabs.setCurrentIndex(2)
    page.dup_dir.setText(str(root))
    page.run_duplicates_ui(str(root))
    qtbot.waitUntil(lambda: "групп" in page.dup_status.text().lower() or "групп" in page.dup_status.text(), timeout=10000)
    assert page.dup_t.rowCount() == 2                     # группа из 2 файлов = 2 строки


def test_duplicates_guard(window, mini_ctx, qtbot, tmp_path):
    import threading
    page = window.pages["storage_intelligence"]
    root = make_tree(tmp_path)
    page.tabs.setCurrentIndex(2)
    page.dup_dir.setText(str(root))
    inflight = threading.Event()
    page._dup_running = True
    page._dup_cancel = threading.Event()
    page.run_duplicates_ui(str(root))
    assert "уже" in page.dup_status.text()
    page._dup_running = False
    page._dup_cancel.set()


def test_router_and_registry(mini_ctx):
    from nexus.core.control import CommandRouter
    from nexus.core import module_registry as reg
    assert reg.get("storage_intelligence").implemented
    r = CommandRouter(mini_ctx, None).route("найди большие файлы")
    assert r["action"] == ("page", "storage_intelligence")
    assert CommandRouter(mini_ctx, None).route("открой хранилище")["action"] == ("page", "storage_intelligence")


def test_mainwindow_page(window, mini_ctx, qtbot):
    window.show_page("storage_intelligence")
    pump(2)
    assert window.stack.currentWidget() is window.pages["storage_intelligence"]
