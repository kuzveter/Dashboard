"""Dependency Intelligence deepening (plan Task 1): project↔tools linking, venv, missing, conflicts."""
import os

from nexus.adapters import development as dev
from nexus.modules.dependency_intelligence import service as di

import pytest


def test_tool_specs_extended():
    ids = {t["id"] for t in dev.TOOL_SPECS}
    assert {"go", "php", "docker"} <= ids


def _tools(**found):
    """Build a tools_by_id map: id → {found, status}."""
    return {tid: {"id": tid, "found": f, "status": "OK" if f else "UNAVAILABLE"} for tid, f in found.items()}


def test_find_venv_with_pyvenv_cfg(tmp_path):
    v = tmp_path / ".venv"
    v.mkdir()
    (v / "pyvenv.cfg").write_text("home = C:\\Python312\nversion = 3.12.1\n", encoding="utf-8")
    res = di.find_venv(str(tmp_path))
    assert res and res["kind"] == ".venv" and res["python_version"] == "3.12.1"


def test_find_venv_scripts_python(tmp_path):
    v = tmp_path / "venv" / "Scripts"
    v.mkdir(parents=True)
    (v / "python.exe").write_bytes(b"")
    res = di.find_venv(str(tmp_path))
    assert res and res["kind"] == "venv"


def test_find_venv_absent(tmp_path):
    assert di.find_venv(str(tmp_path)) is None
    assert di.find_venv(str(tmp_path / "nope")) is None


def test_analyze_project_python_ok():
    project = {"name": "p", "path": "/tmp/p", "techs": ["Python", "Git"]}
    res = di.analyze_project(project, _tools(python=True, pip=True, git=True), msvc_found=False)
    assert res["status"] == "ok" and res["missing"] == []
    assert "python" in res["required"] and "git" in res["required"]


def test_analyze_project_cpp_missing_msvc():
    project = {"name": "c", "path": "/tmp/c", "techs": ["C++"]}
    res = di.analyze_project(project, _tools(cmake=True), msvc_found=False)
    assert "msvc" in res["missing"] and "cmake" in res["available"]
    comp = {c["compiler"]: c["available"] for c in res["compilers"]}
    assert comp["MSVC"] is False and comp["CMake"] is True


def test_analyze_project_no_stack():
    res = di.analyze_project({"name": "x", "path": "/tmp/x", "techs": []}, _tools(), msvc_found=False)
    assert res["status"] == "no-stack" and res["required"] == []


def test_analyze_project_rust_missing():
    project = {"name": "r", "path": "/tmp/r", "techs": ["Rust"]}
    res = di.analyze_project(project, _tools(cargo=False, rustc=False), msvc_found=False)
    assert "cargo" in res["missing"] and "rustc" in res["missing"]


def test_dependency_report():
    projects = [{"name": "a", "path": "/a", "techs": ["Python"]}, {"name": "b", "path": "/b", "techs": ["Go"]}]
    tools = _tools(python=True, pip=True, go=False)
    res = di.dependency_report(projects, tools, msvc={"found": False})
    assert len(res) == 2
    assert res[0]["status"] == "ok"
    assert res[1]["missing"] == ["go"]


def test_version_conflicts_distinct():
    dups = [{"name": "python.exe", "paths": ["/a/python.exe", "/b/python.exe"]}]
    def runner(args, timeout=10):
        return 0, ("Python 3.12.1" if args[0] == "/a/python.exe" else "Python 3.9.0"), ""
    res = di.version_conflicts(dups, runner)
    assert len(res) == 1 and res[0]["tool"] == "python.exe"
    assert set(res[0]["versions"].values()) == {"3.12.1", "3.9.0"}


def test_version_conflicts_same_version_no_conflict():
    dups = [{"name": "git.exe", "paths": ["/a/git.exe", "/b/git.exe"]}]
    res = di.version_conflicts(dups, lambda args, timeout=10: (0, "git version 2.39.1", ""))
    assert res == []


def test_version_conflicts_failed_version_skipped():
    dups = [{"name": "node.exe", "paths": ["/a/node.exe", "/b/node.exe"]}]
    def runner(args, timeout=10):
        return (0, "v20.1.0", "") if args[0] == "/a/node.exe" else (1, "", "broken")
    res = di.version_conflicts(dups, runner)
    # только один путь дал версию → distintos < 2 → не конфликт
    assert res == []


def test_analyze_project_unity_no_tools_not_ok():
    """Finding 1 (Important): Unity (пустой required) — не «ok/всё есть», а «no-tools»."""
    res = di.analyze_project({"name": "u", "path": "/tmp/u", "techs": ["Unity"]}, _tools(), msvc_found=False)
    assert res["status"] == "no-tools"          # NEXUS не может проверить Unity-инструменты
    assert res["required"] == []


def test_analyze_project_docker_only():
    """Docker → docker tool; if found → ok, if not → missing (не no-tools)."""
    res = di.analyze_project({"name": "d", "path": "/d", "techs": ["Docker"]}, _tools(docker=True), msvc_found=False)
    assert res["status"] == "ok" and res["required"] == ["docker"]
