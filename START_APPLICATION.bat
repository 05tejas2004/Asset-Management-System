@echo off
setlocal
cd /d "%~dp0"
title Davangere Smart City Asset Management System V7
where py >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3"
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Python not found. Install Python 3.12 or newer and retry.
    pause
    exit /b 1
  )
  set "PY=python"
)
echo.
echo ==================================================
echo Davangere Smart City Asset Management V7
 echo Browser address: http://127.0.0.1:8000
 echo Keep this window open while using the application.
echo ==================================================
echo.
start "" "http://127.0.0.1:8000"
%PY% app.py
if errorlevel 1 echo Application stopped with an error. Check above.
pause
