@echo off
rem T15-1: final mesqi - gorunmemis bina (3-6 nasazliq) -> kessiz cli.py -> resmi cedvel <-> heqiqet. Netice: exports\final_mesq\
chcp 65001 >nul
pushd "%~dp0"
call scripts\python_tap.bat || (pause & exit /b 9)
"%VOLTIZ_PY%" scripts\final_mesq.py %*
popd
if not "%VOLTIZ_NOPAUSE%"=="1" pause
