@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
echo Nümayiş bazası hazırlanır (köhnə baza data\_arxiv\-ə köçürülür)...
.venv\Scripts\python.exe scripts\demo_hazirla.py
echo.
pause
