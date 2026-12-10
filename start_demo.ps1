# UniPulse — One-Click Demo Launcher (Windows)
# Запускает: (1) анти-сон Windows, (2) FastAPI + сайт на порту 8000,
# (3) Cloudflare Tunnel (публичная HTTPS-ссылка + QR-код для телефона),
# (4) Telegram-бот (если в .env задан TELEGRAM_BOT_TOKEN).

param(
    [int]$Port = 8000,
    [switch]$NoTunnel
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  UniPulse — Цифровой пульс университета (Demo Run)  " -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan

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
"@
[SleepGuard]::SetThreadExecutionState([SleepGuard]::ES_CONTINUOUS -bor [SleepGuard]::ES_SYSTEM_REQUIRED) | Out-Null
Write-Host "[OK] Защита от сна Windows включена." -ForegroundColor Green

$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$Uvicorn = Join-Path $PSScriptRoot ".venv\Scripts\uvicorn.exe"

if (!(Test-Path $Python)) {
    Write-Host "[ERR] Не найдено окружение .venv. Выполните: uv venv .venv && uv pip install -r requirements.txt" -ForegroundColor Red
    exit 1
}

# 2. Запускаем FastAPI + собранный React-сайт
Write-Host "[1/3] Запуск веб-сервера UniPulse на http://127.0.0.1:$Port ..." -ForegroundColor Yellow
$apiProc = Start-Process -FilePath $Uvicorn `
    -ArgumentList "backend.app.main:app --host 0.0.0.0 --port $Port" `
    -WorkingDirectory $PSScriptRoot `
    -PassThru -NoNewWindow

Start-Sleep -Seconds 3

# 3. Поднимаем публичный HTTPS-туннель (приоритет: российский CloudPub bin\clo.exe — без VPN и без X-Frame-Options!)
$publicUrl = "http://localhost:$Port"
$tunnelProc = $null

if (-not $NoTunnel) {
    $cloExe = Join-Path $PSScriptRoot "bin\clo.exe"
    if (Test-Path $cloExe) {
        Write-Host "[2/3] Поднятие российского HTTPS-туннеля (CloudPub — работает в РФ и Telegram Mini App)..." -ForegroundColor Yellow
        $tLog = Join-Path $PSScriptRoot "cloudpub.log"
        if (Test-Path $tLog) { Remove-Item $tLog -Force }
        $tunnelProc = Start-Process -FilePath $cloExe `
            -ArgumentList "publish http $Port -n unipulse" `
            -WorkingDirectory $PSScriptRoot `
            -RedirectStandardOutput $tLog `
            -PassThru -WindowStyle Hidden

        for ($i = 0; $i -lt 25; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Path $tLog) {
                $content = Get-Content $tLog -Raw -ErrorAction SilentlyContinue
                if ($content -match "https://[a-zA-Z0-9\-]+\.cloudpub\.ru") {
                    $publicUrl = $Matches[0]
                    break
                }
            }
        }
        Write-Host "[OK] ПУБЛИЧНАЯ ССЫЛКА ДЛЯ ТЕЛЕФОНА: $publicUrl" -ForegroundColor Green
        & $Python -c "import qrcode; img = qrcode.make('$publicUrl'); img.save(r'docs\demo_qr.png')"
        Write-Host "[OK] QR-код сохранён в docs\demo_qr.png" -ForegroundColor Green
    } else {
        $ssh = Get-Command ssh -ErrorAction SilentlyContinue
        if ($null -eq $ssh) {
            Write-Host "[INFO] ssh и bin\clo.exe не найдены — сайт будет доступен локально." -ForegroundColor DarkYellow
        } else {
            Write-Host "[2/3] Поднятие публичного HTTPS-туннеля (free.pinggy.io, до 60 мин)..." -ForegroundColor Yellow
            $tLog = Join-Path $PSScriptRoot "pinggy.log"
            if (Test-Path $tLog) { Remove-Item $tLog -Force }
            $tunnelProc = Start-Process -FilePath $ssh.Source `
                -ArgumentList "-p 443 -o StrictHostKeyChecking=no -o ServerAliveInterval=30 -R0:127.0.0.1:$Port free.pinggy.io" `
                -WorkingDirectory $PSScriptRoot `
                -RedirectStandardOutput $tLog `
                -PassThru -WindowStyle Hidden

            for ($i = 0; $i -lt 25; $i++) {
                Start-Sleep -Seconds 1
                if (Test-Path $tLog) {
                    $content = Get-Content $tLog -Raw -ErrorAction SilentlyContinue
                    if ($content -match "https://[a-zA-Z0-9\-]+\.free\.pinggy\.net") {
                        $publicUrl = $Matches[0]
                        break
                    }
                }
            }
            Write-Host "[OK] ПУБЛИЧНАЯ ССЫЛКА ДЛЯ ТЕЛЕФОНА: $publicUrl" -ForegroundColor Green
            & $Python -c "import qrcode; img = qrcode.make('$publicUrl'); img.save(r'docs\demo_qr.png')"
            Write-Host "[OK] QR-код сохранён в docs\demo_qr.png" -ForegroundColor Green
        }
    }
}

# 4. Запускаем Telegram-бота, если задан токен в .env
$botProc = $null
$envFile = Join-Path $PSScriptRoot ".env"
$hasTgToken = $false
if (Test-Path $envFile) {
    $tgLine = Get-Content $envFile | Where-Object { $_ -match "^TELEGRAM_BOT_TOKEN=(.+)$" }
    if ($tgLine -and $Matches[1].Trim().Length -gt 10) {
        $hasTgToken = $true
    }
}

if ($hasTgToken) {
    Write-Host "[3/3] Запуск Telegram-бота (ссылка на дашборд: $publicUrl)..." -ForegroundColor Yellow
    $env:PUBLIC_APP_URL = $publicUrl
    $env:UNIPULSE_API_URL = "http://127.0.0.1:$Port"
    $botProc = Start-Process -FilePath $Python `
        -ArgumentList "-m backend.app.telegram_bot" `
        -WorkingDirectory $PSScriptRoot `
        -PassThru -NoNewWindow
} else {
    Write-Host "[3/3] TELEGRAM_BOT_TOKEN пуст в .env — бот пропущен (добавьте токен от @BotFather для включения)." -ForegroundColor DarkYellow
}

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
Write-Host "  UniPulse РАБОТАЕТ!" -ForegroundColor Green
Write-Host "  Локально : http://127.0.0.1:$Port" -ForegroundColor White
Write-Host "  Публично : $publicUrl" -ForegroundColor White
Write-Host "  Swagger  : http://127.0.0.1:$Port/docs" -ForegroundColor White
Write-Host "  Нажмите Ctrl+C для корректной остановки всех служб." -ForegroundColor Gray
Write-Host "=====================================================" -ForegroundColor Green

try {
    Wait-Process -Id $apiProc.Id
} finally {
    Write-Host "Остановка служб UniPulse..." -ForegroundColor Yellow
    foreach ($p in @($botProc, $tunnelProc, $apiProc)) {
        if ($null -ne $p -and !$p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
    [SleepGuard]::SetThreadExecutionState([SleepGuard]::ES_CONTINUOUS) | Out-Null
}
