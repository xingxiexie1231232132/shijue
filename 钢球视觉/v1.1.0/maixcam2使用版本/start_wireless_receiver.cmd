@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "MaixCAM Vision Receiver" /min python -u pc_wireless_receiver.py
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:8000/"
exit /b 0