@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\pulse-docker.ps1" documents %*
if errorlevel 1 (
  if "%~1"=="" pause
  exit /b 1
)
exit /b 0
