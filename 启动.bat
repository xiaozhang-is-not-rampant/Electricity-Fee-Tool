@echo off
cd /d "%~dp0"

where uv >nul 2>nul
if %errorlevel%==0 (
    uv run python main.py
) else (
    "%USERPROFILE%\.local\bin\uv.exe" run python main.py
)

if errorlevel 1 pause