@echo off
chcp 65001 >nul
title EnerjiGöz
cd /d "%~dp0"
if not exist ".venv\Scripts\streamlit.exe" (
  echo ============================================================
  echo  EnerjiGöz: ilk işə salma — quraşdırma gedir, 1-3 dəqiqə...
  echo  Paketlər wheels\ qovluğundan qurulur, internet lazım deyil.
  echo ============================================================
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\qurulum_ve_yoxlama.ps1" -Suretli -Fasilesiz
)
if not exist ".venv\Scripts\streamlit.exe" (
  echo Quraşdırma alınmadı. Hesabat: %~dp0outputs\yoxlama_hesabati.txt
  pause
  exit /b 1
)
echo EnerjiGöz açılır: http://localhost:8501  — bağlamaq üçün bu pəncərəni bağlayın
".venv\Scripts\streamlit.exe" run app.py --browser.gatherUsageStats false
pause
