@echo off
rem F1: canli sayqac simulyatoru - datasetden saatlari serverin /live endpoint-ine POST edir (server isleyir olmalidir: VoltIz_BASLAT.bat)
rem Numune: CANLI_SAYQAC.bat --nasazliq gece_ac --kvt 25
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\canli_sayqac.py %*
pause
