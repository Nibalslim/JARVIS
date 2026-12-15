# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for JARVIS (Windows desktop AI assistant).

Build (from the repo root, on Windows):
    pyinstaller --noconfirm --clean jarvis.spec
Output:
    dist/JARVIS.exe   (single-file, windowed / no console)

Entry point
-----------
ui_app.py is the GUI entry point (tkinter; main() -> new_window() -> mainloop()).
It lazily does `from jarvis import JarvisAgent`, so jarvis.py is bundled as a
library module, NOT as the entry script. jarvis.py's own __main__ block is a
console REPL and is not used by the EXE.

What is deliberately NOT bundled
--------------------------------
- Personal settings. JARVIS seeds config.json from the sanitized example.
- Playwright browsers: only the Playwright *driver* (node) is collected so
  `playwright.sync_api` works frozen. No Chromium/Firefox/WebKit download is
  bundled; JARVIS drives the user's installed Google Chrome
  (browser.channel = "chrome" / browser.executable_path in config.json).
  If a bundled-Chromium mode is ever needed, users must run
  `playwright install chromium` themselves -- it cannot be done from inside
  the frozen EXE as-is.
- Tesseract OCR binary: pytesseract is bundled, but tesseract.exe itself is a
  separate Windows install (code already probes C:\\Program Files\\Tesseract-OCR).
"""

import os
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

SPEC_DIR = os.path.abspath(SPECPATH)

# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------
datas = []

# Ship the sanitized template inside the EXE as a reference / first-run seed.
datas.append((os.path.join(SPEC_DIR, "config.example.json"), "."))

# Playwright driver (node executable + JS driver). Browsers are NOT included.
try:
    datas += collect_data_files("playwright")
except Exception:
    pass

# Windows needs an IANA timezone database.
try:
    datas += collect_data_files("tzdata")
except Exception:
    pass

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
# Most of these are imported lazily inside functions (try/except import ...),
# so PyInstaller's static analysis can miss them.
hiddenimports = [
    # Local packages / modules (phase3/4/5 are reached via modules.* and
    # relative imports; collect_submodules below covers the whole tree, the
    # explicit names document what must never be dropped).
    "jarvis",
    "jarvis_desktop",
    "modules.settings",
    "human_mouse",
    "jarvis_task_runner",
    "modules",
    "modules.action_executor",
    "modules.api_client",
    "modules.audit_log",
    "modules.classifier",
    "modules.env_loader",
    "modules.kill_switch",
    "modules.safety_gate",
    "modules.vision_engine",
    "modules.phase3",
    "modules.phase4",
    "modules.phase4.agent_bridge",
    "modules.phase4.autonomy_loop",
    "modules.phase4.memory_consolidator",
    "modules.phase4.planner",
    "modules.phase4.reflector",
    "modules.phase5",
    "modules.phase5.__main__",
    "modules.phase5.memory_sync",
    "modules.phase5.node_mesh",
    "modules.phase5.security",
    # Lazily imported third-party automation / vision stack.
    "pyautogui",
    "pyscreeze",
    "pyrect",
    "pygetwindow",
    "pyperclip",
    "keyboard",
    "mouse",
    "mss",
    "mss.windows",
    "uiautomation",
    "comtypes",
    "comtypes.client",
    "comtypes.gen",
    "pytesseract",
    "icmplib",
    "cv2",
    "numpy",
    "PIL",
    "PIL.Image",
    "PIL.ImageGrab",
    "PIL.ImageChops",
    "PIL.ImageStat",
    # Text-to-speech: driver is selected dynamically at runtime.
    "pyttsx3",
    "pyttsx3.drivers",
    "pyttsx3.drivers.sapi5",
    # Playwright sync API (driver data collected above; browsers not bundled).
    "playwright",
    "playwright.sync_api",
    # Crypto backend used for the encrypted secret store.
    "cryptography",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.backends.openssl",
    # Stdlib pieces reached dynamically / platform-specifically.
    "tkinter",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "zoneinfo",
    "tzdata",
    "winreg",
    "ctypes.wintypes",
    "sqlite3",
    "email.message",
]

# Whole local package tree, in case new phase modules are added.
try:
    hiddenimports += collect_submodules("modules")
except Exception:
    pass

# De-duplicate, keep order.
hiddenimports = list(dict.fromkeys(hiddenimports))

# ---------------------------------------------------------------------------
# Excludes: heavy packages JARVIS never imports. Keep this list conservative --
# do not exclude setuptools/pkg_resources/unittest, some bundled libraries
# probe for them at runtime.
# ---------------------------------------------------------------------------
excludes = [
    "matplotlib",
    "scipy",
    "pandas",
    "sklearn",
    "torch",
    "tensorflow",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "_pytest",
]

# Optional icon: drop a jarvis.ico next to this spec and it is picked up.
_icon = os.path.join(SPEC_DIR, "jarvis.ico")
icon = _icon if os.path.isfile(_icon) else None

# Standalone Linux Python distributions can keep Tcl/Tk outside the linker path.
binaries = []
if sys.platform.startswith("linux"):
    lib = Path(sys.base_prefix) / "lib"
    binaries += [(str(path), ".") for path in lib.glob("libtcl*.so")]
    binaries += [(str(path), ".") for path in lib.glob("libtk*.so")]

a = Analysis(
    ["ui_app.py"],
    pathex=[SPEC_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="JARVIS",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX off: it corrupts some bundled DLLs (OpenCV/Playwright driver) and
    # sharply increases antivirus false positives on onefile builds.
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # windowed GUI app, no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

