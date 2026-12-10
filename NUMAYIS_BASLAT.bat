@echo off
rem T20: NUMAYIS serveri - Claude Code sessiyasindan ASILI DEYIL, oz penceresinde isleyir.
rem Port 8091, ayri baza (exports\numayis\<tarix_saat>\tustu.db; data\voltiz.db-ye toxunulmur), brauzeri acir.
rem Istifade: NUMAYIS_BASLAT.bat teslim\<tarix_saat>      (TESLIM qovlugu - UI reqemi = tehvil reqemi)
rem           NUMAYIS_BASLAT.bat yeni.xlsx                 (birbasa dataset)
rem T34: istenilen qovluqdan, bosluq/e/s/i olan yolla, .venv olmadan da (scripts\python_tap.bat).
chcp 65001 >nul
if "%~1"=="" (
  echo Istifade: NUMAYIS_BASLAT.bat teslim\^<qovluq^>   ve ya   NUMAYIS_BASLAT.bat yeni.xlsx
  pause
  exit /b 1
)
if not exist "%~f1" (
  echo XETA: tapilmadi: "%~f1"
  pause
  exit /b 1
)
if not "%VOLTIZ_NUMAYIS_PENCERE%"=="1" (
  set "VOLTIZ_NUMAYIS_PENCERE=1"
  start "Voltiz NUMAYIS - port 8091" cmd /c ""%~f0" "%~f1""
  exit /b 0
)
pushd "%~dp0"
call scripts\python_tap.bat || (pause & exit /b 9)
set "PORT=8091"
if not "%VOLTIZ_NUMAYIS_PORT%"=="" set "PORT=%VOLTIZ_NUMAYIS_PORT%"
netstat -ano | findstr /c:":%PORT% " | findstr LISTENING >nul
if not errorlevel 1 (
  echo DAYAN: %PORT% portu artiq meshguldur - evvelki numayis serverini bagla:
  netstat -ano | findstr /c:":%PORT% " | findstr LISTENING
  echo   taskkill /PID ^<PID^> /T /F
  pause
  exit /b 3
)
set "STAMP="
for /f "usebackq delims=" %%s in (`call "%VOLTIZ_PY%" -c "import time;print(time.strftime('%%Y%%m%%d_%%H%%M%%S'))"`) do set "STAMP=%%s"
if "%STAMP%"=="" set "STAMP=numayis"
set "WORK=exports\numayis\%STAMP%"
echo Voltiz numayis: %~f1  -^>  http://127.0.0.1:%PORT%/   (is qovlugu %WORK%)
"%VOLTIZ_PY%" scripts\tustu_testi.py "%~f1" --port %PORT% --keep --yalniz-oxu --dir "%WORK%"
if errorlevel 1 echo XEBERDARLIQ: tustu testinde xeta var - %WORK%\tustu_netice.md (server acig olarsa numayis davam ede biler)
if not exist "%WORK%\server.pid" (
  echo XETA: server acilmadi - %WORK%\server_stdout.txt
  pause
  exit /b 2
)
if not "%VOLTIZ_NUMAYIS_BRAUZER%"=="0" start "" "http://127.0.0.1:%PORT%/"
echo.
echo ================================================================
echo  Server ACIQDIR: http://127.0.0.1:%PORT%/
echo  Bu pencerede istenilen duymeni bas - server DAYANIR.
echo  (Pencereni X ile bagla - server islemeye davam edir.)
echo ================================================================
if "%VOLTIZ_NOPAUSE%"=="1" exit /b 0
pause >nul
for /f "usebackq" %%p in ("%WORK%\server.pid") do taskkill /PID %%p /T /F
