# PyInstaller spec - Scene Descriptus 2027.0.2 build 366
# One single SceneDescriptus.exe, windowed (no console window).
# Double-click and it opens. No Python, no install.bat, no run.bat.
# No model weights bundled (ship-empty; Set up for me downloads them).
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("scene_descriptus") + [
    "wx.media", "win32com.client", "pyttsx3.drivers",
    "pyttsx3.drivers.sapi5",
]

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[],
    datas=[("README.txt", ".")],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="SceneDescriptus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    version="version_info.txt",
)
