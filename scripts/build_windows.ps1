param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if ($Clean) {
    Remove-Item -LiteralPath "$Root\build" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath "$Root\dist" -Recurse -Force -ErrorAction SilentlyContinue
}

python -m pip install -r requirements.txt
python -m pytest tests
python -m PyInstaller audiofinish.spec --noconfirm

Write-Host "Built dist\AudioFinish.exe"
