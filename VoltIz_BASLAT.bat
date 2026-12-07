@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   VoltIz Enterprise - Milli Enerji Analitikasi ve M^&V Platformasi
echo   Unvan: http://127.0.0.1:8090
echo ============================================================
start "" "http://127.0.0.1:8090"
".venv\Scripts\python.exe" server.py
pause
