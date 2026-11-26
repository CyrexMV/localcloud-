@echo off
setlocal
cd /d "%~dp0"

echo [LocalCloud] Pruefe Python-Umgebung...
where python >nul 2>nul
if errorlevel 1 (
    echo FEHLER: Python wurde nicht gefunden.
    echo Bitte installiere Python 3.11+ von https://www.python.org/downloads/
    echo und aktiviere beim Installieren "Add python.exe to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [LocalCloud] Erstelle virtuelle Python-Umgebung...
    python -m venv .venv
)

echo [LocalCloud] Pruefe Abhaengigkeiten...
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt

echo [LocalCloud] Starte Server...
".venv\Scripts\python.exe" server.py
pause
