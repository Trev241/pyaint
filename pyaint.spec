# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a standalone Windows build of Pyaint.

Build with::

    pip install -e ".[build]"
    pyinstaller pyaint.spec

The result is ``dist/pyaint.exe`` (single file). User data (``config.json``,
``color_calibration.json``, ``cache/``, ``targets/``) is written next to the
executable — see ``pyaint/paths.py``.
"""

from PyInstaller.utils.hooks import collect_submodules

import glob
import os

import PySide6

# pynput loads its platform backends lazily; collect them so the listener and
# the setup-wizard click capture work from a frozen build.
hiddenimports = collect_submodules("pynput")

#: Translation catalogues plus Qt's own strings for the supported languages.
datas = [
    ("assets/pyaint.ico", "assets"),
    ("assets/koala.png", "assets"),
    ("pyaint/locales/*.json", "pyaint/locales"),
]
_qt_translations = os.path.join(os.path.dirname(PySide6.__file__), "translations")
for _name in ("qtbase_pt_BR.qm", "qtbase_ru.qm"):
    _path = os.path.join(_qt_translations, _name)
    if os.path.exists(_path):
        datas.append((_path, "PySide6/translations"))

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # numpy + OpenCV (cv2) are real runtime dependencies: the Outline planner
    # uses cv2.findContours/approxPolyDP to trace region contours. Exclude the
    # other heavy scientific stacks that PyInstaller might otherwise pull in
    # from whatever happens to be installed in the build environment.
    excludes=[
        "scipy",
        "matplotlib",
        "pandas",
        "IPython",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="pyaint",
    icon="assets/pyaint.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    # No console window: Pyaint is a GUI app and its log output goes nowhere
    # useful when launched from Explorer. Crash tracebacks still surface in a
    # dialog (disable_windowed_traceback=False).
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
