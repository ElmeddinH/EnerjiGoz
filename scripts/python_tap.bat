@echo off
rem T34: isleyen Python-u tapir -> VOLTIZ_PY. Cagiran: call "%~dp0scripts\python_tap.bat" ^|^| (xeta)
rem Sira: VOLTIZ_PYTHON (muhit), layihenin .venv, py -3.12, python. Her namized ishe dushmeli ve
rem paketleri (numpy, pandas, openpyxl, starlette, uvicorn, python-multipart) olmalidir.
rem Basqa komputerden kocurulmus .venv (pyvenv.cfg kohne yola baxir) islemirse sistem Python yoxlanir.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "VOLTIZ_PY="
for %%R in ("%~dp0..") do set "_VZ_ROOT=%%~fR"
if defined VOLTIZ_PYTHON call :yoxla "%VOLTIZ_PYTHON%"
if not defined VOLTIZ_PY if exist "%_VZ_ROOT%\.venv\Scripts\python.exe" call :yoxla "%_VZ_ROOT%\.venv\Scripts\python.exe"
if not defined VOLTIZ_PY if exist "%_VZ_ROOT%\.venv\Scripts\python.exe" echo XEBERDARLIQ: .venv islemir ^(basqa komputerden kocurulub?^) - sistem Python axtarilir.
if not defined VOLTIZ_PY for /f "delims=" %%P in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do call :yoxla "%%P"
if not defined VOLTIZ_PY for /f "delims=" %%P in ('python -c "import sys;print(sys.executable)" 2^>nul') do call :yoxla "%%P"
if defined VOLTIZ_PY exit /b 0
echo.
echo XETA: isleyen Python 3.12 tapilmadi ^(paketler: numpy, pandas, openpyxl, starlette, uvicorn, python-multipart^).
echo   Ne etmeli ^(README_TESLIM.md, bolme 2^), layihe qovlugunda:
echo     py -3.12 -m venv .venv
echo     .venv\Scripts\pip install -r requirements.txt
echo   Internetsiz komputer: QURASDIRMA_OFLAYN.bat
exit /b 9

:yoxla
"%~1" -c "import numpy, pandas, openpyxl, starlette, uvicorn, multipart" >nul 2>&1 && set "VOLTIZ_PY=%~1"
exit /b 0
