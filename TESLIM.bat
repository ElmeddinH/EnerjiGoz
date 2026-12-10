@echo off
rem T19-b: teslim - yeni dataset -> teslim\<tarix_saat>\ (tapintilar_KhanVision.xlsx/.csv, qisa_hesabat.html, run_log.txt)
rem Istifade: TESLIM.bat yeni.xlsx [--tarix-formati auto|dmy|mdy|iso] [--vahid kvts|mvts|vts] [--kumulyativ]
rem              [--temperatur-vahidi f|c] [--boslugu-qebul-et] [--sayqac-xetasi-yox] [--equipment x.xlsx]   (VOLTIZ_NOPAUSE=1 - pauza yoxdur)
rem T34: dataset yolu cagiran qovluga gore hell olunur; layihe qovlugu ve dataset adinda bosluq/e/s/i/moterize ola biler.
chcp 65001 >nul
if "%~1"=="" (
  echo Istifade: TESLIM.bat yeni.xlsx
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 1
)
set "DS=%~f1"
set "VOLTIZ_DS_ARG=%~1"
if not exist "%DS%" (
  echo XETA: dataset fayli tapilmadi: "%DS%"
  if not "%VOLTIZ_NOPAUSE%"=="1" pause
  exit /b 1
)
rem pushd shift-den EVVEL: shift %0-i de surushdurur, sonra %~dp0 sehv olar
pushd "%~dp0"
rem T31b: 1-ci arqumentden sonraki butun flag-lar (evvel %2..%6 idi - 5-den cox arqument itirdi)
set "ARGS="
:args
shift
if "%~1"=="" goto args_done
set ARGS=%ARGS% %1
goto args
:args_done
call scripts\python_tap.bat || (set "RC=9" & goto :son)
"%VOLTIZ_PY%" scripts\dataset_yoxla.py "%DS%"%ARGS%
if errorlevel 2 (
  echo DAYAN: dataset on yoxlamadan kecmedi - yuxaridaki "Ne etmeli" sutununa bax.
  set "RC=2"
  goto :son
)
"%VOLTIZ_PY%" scripts\teslim.py "%DS%"%ARGS%
set RC=%ERRORLEVEL%
if not "%RC%"=="0" echo XETA: teslim ugursuz ^(kod %RC%^) - teslim\^<son qovluq^>\run_log.txt ve yuxaridaki mesaja bax.
:son
popd
if not "%VOLTIZ_NOPAUSE%"=="1" pause
exit /b %RC%
