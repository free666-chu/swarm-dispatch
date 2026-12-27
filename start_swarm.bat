@echo off
rem Swarm one-click launcher (ASCII only on purpose: cmd mangles non-ASCII paths)
chcp 65001 >nul 2>nul
cd /d "%~dp0"
title Swarm Multi-Agent System

where pwsh >nul 2>nul
if %errorlevel%==0 (
    pwsh -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_swarm.ps1" %*
) else (
    powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_swarm.ps1" %*
)

if errorlevel 1 (
    echo.
    echo Launch failed. Send the error above to your assistant.
    pause
)
