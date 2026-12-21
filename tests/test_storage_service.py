"""Storage Intelligence: Scanner — dir sizes and large files (plan Task 1)."""
import sys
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
    res = s.dir_sizes(str(workdir), cancel=cancel)
    assert res.get("_cancelled") is True               # частичные данные с честным флагом


def test_missing_directory_is_honest(mini_ctx, tmp_path):
    s = Scanner()
    with pytest.raises(FileNotFoundError):
        s.dir_sizes(str(tmp_path / "gone"))
    with pytest.raises(FileNotFoundError):
        s.large_files(str(tmp_path / "gone"))


def test_duplicates_groups_and_progress(mini_ctx, tmp_path):
    s = Scanner()
    root = tmp_path / "dup"
    (root / "one").mkdir(parents=True); (root / "two").mkdir()
    (root / "one" / "a.bin").write_bytes(b"same-content-123")
    (root / "two" / "b.bin").write_bytes(b"same-content-123")
    (root / "unique.bin").write_bytes(b"different!")
    (root / "empty.bin").write_bytes(b"")
    progress = []
    res = s.find_duplicates(str(root), on_progress=lambda n: progress.append(n))
    assert len(res["groups"]) == 1 and len(res["groups"][0]) == 2
    paths = sorted(g["path"] for g in res["groups"][0])
    assert paths[0].endswith("a.bin") and paths[1].endswith("b.bin")
    assert res["cancelled"] is False
    assert progress and progress[-1] >= 3          # уникальный+2 кандидата+прочее
    assert res["wasted_bytes"] == 16


def test_duplicates_cancelled(mini_ctx, tmp_path):
    s = Scanner()
    root = tmp_path / "dup2"
    root.mkdir(); (root / "f.bin").write_bytes(b"x" * 10)
    cancel = threading.Event(); cancel.set()
    res = s.find_duplicates(str(root), cancel=cancel)
    assert res["cancelled"] is True and res["groups"] == []


def test_duplicates_missing_dir(mini_ctx, tmp_path):
    s = Scanner()
    with pytest.raises(FileNotFoundError):
        s.find_duplicates(str(tmp_path / "gone"))


def test_ps_timeout_returns_none_quickly():
    """Регрессия флаки-висания: powershell-грандчайлд держал пайп после TimeoutExpired."""
    from nexus.adapters.hardware.queries import _ps
    import time as _t
    if sys.platform != "win32":
        return
    t0 = _t.monotonic()
    out = _ps("Start-Sleep -Seconds 30", timeout=0.5)
    elapsed = _t.monotonic() - t0
    assert out is None and elapsed < 10


def test_ps_normal_output():
    from nexus.adapters.hardware.queries import _ps
    if sys.platform != "win32":
        return
    assert _ps("Write-Output hello", timeout=15).strip() == "hello"
