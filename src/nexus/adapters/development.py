"""Development environment adapter (spec 3.0 §6.4/§6.9/§6.10; plan increment 4).
Tool detection (PATH + vswhere), PATH conflict analysis, project git status.
READ-ONLY: nothing is installed, removed, or modified; PATH is never changed.
Every CLI call is bounded (temp files + kill on timeout — lesson NEX-10/_ps)."""
import locale
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime

# ---- bounded CLI runner (same pattern as queries._ps, review-proven)
def run_cli(args: list, timeout: int = 15) -> tuple:
    """Run a local CLI; returns (rc, stdout, stderr). rc=-1 on timeout/kill.
    Output goes to temp FILES, never pipes: a grandchild may keep a pipe open
    after TimeoutExpired and block the read forever (NEX-10 lesson)."""
    enc = locale.getpreferredencoding(False) or "utf-8"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                p = subprocess.Popen(args, stdout=out, stderr=err, **kw)
            except OSError:
                return (-2, "", "")            # spawn failed: honest UNAVAILABLE, not a crash
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                return (-1, "", "")
            out.seek(0); err.seek(0)
            return (p.returncode, out.read().decode(enc, errors="replace"), err.read().decode(enc, errors="replace"))
    except OSError:
        return (-2, "", "")


def _parse_version(text: str) -> str | None:
    """First digit token like 3.12.10 / 20.1.0 — tolerates 'git version' / 'warning:' noise."""
    m = re.search(r"\d+(?:\.\d+)*", text or "")
    return m.group(0) if m else None


# ---- tool detection
TOOL_SPECS = [
    {"id": "python", "title": "Python", "exe": ["python"], "version_arg": ["--version"]},
    {"id": "pip", "title": "pip", "exe": ["pip"], "version_arg": ["--version"]},
    {"id": "git", "title": "Git", "exe": ["git"], "version_arg": ["--version"]},
    {"id": "node", "title": "Node.js", "exe": ["node"], "version_arg": ["--version"]},
    {"id": "npm", "title": "npm", "exe": ["npm", "npm.cmd"], "version_arg": ["--version"]},
    {"id": "java", "title": "Java (JDK)", "exe": ["java"], "version_arg": ["-version"], "version_from_stderr": True},
    {"id": "maven", "title": "Maven", "exe": ["mvn"], "version_arg": ["-version"], "version_from_stderr": True},
    {"id": "gradle", "title": "Gradle", "exe": ["gradle"], "version_arg": ["--version"]},
    {"id": "cargo", "title": "Rust Cargo", "exe": ["cargo"], "version_arg": ["--version"]},
    {"id": "rustc", "title": "Rustc", "exe": ["rustc"], "version_arg": ["--version"]},
    {"id": "cmake", "title": "CMake", "exe": ["cmake"], "version_arg": ["--version"]},
    {"id": "ninja", "title": "Ninja", "exe": ["ninja"], "version_arg": ["--version"]},
    {"id": "dotnet", "title": ".NET SDK", "exe": ["dotnet"], "version_arg": ["--version"]},
    {"id": "go", "title": "Go", "exe": ["go"], "version_arg": ["version"]},
    {"id": "php", "title": "PHP", "exe": ["php"], "version_arg": ["--version"]},
    {"id": "docker", "title": "Docker", "exe": ["docker"], "version_arg": ["--version"]},
    {"id": "nvidia_smi", "title": "NVIDIA SMI (CUDA)", "exe": ["nvidia-smi"], "version_arg": ["--query-gpu=driver_version", "--format=csv,noheader"]},
]

_VERSION_LINE = re.compile(r"^\s*(warning|note|info)[:\s]", re.IGNORECASE)


def detect_tools(runner=run_cli, which=None, timeout: int = 15) -> list:
    """Detect development tools: path via PATH, version via bounded CLI call.
    Not found → found=False, status='UNAVAILABLE' (honest, never invented)."""
    which = which or shutil.which
    tools = []
    for spec in TOOL_SPECS:
        path = None
        for cand in spec["exe"]:
            path = which(cand)
            if path:
                break
        if not path:
            tools.append({"id": spec["id"], "title": spec["title"], "found": False,
                          "version": None, "path": None, "source": "PATH", "status": "UNAVAILABLE"})
            continue
        rc, out, err = runner([path] + list(spec["version_arg"]), timeout=timeout)
        if rc == -2:                                   # spawn failed: honest UNAVAILABLE, not a crash
            tools.append({"id": spec["id"], "title": spec["title"], "found": True,
                          "version": None, "path": path, "source": "PATH", "status": "UNAVAILABLE"})
            continue
        if rc != 0:                                    # broken shim / failing CLI: no invented version
            tools.append({"id": spec["id"], "title": spec["title"], "found": True,
                          "version": None, "path": path, "source": "PATH", "status": "UNKNOWN"})
            continue
        text = (err if spec.get("version_from_stderr") else out) or out
        version = None
        for line in (text or "").splitlines():
            if _VERSION_LINE.match(line):
                continue
            version = _parse_version(line)
            if version:
                break
        tools.append({"id": spec["id"], "title": spec["title"], "found": True,
                      "version": version, "path": path, "source": "PATH",
                      "status": "OK" if version else "UNKNOWN"})
    return tools


def _vswhere_default() -> str:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            p = os.path.join(base, "Microsoft Visual Studio", "Installer", "vswhere.exe")
            if os.path.exists(p):
                return p
    return os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                        "Microsoft Visual Studio", "Installer", "vswhere.exe")


def detect_msvc(vswhere_path: str | None = None, runner=run_cli, timeout: int = 30) -> dict:
    """MSVC via vswhere (registry-backed source, spec §6.9). No vswhere → honest UNAVAILABLE."""
    vw = vswhere_path or _vswhere_default()
    if not os.path.exists(vw):
        return {"id": "msvc", "title": "MSVC (Visual Studio Build Tools)", "found": False,
                "version": None, "path": None, "source": "registry",
                "status": "UNAVAILABLE", "detail": "vswhere не найден — Visual Studio Build Tools, вероятно, не установлены"}
    rc, out, err = runner([vw, "-latest", "-products", "*",
                           "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                           "-property", "installationPath"], timeout=timeout)
    lines = (out or "").strip().splitlines()
    path = lines[0].strip().lstrip("\ufeff").strip() if lines and lines[0].strip() else None
    base = {"id": "msvc", "title": "MSVC (Visual Studio Build Tools)", "version": None,
            "source": "registry"}
    if rc == -1:
        return {**base, "found": False, "path": None, "status": "UNAVAILABLE",
                "detail": f"vswhere не ответил за {timeout}с"}
    if rc == -2:
        return {**base, "found": False, "path": None, "status": "UNAVAILABLE",
                "detail": "не удалось запустить vswhere"}
    if not path:                      # пустой вывод → «компонент не найден» (дружелюбнее, чем «код rc»)
        return {**base, "found": False, "path": None, "status": "UNAVAILABLE",
                "detail": "компонент VC.Tools не найден (vswhere вернул пусто)"}
    if rc != 0:
        return {**base, "found": False, "path": None, "status": "UNAVAILABLE",
                "detail": f"vswhere вернул код {rc}: {(err or out or '').strip()[:120]}"}
    if not os.path.isdir(path):
        return {**base, "found": False, "path": None, "status": "UNAVAILABLE",
                "detail": f"каталог установки не существует: {path}"}
    return {**base, "found": True, "path": path, "status": "OK", "detail": f"Установка: {path}"}


def detect_all(runner=run_cli, which=None, vswhere_path: str | None = None) -> list:
    """Full tool list including MSVC."""
    return detect_tools(runner=runner, which=which) + [detect_msvc(vswhere_path=vswhere_path, runner=runner)]


# ---- PATH analysis
_TRACKED_EXES = {"python.exe", "python3.exe", "git.exe", "node.exe", "npm.cmd", "java.exe",
                 "mvn.cmd", "gradle.bat", "cargo.exe", "rustc.exe", "cmake.exe", "ninja.exe",
                 "dotnet.exe", "nvidia-smi.exe", "code.cmd"}


def path_conflicts() -> dict:
    """PATH entries + tracked-exe duplicates across entries (Dependency Intelligence §6.4).
    Never modifies anything."""
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    found: dict = {}
    for entry in entries:
        try:
            names = os.listdir(entry)
        except OSError:
            continue
        for name in names:
            if name.lower() in _TRACKED_EXES:
                found.setdefault(name.lower(), []).append(os.path.join(entry, name))
    duplicates = [{"name": name, "paths": paths} for name, paths in sorted(found.items()) if len(paths) > 1]
    return {"entries": entries, "duplicates": duplicates}


# ---- project git status (never assumes every project is a git repo)
def git_status(path: str, runner=run_cli, timeout: int = 15) -> dict:
    """Branch, dirty count, ahead/behind, last commit date. Non-repo → is_repo=False (honest).
    CLI failure (git missing/timeout) → error set; is_repo stays False but the caller must not
    claim «не репозиторий» — review fix 2."""
    path = os.path.abspath(os.path.expanduser(path))
    res = {"path": path, "is_repo": False, "branch": None, "dirty": None,
           "ahead": None, "behind": None, "last_commit": None, "error": None}
    if not os.path.isdir(path):
        return res
    rc, out, _ = runner(["git", "-C", path, "rev-parse", "--is-inside-work-tree"], timeout=timeout)
    if rc == -1 or rc == -2:                            # git unavailable: honest error, not «не репозиторий»
        res["error"] = "git недоступен (не установлен или таймаут)"
        return res
    if rc != 0 or (out or "").strip().lower() != "true":
        return res                                       # genuine non-repo
    res["is_repo"] = True
    rc, out, _ = runner(["git", "-C", path, "status", "--porcelain=v2", "--branch"], timeout=timeout)
    if rc != 0:
        res["error"] = "git status не получен (ошибка или таймаут)"
        res["dirty"] = None                             # never claim a clean tree we did not see
    else:
        res["dirty"] = 0
        for line in (out or "").splitlines():
            if line.startswith("# branch.head "):
                res["branch"] = line[len("# branch.head "):].strip()
            elif line.startswith("# branch.ab "):
                m = re.search(r"\+(\d+)\s+-(\d+)", line)
                if m:
                    res["ahead"], res["behind"] = int(m.group(1)), int(m.group(2))
            elif line.startswith(("1 ", "2 ", "? ", "u ", ". ")):
                res["dirty"] += 1
    rc, out, _ = runner(["git", "-C", path, "log", "-1", "--format=%cI"], timeout=timeout)
    if rc == 0 and (out or "").strip():
        try:
            res["last_commit"] = datetime.fromisoformat(out.strip()).isoformat(timespec="seconds")
        except ValueError:
            res["last_commit"] = out.strip()
    return res
