@echo off
rem T19-b: teslim - yeni dataset -> teslim\<tarix_saat>\ (tapintilar_KhanVision.xlsx/.csv, qisa_hesabat.html, run_log.txt)
rem Istifade: TESLIM.bat yeni.xlsx [--tarix-formati auto|dmy|mdy|iso] [--vahid kvts|mvts|vts] [--kumulyativ]
rem              [--temperatur-vahidi f|c] [--boslugu-qebul-et] [--equipment x.xlsx]   (VOLTIZ_NOPAUSE=1 - pauza yoxdur)
chcp 65001 >nul
if "%~1"=="" (
  echo Istifade: TESLIM.bat yeni.xlsx
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 1
)
set "DS=%~f1"
set "VOLTIZ_DS_ARG=%~1"
cd /d "%~dp0"
rem T31b: 1-ci arqumentden sonraki butun flag-lar (evvel %2..%6 idi - 5-den cox arqument itirdi)
set "ARGS="
:args
shift
if "%~1"=="" goto args_done
set ARGS=%ARGS% %1
goto args
:args_done
".venv\Scripts\python.exe" scripts\dataset_yoxla.py "%DS%"%ARGS%
if errorlevel 2 (
  echo DAYAN: dataset on yoxlamadan kecmedi - yuxaridaki "Ne etmeli" sutununa bax.
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 2
)
".venv\Scripts\python.exe" scripts\teslim.py "%DS%"%ARGS%
set RC=%ERRORLEVEL%
if not "%VOLTIZ_NOPAUSE%"=="1" pause
exit /b %RC%
