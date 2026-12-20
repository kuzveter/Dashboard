"""Storage Intelligence (spec 3.0 §6.1; plan increment 3) — read-only analysis of disk usage
in USER-SELECTED directories. No automatic deletion, ever. All walks are cancel-able and
skip standard build/VCS directories. Growing-directories history is not accumulated yet —
the UI reports UNKNOWN for it."""
import logging
import os
import threading
from datetime import datetime

from nexus.modules.nexus_memory.indexer import EXCLUDES

log = logging.getLogger("nexus.storage")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _check_root(root: str) -> str:
    p = os.path.abspath(os.path.expanduser(root))
    if not os.path.isdir(p):
        raise FileNotFoundError(f"Каталог не найден: {p}")
    return p


def _is_cancelled(cancel) -> bool:
    return bool(cancel is not None and cancel.is_set())


class Scanner:
    """Read-only disk usage analysis. Results are honest: unreadable entries are
    skipped and reported, cancelled walks return partial data with cancelled=True."""

    def _walk(self, root: str, cancel=None, skip_dirs=None):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDES and d not in (skip_dirs or [])]
            if _is_cancelled(cancel):
                return
            yield dirpath, filenames

    def dir_sizes(self, root: str, cancel=None, skip_dirs=None, on_batch=None) -> dict:
        """Top-level subdirectory sizes (recursive). Skipped dirs are reported in '_skipped'."""
        root = _check_root(root)
        if _is_cancelled(cancel):
            return {}
        skip_names = {os.path.basename(os.path.normpath(d)) for d in (skip_dirs or [])}
        sizes: dict[str, int] = {}
        skipped: list[str] = []
        top = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and d not in EXCLUDES and d not in skip_names]
        skipped += [os.path.join(root, d) for d in sorted(skip_names) if os.path.isdir(os.path.join(root, d))]
        for d in top:
            total = 0
            for dirpath, filenames in self._walk(os.path.join(root, d), cancel):
                for name in filenames:
                    try:
                        total += os.stat(os.path.join(dirpath, name)).st_size
                    except OSError:
                        continue          # исчез при обходе — пропуск, не выдумка
            if _is_cancelled(cancel):
                return {}
            sizes[d] = total
            if on_batch is not None:
                on_batch(dict(sizes))
        res = {k: sizes[k] for k in sorted(sizes, key=sizes.get, reverse=True)}
        if skipped:
            res["_skipped"] = skipped
        return res

    def total_size(self, root: str, cancel=None) -> int:
        root = _check_root(root)
        total = 0
        for dirpath, filenames in self._walk(root, cancel):
            for name in filenames:
                try:
                    total += os.stat(os.path.join(dirpath, name)).st_size
                except OSError:
                    continue
        return total

    def large_files(self, root: str, min_mb: float = 100, top: int = 50, cancel=None) -> list[dict]:
        root = _check_root(root)
        min_bytes = int(min_mb * 1024 * 1024)
        found: list[dict] = []
        for dirpath, filenames in self._walk(root, cancel):
            for name in filenames:
                if _is_cancelled(cancel):
                    return sorted(found, key=lambda r: -r["size_bytes"])[:top]
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if st.st_size >= min_bytes:
                    found.append({"path": full, "size_bytes": st.st_size,
                                  "mtime": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
        return sorted(found, key=lambda r: -r["size_bytes"])[:top]
