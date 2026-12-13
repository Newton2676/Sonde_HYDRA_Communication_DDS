@echo off
rem Logger CSV (bus DDS -> fichiers CSV dans logs\)
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%\python"
"%ROOT%\.venv\Scripts\python.exe" -m sonde_comms.logger_csv %*
