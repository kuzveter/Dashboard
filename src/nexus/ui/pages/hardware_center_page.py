"""Hardware Center page (spec 2.0 Module 10). All values come from real sources; anything the
system does not expose is shown as «—»/UNKNOWN, never invented."""
import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from nexus.modules.hardware_center.service import HardwareStore, snapshot
from nexus.ui.components.common import button_row, fill_table, fmt_bytes, info, make_table
from nexus.ui.pages.base import BasePage, card

log = logging.getLogger("nexus.ui.hardware")


def _v(x, suffix="") -> str:
    return "—" if x is None or x == "" else f"{x}{suffix}"


def _card(title: str):
    f = card()
    lay = QVBoxLayout(f)
    h = QLabel(title)
    h.setStyleSheet("font-weight: 600;")
    lay.addWidget(h)
    return f, lay


class HardwareCenterPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Hardware Center")
        self.ctx = ctx
        self.store = HardwareStore(ctx.db)
        self._snap = None
        self._loading = False

        self.layout_.addLayout(button_row(("Обновить", self.refresh),
                                          ("Сохранить снимок в БД", self.save_snapshot),
                                          ("История снимков", self.show_history)))
        self.status = QLabel("Данные не загружены")
        self.status.setObjectName("muted")
        self.layout_.addWidget(self.status)

        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)

        f, self.system_lay = _card("Процессор и память")
        self.system_lay.addWidget(QLabel("—"))
        cl.addWidget(f)

        f, self.gpu_lay = _card("Графика")
        self.gpu_lay.addWidget(QLabel("—"))
        cl.addWidget(f)

        f = card()
        fl = QVBoxLayout(f)
        h = QLabel("Оперативные модули")
        h.setStyleSheet("font-weight: 600;")
        fl.addWidget(h)
        self.mem_table = make_table(["Слот", "Производитель", "Part", "Объём", "Скорость, MT/s", "Настроено", "Тип"])
        fl.addWidget(self.mem_table)
        cl.addWidget(f)

        f = card()
        fl = QVBoxLayout(f)
        h = QLabel("Накопители")
        h.setStyleSheet("font-weight: 600;")
        fl.addWidget(h)
        self.drive_table = make_table(["Модель", "Интерфейс", "Объём", "Тип"])
        fl.addWidget(self.drive_table)
        self.vol_table = make_table(["Том", "ФС", "Всего", "Свободно", "Заполнение"])
        fl.addWidget(self.vol_table)
        cl.addWidget(f)

        f, self.devices_lay = _card("Плата, BIOS, устройства")
        self.devices_lay.addWidget(QLabel("—"))
        cl.addWidget(f)
        cl.addStretch(1)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(content)
        sc.setFrameShape(QFrame.NoFrame)
        self.layout_.addWidget(sc, 1)

    # ---------- data flow
    def refresh(self) -> None:
        if self._loading:
            return
        self._loading = True
        self.status.setText("Сбор данных оборудования…")
        self.ctx.workers.submit(snapshot, on_result=self._apply, on_error=self._fail)

    def _fail(self, msg: str) -> None:
        self._loading = False
        self.status.setText(f"Ошибка сбора данных: {msg}")

    def _apply(self, snap: dict) -> None:
        self._loading = False
        self._snap = snap
        c, ram, b = snap["cpu"], snap["ram"], snap["board"]
        lines = [
            f"Процессор: {_v(c.get('name'))}",
            f"Архитектура: {_v(c.get('arch'))} · ядер: {_v(c.get('physical'))} · потоков: {_v(c.get('logical'))}",
            f"Частота: {_v(c.get('freq_current'))} МГц (макс. {_v(c.get('freq_max'))} МГц)",
            f"RAM: {fmt_bytes(ram.get('total'))} · занято {ram.get('percent', '—')}% · свободно {fmt_bytes(ram.get('available'))}",
            f"Swap: {fmt_bytes(ram.get('swap_used'))} из {fmt_bytes(ram.get('swap_total'))}",
        ]
        self._set_lines(self.system_lay, lines)

        gpu = snap["gpu"]
        if gpu["available"]:
            glines = []
            for g in gpu["gpus"]:
                glines.append(f"{g.get('name')}: загрузка {_v(g.get('util'), '%')} · температура {_v(g.get('temp_c'), ' °C')} · "
                              f"VRAM {fmt_bytes((g.get('mem_used_mb') or 0) * 1024 * 1024) if g.get('mem_used_mb') is not None else '—'} / "
                              f"{fmt_bytes((g.get('mem_total_mb') or 0) * 1024 * 1024) if g.get('mem_total_mb') is not None else '—'} · драйвер {g.get('driver', '—')}")
            self._set_lines(self.gpu_lay, glines)
        else:
            self._set_lines(self.gpu_lay, [f"NVIDIA GPU не обнаружены ({gpu.get('reason') or 'нет данных'}) · AMD/Intel адаптеры не подключены"])

        fill_table(self.mem_table, [[m.get("slot"), m.get("manufacturer"), m.get("part"),
                                     fmt_bytes(m.get("size_bytes")), m.get("speed_mts"),
                                     m.get("configured_mts"), m.get("type") or "UNKNOWN"] for m in snap["memory_modules"]])
        fill_table(self.drive_table, [[d.get("model"), d.get("interface") or "UNKNOWN",
                                       fmt_bytes(d.get("size_bytes")), d.get("media_type") or "UNKNOWN"] for d in snap["disk_drives"]])
        fill_table(self.vol_table, [[v.get("device"), v.get("fstype"), fmt_bytes(v.get("total")),
                                     fmt_bytes(v.get("free")), f"{v.get('percent')}%" if v.get("percent") is not None else "—"] for v in snap["volumes"]])

        mb = snap["board"]
        dlines = [
            f"Плата: {_v(mb.get('board_vendor'))} {_v(mb.get('board_model'))} {_v(mb.get('board_version'))}",
            f"BIOS: {_v(mb.get('bios_vendor'))} {_v(mb.get('bios_version'))} · источник: {_v(mb.get('source'))}",
            f"Система: {_v(mb.get('system_vendor'))} {_v(mb.get('system_model'))}",
        ]
        dlines += [f"Монитор: {m.get('adapter')}" + (f" · {m.get('monitor')}" if m.get("monitor") else "") for m in snap["monitors"]]
        dlines += [f"Аудио: {a.get('name')}" for a in (snap["audio"] or [])] or ["Аудио: UNKNOWN (pycaw недоступен)"]
        dlines += [f"Принтер: {p.get('name')}" + (" (по умолчанию)" if p.get("default") else "") + (" (офлайн)" if p.get("offline") else "") for p in snap["printers"]]
        dlines += [f"Сеть: {i.get('name')} — IP {i.get('ip') or '—'} · {'подключено' if i.get('up') else 'отключено'}" for i in snap["network"]]
        smart = snap.get("smart")
        if smart:
            dlines += [f"SMART {s.get('device') or '?'}: {'ПРЕДСКАЗАН ОТКАЗ (reason ' + str(s.get('reason')) + ')' if s.get('predict_failure') else 'ok'}"
                       for s in smart]
        else:
            dlines.append("SMART: UNKNOWN (источник root\\wmi недоступен, обычно нужны права администратора — NEX-6)")
        self._set_lines(self.devices_lay, dlines)

        from datetime import datetime
        self.status.setText(f"Обновлено: {datetime.now().strftime('%H:%M:%S')} · источники: psutil, nvidia-smi, реестр Windows, PowerShell CIM, pycaw")

    def _set_lines(self, lay: QVBoxLayout, lines: list[str]) -> None:
        while lay.count() > 1:
            it = lay.takeAt(lay.count() - 1)
            if it.widget():
                it.widget().deleteLater()
        for text in lines:
            lbl = QLabel(text)
            lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(lbl)

    # ---------- actions
    def save_snapshot(self) -> None:
        if not self._snap:
            info(self, "NEXUS DESK", "Сначала нажмите «Обновить» — снимок ещё не собран.")
            return
        try:
            n = self.store.save_snapshot(self._snap)
        except Exception as e:
            info(self, "NEXUS DESK", f"Не удалось сохранить снимок: {e}")
            return
        info(self, "NEXUS DESK", f"Снимок сохранён: {n} записей об устройствах.")

    def show_history(self) -> None:
        rows = self.store.history(limit=300)
        dlg = QDialog(self)
        dlg.setWindowTitle("История снимков оборудования")
        dl = QVBoxLayout(dlg)
        t = make_table(["Время", "Тип", "Устройство"])
        fill_table(t, [[r["ts"], r["kind"], r["name"]] for r in rows])
        t.resizeColumnsToContents()
        dl.addWidget(t)
        close = QPushButton("Закрыть")
        close.clicked.connect(dlg.accept)
        dl.addWidget(close)
        dlg.resize(700, 450)
        dlg.exec()

    def on_show(self) -> None:
        if self._snap is None:
            self.refresh()
