"""Dependency Intelligence (spec 3.0 §6.4; plan increment 6) — links a project's detected tech
stack (Project Station `techs`) to the tools/compilers NEXUS can detect, finds virtualenvs, and
reports missing components and PATH version conflicts. READ-ONLY: never changes PATH or the
environment, never installs anything. Tools NEXUS does not detect are never claimed "missing"."""
import logging
import os

from nexus.adapters.development import _parse_version, _VERSION_LINE, TOOL_SPECS

log = logging.getLogger("nexus.dependency")


def _version_arg_for(exe_name: str) -> list:
    """version_arg for a tracked exe from TOOL_SPECS (fixes the hardcoded --version: nvidia-smi
    uses --query-gpu, java/mvn use -version with output on stderr)."""
    base = (exe_name or "").lower()
    for ext in (".exe", ".cmd", ".bat"):
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    for spec in TOOL_SPECS:
        if base in [c.lower() for c in spec["exe"]]:
            return list(spec["version_arg"])
    return ["--version"]

# project tech (Project Station MARKERS) → required tool ids (development.TOOL_SPECS / msvc)
TECH_TOOLS = {
    "Python": ["python", "pip"],
    "JavaScript": ["node", "npm"],
    "Java": ["java"],
    "C++": ["cmake", "msvc"],
    "Rust": ["cargo", "rustc"],
    "Go": ["go"],
    "PHP": ["php"],
    "Docker": ["docker"],
    "Unity": [],
    "Git": ["git"],
}

_VENV_NAMES = (".venv", "venv", "env")


def find_venv(project_path: str):
    """Detect a Python virtualenv in the project root by filesystem only (no interpreter launch).
    Returns {path, kind, python_version?} or None."""
    if not project_path or not os.path.isdir(project_path):
        return None
    for name in _VENV_NAMES:
        d = os.path.join(project_path, name)
        if not os.path.isdir(d):
            continue
        cfg = os.path.join(d, "pyvenv.cfg")
        has_cfg = os.path.isfile(cfg)
        has_python = (os.path.isfile(os.path.join(d, "Scripts", "python.exe"))
                      or os.path.isfile(os.path.join(d, "bin", "python")))
        if not (has_cfg or has_python):
            continue
        pyver = None
        if has_cfg:
            try:
                with open(cfg, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        key, _, val = line.partition("=")
                        if key.strip().lower() in ("version", "python_version"):
                            pyver = val.strip() or None
                            break
            except OSError:
                pass
        return {"path": d, "kind": name, "python_version": pyver}
    return None


def analyze_project(project: dict, tools_by_id: dict, msvc_found: bool) -> dict:
    """Link one project's stack to required tools; report available/missing/compilers honestly."""
    stack = list(project.get("techs") or [])
    venv = find_venv(project.get("path") or "")
    required: list[str] = []
    for tech in stack:
        for t in TECH_TOOLS.get(tech, []):
            if t not in required:
                required.append(t)
    available, missing = [], []
    for t in required:
        if t == "msvc":
            (available if msvc_found else missing).append(t)
        else:
            tool = tools_by_id.get(t)
            (available if (tool and tool.get("found")) else missing).append(t)
    compilers = []
    if "C++" in stack or "Unity" in stack:
        compilers.append({"compiler": "MSVC", "available": bool(msvc_found)})
        compilers.append({"compiler": "CMake", "available": bool(tools_by_id.get("cmake", {}).get("found"))})
    if "Rust" in stack:
        compilers.append({"compiler": "rustc", "available": bool(tools_by_id.get("rustc", {}).get("found"))})
    if not stack:
        status = "no-stack"
    elif not required:
        status = "no-tools"          # стек есть, но проверяемых инструментов нет (напр. Unity) — не «ok"
    elif not missing:
        status = "ok"
    elif available:
        status = "partial"
    else:
        status = "missing"
    return {"name": project.get("name"), "stack": stack, "venv": venv, "required": required,
            "available": available, "missing": missing, "compilers": compilers, "status": status}


def dependency_report(projects: list, tools, msvc: dict) -> list:
    tools_by_id = tools if isinstance(tools, dict) else {t["id"]: t for t in tools}
    msvc_found = bool(msvc and msvc.get("found"))
    return [analyze_project(p, tools_by_id, msvc_found) for p in projects]


def version_conflicts(duplicates: list, runner) -> list:
    """For PATH duplicates (from path_conflicts), compare tool versions; report tools with
    2+ distinct versions. Bounded: only duplicate paths, best-effort version parsing."""
    conflicts = []
    for dup in duplicates:
        versions = {}
        for p in dup.get("paths", []):
            try:
                rc, out, err = runner([p] + _version_arg_for(dup.get("name")), timeout=10)
            except Exception:
                continue
            if rc == 0:
                # фильтр warning/note/info строк (как в detect_tools), чтобы не взять номер из мусора stderr
                for line in ((out or "") + (err or "")).splitlines():
                    if _VERSION_LINE.match(line):
                        continue
                    v = _parse_version(line)
                    if v:
                        versions[p] = v
                        break
        if len(set(versions.values())) >= 2:
            conflicts.append({"tool": dup.get("name"), "versions": versions})
    return conflicts
