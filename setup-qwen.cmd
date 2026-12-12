@echo off
setlocal
cd /d "%~dp0"
echo Qwen3 0.6B + llama.cpp for Windows x64, about 665 MB. 
where py.exe >nul 2>nul
if errorlevel 1 (
  python backend\model_setup.py
) else (
  py -3 backend\model_setup.py
)
if errorlevel 1 (
  echo Check your internet connection and restart this setup.
  pause
  exit /b 1
)
echo Ready. Launch start.cmd after stopping the previous server.
pause
