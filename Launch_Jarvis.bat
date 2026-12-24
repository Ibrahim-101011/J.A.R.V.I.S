@echo off
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0jarvis_hud.py"
) else (
    start "" /min "%~dp0.venv\Scripts\python.exe" "%~dp0jarvis_hud.py"
)