"""Generates src/nexus/resources/icons/nexus.ico (+ png) with Qt only. Run: python scripts/make_icon.py"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter

app = QGuiApplication(sys.argv)
out = Path(__file__).resolve().parent.parent / "src" / "nexus" / "resources" / "icons"
out.mkdir(parents=True, exist_ok=True)
img = QImage(256, 256, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing)
p.setBrush(QColor("#202327")); p.setPen(Qt.NoPen); p.drawRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
p.setPen(QColor("#4f8cff")); f = QFont("Arial", 120, QFont.Bold); p.setFont(f)
p.drawText(QRectF(0, 0, 256, 256), Qt.AlignCenter, "N")
p.end()
ok_png = img.save(str(out / "nexus.png"))
ok_ico = img.save(str(out / "nexus.ico"))
print("png", ok_png, "ico", ok_ico)


# spin-box arrows used by the theme stylesheet (light arrows for dark themes, dark for LIGHT)
from PySide6.QtGui import QPolygonF
from PySide6.QtCore import QPointF
for tone, col in (("light", "#e6e8ea"), ("dark", "#1b1d20")):
    for name, pts in (("up", [(2, 8), (7, 2), (12, 8)]), ("down", [(2, 2), (7, 8), (12, 2)])):
        a = QImage(14, 10, QImage.Format_ARGB32); a.fill(Qt.transparent)
        q = QPainter(a); q.setRenderHint(QPainter.Antialiasing); q.setBrush(QColor(col)); q.setPen(Qt.NoPen)
        q.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts])); q.end()
        a.save(str(out / f"arrow_{name}_{tone}.png"))

sys.exit(0 if ok_png and ok_ico else 1)
