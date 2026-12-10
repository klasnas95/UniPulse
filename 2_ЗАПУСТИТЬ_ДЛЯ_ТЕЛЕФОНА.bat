@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo =========================================================
echo   UniPulse — Запуск для защиты с телефона (Cloudflare Tunnel + ТГ-бот)
echo =========================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_demo.ps1"
pause
