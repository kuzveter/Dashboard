import psutil
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QTabWidget, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

from nexus.adapters import platform_utils as pu
from nexus.adapters import system as sysinfo
from nexus.adapters import windows as win
from nexus.adapters import boot_analyzer as bootmod
from nexus.ui.components.common import button_row, confirm, error, fill_table, info, make_table, safe_call, selected_data
from nexus.ui.pages.base import BasePage


class WindowsControlPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Windows Control")
        self.ctx = ctx
        self.tabs = QTabWidget(); self.layout_.addWidget(self.tabs, 1)
        self.banner = QLabel("" if pu.IS_WIN else "Эта система — не Windows: автозагрузка, службы, питание и звук недоступны. Раздел «Сеть» работает."); self.banner.setObjectName("muted")
        self.layout_.addWidget(self.banner)
        # startup
        w = QWidget(); l = QVBoxLayout(w)
        self.start_t = make_table(["Название", "Путь", "Источник", "Состояние", "Издатель"]); l.addWidget(self.start_t, 1)
        l.addLayout(button_row(("Обновить", self.load_startup), ("Включить…", lambda: self.toggle(True)), ("Отключить…", lambda: self.toggle(False))))
        self.tabs.addTab(w, "Автозагрузка")
        # services
        w = QWidget(); l = QVBoxLayout(w)
        self.svc_t = make_table(["Название", "Имя", "Состояние", "Запуск", "Описание"]); l.addWidget(self.svc_t, 1)
        l.addLayout(button_row(("Обновить", self.load_services), ("Запустить", lambda: self.svc("start")), ("Остановить", lambda: self.svc("stop")), ("Перезапустить", lambda: self.svc("restart")),
                               ("Авто", lambda: self.svc_type("automatic")), ("Вручную", lambda: self.svc_type("manual")), ("Отключена", lambda: self.svc_type("disabled"))))
        self.tabs.addTab(w, "Службы")
        # power & sound
        w = QWidget(); l = QVBoxLayout(w)
        l.addLayout(button_row(("Блокировка", lambda: self.power("lock")), ("Сон", lambda: self.power("sleep")), ("Перезагрузка", lambda: self.power("restart")),
                               ("Выключение", lambda: self.power("shutdown")), ("Отменить выключение", lambda: self.power("cancel"))))
        self.audio_lbl = QLabel("Звук: —"); l.addWidget(self.audio_lbl)
        self.vol = QSlider(Qt.Horizontal); self.vol.setRange(0, 100); self.vol.sliderReleased.connect(lambda: safe_call(self, win.set_volume, self.vol.value())); l.addWidget(self.vol)
        l.addLayout(button_row(("Обновить звук", self.load_audio), ("Mute вкл", lambda: safe_call(self, win.set_mute, True)), ("Mute выкл", lambda: safe_call(self, win.set_mute, False))))
        self.comp = QLabel(""); self.comp.setWordWrap(True); l.addWidget(self.comp); l.addStretch(1)
        self.tabs.addTab(w, "Питание и звук")
        # network
        w = QWidget(); l = QVBoxLayout(w)
        self.net_t = make_table(["Адаптер", "Состояние", "IP", "Маска", "Скорость"]); l.addWidget(self.net_t, 1)
        self.net_l = QLabel(""); l.addWidget(self.net_l)
        l.addWidget(QLabel("Изменение сетевой конфигурации в базовой версии не реализовано (только просмотр)."))
        l.addLayout(button_row(("Обновить", self.load_net),))
        self.tabs.addTab(w, "Сеть")
        # boot analyzer
        w = QWidget(); l = QVBoxLayout(w)
        self.boot_t = make_table(["Название", "Путь", "Класс", "exe", "Источник", "Достоверность"]); l.addWidget(self.boot_t, 1)
        self.boot_perf_l = QLabel("Влияние на запуск: не анализировалось."); self.boot_perf_l.setObjectName("muted"); self.boot_perf_l.setWordWrap(True); l.addWidget(self.boot_perf_l)
        self.boot_rec_l = QLabel(""); self.boot_rec_l.setObjectName("muted"); self.boot_rec_l.setWordWrap(True); l.addWidget(self.boot_rec_l)
        l.addLayout(button_row(("Проанализировать автозагрузку", self.refresh_boot),
                               ("Проанализировать запуск", self.check_boot_performance),
                               ("Рекомендации", self.show_boot_recommendations)))
        l.addWidget(QLabel("Boot Analyzer только читает и советует; включение/отключение — на вкладке «Автозагрузка» с подтверждением."))
        self.tabs.addTab(w, "Boot Analyzer")

    def _err(self, e: Exception):
        error(self, str(e))

    def load_startup(self):
        def done(rows):
            self._startup = rows
            fill_table(self.start_t, [[r["name"], r["path"], r["source"], "включено" if r["enabled"] else "отключено", r["publisher"] or "UNKNOWN"] for r in rows], user_data=list(range(len(rows))))
        self.run_async(self.ctx, win.startup_entries, done, lambda e: self.banner.setText(e), key="startup")

    def toggle(self, enable):
        i = selected_data(self.start_t)
        if i is None: return info(self, "Автозагрузка", "Выберите элемент.")
        e = self._startup[i]
        if confirm(self, "Автозагрузка", f"{'Включить' if enable else 'Отключить'} «{e['name']}» в автозагрузке?"):
            r = safe_call(self, win.set_startup_enabled, e, enable)
            self.ctx.db.log_activity(f"startup {'enable' if enable else 'disable'} {e['name']}", "done", "windows_control"); self.load_startup()

    def load_services(self):
        def done(rows):
            self._svcs = rows
            fill_table(self.svc_t, [[("⚠ " if r["critical"] else "") + r["name"], r["id"], r["status"], r["start_type"], r["description"]] for r in rows], user_data=list(range(len(rows))))
        self.run_async(self.ctx, win.services, done, lambda e: self.banner.setText(e), key="services")

    def _svc(self):
        i = selected_data(self.svc_t)
        if i is None: info(self, "Службы", "Выберите службу."); return None
        return self._svcs[i]

    def _guard(self, s, what):
        text = f"{what} службу «{s['name']}» ({s['id']})?"
        if s["critical"]: text = f"ВНИМАНИЕ: это критическая служба Windows. Изменение может нарушить работу системы.\n\n" + text
        return confirm(self, "Службы", text)

    def svc(self, action):
        s = self._svc()
        if s and self._guard(s, {"start": "Запустить", "stop": "Остановить", "restart": "Перезапустить"}[action]):
            safe_call(self, win.service_action, s["id"], action); self.ctx.db.log_activity(f"service {action} {s['id']}", "requested", "windows_control"); self.load_services()

    def svc_type(self, t):
        s = self._svc()
        if s and self._guard(s, f"Изменить тип запуска ({t}) для"):
            safe_call(self, win.service_set_start_type, s["id"], t); self.ctx.db.log_activity(f"service start type {t} {s['id']}", "requested", "windows_control"); self.load_services()

    def power(self, a):
        if a in ("restart", "shutdown") and not confirm(self, "Питание", f"{'Перезагрузить' if a == 'restart' else 'Выключить'} компьютер? Будет задержка 15 секунд, её можно отменить."): return
        if a == "sleep" and not confirm(self, "Питание", "Перевести компьютер в сон?"): return
        safe_call(self, win.power, a); self.ctx.db.log_activity(f"power {a}", "requested", "windows_control")

    def load_audio(self):
        def done(state):
            self.audio_lbl.setText(f"Звук: {state['device']}, громкость {state['volume']}%, {'mute' if state['muted'] else 'звук включён'}. {state['switching']}")
            self.vol.setValue(state["volume"])
        self.run_async(self.ctx, win.audio_state, done, lambda e: self.audio_lbl.setText(f"Звук: {e}"), key="audio")

    def load_net(self):
        def net_rows():
            ifs = sysinfo.interfaces(); gd = sysinfo.gateway_dns()
            return [[i["name"], "подключён" if i["up"] else "отключён", i["ip"] or "—", i["mask"] or "—", f"{i['speed_mbps']} Мбит/с" if i["speed_mbps"] else "UNKNOWN"] for i in ifs], gd
        def done(payload):
            rows, gd = payload
            fill_table(self.net_t, rows)
            self.net_l.setText(f"Шлюз: {gd['gateway'] or 'UNKNOWN'} · DNS: {', '.join(gd['dns']) or 'UNKNOWN'} (источник: {gd['source']})")
        self.net_l.setText("Загрузка…")
        self.run_async(self.ctx, net_rows, done, lambda e: self.net_l.setText(f"Сеть: {e}"), key="net")

    def load_components(self):
        def done(comps):
            self.comp.setText("Компоненты: " + "; ".join(f"{c['name']} — {c['status']}" for c in comps))
        self.run_async(self.ctx, win.windows_components, done, lambda e: self.comp.setText(str(e)), key="components")

    # ---- boot analyzer (spec §6.3)
    def refresh_boot(self):
        def done(items):
            self._boot_items = items
            fill_table(self.boot_t, [[i["name"], i["path"] or "—", i["location_class"],
                                      {True: "есть", False: "нет", None: "UNKNOWN"}[i["exe_exists"]],
                                      i["source"] or "—", i["confidence"]] for i in items])
        self.run_async(self.ctx, bootmod.analyze_startup, done, lambda e: self.boot_perf_l.setText(f"Boot: {e}"), key="boot")

    def check_boot_performance(self):
        def done(res):
            if not res["available"]:
                self.boot_perf_l.setText(f"Влияние на запуск: недоступно — {res['reason']}")
                return
            parts = []
            if res["boot_time_ms"] is not None:
                parts.append(f"время загрузки ≈{res['boot_time_ms']} мс")
            if res["slow_startups"]:
                parts.append("медленные: " + ", ".join(f"{s['app']} (+{s['degradation_ms']} мс)" for s in res["slow_startups"][:5]))
            self.boot_perf_l.setText("Влияние на запуск: " + ("; ".join(parts) if parts else res.get("reason") or "событий деградации не найдено"))
        self.run_async(self.ctx, bootmod.boot_performance, done, lambda e: self.boot_perf_l.setText(f"Boot: {e}"), key="bootperf")

    def show_boot_recommendations(self):
        items = getattr(self, "_boot_items", None)
        if items is None:
            # честный исход: не аналировали — не значит «всё чисто» (review fix 1)
            self.boot_rec_l.setText("Сначала нажмите «Проанализировать автозагрузку».")
            return
        recs = bootmod.recommendations(items)
        self.boot_rec_l.setText("Рекомендации: " + ("; ".join(recs) if recs else "подозрительных или устаревших записей не найдено"))

    def on_show(self):
        self.load_net()
        if pu.IS_WIN:
            self.load_startup(); self.load_services(); self.load_audio(); self.load_components()
