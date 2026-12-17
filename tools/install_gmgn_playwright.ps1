$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Stop-WithMessage([string]$Message) {
    Write-Host ""
    Write-Host $Message -ForegroundColor Red
    Write-Host "No credentials, wallet keys, or account secrets were requested or saved." -ForegroundColor Yellow
    Read-Host "Press Enter to close"
    exit 1
}

$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ProjectFile = Join-Path $RepositoryRoot "pyproject.toml"
$BrowserScript = Join-Path $RepositoryRoot "apps\gmgn_screener\gmgn_browser_session.py"

if (-not (Test-Path $ProjectFile) -or -not (Test-Path $BrowserScript)) {
    Stop-WithMessage "PROJECT IZI files were not found. Extract the complete GitHub ZIP and run the installer from its tools folder."
}

Set-Location $RepositoryRoot

$PythonLauncher = $null
$VersionText = $null

if (Get-Command py -ErrorAction SilentlyContinue) {
    $VersionText = (& py -3 --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0) { $PythonLauncher = "py" }
}

if (-not $PythonLauncher -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $VersionText = (& python --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0) { $PythonLauncher = "python" }
}

if (-not $PythonLauncher) {
    Stop-WithMessage "Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/windows/ and run this installer again."
}

$VersionMatch = [regex]::Match($VersionText, "Python\s+(\d+)\.(\d+)")
if (-not $VersionMatch.Success) {
    Stop-WithMessage "Could not verify the Python version. Detected output: $VersionText"
}
$Major = [int]$VersionMatch.Groups[1].Value
$Minor = [int]$VersionMatch.Groups[2].Value
if (($Major -lt 3) -or (($Major -eq 3) -and ($Minor -lt 11))) {
    Stop-WithMessage "Python 3.11 or newer is required. Detected: $VersionText"
}

function Invoke-ProjectPython([string[]]$Arguments) {
    if ($script:PythonLauncher -eq "py") {
        & py -3 @Arguments
    } else {
        & python @Arguments
    }
    if ($LASTEXITCODE -ne 0) {
        throw "A Python setup command failed with exit code $LASTEXITCODE."
    }
}

Write-Host ""
Write-Host "PROJECT IZI - GMGN isolated browser setup" -ForegroundColor Cyan
Write-Host "Python: $VersionText"
Write-Host "Installing the optional pinned Playwright dependency..."
try {
    Invoke-ProjectPython @("-m", "pip", "install", "-e", ".[gmgn-browser]")
    Write-Host "Installing the Playwright Chromium browser..."
    Invoke-ProjectPython @("-m", "playwright", "install", "chromium")
} catch {
    Stop-WithMessage "Setup did not complete: $($_.Exception.Message)"
}

Write-Host ""
Write-Host "Opening the dedicated GMGN browser profile..." -ForegroundColor Green
Write-Host "Sign in manually only on the official GMGN page if required."
Write-Host "Do NOT connect Phantom, sign messages, approve transactions, or trade."
Write-Host "Do NOT share passwords, OTPs, API keys, cookies, or private keys."
try {
    Invoke-ProjectPython @($BrowserScript)
} catch {
    Stop-WithMessage "The browser session did not complete: $($_.Exception.Message)"
}

Write-Host ""
Write-Host "Browser closed. The dedicated local profile remains on this PC." -ForegroundColor Green
Read-Host "Press Enter to close"
