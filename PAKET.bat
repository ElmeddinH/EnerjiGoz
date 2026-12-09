@echo off
rem T19-c: menbe kodu paketi - git archive HEAD -> voltiz_menbe_kodu.zip + sirr skani (tapsa DAYAN, zip silinir)
rem Yalniz commit olunmus fayllar paketlenir. .env, *.db, server.log, .venv, token paketde OLMUR.
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\paket.py %*
set RC=%ERRORLEVEL%
if not "%VOLTIZ_NOPAUSE%"=="1" pause
exit /b %RC%
