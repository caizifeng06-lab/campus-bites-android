@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
where node >nul 2>nul
if errorlevel 1 if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe" set "PATH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin;%PATH%"
python -B lab.py --web
if errorlevel 1 pause
