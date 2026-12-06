@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\streamlit.exe" (
  echo Əvvəlcə QURULUM.bat işə salın
  pause
  exit /b 1
)
".venv\Scripts\streamlit.exe" run app.py --server.headless false --browser.gatherUsageStats false
