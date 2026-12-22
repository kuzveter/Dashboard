"""Automation Center service (spec 2.0 Module 12). Scenarios are ordered lists of whitelisted
action kinds — no arbitrary code execution (spec §17 Безопасность). Every step is validated,
executed in worker threads and logged; launch actions pass through PermissionGate."""
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from nexus.core.database import now
from nexus.core.permissions import PermissionGate

log = logging.getLogger("nexus.automation")

TRIGGERS = ("manual", "interval", "daily", "login")

ACTION_LABELS = {
    "launch_app": "Запустить программу",
    "open_folder": "Открыть папку",
    "open_project": "Открыть проект",
    "open_vscode": "Открыть в VS Code",
    "open_terminal": "Открыть терминал",
    "run_backup_profile": "Резервная копия профиля",
    "notify": "Показать уведомление",
    "check_system": "Проверить системные показатели",
}


class AutomationError(Exception):
    pass


class AutomationStore:
    def __init__(self, db):
        self.db = db

    def profiles(self) -> list[dict]:
        out = []
        for r in self.db.query("SELECT * FROM automation_profiles ORDER BY name"):
            n = self.db.query("SELECT COUNT(*) c FROM automation_actions WHERE profile_id=?", (r["id"],))[0]["c"]
            out.append({"id": r["id"], "name": r["name"], "description": r["description"],
                        "enabled": bool(r["enabled"]), "trigger_kind": r["trigger_kind"],
                        "trigger_value": r["trigger_value"], "steps": n, "created_at": r["created_at"]})
        return out

    def profile(self, pid: int) -> dict:
        for p in self.profiles():
            if p["id"] == pid:
                return p
        raise AutomationError(f"сценарий {pid} не найден")

    def add_profile(self, name: str, description: str = "", trigger_kind: str = "manual",
                    trigger_value: str | None = None, enabled: bool = False) -> int:
        if not name:
            raise AutomationError("нужно название сценария")
        if trigger_kind not in TRIGGERS:
            raise AutomationError(f"триггер: {'|'.join(TRIGGERS)}")
        cur = self.db.execute(
            "INSERT INTO automation_profiles(name,description,enabled,trigger_kind,trigger_value,created_at) VALUES(?,?,?,?,?,?)",
            (name, description, int(enabled), trigger_kind, trigger_value, now()))
        return cur.lastrowid

    def update_profile(self, pid: int, **fields) -> None:
        allowed = {"name", "description", "enabled", "trigger_kind", "trigger_value"}
        bad = set(fields) - allowed
        if bad:
            raise ValueError(f"unknown fields: {bad}")
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE automation_profiles SET {sets} WHERE id=?", (*fields.values(), pid))

    def delete_profile(self, pid: int) -> None:
        self.db.execute("DELETE FROM automation_profiles WHERE id=?", (pid,))

    def actions(self, pid: int) -> list[dict]:
        return [{"id": r["id"], "kind": r["kind"], "params": json.loads(r["params"])}
                for r in self.db.query("SELECT * FROM automation_actions WHERE profile_id=? ORDER BY position", (pid,))]

    def set_actions(self, pid: int, actions: list[tuple[str, dict]]) -> None:
        for kind, _p in actions:
            if kind not in ACTION_LABELS:
                raise ValueError(f"неизвестный тип действия: {kind}")
        with self.db.conn:
            self.db.execute("DELETE FROM automation_actions WHERE profile_id=?", (pid,))
            for i, (kind, params) in enumerate(actions):
                self.db.execute("INSERT INTO automation_actions(profile_id,position,kind,params) VALUES(?,?,?,?)",
                                (pid, i, kind, json.dumps(params, ensure_ascii=False)))


# ---------- action implementations (each returns (ok, detail); never raise past the engine)
def _act_launch_app(params, ctx, gate):
    path = params.get("path")
    if not path or not Path(path).is_file():
        return False, f"файл не найден: {path}"
    if not gate.request("EXECUTE_APPLICATION", f"сценарий: запуск {path}", confirm=None, source="automation"):
        return False, "не подтверждено"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
    subprocess.Popen([path], **kw)
    return True, path


def _act_open_path(path, ok_text):
    if not path or not Path(path).exists():
        return False, f"путь не найден: {path}"
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - user-configured local path
    else:
        subprocess.Popen(["xdg-open", path])
    return True, f"{ok_text}: {path}"


def _act_open_folder(params, ctx, gate):
    path = params.get("path")
    if not path or not Path(path).exists():
        return False, f"путь не найден: {path}"
    if not gate.request("EXECUTE_APPLICATION", f"сценарий: открыть папку {path}", confirm=None, source="automation"):
        return False, "не подтверждено"
    return _act_open_path(path, "открыта папка")


def _act_open_project(params, ctx, gate):
    path = params.get("path")
    if not path and params.get("project_id") and getattr(ctx, "projects", None):
        for p in ctx.projects.projects():
            if p["id"] == params["project_id"]:
                path = p["path"]
                break
    if not path or not Path(path).exists():
        return False, f"путь не найден: {path}"
    if not gate.request("EXECUTE_APPLICATION", f"сценарий: открыть проект {path}", confirm=None, source="automation"):
        return False, "не подтверждено"
    return _act_open_path(path, "открыт проект")


def _act_open_vscode(params, ctx, gate):
    exe = shutil.which("code")
    if not exe:
        return False, "VS Code не найден в PATH"
    path = params.get("path") or "."
    if not Path(path).exists():
        return False, f"путь не найден: {path}"
    if not gate.request("EXECUTE_APPLICATION", f"сценарий: VS Code {path}", confirm=None, source="automation"):
        return False, "не подтверждено"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
    subprocess.Popen([exe, path], **kw)
    return True, f"VS Code: {path}"


def _act_open_terminal(params, ctx, gate):
    path = params.get("path") or "."
    if not Path(path).exists():
        return False, f"путь не найден: {path}"
    if not gate.request("EXECUTE_APPLICATION", f"сценарий: терминал в {path}", confirm=None, source="automation"):
        return False, "не подтверждено"
    if sys.platform == "win32":
        subprocess.Popen(["cmd"], cwd=path, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(["x-terminal-emulator"], cwd=path)
    return True, f"терминал в {path}"


def _act_run_backup_profile(params, ctx, gate):
    from nexus.modules.backup_center.service import BackupError, run_profile as backup_run
    pid = params.get("profile_id")
    if not pid:
        return False, "не указан profile_id"
    if not gate.request("WRITE_FILES", "сценарий: резервная копия профиля", confirm=None, source="automation"):
        return False, "не подтверждено"
    try:
        res = backup_run(ctx.db, int(pid))
    except BackupError as e:
        return False, str(e)
    return True, f"копия: {res['archive']} ({res['integrity']})"


def _act_notify(params, ctx, gate):
    title = params.get("title") or "Сценарий"
    notifier = getattr(ctx, "notifier", None)
    if notifier:
        notifier.add("information", title, params.get("body") or "", "automation_center")
        return True, title
    return False, "центр уведомлений недоступен"


def _act_check_system(params, ctx, gate):
    import psutil
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory().percent
    cpu_max = float(params.get("cpu_max") or 90)
    ram_max = float(params.get("ram_max") or 90)
    detail = f"CPU {cpu:.0f}% (порог {cpu_max:.0f}%) · RAM {ram:.0f}% (порог {ram_max:.0f}%)"
    if cpu > cpu_max or ram > ram_max:
        notifier = getattr(ctx, "notifier", None)
        if notifier:
            notifier.add("warning", "Нагрузка системы выше порога", detail, "automation_center")
        return True, "ВНИМАНИЕ: " + detail
    return True, detail


ACTIONS = {
    "launch_app": _act_launch_app,
    "open_folder": _act_open_folder,
    "open_project": _act_open_project,
    "open_vscode": _act_open_vscode,
    "open_terminal": _act_open_terminal,
    "run_backup_profile": _act_run_backup_profile,
    "notify": _act_notify,
    "check_system": _act_check_system,
}


def run_profile(ctx, profile_id: int) -> dict:
    """Execute the scenario steps in order (blocking; call from a worker thread)."""
    store = AutomationStore(ctx.db)
    prof = store.profile(profile_id)
    gate = PermissionGate(ctx.db)
    results = []
    for act in store.actions(profile_id):
        fn = ACTIONS.get(act["kind"])
        if fn is None:
            results.append({"kind": act["kind"], "ok": False, "detail": "неизвестный тип действия"})
            continue
        try:
            ok, detail = fn(act["params"], ctx, gate)
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        results.append({"kind": act["kind"], "ok": ok, "detail": detail})
    ok_n = sum(1 for r in results if r["ok"])
    ctx.db.log_activity(f"automation:{prof['name']}", f"шагов {len(results)}, успешно {ok_n}", "automation_center")
    return {"name": prof["name"], "results": results}


def register_scheduled(ctx) -> str:
    """Service hook: schedule enabled scenarios and fire 'login' ones once at startup."""
    store = AutomationStore(ctx.db)
    n = 0
    for p in store.profiles():
        if not p["enabled"]:
            continue
        job = f"automation:{p['id']}"
        fn = lambda pid=p["id"]: run_profile(ctx, pid)
        try:
            if p["trigger_kind"] == "interval":
                minutes = max(5, int(p["trigger_value"] or 60))
                ctx.scheduler.add_job(job, fn, interval_s=minutes * 60, persist=True)
                n += 1
            elif p["trigger_kind"] == "daily" and p["trigger_value"]:
                ctx.scheduler.add_job(job, fn, daily=p["trigger_value"], persist=True)
                n += 1
            elif p["trigger_kind"] == "login":
                ctx.workers.submit(fn)
                n += 1
        except ValueError as e:
            log.warning("automation schedule for %s rejected: %s", p["id"], e)
    return f"активных сценариев: {n}"
