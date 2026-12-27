@echo off
rem Swarm Console launcher (ASCII only) - starts watchdog if port is free
chcp 65001 >nul 2>nul
cd /d "%~dp0"
title Swarm Console - 127.0.0.1:8848

set PY=%~dp0..\swarms\.venv\Scripts\python.exe
if not exist "%PY%" (
    echo [X] Python venv not found: %PY%
    pause
    exit /b 1
)

rem --- already listening? then just open the browser ---
netstat -ano | findstr /R /C:"127.0.0.1:8848 .*LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo [OK] Console already running, opening browser...
    start "" http://127.0.0.1:8848
    exit /b 0
)

echo.
echo   Swarm Console starting ...
echo   URL : http://127.0.0.1:8848
echo   Server runs in background with a watchdog; log: watch.log
echo.

rem --- start hidden watchdog (pythonw = no console window, auto restart) ---
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "Start-Process -FilePath '%~dp0..\swarms\.venv\Scripts\pythonw.exe' -ArgumentList '%~dp0watch_ui.py' -WorkingDirectory '%~dp0' -WindowStyle Hidden"

rem --- wait until port is up, then open browser ---
set /a tries=0
:wait
ping -n 2 127.0.0.1 >nul 2>nul
set /a tries+=1
netstat -ano | findstr /R /C:"127.0.0.1:8848 .*LISTENING" >nul 2>nul
if not errorlevel 1 goto ready
if %tries% lss 20 goto wait
echo [X] Server did not come up in 20s, check watch.log
exit /b 1

:ready
start "" http://127.0.0.1:8848
exit /b 0
