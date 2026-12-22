@echo off
setlocal
cd /d "%~dp0"
if not defined ANDROID_HOME set "ANDROID_HOME=D:\Android\Sdk"
if not defined JAVA_HOME set "JAVA_HOME=C:\Program Files\Android\openjdk\jdk-21.0.8"
set "PYTHONUTF8=1"
where node >nul 2>nul
if errorlevel 1 if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe" set "PATH=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin;%PATH%"
if not defined CB_ORDER_PYTHON if exist "D:\Android\setup\cb-delivery\ocr\venv\Scripts\python.exe" set "CB_ORDER_PYTHON=D:\Android\setup\cb-delivery\ocr\venv\Scripts\python.exe"
python -B tools\dual_demo.py %*
if errorlevel 1 pause
