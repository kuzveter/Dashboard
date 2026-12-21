import subprocess
import threading

import psutil
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QPlainTextEdit, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from nexus.adapters import gpu as gpu_adapter
from nexus.adapters import platform_utils as pu
from nexus.modules.ai_center import detector
from nexus.modules.resource_planner import service as planner
from nexus.ui.components.common import button_row, confirm, error, fill_table, fmt_bytes, info, make_table, safe_call, selected_data
from nexus.ui.pages.base import BasePage


class AiCenterPage(BasePage):
    def __init__(self, ctx):
        super().__init__("AI Command Center")
        self.ctx, self.st = ctx, ctx.ai
        self.tabs = QTabWidget(); self.layout_.addWidget(self.tabs, 1)
        self.status = QLabel("Обнаружение только читает систему: модели не запускаются и не скачиваются."); self.status.setObjectName("muted")
        self.layout_.addWidget(self.status)
        # inventory
        w = QWidget(); l = QVBoxLayout(w)
        self.tools = make_table(["Название", "Версия", "Тип", "Назначение", "Статус", "Запуск", "Источник", "Путь"]); l.addWidget(self.tools, 1)
        l.addLayout(button_row(("Обнаружить инструменты", self.scan_tools), ("Запустить выбранный", self.launch_tool), ("Расположение", self.reveal_tool)))
        self.tabs.addTab(w, "AI Inventory")
        # models
        w = QWidget(); l = QVBoxLayout(w)
        self.models = make_table(["Название", "Формат", "Размер", "Файлов", "Квантование", "Совместимый движок", "Путь"]); l.addWidget(self.models, 1)
        l.addWidget(QLabel("Наличие файла не доказывает, что модель запустится."))
        l.addLayout(button_row(("Добавить каталог моделей…", self.add_dir), ("Сканировать модели", self.scan_models), ("Расположение", self.reveal_model)))
        self.tabs.addTab(w, "Локальные модели")
        # workspace
        w = QWidget(); l = QVBoxLayout(w)
        self.projects = make_table(["Проект", "Модель", "Движок", "Состояние", "Папка", "Заметки"]); l.addWidget(self.projects, 1)
        self.history = QPlainTextEdit(); self.history.setReadOnly(True); self.history.setMaximumHeight(110); l.addWidget(self.history)
        self.projects.itemSelectionChanged.connect(self.show_history)
        l.addLayout(button_row(("Новый проект…", self.new_project), ("Модель…", self.bind_model), ("Движок…", self.bind_tool), ("Состояние…", self.set_state),
                               ("Заметки…", self.set_notes), ("Папка…", self.set_path), ("Удалить", self.del_project)))
        self.tabs.addTab(w, "AI Workspace")
        # resources
        w = QWidget(); l = QVBoxLayout(w)
        self.res = make_table(["Процесс", "PID", "CPU %", "RAM", "VRAM", "Путь"]); l.addWidget(self.res, 1)
        self.res_note = QLabel(""); self.res_note.setObjectName("muted"); l.addWidget(self.res_note)
        l.addLayout(button_row(("Обновить", self.refresh_res),))
        self.tabs.addTab(w, "Ресурсы AI")
        # resource planner
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addWidget(QLabel("Модель:"))
        self.planner_model = QComboBox(); row.addWidget(self.planner_model, 1)
        row.addWidget(QLabel("Контекст:"))
        self.planner_ctx = QSpinBox(); self.planner_ctx.setRange(2048, 32768); self.planner_ctx.setSingleStep(1024); self.planner_ctx.setValue(4096); row.addWidget(self.planner_ctx)
        l.addLayout(row)
        self.planner_out = QPlainTextEdit(); self.planner_out.setReadOnly(True); self.planner_out.setMaximumHeight(180); l.addWidget(self.planner_out)
        l.addLayout(button_row(("Рассчитать", self.run_planner),))
        l.addWidget(QLabel("Все числа — ОЦЕНКИ, не гарантия запуска. Модель не запускается и не скачивается здесь."))
        self.tabs.addTab(w, "Resource Planner")
        self.reload_tools(); self.reload_models(); self.reload_projects()

    # tools
    def reload_tools(self):
        t = self.st.tools()
        fill_table(self.tools, [[x["name"], x["version"] or "UNKNOWN", x["kind"], x["purpose"], x["status"], "да" if x["launchable"] else "нет", x["source"], x["path"]] for x in t],
                   user_data=[x["id"] for x in t])

    def scan_tools(self):
        self.status.setText("Обнаружение…")
        self.ctx.workers.submit(self.st.refresh_tools, lambda n: (self.status.setText(f"Найдено инструментов: {n}"), self.reload_tools()),
                                lambda e: self.status.setText(f"Ошибка: {e}"))

    def _tool(self):
        i = selected_data(self.tools)
        return next((t for t in self.st.tools() if t["id"] == i), None) if i else None

    def launch_tool(self):
        t = self._tool()
        if not t: return info(self, "AI", "Выберите инструмент.")
        if not t["launchable"]: return error(self, "Для этого инструмента запуск не поддерживается (не найден исполняемый файл).")
        if confirm(self, "Запуск", f"Запустить {t['name']}?\n{t['path']}"):
            safe_call(self, pu.launch, t["path"]); self.ctx.db.log_activity(f"launch ai tool {t['name']}", "requested", "ai_center")

    def reveal_tool(self):
        t = self._tool()
        if t: safe_call(self, pu.reveal, t["path"])

    # models
    def reload_models(self):
        m = self.st.models()
        fill_table(self.models, [[x["name"], x["format"], fmt_bytes(x["size_bytes"]), x["file_count"], x["quantization"] or "UNKNOWN", x["engine"] or "UNKNOWN", x["path"]] for x in m],
                   [[None, None, x["size_bytes"], x["file_count"], None, None, None] for x in m], [x["id"] for x in m])

    def scan_models(self):
        self.status.setText("Сканирование моделей…")
        self.ctx.workers.submit(self.st.refresh_models, lambda n: (self.status.setText(f"Моделей: {n}"), self.reload_models()), lambda e: self.status.setText(f"Ошибка: {e}"))

    def add_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Каталог моделей")
        if d:
            dirs = list(self.ctx.config.get("model_dirs") or [])
            if d not in dirs: dirs.append(d)
            self.ctx.config.set("model_dirs", dirs); self.scan_models()

    def reveal_model(self):
        i = selected_data(self.models)
        m = next((x for x in self.st.models() if x["id"] == i), None)
        if m: safe_call(self, pu.reveal, m["path"])

    # workspace
    def reload_projects(self):
        p = self.st.projects()
        fill_table(self.projects, [[x["name"], x["model"] or "—", x["tool"] or "—", x["state"] or "—", x["work_path"] or "—", (x["notes"] or "")[:60]] for x in p], user_data=[x["id"] for x in p])

    def _pid(self):
        i = selected_data(self.projects)
        if i is None: info(self, "AI Workspace", "Выберите проект.")
        return i

    def show_history(self):
        i = selected_data(self.projects)
        self.history.setPlainText("\n".join(f"{r['ts']}  {r['action']} — {r['result']}" for r in self.st.project_history(i)) if i else "")

    def new_project(self):
        n, ok = QInputDialog.getText(self, "Новый AI-проект", "Название:")
        if ok and n.strip(): self.st.add_project(n.strip()); self.reload_projects()

    def _choose(self, title, items):
        names = ["— нет —"] + [x["name"] for x in items]
        n, ok = QInputDialog.getItem(self, title, "Выберите:", names, 0, False)
        if not ok: return False, None
        return True, None if n == names[0] else items[names.index(n) - 1]["id"]

    def bind_model(self):
        i = self._pid()
        if i:
            ok, v = self._choose("Модель", list(self.st.models()))
            if ok: self.st.update_project(i, model_id=v); self.reload_projects(); self.show_history()

    def bind_tool(self):
        i = self._pid()
        if i:
            ok, v = self._choose("Движок", self.st.tools())
            if ok: self.st.update_project(i, tool_id=v); self.reload_projects(); self.show_history()

    def set_state(self):
        i = self._pid()
        if i:
            s, ok = QInputDialog.getItem(self, "Состояние", "Состояние:", ["active", "paused", "idea", "done"], 0, False)
            if ok: self.st.update_project(i, state=s); self.reload_projects(); self.show_history()

    def set_notes(self):
        i = self._pid()
        if i:
            cur = next(x for x in self.st.projects() if x["id"] == i)["notes"] or ""
            t, ok = QInputDialog.getMultiLineText(self, "Заметки", "Текст:", cur)
            if ok: self.st.update_project(i, notes=t); self.reload_projects(); self.show_history()

    def set_path(self):
        i = self._pid()
        if i:
            d = QFileDialog.getExistingDirectory(self, "Рабочая папка")
            if d: self.st.update_project(i, work_path=d); self.reload_projects(); self.show_history()

    def del_project(self):
        i = self._pid()
        if i and confirm(self, "Удалить", "Удалить AI-проект из каталога? Файлы не затрагиваются."): self.st.delete_project(i); self.reload_projects()

    # resources
    def refresh_res(self):
        procs = self.ctx.monitor.latest_procs
        self.ctx.workers.submit(lambda: (detector.ai_processes(procs, gpu_adapter.read_compute_apps()), gpu_adapter.read_gpus()), self._res_done, lambda e: self.res_note.setText(e))

    def _res_done(self, res):
        rows, g = res
        fill_table(self.res, [[r["name"], r["pid"], f"{r['cpu']:.1f}", fmt_bytes(r["rss"]), f"{r['vram_mb']:.0f} МБ" if r["vram_mb"] is not None else "UNKNOWN", r["exe"] or "—"] for r in rows])
        gp = g["gpus"][0] if g["available"] else None
        self.res_note.setText((f"GPU {gp['name']}: загрузка {gp['util']:.0f}%, VRAM {gp['mem_used_mb']:.0f}/{gp['mem_total_mb']:.0f} МБ. " if gp else f"{g['reason']}. ") +
                              (f"Найдено AI-процессов: {len(rows)}" if rows else "AI-процессы не найдены"))

    def on_show(self):
        self.reload_tools(); self.reload_models(); self.reload_projects()
        self.refresh_res()
        self.refresh_planner_models()

    # resource planner (spec §6.11)
    def refresh_planner_models(self):
        self.planner_model.clear()
        for m in self.st.models():
            self.planner_model.addItem(f"{m['name']} ({fmt_bytes(m['size_bytes'])})", m["id"])

    def run_planner(self):
        mid = self.planner_model.currentData()
        if mid is None:
            self.planner_out.setPlainText("Добавьте и просканируйте модели (вкладка «Локальные модели»).")
            return
        model = next((dict(m) for m in self.st.models() if m["id"] == mid), None)
        if model is None:
            self.planner_out.setPlainText("Модель не найдена в каталоге.")
            return
        ctx_tokens = self.planner_ctx.value()

        def work():
            # read_gpus (nvidia-smi) и psutil — вне GUI-потока (review fix 2)
            g = gpu_adapter.read_gpus()
            gpu_total = g["gpus"][0]["mem_total_mb"] if g["available"] and g["gpus"] else None
            ram_available = psutil.virtual_memory().available / (1024 * 1024)
            return planner.estimate(model, context=ctx_tokens, gpu_total_mb=gpu_total, ram_available_mb=ram_available)

        def done(res):
            if res["status"] != "OK":
                self.planner_out.setPlainText(f"UNKNOWN: {res['reason']}. " + "; ".join(res["constraints"]))
                return

            def _feas(v, missing):
                return "возможен (оценка)" if v else ("невозможен (оценка)" if v is False else missing)

            lines = [f"Модель: {model['name']}", res["reason"], f"Вес файла: {res['weights_mb']:.0f} МБ"]
            if res["kv_mb"] is not None:
                lines.append(f"KV-кэш (контекст {ctx_tokens}): {res['kv_mb']:.0f} МБ ({res['kv_per_token_mb']:.3f} МБ/токен)")
            lines.append(f"Итого (с накладными расходами): ≈{res['total_mb']:.0f} МБ")
            lines.append(f"GPU-запуск: {_feas(res['feasible_gpu'], 'неизвестен — нет данных VRAM')}")
            lines.append(f"CPU-запуск: {_feas(res['feasible_cpu'], 'неизвестен — нет данных RAM')}")
            if res["constraints"]:
                lines.append("Ограничения: " + "; ".join(res["constraints"]))
            self.planner_out.setPlainText("\n".join(lines))

        self.run_async(self.ctx, work, done, lambda e: self.planner_out.setPlainText(f"Ошибка: {e}"), key="planner")
