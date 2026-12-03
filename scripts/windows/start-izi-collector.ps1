[CmdletBinding()]
param(
    [ValidateRange(60, 86400)]
    [int]$IntervalSeconds = 300
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
Set-Location $RepoRoot

$Python = Get-Command py -ErrorAction SilentlyContinue
if (-not $Python) {
    throw "Python Launcher (py) was not found. Install Python 3.11+ from python.org; do not install paid tools."
}

$Version = & py -3.11 --version 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 is required. Detected: $Version"
}

$VenvPython = Join-Path $RepoRoot ".venv/Scripts/python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating local virtual environment..."
    & py -3.11 -m venv (Join-Path $RepoRoot ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
}

Write-Host "Installing the free public-market-data dependency..."
& $VenvPython -m pip install -e ".[bybit-market-data]"
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed. No paid fallback will be used." }

if (-not $env:BYBIT_DOMAIN) { $env:BYBIT_DOMAIN = "bybit" }
if (-not $env:BYBIT_TLD) { $env:BYBIT_TLD = "id" }

Write-Host "Starting public Bybit USDT perpetual data collector."
Write-Host "No API key/secret is used. No order endpoints exist in this collector."
Write-Host "Interval: $IntervalSeconds seconds. Stop safely with Ctrl+C."
& $VenvPython -m izi_runtime.free_collector --interval-seconds $IntervalSeconds
if ($LASTEXITCODE -ne 0) {
    throw "Collector stopped with an error. Review the message above; no paid fallback will be attempted."
}
