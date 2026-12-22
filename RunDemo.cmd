@echo off
setlocal
cd /d "%~dp0"
if not defined ANDROID_HOME set "ANDROID_HOME=D:\Android\Sdk"
if not defined JAVA_HOME set "JAVA_HOME=C:\Program Files\Android\openjdk\jdk-21.0.8"
set "PYTHONUTF8=1"
if not defined CB_ORDER_PYTHON if exist "D:\Android\setup\cb-delivery\ocr\venv\Scripts\python.exe" set "CB_ORDER_PYTHON=D:\Android\setup\cb-delivery\ocr\venv\Scripts\python.exe"
if not defined CB_DEMO_ACCOUNTS if exist "D:\Android\setup\cb-delivery\adjust\demo-users.json" set "CB_DEMO_ACCOUNTS=D:\Android\setup\cb-delivery\adjust\demo-users.json"
python tools\review.py %*
exit /b %errorlevel%
