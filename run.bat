
@echo off
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
    python -m venv .venv
)

if not exist .venv\Scripts\python.exe (
    echo Failed to create virtual environment.
    pause
    exit /b 1
)

if not exist .env (
    copy .env.example .env
)

.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install dependencies.
    pause
    exit /b 1
)

.venv\Scripts\python.exe app.py
pause
