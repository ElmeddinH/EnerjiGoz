@echo off
rem T15-2 (P11): internetli komputerde oflayn qurasdirma paketi hazirlayir -> wheels\
rem Versiyalar sinanmis .venv-den goturulur (pip freeze), yalniz hazir binary (wheel), Windows x64, Python 3.12.
rem Python qurasdiricisinin ozu pakete daxil DEYIL - numayis noutbukunda Python 3.12 (64-bit) olmalidir.
chcp 65001 >nul
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo XETA: .venv tapilmadi. Evvel: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
  exit /b 1
)
if not exist wheels mkdir wheels
".venv\Scripts\python.exe" -m pip freeze --exclude-editable > wheels\requirements-lock.txt || exit /b 1
".venv\Scripts\python.exe" -m pip download -r wheels\requirements-lock.txt -d wheels ^
  --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 || exit /b 1
echo.
echo Hazirdir: wheels\ (requirements-lock.txt + .whl fayllari). Bu qovlugu layihe ile birlikde fleshkaya kocurun.
echo Numayis noutbukunda: QURASDIRMA_OFLAYN.bat
exit /b 0
