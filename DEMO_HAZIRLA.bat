@echo off
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || goto :son
echo Numayis bazasi hazirlanir (kohne baza data\_arxiv\-e kocurulur)...
"%VOLTIZ_PY%" scripts\demo_hazirla.py
:son
popd
echo.
if not "%VOLTIZ_NOPAUSE%"=="1" pause
