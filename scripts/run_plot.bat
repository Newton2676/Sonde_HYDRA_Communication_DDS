@echo off
rem Graphiques temps reel (bus DDS -> Matplotlib)
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%\python"
"%ROOT%\.venv\Scripts\python.exe" -m sonde_comms.live_plot %*
