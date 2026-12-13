@echo off
rem ===========================================================================
rem Installation initiale du projet sonde :
rem   1. venv Python (.venv)
rem   2. dependances (cyclonedds, matplotlib, pyserial)
rem   3. generation des types DDS depuis idl/sonde.idl
rem ===========================================================================
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

where python >nul 2>nul
if errorlevel 1 (
  echo ERREUR: Python introuvable dans le PATH. Installe Python 3.12+ depuis python.org
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creation du venv .venv ...
  python -m venv .venv
  if errorlevel 1 exit /b 1
)

echo Installation des dependances Python ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r "python\requirements.txt"
if errorlevel 1 exit /b 1

echo.
call "scripts\generate_types.bat"
if errorlevel 1 exit /b 1

echo.
echo Installation terminee. Essayez la demo sans materiel :
echo   scripts\demo.bat
