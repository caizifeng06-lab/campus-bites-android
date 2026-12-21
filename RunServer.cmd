@echo off
setlocal
cd /d "%~dp0"
echo CampusBites development server - http://127.0.0.1:8765
echo Press Ctrl+C to stop the server.
python server\server.py serve
if errorlevel 1 pause
