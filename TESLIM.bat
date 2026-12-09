@echo off
rem T19-b: teslim - yeni dataset -> teslim\<tarix_saat>\ (tapintilar_KhanVision.xlsx/.csv, qisa_hesabat.html, run_log.txt)
rem Istifade: TESLIM.bat yeni.xlsx [--tarix-formati auto|dmy|mdy|iso]   (VOLTIZ_NOPAUSE=1 - pauza yoxdur, skriptler ucun)
chcp 65001 >nul
if "%~1"=="" (
  echo Istifade: TESLIM.bat yeni.xlsx
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 1
)
set "DS=%~f1"
set "VOLTIZ_DS_ARG=%~1"
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\dataset_yoxla.py "%DS%" %2 %3 %4 %5 %6
if errorlevel 2 (
  echo DAYAN: dataset on yoxlamadan kecmedi - yuxaridaki "Ne etmeli" sutununa bax.
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 2
)
".venv\Scripts\python.exe" scripts\teslim.py "%DS%" %2 %3 %4 %5 %6
set RC=%ERRORLEVEL%
if not "%VOLTIZ_NOPAUSE%"=="1" pause
exit /b %RC%
