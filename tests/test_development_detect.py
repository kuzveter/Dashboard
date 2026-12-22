"""Environment/Developer Center: development adapter — detection, PATH, git status (plan Task 1)."""
import os
import subprocess
import sys

from nexus.adapters import development as dev

import pytest


def test_run_cli_returns_rc_and_streams():
    if sys.platform != "win32":
        pytest.skip("windows-only")
    rc, out, err = dev.run_cli([sys.executable, "-c", "print('hi')"])
    assert rc == 0 and "hi" in out


def test_run_cli_timeout_bounded(monkeypatch):
    """Бounded runner: таймаут убивает процесс и возвращает -1, не вися (lesson _ps/NEX-10)."""
    if sys.platform != "win32":
        pytest.skip("windows-only")
    rc, out, err = dev.run_cli([sys.executable, "-c", "import time; time.sleep(10)"], timeout=1)
    assert rc == -1 and out == ""


def test_detect_tools_with_injected_runner_and_which():
    def fake_which(name):
        return r"C:\fake\python.exe" if name == "python" else None

    def fake_runner(args, timeout=15):
        if args and args[0].endswith("python.exe"):
            return 0, "Python 3.12.10\n", ""
        return 0, "", ""

    tools = dev.detect_tools(runner=fake_runner, which=fake_which)
    by_id = {t["id"]: t for t in tools}
    assert by_id["python"]["found"] is True
    assert by_id["python"]["version"] == "3.12.10"
    assert by_id["python"]["path"] == r"C:\fake\python.exe"
    assert by_id["python"]["source"] == "PATH"
    assert by_id["git"]["found"] is False and by_id["git"]["status"] == "UNAVAILABLE"


def test_detect_tools_junk_version_output():
    """Мусор в выводе (warning:, stderr-первый) — версия всё равно из первой осмысленной строки."""
    def fake_which(name):
        return r"C:\fake\git.exe" if name == "git" else None

    def fake_runner(args, timeout=15):
        return 0, "warning: something\nGIT VERSION 2.39.1\n", ""

    tools = dev.detect_tools(runner=fake_runner, which=fake_which)
    git = next(t for t in tools if t["id"] == "git")
    assert git["found"] and git["version"] == "2.39.1"
    res = dev.detect_msvc(vswhere_path="C:/no/such/vswhere.exe")
    assert res["found"] is False and "vswhere" in res["detail"].lower()


def test_detect_msvc_with_fake_vswhere(tmp_path, monkeypatch):
    fake = tmp_path / "vswhere.exe"
    fake.write_bytes(b"")
    real_dir = tmp_path / "VS2022"          # реально существующий каталог (isdir-валидация)
    real_dir.mkdir()
    def fake_runner(args, timeout=15):
        return 0, str(real_dir), ""
    res = dev.detect_msvc(vswhere_path=str(fake), runner=fake_runner)
    assert res["found"] is True and str(real_dir) in res["detail"]


def test_detect_msvc_nonexistent_dir_is_unavailable(tmp_path):
    """isdir-валидация: устаревший путь установки (каталога нет) → честный UNAVAILABLE, не OK."""
    fake = tmp_path / "vswhere.exe"
    fake.write_bytes(b"")
    def fake_runner(args, timeout=15):
        return 0, r"C:\Program Files\Gone\VS2022", ""
    res = dev.detect_msvc(vswhere_path=str(fake), runner=fake_runner)
    assert res["found"] is False and res["status"] == "UNAVAILABLE" and "не существует" in res["detail"]


def test_detect_msvc_timeout_is_distinguished(tmp_path):
    """таймаут vswhere → отдельная честная причина (не «вернул пусто»)."""
    fake = tmp_path / "vswhere.exe"
    fake.write_bytes(b"")
    def fake_runner(args, timeout=15):
        return -1, "", ""
    res = dev.detect_msvc(vswhere_path=str(fake), runner=fake_runner, timeout=30)
    assert res["found"] is False and "не ответил" in res["detail"]


def test_path_conflicts_detects_duplicates(tmp_path, monkeypatch):
    d1 = tmp_path / "bin1"; d1.mkdir()
    (d1 / "python.exe").write_bytes(b"")
    d2 = tmp_path / "bin2"; d2.mkdir()
    (d2 / "python.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", f"{d1}{os.pathsep}{d2}")
    conflicts = dev.path_conflicts()
    dup = conflicts["duplicates"]
    assert any(c["name"] == "python.exe" and len(c["paths"]) == 2 for c in dup)
    assert len(conflicts["entries"]) == 2


@pytest.mark.skipif(not dev.shutil.which("git"), reason="git not available")
def test_git_status_real_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    dev.run_cli(["git", "init", "-b", "main", str(repo)], timeout=15)
    dev.run_cli(["git", "-C", str(repo), "config", "user.email", "t@t"])
    dev.run_cli(["git", "-C", str(repo), "config", "user.name", "T"])
    (repo / "a.txt").write_text("x")
    dev.run_cli(["git", "-C", str(repo), "add", "a.txt"])
    dev.run_cli(["git", "-C", str(repo), "commit", "-m", "init"])
    st = dev.git_status(str(repo))
    assert st["is_repo"] and st["branch"] == "main" and st["dirty"] == 0
    (repo / "a.txt").write_text("changed")
    st2 = dev.git_status(str(repo))
    assert st2["dirty"] == 1


def test_git_status_non_repo(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    st = dev.git_status(str(d))
    assert st["is_repo"] is False and st["branch"] is None


def test_detect_tools_nonzero_rc_is_unknown_not_ok():
    """Finding 1: сломанный shim (rc!=0) — честный UNKNOWN, версия из мусора не выдумывается."""
    def fake_which(name):
        return r"C:\fake\npm.cmd" if name == "npm" else None

    def fake_runner(args, timeout=15):
        return 1, "npm error code 42\nat 2 locations", ""

    tools = dev.detect_tools(runner=fake_runner, which=fake_which)
    npm = next(t for t in tools if t["id"] == "npm")
    assert npm["status"] == "UNKNOWN" and npm["version"] is None


def test_detect_tools_spawn_failure_is_unavailable():
    def fake_which(name):
        return r"C:\fake\git.exe" if name == "git" else None

    tools = dev.detect_tools(runner=lambda *a, **k: (-2, "", ""), which=fake_which)
    git = next(t for t in tools if t["id"] == "git")
    assert git["status"] == "UNAVAILABLE" and git["version"] is None


def test_git_status_git_unavailable_is_honest(tmp_path):
    """Finding 2a: git не установлен/таймаут — не «не репозиторий», а честная ошибка."""
    st = dev.git_status(str(tmp_path), runner=lambda *a, **k: (-2, "", ""))
    assert st["is_repo"] is False and st["error"]


def test_git_status_status_call_failure(tmp_path):
    """Finding 2b: rev-parse прошёл, status упал — dirty не выдумывается как 0."""
    calls = {"n": 0}
    def runner(args, timeout=15):
        calls["n"] += 1
        if "rev-parse" in args:
            return 0, "true\n", ""
        return -1, "", ""
    st = dev.git_status(str(tmp_path), runner=runner)
    assert st["is_repo"] is True and st["dirty"] is None and st["error"]
