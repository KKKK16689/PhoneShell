# 构建 Windows 免安装目录 dist/PhoneShell
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "未找到 .venv。请先执行：uv venv; uv pip install -e .[dev]"
}

& (Join-Path $root "scripts\fetch_vendor.ps1")
& $python -c "import PyInstaller"
if ($LASTEXITCODE -ne 0) {
    throw "缺少 PyInstaller，请先执行：uv pip install -e .[dev]"
}

$icon = Join-Path $root "assets\icons\phoneshell.ico"
$iconArgs = @()
if (Test-Path $icon) {
    $iconArgs = @("--icon", $icon)
}

& $python -m PyInstaller `
    --noconfirm --clean --windowed `
    --name PhoneShell `
    @iconArgs `
    --paths $root `
    --add-data "assets;assets" `
    --add-data "vendor\win;vendor\win" `
    app\main.py

Write-Host "完成：$root\dist\PhoneShell\PhoneShell.exe"
