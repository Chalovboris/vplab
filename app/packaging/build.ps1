# Сборка Windows-приложения Feiyu GIMBAL: exe с иконкой + установщик
# Запуск: powershell -ExecutionPolicy Bypass -File packaging\build.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = "N:\DSH\home\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

Write-Host "0/4 проверка иконки..." -ForegroundColor Cyan
if (-not (Test-Path "assets\icon.ico")) { & $python "tools\make_icon.py" }

Write-Host "1/4 установка зависимостей..." -ForegroundColor Cyan
& $python -m pip install --quiet --upgrade PySide6 bleak pyinstaller

Write-Host "2/4 сборка exe..." -ForegroundColor Cyan
Get-Process -Name "FeiyuGimbal" -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item "build", "dist" -Recurse -Force -ErrorAction SilentlyContinue
& $python -m PyInstaller --noconfirm --clean `
    --name "FeiyuGimbal" `
    --windowed `
    --onefile `
    --paths "src" `
    --hidden-import "bleak" `
    --icon "assets\icon.ico" `
    --add-data "assets;assets" `
    "run.py"

Write-Host "3/4 установщик (Inno Setup)..." -ForegroundColor Cyan
$iscc = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc "packaging\installer.iss"
    Write-Host "4/4 готово: dist\FeiyuGimbal.exe и installer\FeiyuGIMBAL-Setup-1.1.0.exe" -ForegroundColor Green
} else {
    Write-Host "4/4 Inno Setup не найден — exe собран, установщик пропущен." -ForegroundColor Yellow
    Write-Host "Установите: winget install --id JRSoftware.InnoSetup -e" -ForegroundColor Yellow
}
