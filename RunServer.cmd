@echo off
setlocal
cd /d "%~dp0"
if not defined ANDROID_HOME set "ANDROID_HOME=D:\Android\Sdk"
if not defined JAVA_HOME set "JAVA_HOME=C:\Program Files\Android\openjdk\jdk-21.0.8"
set "PYTHONUTF8=1"
python tools\review.py --server
exit /b %errorlevel%
