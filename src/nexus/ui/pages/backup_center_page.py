"""Backup Center page (spec 2.0 Module 11). Profiles, manual and scheduled backups (ZIP, integrity
checked), restore that never overwrites without explicit confirmation."""
import logging

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

from nexus.modules.backup_center import service as bs
from nexus.ui.components.common import (button_row, confirm, error, fill_table, info, make_table, selected_data)
from nexus.ui.pages.base import BasePage

log = logging.getLogger("nexus.ui.backup")
KINDS = [("manual", "Вручную"), ("interval", "Интервал (минуты)"), ("daily", "Ежедневно (ЧЧ:ММ)")]


class ProfileDialog(QDialog):
    def __init__(self, parent, prof=None):
        super().__init__(parent)
        self.setWindowTitle("Профиль резервного копирования")
        form = QFormLayout(self)
        self.name = QLineEdit(prof["name"] if prof else "")
        self.sources = QLineEdit("; ".join(prof["sources"]) if prof else "")
        src_btn = QPushButton("Добавить каталог…")
        src_btn.clicked.connect(self._add_source)
        self.dest = QLineEdit(prof["dest_dir"] if prof else "")
        dest_btn = QPushButton("…")
        dest_btn.setFixedWidth(30)
        dest_btn.clicked.connect(self._pick_dest)
        self.kind = QComboBox()
        for _k, label in KINDS:
            self.kind.addItem(label)
        self.value = QLineEdit(prof["schedule_value"] or "" if prof else "")
        form.addRow("Название:", self.name)
        form.addRow("Источники (;):", self.sources)
        form.addRow("", src_btn)
        form.addRow("Каталог копий:", self.dest)
        form.addRow("", dest_btn)
        form.addRow("Расписание:", self.kind)
        form.addRow("Параметр расписания:", self.value)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        if prof:
            idx = [k for k, _ in KINDS].index(prof["schedule_kind"])
            self.kind.setCurrentIndex(idx)

    def _add_source(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Каталог для резервного копирования")
        if d:
            cur = [x.strip() for x in self.sources.text().split(";") if x.strip()]
            if d not in cur:
                cur.append(d)
            self.sources.setText("; ".join(cur))

    def _pick_dest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Каталог для копий")
        if d:
            self.dest.setText(d)

    def result_values(self) -> dict:
        return {"name": self.name.text().strip(), "sources": [s.strip() for s in self.sources.text().split(";") if s.strip()],
                "dest_dir": self.dest.text().strip(),
                "schedule_kind": [k for k, _ in KINDS][self.kind.currentIndex()],
                "schedule_value": self.value.text().strip() or None}


class BackupCenterPage(BasePage):
    def __init__(self, ctx):
        super().__init__("Backup Center")
        self.ctx = ctx
        self.store = bs.BackupStore(ctx.db)
        self._running = False
        self.layout_.addLayout(button_row(
            ("Создать профиль", self.add_profile), ("Изменить", self.edit_profile), ("Удалить", self.delete_profile),
            ("Создать копию сейчас", self.run_now), ("Восстановить…", self.restore_dialog), ("История", self.show_history)))
        self.table = make_table(["Название", "Источники", "Каталог копий", "Расписание"])
        self.layout_.addWidget(self.table, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.layout_.addWidget(self.status)
        self.reload()

    def reload(self) -> None:
        profiles = self.store.profiles()
        rows = [[p["name"], "; ".join(p["sources"]), p["dest_dir"],
                 p["schedule_kind"] + (f" ({p['schedule_value']})" if p["schedule_value"] else "")] for p in profiles]
        fill_table(self.table, rows, user_data=[p["id"] for p in profiles])

    def _selected(self):
        pid = selected_data(self.table)
        if pid is None:
            info(self, "NEXUS DESK", "Выберите профиль в таблице.")
        return pid

    # ---------- profiles
    def add_profile(self) -> None:
        dlg = ProfileDialog(self)
        if dlg.exec() and dlg.result_values()["name"]:
            v = dlg.result_values()
            try:
                self.store.add_profile(**v)
                bs.register_scheduled(self.ctx)
            except (bs.BackupError, ValueError) as e:
                error(self, str(e))
                return
            self.reload()

    def edit_profile(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        prof = self.store.profile(pid)
        dlg = ProfileDialog(self, prof)
        if dlg.exec():
            v = dlg.result_values()
            try:
                self.store.update_profile(pid, **v)
                bs.register_scheduled(self.ctx)
            except (bs.BackupError, ValueError) as e:
                error(self, str(e))
                return
            self.reload()

    def delete_profile(self) -> None:
        pid = self._selected()
        if pid is None:
            return
        if not confirm(self, "Удаление профиля", "Удалить профиль? Существующие архивы и история копий сохраняются."):
            return
        self.store.delete_profile(pid)
        try:
            self.ctx.scheduler.remove_job(f"backup:{pid}")
        except KeyError:
            pass
        self.reload()

    # ---------- backup / restore
    def run_now(self) -> None:
        pid = self._selected()
        if pid is None or self._running:
            return
        self._running = True
        self.status.setText("Создание резервной копии…")
        # submit(fn, on_result, on_error, *args): db и pid — аргументы run_profile (был баг: TypeError)
        self.ctx.workers.submit(bs.run_profile, self._run_done, self._run_fail, self.ctx.db, pid)

    def _run_done(self, res: dict) -> None:
        self._running = False
        self.status.setText(f"Копия создана: {res['archive']} ({res['files']} файлов, целостность {res['integrity']})")
        info(self, "NEXUS DESK", f"Резервная копия создана.\n{res['archive']}\nЦелостность: {res['integrity']}")

    def _run_fail(self, msg: str) -> None:
        self._running = False
        self.status.setText(f"Ошибка: {msg}")
        error(self, f"Резервное копирование не выполнено: {msg}")

    def restore_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Восстановление из копии")
        form = QFormLayout(dlg)
        arch = QLineEdit()
        ab = QPushButton("…")
        ab.setFixedWidth(30)
        ab.clicked.connect(lambda: arch.setText(QFileDialog.getOpenFileName(dlg, "Файл архива", "", "ZIP (*.zip)")[0]))
        ar = QHBoxLayout()
        ar.addWidget(arch)
        ar.addWidget(ab)
        dest = QLineEdit()
        db_ = QPushButton("…")
        db_.setFixedWidth(30)
        db_.clicked.connect(lambda: dest.setText(QFileDialog.getExistingDirectory(dlg, "Куда восстановить")))
        dr = QHBoxLayout()
        dr.addWidget(dest)
        dr.addWidget(db_)
        over = QCheckBox("Перезаписывать существующие файлы (требует подтверждения)")
        form.addRow("Архив:", ar)
        form.addRow("Каталог:", dr)
        form.addRow("", over)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if not dlg.exec():
            return
        if not arch.text().strip() or not dest.text().strip():
            error(self, "Укажите архив и каталог восстановления.")
            return
        overwrite = over.isChecked()
        if overwrite and not confirm(self, "Восстановление",
                                     "Существующие файлы будут ПЕРЕЗАПИСАНЫ. Продолжить?\n" + dest.text().strip()):
            return
        self.status.setText("Восстановление…")
        # submit(fn, on_result, on_error, *args): аргументы restore (был баг: TypeError)
        self.ctx.workers.submit(bs.restore, self._restore_done, self._run_fail,
                                self.ctx.db, arch.text().strip(), dest.text().strip(), overwrite)

    def _restore_done(self, res: dict) -> None:
        self.status.setText(f"Восстановлено файлов: {res['restored']} → {res['dest']}")
        skipped = "\n".join(res["skipped"][:10])
        info(self, "NEXUS DESK",
             f"Восстановлено файлов: {res['restored']}\nПропущено (существуют/небезопасные): {len(res['skipped'])}"
             + (f"\n{skipped}" if skipped else ""))

    def show_history(self) -> None:
        rows = self.store.history(limit=200)
        dlg = QDialog(self)
        dlg.setWindowTitle("История резервных копий")
        dl = QVBoxLayout(dlg)
        t = make_table(["Время", "Профиль", "Архив", "Размер", "Файлов", "Целостность"])
        from nexus.ui.components.common import fmt_bytes
        fill_table(t, [[r["ts"], r["profile_name"] or "?", r["archive_path"], fmt_bytes(r["size_bytes"]),
                        r["files"], r["integrity"]] for r in rows])
        t.resizeColumnsToContents()
        dl.addWidget(t)
        close = QPushButton("Закрыть")
        close.clicked.connect(dlg.accept)
        dl.addWidget(close)
        dlg.resize(860, 450)
        dlg.exec()

    def on_show(self) -> None:
        self.reload()
