"""Storage Intelligence (spec 3.0 §6.1; plan increment 3) — read-only analysis of disk usage
in USER-SELECTED directories. No automatic deletion, ever. All walks are cancel-able and
skip standard build/VCS directories. Growing-directories history is not accumulated yet —
the UI reports UNKNOWN for it."""
import logging
import os
import sys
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

    def _walk(self, root: str, cancel=None, skip_dirs=None, onerror=None):
        for dirpath, dirnames, filenames in os.walk(root, onerror=onerror):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDES and d not in (skip_dirs or [])]
            if _is_cancelled(cancel):
                return
            yield dirpath, filenames

    def dir_sizes(self, root: str, cancel=None, skip_dirs=None, on_batch=None) -> dict:
        """Top-level subdirectory sizes (recursive). Cancel returns partial data with
        '_cancelled': True; access errors and user skips are listed in '_skipped'."""
        root = _check_root(root)
        if _is_cancelled(cancel):
            return {"_cancelled": True}
        skip_names = {os.path.basename(os.path.normpath(d)) for d in (skip_dirs or [])}
        sizes: dict[str, int] = {}
        skipped: list[str] = []
        try:
            entries = os.listdir(root)
        except OSError as e:
            skipped.append(f"{root}: {e}")
            entries = []
        top = [d for d in entries if os.path.isdir(os.path.join(root, d)) and d not in EXCLUDES and d not in skip_names]
        skipped += [os.path.join(root, d) for d in sorted(skip_names) if os.path.isdir(os.path.join(root, d))]
        for d in top:
            total = 0
            for dirpath, filenames in self._walk(os.path.join(root, d), cancel, onerror=lambda e: skipped.append(str(getattr(e, "filename", None) or e))):
                for name in filenames:
                    try:
                        total += os.stat(os.path.join(dirpath, name)).st_size
                    except OSError:
                        continue          # исчез при обходе — пропуск, не выдумка
            if _is_cancelled(cancel):
                res = {k: sizes[k] for k in sorted(sizes, key=sizes.get, reverse=True)}
                res["_cancelled"] = True
                if skipped:
                    res["_skipped"] = skipped
                return res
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
        import heapq
        found: list[dict] = []          # bounded top (review fix 5): heap, не весь список
        heap: list[tuple[int, str, int, str]] = []
        for dirpath, filenames in self._walk(root, cancel):
            for name in filenames:
                if _is_cancelled(cancel):
                    break
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                if st.st_size >= min_bytes:
                    entry = (st.st_size, full, st.st_mtime)
                    if len(heap) < top:
                        heapq.heappush(heap, entry)
                    elif st.st_size > heap[0][0]:
                        heapq.heapreplace(heap, entry)
        rows = sorted(heap, key=lambda e: -e[0])
        found = [{"path": p, "size_bytes": s, "mtime": datetime.fromtimestamp(m).isoformat(timespec="seconds")}
                 for s, p, m in rows]
        return found

    # ---- duplicates (on-demand only; spec 6.1: streaming hash, never auto-delete)
    def find_duplicates(self, root: str, cancel=None, on_progress=None,
                        hash_chunk: int = 1024 * 1024) -> dict:
        root = _check_root(root)
        if _is_cancelled(cancel):
            return {"groups": [], "scanned_files": 0, "cancelled": True, "wasted_bytes": 0}
        # шаг 1: группировка по размеру (только счётчики — пути не держим в памяти, review fix 4)
        by_size: dict[int, int] = {}
        scanned = 0
        for dirpath, filenames in self._walk(root, cancel):
            for name in filenames:
                if _is_cancelled(cancel):
                    return {"groups": [], "scanned_files": scanned, "cancelled": True, "wasted_bytes": 0}
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                scanned += 1
                if st.st_size > 0:
                    by_size[st.st_size] = by_size.get(st.st_size, 0) + 1
                if on_progress is not None:
                    on_progress(scanned)
        # шаг 2: пути собираем только для размеров-кандидатов; хешируем потоково чанками
        groups: list[list[dict]] = []
        wasted = 0
        skipped: list[str] = []
        candidate_sizes = {size for size, n in by_size.items() if n >= 2}
        if candidate_sizes and not _is_cancelled(cancel):
            paths_by_size: dict[int, list[str]] = {size: [] for size in candidate_sizes}
            for dirpath, filenames in self._walk(root, cancel):
                for name in filenames:
                    if _is_cancelled(cancel):
                        break
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    if st.st_size in paths_by_size:
                        paths_by_size[st.st_size].append(full)
            for size, paths in sorted(paths_by_size.items(), key=lambda kv: -kv[0]):
                if _is_cancelled(cancel):
                    break
                if len(paths) < 2:
                    continue
                by_hash: dict[str, list[str]] = {}
                for full in paths:
                    digest = self._hash_file(full, cancel, hash_chunk)
                    if _is_cancelled(cancel):
                        break
                    if digest is None:
                        continue                  # файл исчез/изменился — честный пропуск
                    try:
                        actual = os.stat(full).st_size
                    except OSError:
                        skipped.append(full)
                        continue
                    if actual != size:            # TOCTOU: размер изменился между stat и хешированием
                        skipped.append(full)
                        continue
                    by_hash.setdefault(digest, []).append(full)
                for files in by_hash.values():
                    if len(files) >= 2:
                        groups.append([{"path": p, "size_bytes": size} for p in sorted(files)])
                        wasted += size * (len(files) - 1)
        groups.sort(key=lambda g: -(g[0]["size_bytes"] * (len(g) - 1)))
        res = {"groups": groups, "scanned_files": scanned, "cancelled": _is_cancelled(cancel),
               "wasted_bytes": wasted}
        if skipped:
            res["skipped"] = skipped
        return res

    @staticmethod
    def _hash_file(full: str, cancel=None, chunk: int = 1024 * 1024) -> str | None:
        import hashlib
        h = hashlib.sha256()
        try:
            with open(full, "rb") as f:
                while True:
                    if _is_cancelled(cancel):
                        return None
                    block = f.read(chunk)
                    if not block:
                        break
                    h.update(block)
            return h.hexdigest()
        except OSError:
            return None                       # исчез при хешировании — честный пропуск
