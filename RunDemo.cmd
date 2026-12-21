@echo off
setlocal
cd /d "%~dp0"
if not defined ANDROID_HOME set "ANDROID_HOME=D:\Android\Sdk"
if not defined JAVA_HOME set "JAVA_HOME=C:\Program Files\Android\openjdk\jdk-21.0.8"
set "ADB=%ANDROID_HOME%\platform-tools\adb.exe"
set "EMU=%ANDROID_HOME%\emulator\emulator.exe"
set "APK=app\build\outputs\apk\debug\app-debug.apk"
if not exist "%EMU%" goto fail
"%EMU%" -accel-check || goto reboot
if /i "%~1"=="--check" exit /b 0
call gradlew.bat --offline assembleDebug
if errorlevel 1 call gradlew.bat assembleDebug
if errorlevel 1 goto fail
"%ADB%" start-server || goto fail
"%ADB%" -s emulator-5580 emu avd name 2>nul | findstr /x Campus_API_35 >nul && goto install
"%ADB%" devices | findstr /b emulator-5580 >nul && goto busy
start "CampusBites" "%EMU%" -avd Campus_API_35 -port 5580 -no-snapshot-load
for /l %%i in (1,1,120) do (
  "%ADB%" -s emulator-5580 shell getprop sys.boot_completed 2>nul | findstr /b 1 >nul && goto install
  timeout /t 2 /nobreak >nul
)
goto fail
:install
"%ADB%" -s emulator-5580 emu avd name | findstr /x Campus_API_35 >nul || goto busy
"%ADB%" -s emulator-5580 install -r "%APK%" || goto fail
"%ADB%" -s emulator-5580 shell am start -W -n cn.campusbites/.MainActivity || goto fail
exit /b 0
:busy
echo Emulator port 5580 is busy. Close that emulator and try again.
goto fail
:reboot
echo Hardware acceleration unavailable. Restart Windows after enabling WHPX.
if /i "%~1"=="--check" exit /b 1
:fail
echo Unable to launch. See the messages above.
pause
exit /b 1
