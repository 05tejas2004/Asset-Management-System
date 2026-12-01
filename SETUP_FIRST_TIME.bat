@echo off
setlocal
cd /d "%~dp0"
title Davangere Smart City - Initial Setup V7
where py >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3"
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Python not found. Install Python 3.12 or newer, then retry.
    pause
    exit /b 1
  )
  set "PY=python"
)
%PY% app.py init-admin
if errorlevel 1 (
  echo Administrator setup incomplete. Please review the message.
  pause
  exit /b 1
)
echo Complete! Run START_APPLICATION.bat to open the dashboard.
pause
