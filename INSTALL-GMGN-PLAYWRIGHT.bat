@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_gmgn_playwright.ps1"
exit /b %ERRORLEVEL%
