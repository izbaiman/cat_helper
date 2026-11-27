@echo off
rem Double-click this file to start the desktop cat (no console window stays open).
cd /d "%~dp0"
if exist "..\.venv311\Scripts\pythonw.exe" (
    start "" "..\.venv311\Scripts\pythonw.exe" "%~dp0cat.py"
) else (
    start "" pythonw "%~dp0cat.py"
)
