# UniPulse — One-Click Demo Launcher (Windows)
# Запускает: (1) анти-сон Windows, (2) FastAPI + сайт на порту 8000 + прогрев 500 обращений ЧГУ v2,
# (3) российский HTTPS-туннель CloudPub (bin\clo.exe run) с проверкой доступности,
# (4) Telegram-бот @MegaMozgQ_bot + Mini App.

param(
    [int]$Port = 8000,
    [switch]$NoTunnel
)

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host "=========================================================" -ForegroundColor Cyan
Write-Host "  UniPulse — Запуск сайта, телефона и Telegram-бота      " -ForegroundColor Cyan
Write-Host "=========================================================" -ForegroundColor Cyan
Write-Host ""

# 0. Очищаем старые зависшие процессы именно от UniPulse (не трогая другие программы!)
Write-Host "[0/4] Проверка и очистка старых процессов UniPulse..." -ForegroundColor DarkGray
Get-Process -Name "clo" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -and (
        $_.CommandLine -match "backend\.app\.main:app" -or
        $_.CommandLine -match "backend\.app\.telegram_bot" -or
        $_.CommandLine -match "backend\.app\.admin_bot"
    )
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 800

# 1. Запрещаем Windows засыпать, пока открыто окно запуска (для очной защиты с телефона!)
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class SleepGuard {
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern uint SetThreadExecutionState(uint esFlags);
    public const uint ES_CONTINUOUS = 0x80000000;
    public const uint ES_SYSTEM_REQUIRED = 0x00000001;
    public const uint ES_DISPLAY_REQUIRED = 0x00000002;
}
"@ -ErrorAction SilentlyContinue
try {
    [SleepGuard]::SetThreadExecutionState([SleepGuard]::ES_CONTINUOUS -bor [SleepGuard]::ES_SYSTEM_REQUIRED) | Out-Null
    Write-Host "[OK] Защита от сна Windows включена." -ForegroundColor Green
} catch {}

$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$EnvFile = Join-Path $PSScriptRoot ".env"

if (!(Test-Path $Python)) {
    Write-Host "[ОШИБКА] Не найдена папка .venv! Запустите сначала 1_ЗАПУСТИТЬ_САЙТ.bat для настройки." -ForegroundColor Red
    exit 1
}

# Читаем сохранённый публичный URL и наличие Telegram-токенов из .env
$savedPublicUrl = ""
$hasTgToken = $false
$hasAdminBotToken = $false
if (Test-Path $EnvFile) {
    foreach ($line in Get-Content $EnvFile -Encoding UTF8) {
        if ($line -match "^PUBLIC_APP_URL=(.+)$") {
            $savedPublicUrl = $Matches[1].Trim().TrimEnd("/")
        }
        if ($line -match "^TELEGRAM_BOT_TOKEN=(.+)$" -and $Matches[1].Trim().Length -gt 10) {
            $hasTgToken = $true
        }
        if ($line -match "^ADMIN_BOT_TOKEN=(.+)$" -and $Matches[1].Trim().Length -gt 10) {
            $hasAdminBotToken = $true
        }
    }
}

# 2. Запускаем FastAPI + собранный React-сайт
Write-Host "[1/4] Запуск веб-сервера UniPulse на http://127.0.0.1:$Port ..." -ForegroundColor Yellow
$apiOutLog = Join-Path $PSScriptRoot "uvicorn.log"
$apiErrLog = Join-Path $PSScriptRoot "uvicorn.err.log"
$apiProc = Start-Process -FilePath $Python `
    -ArgumentList "-m uvicorn backend.app.main:app --host 0.0.0.0 --port $Port" `
    -WorkingDirectory $PSScriptRoot `
    -RedirectStandardOutput $apiOutLog `
    -RedirectStandardError $apiErrLog `
    -PassThru -WindowStyle Hidden

$serverReady = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            $serverReady = $true
            break
        }
    } catch {}
}

if (-not $serverReady) {
    Write-Host "[ОШИБКА] Веб-сервер не смог запуститься. Последние строки uvicorn.err.log:" -ForegroundColor Red
    if (Test-Path $apiErrLog) { Get-Content $apiErrLog -Tail 15 }
    exit 1
}
Write-Host "[OK] Локальный сервер запущен. Прогреваю базу ЧГУ (500 обращений)..." -ForegroundColor Green
try {
    $warm = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/analysis" -TimeoutSec 60
    Write-Host "[OK] База готова: $($warm.summary.total_appeals) обращений -> $($warm.summary.total_incidents) очагов ($($warm.dataset_name))." -ForegroundColor Green
} catch {
    Write-Host "[WARN] Прогрев занял больше времени — догрузится при первом открытии." -ForegroundColor DarkYellow
}

# 3. Поднимаем российский HTTPS-туннель CloudPub (bin\clo.exe run)
$publicUrl = if ($savedPublicUrl) { $savedPublicUrl } else { "http://127.0.0.1:$Port" }
$tunnelProc = $null
$publicOnline = $false

if (-not $NoTunnel) {
    $cloExe = Join-Path $PSScriptRoot "bin\clo.exe"
    if (Test-Path $cloExe) {
        Write-Host "[2/4] Подключаю российский HTTPS-туннель CloudPub (ждите 5-25 сек)..." -ForegroundColor Yellow
        $tOutLog = Join-Path $PSScriptRoot "cloudpub.log"
        $tErrLog = Join-Path $PSScriptRoot "cloudpub.err.log"
        if (Test-Path $tOutLog) { Remove-Item $tOutLog -Force -ErrorAction SilentlyContinue }
        if (Test-Path $tErrLog) { Remove-Item $tErrLog -Force -ErrorAction SilentlyContinue }

        # ВАЖНО: сервис unipulse уже зарегистрирован -> запускаем именно `clo.exe run`!
        $tunnelProc = Start-Process -FilePath $cloExe `
            -ArgumentList "run" `
            -WorkingDirectory $PSScriptRoot `
            -RedirectStandardOutput $tOutLog `
            -RedirectStandardError $tErrLog `
            -PassThru -WindowStyle Hidden

        for ($i = 0; $i -lt 45; $i++) {
            Start-Sleep -Seconds 1
            foreach ($logFile in @($tOutLog, $tErrLog)) {
                if (Test-Path $logFile) {
                    $txt = Get-Content $logFile -Raw -ErrorAction SilentlyContinue
                    if ($txt -match "https://[a-zA-Z0-9\-]+\.cloudpub\.ru") {
                        $publicUrl = $Matches[0]
                    }
                }
            }
            if ($publicUrl -like "https://*.cloudpub.ru") {
                try {
                    $chk = Invoke-WebRequest -Uri "$publicUrl/api/pulse-version" -UseBasicParsing -TimeoutSec 3
                    if ($chk.StatusCode -eq 200) {
                        $publicOnline = $true
                        break
                    }
                } catch {}
            }
            if (($i % 5) -eq 4) {
                Write-Host "      ...подключение к CloudPub ($($i + 1) сек)..." -ForegroundColor DarkGray
            }
        }

        if ($publicOnline) {
            Write-Host "[OK] САЙТ ДОСТУПЕН С ТЕЛЕФОНА (HTTP 200): $publicUrl" -ForegroundColor Green
            try {
                & $Python -c "import qrcode; img = qrcode.make('$publicUrl'); img.save(r'docs\demo_qr.png')" 2>$null
            } catch {}
        } else {
            Write-Host "[ВНИМАНИЕ] CloudPub ещё подключается или не получил ответ за 45 сек." -ForegroundColor Red
            Write-Host "           Проверьте интернет (если включён VPN — выберите регион Russia / RU)." -ForegroundColor Yellow
            if (Test-Path $tErrLog) { Get-Content $tErrLog -Tail 10 }
        }
    } else {
        Write-Host "[WARN] Не найден bin\clo.exe — сайт будет доступен только локально на ПК." -ForegroundColor DarkYellow
    }
}

# 4. Запускаем Telegram-бота, если задан токен в .env
$botProc = $null
if ($hasTgToken) {
    Write-Host "[3/4] Запуск Telegram-бота @MegaMozgQ_bot (Mini App: $publicUrl/miniapp)..." -ForegroundColor Yellow
    $env:PUBLIC_APP_URL = $publicUrl
    $env:UNIPULSE_API_URL = "http://127.0.0.1:$Port"
    $botOutLog = Join-Path $PSScriptRoot "telegram_bot.log"
    $botErrLog = Join-Path $PSScriptRoot "telegram_bot.err.log"
    $botProc = Start-Process -FilePath $Python `
        -ArgumentList "-m backend.app.telegram_bot" `
        -WorkingDirectory $PSScriptRoot `
        -RedirectStandardOutput $botOutLog `
        -RedirectStandardError $botErrLog `
        -PassThru -WindowStyle Hidden
    Start-Sleep -Seconds 2
    if (!$botProc.HasExited) {
        Write-Host "[OK] Telegram-бот запущен." -ForegroundColor Green
    } else {
        Write-Host "[WARN] Telegram-бот не запустился (проверьте VPN для доступа к Telegram)." -ForegroundColor DarkYellow
    }
} else {
    Write-Host "[3/4] TELEGRAM_BOT_TOKEN пуст в .env — бот пропущен." -ForegroundColor DarkYellow
}

$adminBotProc = $null
if ($hasAdminBotToken) {
    Write-Host "[3.5/4] Запуск Админ-бота для служб и айтишников..." -ForegroundColor Yellow
    $env:PUBLIC_APP_URL = $publicUrl
    $env:UNIPULSE_API_URL = "http://127.0.0.1:$Port"
    $admOutLog = Join-Path $PSScriptRoot "admin_bot.log"
    $admErrLog = Join-Path $PSScriptRoot "admin_bot.err.log"
    $adminBotProc = Start-Process -FilePath $Python `
        -ArgumentList "-m backend.app.admin_bot" `
        -WorkingDirectory $PSScriptRoot `
        -RedirectStandardOutput $admOutLog `
        -RedirectStandardError $admErrLog `
        -PassThru -WindowStyle Hidden
    Start-Sleep -Seconds 2
    if (!$adminBotProc.HasExited) {
        Write-Host "[OK] Админ-бот запущен (напишите ему /start для получения жалоб)." -ForegroundColor Green
    } else {
        Write-Host "[WARN] Админ-бот не запустился (проверьте admin_bot.err.log)." -ForegroundColor DarkYellow
    }
}

Write-Host ""
Write-Host "=========================================================" -ForegroundColor Green
Write-Host "  [4/4] UniPulse ГОТОВ К РАБОТЕ!" -ForegroundColor Green
Write-Host ""
Write-Host "  Сайт (ПК и телефон) : $publicUrl" -ForegroundColor White
Write-Host "  Кабинет служб       : $publicUrl/?tab=admin" -ForegroundColor White
Write-Host "  Telegram Mini App   : $publicUrl/miniapp" -ForegroundColor White
Write-Host "  Локально на ПК      : http://127.0.0.1:$Port" -ForegroundColor Gray
Write-Host "  Telegram-бот        : @MegaMozgQ_bot" -ForegroundColor Cyan
Write-Host ""
Write-Host "  НЕ ЗАКРЫВАЙТЕ ЭТО ОКНО, пока пользуетесь сайтом!" -ForegroundColor Yellow
Write-Host "  Чтобы выключить всё аккуратно — нажмите Ctrl+C." -ForegroundColor Gray
Write-Host "=========================================================" -ForegroundColor Green

try {
    Wait-Process -Id $apiProc.Id
} finally {
    Write-Host ""
    Write-Host "Остановка всех служб UniPulse..." -ForegroundColor Yellow
    foreach ($p in @($adminBotProc, $botProc, $tunnelProc, $apiProc)) {
        if ($null -ne $p -and !$p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
    try {
        [SleepGuard]::SetThreadExecutionState([SleepGuard]::ES_CONTINUOUS) | Out-Null
    } catch {}
    Write-Host "[OK] Все службы остановлены." -ForegroundColor Green
}
