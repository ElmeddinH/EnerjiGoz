@echo off
rem Veb is masasi. Port: VOLTIZ_PORT (defolt 8090). VOLTIZ_BRAUZER=0 - brauzer acilmir, VOLTIZ_NOPAUSE=1 - pauza yoxdur.
rem T34: istenilen qovluqdan (bosluq, e/s/i herfleri, uzun yol) ve .venv olmadan da isleyir (scripts\python_tap.bat).
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || goto :son
set "PORT=8090"
if not "%VOLTIZ_PORT%"=="" set "PORT=%VOLTIZ_PORT%"
set "VOLTIZ_PORT=%PORT%"
netstat -ano | findstr /c:":%PORT% " | findstr LISTENING >nul
if not errorlevel 1 (
  echo XETA: %PORT% portu artiq meshguldur - VoltIz artiq acigdir ve ya basqa proqram bu portu tutub.
  echo   Brauzerde acin: http://127.0.0.1:%PORT%   ve ya evvelki pencereni baglayin.
  goto :son
)
echo ============================================================
echo   VoltIz Enterprise - Milli Enerji Analitikasi ve M^&V Platformasi
echo   Unvan: http://127.0.0.1:%PORT%
echo   Qovluq: %CD%
echo   Xeta olarsa: logs\server.log
echo ============================================================
if not "%VOLTIZ_BRAUZER%"=="0" start "" "http://127.0.0.1:%PORT%"
"%VOLTIZ_PY%" server.py
if errorlevel 1 echo XETA: server dayandi ^(kod %ERRORLEVEL%^) - sebebi logs\server.log faylindadir.
:son
popd
if not "%VOLTIZ_NOPAUSE%"=="1" pause
