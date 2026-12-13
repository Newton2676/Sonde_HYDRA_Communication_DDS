@echo off
rem ===========================================================================
rem Genere les types Python depuis idl\sonde.idl vers python\generated\
rem (necessite .venv avec le paquet cyclonedds installe -- cf. README)
rem   idlc est embarque dans le wheel cyclonedds ; il a besoin du python du
rem   venv et du dossier cyclonedds.libs dans le PATH.
rem ===========================================================================
setlocal
set "ROOT=%~dp0.."
set "VENV=%ROOT%\.venv"

if not exist "%VENV%\Scripts\python.exe" (
  echo ERREUR: venv introuvable. Lancez d'abord:
  echo   python -m venv .venv
  echo   .venv\Scripts\python -m pip install -r python\requirements.txt
  exit /b 1
)

set "IDLC="
for /f "delims=" %%i in ('dir /s /b "%VENV%\Lib\site-packages\cyclonedds\.libs\idlc.exe" 2^>nul') do set "IDLC=%%i"
if not defined IDLC (
  echo ERREUR: idlc.exe introuvable dans le venv ^(cyclonedds installe ?^)
  exit /b 1
)

rem cyclonedds.libs est a cote de cyclonedds\.libs (idlc en depend)
setlocal enabledelayedexpansion
set "LIBS=!IDLC:\.libs\idlc.exe=.libs!"
endlocal & set "LIBS=%LIBS%"

if exist "%ROOT%\python\generated\sonde" rmdir /s /q "%ROOT%\python\generated\sonde"
if not exist "%ROOT%\python\generated" mkdir "%ROOT%\python\generated"

rem le backend py ecrit les fichiers relativement au repertoire courant
cd /d "%ROOT%\python\generated"
set "PATH=%VENV%\Scripts;%LIBS%;%PATH%"
"%IDLC%" -l py "%ROOT%\idl\sonde.idl"

echo Types generes dans python\generated\sonde\ :
dir /b sonde
