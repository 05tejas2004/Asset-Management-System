# Run once from an elevated PowerShell session in the extracted application folder.
# Schedules previous-day snapshot at 00:05 and database backup at 00:10 local machine time.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root 'app.py'
$Python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $Python) { throw 'Python could not be found on PATH. Install Python 3.12+ or update the $Python variable with the full python.exe path.' }
$Version = & $Python --version
if ($LASTEXITCODE -ne 0) { throw 'Cannot launch Python.' }
Write-Host "Using: $Python ($Version)"
$EodAction = New-ScheduledTaskAction -Execute $Python -Argument ('"' + $App + '" end-of-day-yesterday') -WorkingDirectory $Root
$EodTrigger = New-ScheduledTaskTrigger -Daily -At '00:05'
Register-ScheduledTask -TaskName 'Davangere_SmartCity_EOD' -Action $EodAction -Trigger $EodTrigger -Description 'Freeze yesterday Smart City inventory report' -Force | Out-Null
$BackupAction = New-ScheduledTaskAction -Execute $Python -Argument ('"' + $App + '" backup') -WorkingDirectory $Root
$BackupTrigger = New-ScheduledTaskTrigger -Daily -At '00:10'
Register-ScheduledTask -TaskName 'Davangere_SmartCity_Backup' -Action $BackupAction -Trigger $BackupTrigger -Description 'Backup Davangere Smart City SQLite assets database' -Force | Out-Null
Write-Host 'Daily EOD report scheduled for 12:05 AM and database backup scheduled for 12:10 AM.'
Write-Host 'Confirm tasks and run history in Windows Task Scheduler.'
