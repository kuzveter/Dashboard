THEMES = {
    "GRAPHITE": dict(bg="#16181b", panel="#202327", surface="#2a2e33", text="#e6e8ea", muted="#9aa0a6", border="#33383e"),
    "MIDNIGHT": dict(bg="#0b1020", panel="#121a30", surface="#1a2440", text="#e8ecf8", muted="#8f9bbd", border="#26325a"),
    "LIGHT": dict(bg="#f2f3f5", panel="#ffffff", surface="#e8eaed", text="#1b1d20", muted="#5f6368", border="#d0d3d8"),
}
STATUS = dict(ok="#3ecf6e", warn="#f2c230", crit="#ef4444")


def stylesheet(theme: str, accent: str, font_size: int, density: str) -> str:
    t = THEMES.get(theme, THEMES["GRAPHITE"])
    pad = 6 if density == "compact" else 10
    return f"""
* {{ font-size: {font_size}pt; }}
QMainWindow, QWidget#root, QStackedWidget {{ background: {t['bg']}; color: {t['text']}; }}
QWidget {{ color: {t['text']}; }}
QScrollArea {{ border: none; background: {t['bg']}; }}
QScrollArea > QWidget > QWidget {{ background: {t['bg']}; }}
QTabWidget::pane {{ border: 1px solid {t['border']}; }}
QTabBar::tab {{ background: {t['panel']}; padding: 6px 14px; }}
QTabBar::tab:selected {{ background: {t['surface']}; border-bottom: 2px solid {accent}; }}
QFrame#navPanel, QFrame#topBar, QFrame#statusBar {{ background: {t['panel']}; border: none; }}
QFrame#card {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QLabel#h1 {{ font-size: {font_size + 6}pt; font-weight: 600; }}
QLabel#muted {{ color: {t['muted']}; }}
QPushButton {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 6px; padding: {pad - 3}px {pad + 4}px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#navBtn {{ text-align: left; border: none; border-radius: 6px; padding: {pad}px {pad + 2}px; background: transparent; }}
QPushButton#navBtn:hover {{ background: {t['surface']}; }}
QPushButton#navBtn:checked {{ background: {t['surface']}; border-left: 3px solid {accent}; }}
QLineEdit, QComboBox, QSpinBox, QTableWidget, QPlainTextEdit {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 6px; padding: 4px; }}
QLineEdit:focus {{ border-color: {accent}; }}
QHeaderView::section {{ background: {t['panel']}; border: none; padding: 4px; }}
QCheckBox::indicator:checked {{ background: {accent}; }}
"""
