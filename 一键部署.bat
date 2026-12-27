@echo off
chcp 65001 >nul 2>nul
cd /d "%~dp0"
title swarm-dispatch one-click deploy

where pwsh >nul 2>nul
if %errorlevel%==0 (
    pwsh -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" %*
) else (
    powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" %*
)

if errorlevel 1 (
    echo.
    echo Deploy failed, see messages above.
    pause
)
