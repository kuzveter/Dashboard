# PyInstaller spec: run on Windows via build_exe.bat
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("nexus")
a = Analysis(
    ["src/main.py"],
    pathex=["src"],
    datas=[("src/nexus/resources", "nexus/resources")],
    hiddenimports=hidden,
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQml", "PySide6.QtQuick"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="NEXUS_DESK", console=False,
          icon="src/nexus/resources/icons/nexus.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="NEXUS_DESK")
