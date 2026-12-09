@echo off
rem T15-2 (P11): internetsiz qurasdirma - wheels\ qovlugundan yeni .venv (pip --no-index).
rem Teleb: Python 3.12 (64-bit) komputerde qurasdirilmis olmalidir - qurasdirici pakete daxil DEYIL.
rem Istifade: QURASDIRMA_OFLAYN.bat            (layihe qovlugunda .venv)
rem           QURASDIRMA_OFLAYN.bat C:\yol\venv (basqa yerde - sinaq ucun)
chcp 65001 >nul
cd /d "%~dp0"
set "VENV=%~1"
if "%VENV%"=="" set "VENV=.venv"
if not exist "wheels\requirements-lock.txt" (
  echo XETA: wheels\requirements-lock.txt yoxdur. Internetli komputerde: scripts\oflayn_paket.bat
  exit /b 1
)
set "PY="
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12"
if "%PY%"=="" python -c "import sys; assert sys.version_info[:2]==(3,12)" >nul 2>&1 && set "PY=python"
if "%PY%"=="" (
  echo XETA: Python 3.12 tapilmadi. Python 3.12 64-bit qurasdirin ^(qurasdirici bu pakete daxil deyil^).
  exit /b 1
)
if exist "%VENV%\Scripts\python.exe" (
  echo %VENV% artiq var - uzerine qurasdirilir.
) else (
  %PY% -m venv "%VENV%" || exit /b 1
)
"%VENV%\Scripts\python.exe" -m pip install --no-index --find-links wheels -r wheels\requirements-lock.txt || exit /b 1
"%VENV%\Scripts\python.exe" -c "import numpy, pandas, openpyxl, starlette, uvicorn, multipart, requests; print('Paketler yoxlandi: OK')" || exit /b 1
echo.
echo Hazirdir. Baslatmaq: VoltIz_BASLAT.bat
exit /b 0
