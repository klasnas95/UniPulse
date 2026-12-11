@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo =========================================================
echo   UniPulse — Запуск сайта на http://127.0.0.1:8000
echo =========================================================
echo.
".venv\Scripts\python.exe" -c "import fastapi, uvicorn" >nul 2>&1
if not errorlevel 1 goto :run_server

echo [ПЕРЕНОС НА НОВЫЙ ПК] Настраиваю окружение Python для этого компьютера (1-2 мин)...
set "SYS_PY="
where py >nul 2>&1 && py -3 -c "import sys, venv" >nul 2>&1 && set "SYS_PY=py -3"
if defined SYS_PY goto :create_venv
where python >nul 2>&1 && python -c "import sys, venv" >nul 2>&1 && set "SYS_PY=python"
if defined SYS_PY goto :create_venv

echo [ОШИБКА] На этом ПК не найден Python 3.11/3.12!
echo Установите Python с сайта python.org (отметьте галочку "Add Python to PATH")
echo ИЛИ откройте уже работающий сайт по публичной ссылке без установки:
echo https://gorgeously-spruce-fieldmouse.cloudpub.ru
pause
exit /b 1

:create_venv
if exist ".venv" rmdir /s /q ".venv"
%SYS_PY% -m venv ".venv"
if errorlevel 1 (
    echo [ОШИБКА] Не удалось создать .venv.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить библиотеки из requirements.txt. Проверьте интернет.
    pause
    exit /b 1
)

:run_server
echo Открываю браузер через 3 секунды...
start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000"
echo Сервер работает. НЕ ЗАКРЫВАЙТЕ это окно, пока пользуетесь сайтом!
echo.
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
pause
