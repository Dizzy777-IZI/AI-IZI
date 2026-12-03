[CmdletBinding()]
param(
    [ValidateRange(60, 86400)]
    [int]$IntervalSeconds = 300,

    [switch]$Once,

    [ValidateNotNullOrEmpty()]
    [string]$DatabasePath = "data/izi-market.sqlite3"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
Set-Location $RepoRoot

if ([string]::IsNullOrWhiteSpace($DatabasePath)) {
    throw "DatabasePath must not be empty."
}

$Python = Get-Command py -ErrorAction SilentlyContinue
if (-not $Python) {
    throw "Python Launcher (py) was not found. Install Python 3.11+ from python.org; do not install paid tools."
}

$Version = & py -3.11 --version 2>&1
if ($LASTEXITCODE -ne 0 -or "$Version" -notmatch "Python 3\.11") {
    throw "Python 3.11 is required. Detected: $Version"
}

$VenvPath = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts/python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating local virtual environment..."
    & py -3.11 -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
}

$VenvVersion = & $VenvPython --version 2>&1
if ($LASTEXITCODE -ne 0 -or "$VenvVersion" -notmatch "Python 3\.11") {
    throw "The project virtual environment is not using Python 3.11: $VenvVersion"
}

Write-Host "Installing the pinned, free public-market-data dependency..."
& $VenvPython -m pip install -e ".[bybit-market-data]"
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed. No paid fallback will be used." }

if (-not $env:BYBIT_DOMAIN) { $env:BYBIT_DOMAIN = "bybit" }
if (-not $env:BYBIT_TLD) { $env:BYBIT_TLD = "id" }

$CollectorArgs = @(
    "-m",
    "izi_runtime.free_collector",
    "--db",
    $DatabasePath,
    "--interval-seconds",
    "$IntervalSeconds"
)
if ($Once) {
    $CollectorArgs += "--once"
    Write-Host "Running one public-data collection pass for smoke testing."
}
else {
    Write-Host "Starting public Bybit USDT perpetual data collector."
    Write-Host "Stop safely with Ctrl+C."
}

Write-Host "No API key/secret is used. No order endpoints exist in this collector."
Write-Host "Database: $DatabasePath | Interval: $IntervalSeconds seconds"
& $VenvPython @CollectorArgs
if ($LASTEXITCODE -ne 0) {
    throw "Collector stopped with an error. Review the message above; no paid fallback will be attempted."
}
