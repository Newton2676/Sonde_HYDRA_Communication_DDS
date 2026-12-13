@echo off
rem Bridge : station ESP32 (UDP/série) -> bus DDS
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%\python"
"%ROOT%\.venv\Scripts\python.exe" -m sonde_comms.bridge %*
