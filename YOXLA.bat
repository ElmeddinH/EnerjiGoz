@echo off
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || goto :son
"%VOLTIZ_PY%" scripts\yoxla.py %*
:son
popd
echo.
if not "%VOLTIZ_NOPAUSE%"=="1" pause
