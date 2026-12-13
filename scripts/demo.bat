@echo off
rem ===========================================================================
rem DEMO SANS MATERIEL : bridge + graphiques + simulateur dans 3 fenetres.
rem Le simulateur rejoue la mission du CR EN TEMPS REEL (~2 min/mission) :
rem descente 2 m, tenue 30 s, 4 m, remontee tous les 50 cm, trames S toutes
rem les 5 s, rejeu du journal en surface. Latence LoRa et 1%% de pertes
rem simulees par defaut.
rem
rem Pour une demo plus rapide : run_simulator.bat --accel 10
rem
rem Usage :  demo.bat          (interaction : appuyer sur une touche)
rem          demo.bat auto     (lancement immediat)
rem ===========================================================================
setlocal
set "ROOT=%~dp0.."

if /i not "%~1"=="auto" (
  echo Lance 3 fenetres : bridge, graphiques, simulateur.
  echo Ferme les 3 fenetres pour arreter la demo.
  pause
)

start "bridge-sonde" cmd /k ""%ROOT%\scripts\run_bridge.bat""
start "graphiques-sonde" cmd /k ""%ROOT%\scripts\run_plot.bat""
timeout /t 3 /nobreak >nul
start "simulateur-sonde" cmd /k ""%ROOT%\scripts\run_simulator.bat" --loop 2"
