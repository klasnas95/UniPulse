@echo off
chcp 65001 >nul
cd /d "%~dp0"
title UniPulse — Сайт, телефон и Telegram-бот
echo =========================================================
echo   UniPulse — Запуск для ПК, телефона и Telegram (CloudPub)
echo =========================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_demo.ps1"
echo.
pause
