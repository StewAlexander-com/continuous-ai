@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File ".\setup.ps1" --upgrade
if errorlevel 1 (
  echo Upgrade stopped. Check the message above.
  pause
  exit /b 1
)
call Aida.cmd
