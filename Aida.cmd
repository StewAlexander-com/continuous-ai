@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.ps1 in PowerShell first.
  exit /b 1
)
".venv\Scripts\python.exe" bootstrap.py %*
exit /b %errorlevel%
