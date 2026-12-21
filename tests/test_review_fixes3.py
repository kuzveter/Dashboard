"""Review-fix pass for Storage Intelligence (final review findings 1-3, 7, 8)."""
import threading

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


def test_duplicates_rerun_after_completion(window, mini_ctx, qtbot, tmp_path):
    """Finding 1 (Critical): after a completed scan the guard must allow a re-run."""
    page = window.pages["storage_intelligence"]
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.bin").write_bytes(b"same")
    (root / "b.bin").write_bytes(b"same")
    page.run_duplicates_ui(str(root))
    qtbot.waitUntil(lambda: getattr(page, "_dup_running", False) is False, timeout=10000)
    page.run_duplicates_ui(str(root))                 # второй запуск — не «уже выполняется»
    assert "уже" not in page.dup_status.text()


def test_cancel_button_sets_event(window, mini_ctx, qtbot):
    """Finding 1 (Critical): «Отменить» реально ставит cancel-событие дубликатов."""
    page = window.pages["storage_intelligence"]
    page.tabs.setCurrentIndex(2)
    ev = threading.Event()
    page._dup_cancel = ev
    page._cancel_key("dup")
    assert ev.is_set()


def test_large_cancel_event_reaches_scanner(window, mini_ctx, qtbot, tmp_path):
    """Finding 2 (Critical): «Отменить» на вкладке больших файлов ставит cancel,
    и scanner.large_files получает событие."""
    page = window.pages["storage_intelligence"]
    root = tmp_path / "data"
    root.mkdir(); (root / "a.txt").write_bytes(b"x" * 3000)
    page.tabs.setCurrentIndex(1)
    page.large_dir.setText(str(root))
    seen = {}
    orig = page.scanner.large_files
    def spy(root_arg, min_mb=100, top=50, cancel=None):
        seen["cancel"] = cancel
        return orig(root_arg, min_mb=min_mb, top=top, cancel=cancel)
    page.scanner.large_files = spy
    page.refresh_large()
    qtbot.waitUntil(lambda: "cancel" in seen, timeout=5000)
    assert isinstance(seen["cancel"], threading.Event)
    page._cancel_key("large")
    assert page._cancel_large.is_set()


def test_duplicate_toctou_skip(mini_ctx, tmp_path, monkeypatch):
    """Finding 3 (Important): файл, изменившийся между stat и хешированием, пропускается честно."""
    from nexus.modules.storage_intelligence.service import Scanner
    s = Scanner()
    root = tmp_path / "toctou"
    root.mkdir()
    (root / "x.bin").write_bytes(b"same")
    (root / "y.bin").write_bytes(b"same")
    orig_hash = Scanner.__dict__["_hash_file"].__func__
    def shrinking(self, full, cancel=None, chunk=1024 * 1024):
        if full.endswith("x.bin"):
            open(full, "wb").close()              # файл уменьшился до хеширования
        return orig_hash(full, cancel, chunk)
    monkeypatch.setattr(Scanner, "_hash_file", shrinking)
    res = s.find_duplicates(str(root))
    assert res["groups"] == []                    # пара больше не кандидат
    assert res.get("skipped") and any(p.endswith("x.bin") for p in res["skipped"])


def test_walk_onerror_recorded(mini_ctx, tmp_path, monkeypatch):
    """Finding 7 (Important): ошибки доступа при обходе фиксируются в _skipped."""
    import os as _os
    from nexus.modules.storage_intelligence import service as svc
    s = svc.Scanner()
    root = tmp_path / "denied"
    (root / "sub").mkdir(parents=True); (root / "sub" / "f.txt").write_bytes(b"x")
    real_walk = _os.walk
    def walk_with_error(path, onerror=None, *a, **k):
        if onerror is not None:
            onerror(OSError(13, "denied", str(root / "locked")))
        yield from real_walk(path, onerror=None, *a, **k)
    monkeypatch.setattr(svc.os, "walk", walk_with_error)
    res = s.dir_sizes(str(root))
    assert res.get("_skipped") and "denied" in res["_skipped"][0]


def test_overview_shows_skipped_and_total(window, mini_ctx, qtbot, monkeypatch):
    """Finding 8 (Important) + minor 13: _skipped не выбрасывается, показывается сумма."""
    page = window.pages["storage_intelligence"]
    monkeypatch.setattr(page.scanner, "dir_sizes",
                        lambda root, cancel=None, skip_dirs=None, on_batch=None:
                        {"videos": 3000, "docs": 200, "_skipped": ["X:\\locked"]})
    page.dir_input.setText("C:\\fake")
    page.refresh_overview()
    qtbot.waitUntil(lambda: "пропущено" in page.overview_l.text().lower(), timeout=5000)
    assert "3.1 КБ" in page.overview_l.text()     # честная сумма в человекочитаемом виде
    assert "Пропущено каталогов: 1" in page.overview_l.text()
    assert page.overview_t.rowCount() == 2
