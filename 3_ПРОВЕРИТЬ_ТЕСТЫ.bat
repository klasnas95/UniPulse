@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo =========================================================
echo   UniPulse — Проверка автотестов и метрик качества
echo =========================================================
echo.
".venv\Scripts\python.exe" -m pytest -v
echo.
".venv\Scripts\python.exe" scripts\run_benchmark.py
echo.
pause
