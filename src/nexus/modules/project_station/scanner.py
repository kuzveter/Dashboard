"""Project detection. A marker folder is its own project unless it sits inside an already detected project
and has no .git of its own (then it is a component of that monorepo)."""
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

log = logging.getLogger("nexus.projects")

MARKERS = {
    "Python": ["pyproject.toml", "requirements.txt", "setup.py", ".venv"],
    "C++": ["CMakeLists.txt", "Makefile", "*.sln", "*.vcxproj"],
    "JavaScript": ["package.json", "pnpm-lock.yaml", "yarn.lock"],
    "Java": ["pom.xml", "build.gradle"],
    "Rust": ["Cargo.toml"],
    "PHP": ["composer.json"],
    "Go": ["go.mod"],
    "Docker": ["Dockerfile"],
    "Unity": ["ProjectSettings/ProjectVersion.txt"],
    "Git": [".git"],
}
PRIORITY = ["Unity", "Rust", "Go", "Java", "C++", "PHP", "Python", "JavaScript", "Docker", "Git"]
SKIP_DIRS = {"node_modules", ".venv", "venv", "__pycache__", ".git", "target", "build", "dist", ".idea", ".vs", "site-packages",
             "$recycle.bin", "system volume information", "windows", "program files", "program files (x86)", "programdata", "appdata"}
HEAVY = SKIP_DIRS | {"library", "temp", "obj", "bin", ".gradle", ".next", ".cache"}


@dataclass
class Detected:
    path: str
    name: str
    techs: list[str]
    type: str
    components: list[str] = field(default_factory=list)


def detect_techs(d: Path) -> list[str]:
    try:
        names = {e.name for e in os.scandir(d)}
    except OSError:
        return []
    techs = []
    for tech, marks in MARKERS.items():
        for m in marks:
            if "*" in m:
                pat = re.compile(m.replace(".", r"\.").replace("*", ".*") + "$", re.I)
                ok = any(pat.match(n) for n in names)
            elif "/" in m:
                ok = (d / m).exists()
            else:
                ok = m in names
            if ok:
                techs.append(tech)
                break
    return techs


def primary_type(techs: list[str]) -> str:
    for t in PRIORITY:
        if t in techs:
            return t
    return "Unknown"


def scan(roots: list[str], excluded: set[str] | None = None, max_depth: int = 4, cancel: threading.Event | None = None) -> list[Detected]:
    excluded = {os.path.normcase(os.path.normpath(e)) for e in (excluded or set())}
    found: list[Detected] = []
    for root in roots:
        rp = Path(root)
        if not rp.is_dir():
            log.warning("scan root unavailable: %s", root)
            continue
        _walk(rp, 0, max_depth, None, found, excluded, cancel)
    return found


def _walk(d: Path, depth: int, max_depth: int, parent: Detected | None, found: list, excluded: set, cancel):
    if cancel and cancel.is_set():
        return
    if os.path.normcase(os.path.normpath(d)) in excluded:
        return
    techs = detect_techs(d)
    cur = parent
    # a bare ".venv" or ".git" alone still counts, as does any marker
    if techs:
        if parent is not None and ".git" not in {e.name for e in _scandir(d)}:
            parent.components.append(str(d.relative_to(parent.path)))
            for t in techs:
                if t not in parent.techs and t != "Git":
                    parent.techs.append(t)
        else:
            cur = Detected(str(d), d.name, techs, primary_type(techs))
            found.append(cur)
    if depth >= max_depth:
        return
    for e in sorted(_scandir(d), key=lambda x: x.name):
        try:
            if e.is_dir(follow_symlinks=False) and e.name.lower() not in HEAVY:
                _walk(Path(e.path), depth + 1, max_depth, cur, found, excluded, cancel)
        except OSError:
            continue


def _scandir(d: Path):
    try:
        return list(os.scandir(d))
    except OSError as e:
        log.warning("no access: %s (%s)", d, e)
        return []


def project_stats(path: str, cap: int = 20000) -> dict:
    count = size = 0
    last = 0.0
    capped = False
    for root, dirs, files in os.walk(path):
        dirs[:] = [x for x in dirs if x.lower() not in HEAVY]
        for f in files:
            count += 1
            try:
                st = os.stat(os.path.join(root, f))
                size += st.st_size
                last = max(last, st.st_mtime)
            except OSError:
                pass
            if count >= cap:
                capped = True
                break
        if capped:
            break
    return {"files": count, "size": size, "approx": capped,
            "last_modified": datetime.fromtimestamp(last).isoformat(timespec="seconds") if last else None}


def git_status(path: str) -> dict | None:
    if not (Path(path) / ".git").exists() or not shutil.which("git"):
        return None
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        b = subprocess.run(["git", "-C", path, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5, **kw)
        s = subprocess.run(["git", "-C", path, "status", "--porcelain"], capture_output=True, text=True, timeout=10, **kw)
        if b.returncode or s.returncode:
            return None
        return {"branch": b.stdout.strip(), "dirty": len([l for l in s.stdout.splitlines() if l.strip()])}
    except (OSError, subprocess.TimeoutExpired):
        return None
