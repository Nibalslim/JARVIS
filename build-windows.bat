@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
py -3.12 -c "import sys,struct; sys.exit(sys.version_info[:2] != (3,12) or struct.calcsize('P') != 8)"
if errorlevel 1 (
    echo Install 64-bit Python 3.12 with the Windows Python launcher.
    exit /b 1
)
py -3.12 -m venv .venv-build || exit /b 1
set "PY=.venv-build\Scripts\python.exe"
"%PY%" -c "import sys,struct; sys.exit(sys.version_info[:2] != (3,12) or struct.calcsize('P') != 8)" || exit /b 1
"%PY%" -m pip install -r requirements.txt "pyinstaller>=6.11,<7" || exit /b 1
"%PY%" -m pip check || exit /b 1
"%PY%" tests\run_all_tests.py || exit /b 1
"%PY%" -m PyInstaller --clean --noconfirm jarvis.spec || exit /b 1
"%PY%" windows_release.py || exit /b 1
echo Verified dist\JARVIS-Windows.zip
