@echo off
rem Simulateur de la sonde (mission complete envoyee en UDP au bridge)
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%\python"
"%ROOT%\.venv\Scripts\python.exe" -m sonde_comms.simulator %*
