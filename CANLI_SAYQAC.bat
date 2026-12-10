@echo off
rem F1: canli sayqac simulyatoru - datasetden saatlari serverin /live endpoint-ine POST edir (server isleyir olmalidir: VoltIz_BASLAT.bat)
rem Numune: CANLI_SAYQAC.bat --nasazliq gece_ac --kvt 25
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || (pause & exit /b 9)
"%VOLTIZ_PY%" scripts\canli_sayqac.py %*
popd
if not "%VOLTIZ_NOPAUSE%"=="1" pause
