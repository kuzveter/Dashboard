import os
import time

import psutil
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QTabWidget,
                               QVBoxLayout, QWidget)

from nexus.adapters import platform_utils as pu
from nexus.adapters import system as sysinfo
from nexus.adapters import network_intel as netintel
from nexus.modules.system_monitor import processes as procmod
from nexus.ui.components.chart import LineChart
from nexus.ui.components.common import (button_row, confirm, error, fill_table, fmt_bytes, fmt_pct, info, make_table,
                                        safe_call, selected_data)
from nexus.ui.pages.base import BasePage

INTERVALS = {"60 секунд": 60, "15 минут": 900, "1 час": 3600, "24 часа": 86400}
METRIC_LABELS = {"cpu": "CPU %", "ram": "RAM %", "swap": "Swap %", "gpu_util": "GPU %", "gpu_mem": "VRAM %", "net_down": "Сеть ↓ Б/с", "net_up": "Сеть ↑ Б/с"}


class SystemMonitorPage(BasePage):
    def __init__(self, ctx):
        super().__init__("System Monitor")
        self.ctx = ctx
        self.tabs = QTabWidget()
        self.layout_.addWidget(self.tabs, 1)
        self._build_overview()
        self._build_charts()
        self._build_processes()
        self._build_netintel()
        ctx.monitor.sample_ready.connect(self._on_sample)
        self._static_done = False

    # ---- overview
    def _build_overview(self):
        w = QWidget(); l = QVBoxLayout(w)
        self.cpu_info = QLabel(); self.ram_info = QLabel(); self.gpu_info = QLabel(); self.net_info = QLabel()
        for x in (self.cpu_info, self.ram_info, self.gpu_info, self.net_info):
            x.setWordWrap(True); l.addWidget(x)
        l.addWidget(QLabel("Ядра CPU"))
        self.cores = make_table(["Ядро", "Загрузка"], False); self.cores.setMaximumHeight(180); l.addWidget(self.cores)
        l.addWidget(QLabel("Диски"))
        self.disks = make_table(["Диск", "Модель", "ФС", "Всего", "Свободно", "Заполнено", "Статус"]); l.addWidget(self.disks, 1)
        self.tabs.addTab(w, "Обзор")

    def _on_sample(self, s):
        if not self.isVisible():
            return
        if self.tabs.currentIndex() == 0:
            self._update_overview(s)
        elif self.tabs.currentIndex() == 1:
            self.refresh_chart()
        elif self.tabs.currentIndex() == 2 and self.auto_proc.isChecked() and s.get("procs") is not None:
            self.refresh_processes()

    def _update_overview(self, s):
        if not self._static_done:
            c = sysinfo.cpu_static()
            self._cpu_static = f"{c['name']} · {c['arch']} · физ. ядер {c['physical']}, логических {c['logical']}"
            self._static_done = True
        f = s.get("freq")
        self.cpu_info.setText(f"CPU: {self._cpu_static}\nЗагрузка {fmt_pct(s['cpu'])} · частота {f['current']:.0f} МГц" if f else f"CPU: {self._cpu_static}\nЗагрузка {fmt_pct(s['cpu'])} · частота UNKNOWN")
        m = s["mem"]
        self.ram_info.setText(f"RAM: всего {fmt_bytes(m['total'])}, использовано {fmt_bytes(m['used'])} ({m['percent']:.0f}%), доступно {fmt_bytes(m['available'])}, свободно {fmt_bytes(m['free'])}\n"
                              f"Swap/Pagefile: {fmt_bytes(m['swap_used'])} из {fmt_bytes(m['swap_total'])} ({m['swap_percent']:.0f}%)")
        g = self.ctx.monitor.latest_gpu
        if g["available"]:
            x = g["gpus"][0]
            self.gpu_info.setText(f"GPU: {x['name']} · загрузка {fmt_pct(x['util'])} · VRAM {x['mem_used_mb']:.0f}/{x['mem_total_mb']:.0f} МБ · {x['temp_c']:.0f} °C · "
                                  f"{('%.0f Вт' % x['power_w']) if x['power_w'] is not None else 'питание UNKNOWN'} · {x['clock_gr']:.0f}/{x['clock_mem']:.0f} МГц · драйвер {x['driver']}")
        else:
            self.gpu_info.setText(f"GPU: {g['reason']}")
        n = s["net"]
        ai = sysinfo.active_interface() if int(time.time()) % 5 == 0 or not hasattr(self, "_iface") else self._iface
        self._iface = ai
        gd = getattr(self, "_gd", None) or sysinfo.gateway_dns()
        self._gd = gd
        self.net_info.setText(f"Сеть: ↓ {fmt_bytes(n['down'])}/с · ↑ {fmt_bytes(n['up'])}/с · принято {fmt_bytes(n['total_recv'])} · отправлено {fmt_bytes(n['total_sent'])}\n"
                              f"Интерфейс: {ai['name'] if ai else 'UNKNOWN'} · IP {ai['ip'] if ai else 'UNKNOWN'} · шлюз {gd['gateway'] or 'UNKNOWN'} · DNS {', '.join(gd['dns']) or 'UNKNOWN'}")
        fill_table(self.cores, [[f"Ядро {i}", f"{v:.0f}%"] for i, v in enumerate(s["cores"])])
        if s.get("disks") is not None:
            rows = [[d["mount"], d["model"] or "UNKNOWN", d["fstype"], fmt_bytes(d["total"]), fmt_bytes(d["free"]), fmt_pct(d["percent"]), d["status"]] for d in s["disks"]]
            fill_table(self.disks, rows)

    # ---- charts
    def _build_charts(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.interval = QComboBox(); self.interval.addItems(list(INTERVALS))
        row.addWidget(QLabel("Интервал")); row.addWidget(self.interval)
        self.metric_boxes = {}
        sel = self.ctx.config.get("chart_metrics") or ["cpu", "ram"]
        for k, lab in METRIC_LABELS.items():
            cb = QCheckBox(lab); cb.setChecked(k in sel); cb.toggled.connect(self._metrics_changed)
            self.metric_boxes[k] = cb; row.addWidget(cb)
        row.addStretch(1)
        l.addLayout(row)
        self.chart = LineChart(unit="")
        l.addWidget(self.chart, 1)
        self.chart_note = QLabel(""); self.chart_note.setObjectName("muted"); l.addWidget(self.chart_note)
        self.interval.currentTextChanged.connect(lambda *_: self.refresh_chart())
        self.tabs.addTab(w, "Графики")

    def _metrics_changed(self):
        self.ctx.config.set("chart_metrics", [k for k, c in self.metric_boxes.items() if c.isChecked()])
        self.refresh_chart()

    def _chosen_metrics(self):
        return [k for k, c in self.metric_boxes.items() if c.isChecked()]

    def refresh_chart(self):
        secs = INTERVALS[self.interval.currentText()]
        chosen = self._chosen_metrics()
        percent_only = all(k in ("cpu", "ram", "swap", "gpu_util", "gpu_mem") for k in chosen)
        self.chart.fixed_max = 100 if percent_only else None
        self._chart_request = (secs, tuple(chosen))
        if secs == 60:
            mon = self.ctx.monitor
            self.chart.set_series({METRIC_LABELS[k]: [(s["ts"], s[k]) for s in mon.live if s.get(k) is not None and s["ts"] >= time.time() - 60] for k in chosen})
        else:
            if self._section_busy("chart"):
                self._chart_dirty = True            # перезапрос будет сделан по завершении текущего
                return
            self._chart_dirty = False
            request = self._chart_request

            def load_history():
                return {k: self.ctx.monitor.store.history(k, secs) for k in chosen}

            def done(payload):
                current = (INTERVALS[self.interval.currentText()], tuple(self._chosen_metrics()))
                # устаревший ответ (интервал/метрики сменились) или был пропущенный перезапрос: не рисуем stale
                if getattr(self, "_chart_dirty", False) or current != request:
                    self.refresh_chart()
                    return
                self.chart.set_series({METRIC_LABELS[k]: pts for k, pts in payload.items()})

            self.run_async(self.ctx, load_history, done, key="chart")
        self.chart_note.setText("Источник: " + ("оперативные замеры" if secs == 60 else "SQLite (усреднение по 10 с)") +
                                ("" if self.ctx.config.get("analytics_enabled") else " · сохранение истории отключено в настройках"))

    # ---- processes
    def _build_processes(self):
        w = QWidget(); l = QVBoxLayout(w)
        row = QHBoxLayout()
        self.proc_search = QLineEdit(); self.proc_search.setPlaceholderText("Фильтр по имени/PID…"); self.proc_search.textChanged.connect(lambda *_: self.refresh_processes())
        self.auto_proc = QCheckBox("Автообновление"); self.auto_proc.setChecked(True)
        row.addWidget(self.proc_search); row.addWidget(self.auto_proc)
        l.addLayout(row)
        self.proc_table = make_table(["Имя", "PID", "CPU %", "RAM", "Диск/с", "Сеть", "Путь", "Пользователь", "Запущен"])
        l.addWidget(self.proc_table, 1)
        l.addLayout(button_row(("Открыть расположение", self.open_loc), ("Свойства", self.props), ("Завершить…", self.kill),
                               ("Перезапустить…", self.restart), ("В исключения мониторинга", self.exclude)))
        self.tabs.addTab(w, "Процессы")

    def refresh_processes(self):
        rows = self.ctx.monitor.latest_procs
        q = self.proc_search.text().lower()
        rows = [r for r in rows if not q or q in r["name"].lower() or q == str(r["pid"])]
        data = [[r["name"], r["pid"], f"{r['cpu']:.1f}", fmt_bytes(r["rss"]), fmt_bytes(r["disk_bps"]), "UNKNOWN", r["exe"] or "—", r["user"] or "—", r["started"]] for r in rows]
        keys = [[None, r["pid"], r["cpu"], r["rss"], r["disk_bps"] or 0, None, None, None, None] for r in rows]
        sel = selected_data(self.proc_table)
        fill_table(self.proc_table, data, keys, [r["pid"] for r in rows])

    def _sel(self):
        pid = selected_data(self.proc_table)
        if pid is None:
            info(self, "Процессы", "Выберите процесс в таблице.")
        return pid

    def _row(self, pid):
        return next((r for r in self.ctx.monitor.latest_procs if r["pid"] == pid), None)

    def open_loc(self):
        pid = self._sel(); r = pid and self._row(pid)
        if r:
            if not r["exe"]: return error(self, "Путь к файлу недоступен (нет прав или системный процесс).")
            safe_call(self, pu.reveal, r["exe"])

    def props(self):
        pid = self._sel()
        if pid is None: return
        try:
            d = procmod.details(pid)
        except psutil.Error as e:
            return error(self, f"Процесс недоступен: {e}")
        info(self, f"Свойства {d['name']}", "\n".join(f"{k}: {v}" for k, v in d.items()))

    def kill(self):
        pid = self._sel(); r = pid and self._row(pid)
        if not r: return
        if r["protected"]:
            return error(self, f"{r['name']} (PID {pid}) — защищённый процесс, завершение запрещено.")
        if confirm(self, "Завершить процесс", f"Завершить {r['name']} (PID {pid})? Несохранённые данные будут потеряны."):
            res = safe_call(self, procmod.terminate, pid)
            self.ctx.db.log_activity(f"terminate {r['name']} pid={pid}", str(res), "system_monitor")

    def restart(self):
        pid = self._sel(); r = pid and self._row(pid)
        if not r: return
        if r["protected"]:
            return error(self, f"{r['name']} защищён, перезапуск запрещён.")
        if confirm(self, "Перезапуск", f"Завершить и заново запустить {r['name']} (PID {pid}) с той же командной строкой?"):
            res = safe_call(self, procmod.restart, pid)
            self.ctx.db.log_activity(f"restart {r['name']} pid={pid}", f"new pid {res}", "system_monitor")

    def exclude(self):
        pid = self._sel(); r = pid and self._row(pid)
        if r:
            ex = list(self.ctx.config.get("monitor_exclusions") or [])
            if r["name"] not in ex: ex.append(r["name"])
            self.ctx.config.set("monitor_exclusions", ex)
            info(self, "Исключения", f"{r['name']} скрыт из списка процессов. Список: Настройки → monitor_exclusions в config.json.")

    def on_show(self):
        if self.ctx.monitor.latest:
            self._on_sample(self.ctx.monitor.latest)
        self.refresh_processes()
        self.refresh_chart()

    # ---- network intelligence (spec §6.12), read-only
    def _build_netintel(self):
        w = QWidget(); l = QVBoxLayout(w)
        self.net_conn_t = make_table(["Протокол", "Локальный", "Удалённый", "Статус", "PID", "Процесс"]); l.addWidget(self.net_conn_t, 1)
        self.net_listen_t = make_table(["Протокол", "Адрес", "PID", "Процесс"]); self.net_listen_t.setMaximumHeight(140); l.addWidget(self.net_listen_t)
        self.net_sum_l = QLabel("Соединения не анализировались."); self.net_sum_l.setObjectName("muted"); self.net_sum_l.setWordWrap(True); l.addWidget(self.net_sum_l)
        l.addLayout(button_row(("Обновить соединения", self.refresh_netintel),))
        l.addWidget(QLabel("Только просмотр: без сканирования устройств и без перехвата содержимого трафика."))
        self.tabs.addTab(w, "Сеть")

    def refresh_netintel(self):
        def done(payload):
            conns, listen, traffic, summ = payload
            fill_table(self.net_conn_t, [[c["proto"], c["laddr"] or "—", c["raddr"] or "—", c["status"] or "—",
                                          str(c["pid"]) if c["pid"] else "—", c["process"] or "UNKNOWN"] for c in conns])
            fill_table(self.net_listen_t, [[p["proto"], p["laddr"], str(p["pid"]) if p["pid"] else "—", p["process"] or "UNKNOWN"] for p in listen])
            from nexus.ui.components.common import fmt_bytes
            self.net_sum_l.setText(f"Соединений: {summ['connections']} · прослушивают: {summ['listening']} · адаптеров: {summ['adapters']} · "
                                   f"отправлено {fmt_bytes(summ['totals']['bytes_sent'])}, получено {fmt_bytes(summ['totals']['bytes_recv'])}")
        self.net_sum_l.setText("Загрузка…")
        self.run_async(self.ctx, lambda: (netintel.active_connections(), netintel.listening_ports(),
                                          netintel.adapter_traffic(), netintel.summary()),
                       done, lambda e: self.net_sum_l.setText(f"Сеть: {e}"), key="netintel")
