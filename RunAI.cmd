@echo off
setlocal
cd /d "%~dp0"
title CampusBites - DeepSeek - isolated Android 5584
echo Starts a new isolated demo. Only confirmed AI requests use the paid API.
call "%~dp0RunDemo.cmd" --deepseek
if errorlevel 1 pause
