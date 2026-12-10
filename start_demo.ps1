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

# 3. Запускаем Cloudflare Quick Tunnel для доступа с телефона из любой сети
$publicUrl = "http://localhost:$Port"
$tunnelProc = $null

if (-not $NoTunnel) {
    $cf = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($null -eq $cf) {
        Write-Host "[INFO] cloudflared не установлен. Установите одной командой:" -ForegroundColor DarkYellow
        Write-Host "       winget install Cloudflare.cloudflared" -ForegroundColor White
        Write-Host "       Затем перезапустите start_demo.ps1 для получения публичной HTTPS-ссылки." -ForegroundColor DarkYellow
    } else {
        Write-Host "[2/3] Поднятие Cloudflare Tunnel (HTTPS-ссылка для телефона)..." -ForegroundColor Yellow
        $cfLog = Join-Path $PSScriptRoot "cloudflared.log"
        if (Test-Path $cfLog) { Remove-Item $cfLog -Force }
        $tunnelProc = Start-Process -FilePath $cf.Source `
            -ArgumentList "tunnel --url http://127.0.0.1:$Port --logfile `"$cfLog`"" `
            -WorkingDirectory $PSScriptRoot `
            -PassThru -WindowStyle Hidden

        for ($i = 0; $i -lt 25; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Path $cfLog) {
                $content = Get-Content $cfLog -Raw -ErrorAction SilentlyContinue
                if ($content -match "https://[a-zA-Z0-9\-]+\.trycloudflare\.com") {
                    $publicUrl = $Matches[0]
                    break
                }
            }
        }
        Write-Host "[OK] ПУБЛИЧНАЯ ССЫЛКА ДЛЯ ТЕЛЕФОНА: $publicUrl" -ForegroundColor Green

        # Генерируем QR-код для быстрого открытия на телефоне / показа жюри
        & $Python -c "import qrcode; img = qrcode.make('$publicUrl'); img.save(r'docs\demo_qr.png')"
        Write-Host "[OK] QR-код сохранён в docs\demo_qr.png" -ForegroundColor Green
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
