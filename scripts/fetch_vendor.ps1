# 下载 scrcpy 5.0.1（Windows 64 位）到 vendor/win
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "vendor\win"
if (Test-Path (Join-Path $dest "scrcpy.exe")) {
    Write-Host "vendor/win 已存在，跳过下载。"
    exit 0
}

$version = "5.0.1"
$url = "https://github.com/Genymobile/scrcpy/releases/download/v$version/scrcpy-win64-v$version.zip"
$zip = Join-Path $env:TEMP "scrcpy-win64-v$version.zip"
$extract = Join-Path $env:TEMP "scrcpy-win64-v$version"

Write-Host "下载 $url"
curl.exe -L --fail --max-time 600 -o $zip $url
if ($LASTEXITCODE -ne 0) { throw "下载失败，请检查网络后重试。" }

if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
Expand-Archive -Path $zip -DestinationPath $extract
$inner = Join-Path $extract "scrcpy-win64-v$version"
if (-not (Test-Path $inner)) { throw "解压目录不符合预期：$inner" }

New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item (Join-Path $inner "*") $dest -Recurse -Force
Write-Host "已准备：$dest"
