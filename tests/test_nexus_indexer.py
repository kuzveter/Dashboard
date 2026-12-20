"""NEXUS MEMORY: FileIndexer — metadata-only index over user-selected directories (plan Task 2)."""
import os
import threading

from nexus.core.application import AppContext
from nexus.modules.nexus_memory.indexer import FileIndexer

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path / "ctxdata")          # данные NEXUS отдельно от индексируемого каталога


@pytest.fixture
def workdir(tmp_path):
    root = tmp_path / "work"
    (root / "a").mkdir(); (root / "a" / "b").mkdir()
    (root / "a" / "b" / "report_final.txt").write_text("x")
    (root / "a" / "notes.md").write_text("x")
    (root / ".git").mkdir(); (root / ".git" / "config").write_text("x")
    (root / "node_modules").mkdir(); (root / "node_modules" / "y.js").write_text("x")
    (root / ".venv").mkdir(); (root / ".venv" / "z.py").write_text("x")
    return root


def test_add_location_idempotent(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    assert idx.add_location(str(workdir)) == lid            # UNIQUE path
    assert len(idx.locations()) == 1
    with pytest.raises(ValueError):
        idx.add_location(str(workdir / "no_such_dir"))


def test_scan_counts_metadata_and_skips_excludes(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    res = idx.scan(lid)
    assert res["files"] == 2 and res["cancelled"] is False
    rows = idx.search_files("report")
    assert rows and rows[0]["ext"] == ".txt" and rows[0]["size_bytes"] == 1
    assert idx.search_files("y.js") == []                    # node_modules исключён
    loc = [l for l in idx.locations() if l["id"] == lid][0]
    assert loc["files"] == 2 and loc["indexed_at"]


def test_rescan_updates_without_duplicates(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    idx.scan(lid)
    (workdir / "new_file.csv").write_text("x")
    idx.scan(lid)
    assert idx.indexed_stats()["files"] == 3
    assert len(mini_ctx.db.query("SELECT id FROM knowledge_files")) == 3


def test_disabled_location_cannot_scan(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    idx.set_enabled(lid, False)
    with pytest.raises(ValueError):
        idx.scan(lid)


def test_remove_location_cascades(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    idx.scan(lid)
    idx.remove_location(lid)
    assert idx.locations() == []
    assert mini_ctx.db.query("SELECT id FROM knowledge_files") == []


def test_scan_cancelled_before_start(mini_ctx, workdir):
    idx = FileIndexer(mini_ctx.db)
    lid = idx.add_location(str(workdir))
    cancel = threading.Event(); cancel.set()
    res = idx.scan(lid, cancel=cancel)
    assert res["cancelled"] is True and res["files"] == 0


def test_scan_missing_directory_is_honest(mini_ctx, tmp_path):
    idx = FileIndexer(mini_ctx.db)
    gone = tmp_path / "gone"
    gone.mkdir()
    lid = idx.add_location(str(gone))
    gone.rmdir()
    with pytest.raises(FileNotFoundError):
        idx.scan(lid)
