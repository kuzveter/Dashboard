"""Environment & Developer Center page (spec 3.0 §6.4/§6.9/§6.10; plan increment 4 Task 2).
Tool detection + PATH analysis + project git status + quick launch. Read-only: nothing is
installed/removed and PATH is never modified; every action is an explicit user click."""
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from nexus.adapters import development as dev
from nexus.adapters import platform_utils as pu
from nexus.modules.dependency_intelligence import service as di
from nexus.ui.components.common import button_row, fill_table, info, make_table, selected_data
from nexus.ui.pages.base import BasePage


class DeveloperCenterPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Environment & Developer Center")
        self.ctx = ctx
        self.tabs = QTabWidget()
        self.layout_.addWidget(self.tabs, 1)
        self._build_tools()
        self._build_projects()
        self._build_path()
        self._build_deps()

    # ================= Инструменты =================
    def _build_tools(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(QPushButton("Обновить", clicked=self.refresh_tools))
        l.addLayout(row)
        self.tools_t = make_table(["Инструмент", "Версия", "Путь", "Статус"])
        l.addWidget(self.tools_t, 1)
        self.tools_l = QLabel("Детекция: PATH (which) + реестр (vswhere для MSVC). Версии — фактический вывод CLI; ничего не устанавливается.")
        self.tools_l.setObjectName("muted")
        self.tools_l.setWordWrap(True)
        l.addWidget(self.tools_l)
        self.conflict_l = QLabel("")
        self.conflict_l.setObjectName("muted")
        self.conflict_l.setWordWrap(True)
        l.addWidget(self.conflict_l)
        self.tabs.addTab(w, "Инструменты")

    def refresh_tools(self):
        # detect + path_conflicts выполняются вместе в воркере — os.listdir по всем PATH-записям
        # не должен выполняться в GUI-потоке (review fix 3)
        def work():
            return dev.detect_all(), dev.path_conflicts()

        def done(payload):
            tools, conflicts = payload
            rows = [[t["title"], t["version"] or "—", t["path"] or "—",
                     {"OK": "OK", "UNKNOWN": "UNKNOWN", "UNAVAILABLE": "UNAVAILABLE"}[t["status"]]]
                    for t in tools]
            fill_table(self.tools_t, rows)
            n_ok = sum(1 for t in tools if t["status"] == "OK")
            self.tools_l.setText(f"Найдено и проверено: {n_ok}/{len(tools)}. Ничего не устанавливается и не удаляется.")
            self.conflict_l.setText("Конфликты PATH: " + (", ".join(f"{c['name']} ×{len(c['paths'])}" for c in conflicts["duplicates"]) or "нет дубликатов") + ".")
        self.run_async(self.ctx, work, done, lambda e: self.tools_l.setText(f"Ошибка: {e}"), key="tools")

    # ================= Проекты =================
    def _build_projects(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(QPushButton("Обновить список", clicked=self.refresh_projects))
        row.addWidget(QPushButton("Обновить git-статус", clicked=self.refresh_git))
        l.addLayout(row)
        self.projects_t = make_table(["Проект", "Путь", "Тип", "Git", "Последняя активность"])
        l.addWidget(self.projects_t, 1)
        self.git_l = QLabel("Выберите проект и нажмите «Обновить git-статус». Не все проекты используют Git — статус честный.")
        self.git_l.setObjectName("muted")
        self.git_l.setWordWrap(True)
        l.addWidget(self.git_l)
        l.addLayout(button_row(("Терминал", self.launch_terminal), ("VS Code", self.launch_vscode),
                               ("Открыть папку", self.open_folder)))
        self.tabs.addTab(w, "Проекты")

    def _projects(self):
        try:
            return [dict(r) for r in self.ctx.projects.list()]
        except Exception as e:
            self.git_l.setText(f"Каталог проектов недоступен: {e}")
            return []

    def refresh_projects(self):
        def done(rows):
            fill_table(self.projects_t, [[r["name"], r.get("path") or "—", r.get("type") or "—", "—", r.get("last_modified") or "—"]
                                         for r in rows],
                       user_data=[r.get("path") for r in rows])
        self.run_async(self.ctx, self._projects, done, lambda e: self.git_l.setText(f"Ошибка: {e}"), key="projects")

    def _selected_path(self):
        return selected_data(self.projects_t)

    def refresh_git(self):
        path = self._selected_path()
        if not path:
            self.git_l.setText("Выберите проект в таблице.")
            return
        def done(st):
            if st.get("error"):
                self.git_l.setText(f"{path}: {st['error']}")
                return
            if not st["is_repo"]:
                self.git_l.setText(f"{path}: не git-репозиторий (честный статус, без выдуманных данных).")
                return
            self.git_l.setText(f"{st['branch'] or '?'} · изменено файлов: {st['dirty'] if st['dirty'] is not None else '—'} · "
                               f"ahead {st['ahead'] or 0} / behind {st['behind'] or 0} · "
                               f"последний коммит {st['last_commit'] or '—'}")
        self.run_async(self.ctx, lambda: dev.git_status(path), done, lambda e: self.git_l.setText(f"Ошибка: {e}"), key="git")

    def _log(self, action: str):
        try:
            self.ctx.db.log_activity(action, "ok", "developer_center")
        except Exception:
            pass

    def launch_terminal(self):
        path = self._selected_path()
        if not path:
            return info(self, "Запуск", "Выберите проект.")
        try:
            pu.open_terminal(path)
            self._log(f"terminal {path}")
        except Exception as e:
            self.git_l.setText(f"Терминал: {e}")

    def launch_vscode(self):
        path = self._selected_path()
        if not path:
            return info(self, "Запуск", "Выберите проект.")
        try:
            pu.open_vscode(path)
            self._log(f"vscode {path}")
        except Exception as e:
            self.git_l.setText(f"VS Code: {e}")

    def open_folder(self):
        path = self._selected_path()
        if not path:
            return info(self, "Открыть", "Выберите проект.")
        try:
            pu.open_path(path)
            self._log(f"open_path {path}")
        except Exception as e:
            self.git_l.setText(f"Папка: {e}")

    # ================= PATH =================
    def _build_path(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(QPushButton("Обновить", clicked=self.refresh_path))
        l.addLayout(row)
        self.path_t = make_table(["#", "Запись PATH", "Дубликаты отслеживаемых exe"])
        l.addWidget(self.path_t, 1)
        self.path_l = QLabel("PATH не изменяется — только анализ. Дубликаты отмечаются для сведения о конфликтах.")
        self.path_l.setObjectName("muted")
        self.path_l.setWordWrap(True)
        l.addWidget(self.path_l)
        self.tabs.addTab(w, "PATH")

    def refresh_path(self):
        def done(conf):
            dup_names = {c["name"] for c in conf["duplicates"]}
            rows = [[str(i + 1), e, ""] for i, e in enumerate(conf["entries"])]
            fill_table(self.path_t, rows)
            self.path_l.setText(f"Записей PATH: {len(conf['entries'])} · дубликатов отслеживаемых exe: {len(conf['duplicates'])}"
                                + (" (" + ", ".join(sorted(dup_names)) + ")" if dup_names else ""))
        self.run_async(self.ctx, dev.path_conflicts, done, lambda e: self.path_l.setText(f"Ошибка: {e}"), key="path")

    # ================= Зависимости (Dependency Intelligence, spec §6.4) =================
    def _build_deps(self):
        w = QWidget(); l = QVBoxLayout(w)
        self.deps_t = make_table(["Проект", "Стек", "venv", "Требуется", "Отсутствуют", "Статус"]); l.addWidget(self.deps_t, 1)
        self.deps_l = QLabel("Зависимости не анализировались. Стек проекта берётся из Project Station; инструменты — из детекции PATH/реестра.")
        self.deps_l.setObjectName("muted"); self.deps_l.setWordWrap(True); l.addWidget(self.deps_l)
        l.addLayout(button_row(("Анализировать зависимости", self.refresh_deps),))
        l.addWidget(QLabel("Только анализ: PATH и среда не изменяются, ничего не устанавливается."))
        self.tabs.addTab(w, "Зависимости")

    _DEP_STATUS = {"ok": "всё есть", "partial": "частично", "missing": "не хватает", "no-stack": "стек не определён", "no-tools": "не проверяется"}

    _TOOL_TITLES = None

    def _tool_title(self, tid: str) -> str:
        """Человекочитаемое имя инструмента вместо голого id (cleanup: «python» → «Python»)."""
        if DeveloperCenterPage._TOOL_TITLES is None:
            titles = {s["id"]: s["title"] for s in dev.TOOL_SPECS}
            titles["msvc"] = "MSVC"
            DeveloperCenterPage._TOOL_TITLES = titles
        return DeveloperCenterPage._TOOL_TITLES.get(tid, tid)

    def refresh_deps(self):
        def work():
            projects = [dict(p) for p in self.ctx.projects.list()]
            tools = dev.detect_all()
            msvc = dev.detect_msvc()
            dups = dev.path_conflicts()["duplicates"]
            report = di.dependency_report(projects, tools, msvc)
            conflicts = di.version_conflicts(dups, dev.run_cli)
            return report, conflicts

        def done(payload):
            report, conflicts = payload
            fill_table(self.deps_t, [[r["name"] or "—", ", ".join(r["stack"]) or "—",
                                      (r["venv"] or {}).get("kind", "—") if r["venv"] else "—",
                                      ", ".join(self._tool_title(t) for t in r["required"]) or "—",
                                      ", ".join(self._tool_title(t) for t in r["missing"]) or "нет",
                                      self._DEP_STATUS.get(r["status"], r["status"])] for r in report])
            n_miss = sum(len(r["missing"]) for r in report)
            text = f"Проектов: {len(report)} · недостающих инструментов: {n_miss}"
            if conflicts:
                text += " · конфликты версий: " + ", ".join(c["tool"] for c in conflicts)
            self.deps_l.setText(text)

        self.deps_l.setText("Анализ зависимостей…")
        self.run_async(self.ctx, work, done, lambda e: self.deps_l.setText(f"Зависимости: {e}"), key="deps")
