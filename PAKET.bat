@echo off
rem T19-c: menbe kodu paketi - git archive HEAD -> voltiz_menbe_kodu.zip + sirr skani (tapsa DAYAN, zip silinir)
rem Yalniz commit olunmus fayllar paketlenir. .env, *.db, server.log, .venv, token paketde OLMUR.
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || (set "RC=9" & goto :son)
"%VOLTIZ_PY%" scripts\paket.py %*
set RC=%ERRORLEVEL%
:son
popd
if not "%VOLTIZ_NOPAUSE%"=="1" pause
exit /b %RC%
