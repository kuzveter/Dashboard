"""Storage Intelligence: Scanner — dir sizes and large files (plan Task 1)."""
import threading

from nexus.core.application import AppContext
from nexus.modules.storage_intelligence.service import Scanner

import pytest


@pytest.fixture
def mini_ctx(tmp_path):
    return AppContext(base=tmp_path / "ctxdata")


@pytest.fixture
def workdir(tmp_path):
    root = tmp_path / "data"
    (root / "videos").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "videos" / "movie.bin").write_bytes(b"x" * 3000)
    (root / "videos" / "clip.bin").write_bytes(b"x" * 1500)
    (root / "docs" / "a.txt").write_bytes(b"x" * 200)
    (root / ".git").mkdir(); (root / ".git" / "obj").write_bytes(b"x" * 5000)
    return root


def test_dir_sizes_streaming(mini_ctx, workdir):
    s = Scanner()
    sizes = s.dir_sizes(str(workdir))
    assert sizes["videos"] == 4500
    assert sizes["docs"] == 200
    assert ".git" not in sizes                                    # исключения не обходятся
    assert s.total_size(str(workdir)) == 4700


def test_dir_sizes_skips_unreadable(mini_ctx, workdir):
    s = Scanner()
    locked = workdir / "locked"
    locked.mkdir()
    res = s.dir_sizes(str(workdir), skip_dirs=[locked])
    assert "locked" not in res and res.get("_skipped") == [str(locked)]


def test_large_files_top_and_min_mb(mini_ctx, workdir):
    s = Scanner()
    big = s.large_files(str(workdir), min_mb=0.001, top=2)
    assert len(big) == 2
    assert big[0]["path"].endswith("movie.bin") and big[0]["size_bytes"] == 3000
    assert s.large_files(str(workdir), min_mb=0.01) == []         # всё меньше порога


def test_cancelled_before_start(mini_ctx, workdir):
    s = Scanner()
    cancel = threading.Event(); cancel.set()
    assert s.large_files(str(workdir), cancel=cancel) == []
    assert s.dir_sizes(str(workdir), cancel=cancel) == {}


def test_missing_directory_is_honest(mini_ctx, tmp_path):
    s = Scanner()
    with pytest.raises(FileNotFoundError):
        s.dir_sizes(str(tmp_path / "gone"))
    with pytest.raises(FileNotFoundError):
        s.large_files(str(tmp_path / "gone"))
