@echo off
cd /d "%~dp0"
title Life OS v2 Launcher
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" desktop_app.py
) else if exist ".venv\Scripts\python.exe" (
    start "" ".venv\Scripts\python.exe" desktop_app.py
) else (
    start "" pythonw desktop_app.py
)
