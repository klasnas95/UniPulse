@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo =========================================================
echo   UniPulse — Запуск сайта на http://127.0.0.1:8000
echo =========================================================
echo.
if not exist ".venv\Scripts\uvicorn.exe" (
    echo [ОШИБКА] Не найдена папка .venv!
    pause
    exit /b 1
)
echo Открываю браузер через 3 секунды...
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"
echo Сервер работает. НЕ ЗАКРЫВАЙТЕ это окно, пока пользуетесь сайтом!
echo.
".venv\Scripts\uvicorn.exe" backend.app.main:app --host 0.0.0.0 --port 8000
pause
