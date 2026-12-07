@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 1) Qovlugu GitHub-daki voltiz-enterprise branch-ina bagla (bir defe)
where git >nul 2>&1 && (
  if not exist .git (
    git init -q
    git remote add origin https://github.com/ElmeddinH/EnerjiGoz.git
    git fetch -q origin voltiz-enterprise && (
      git checkout -q -b voltiz-enterprise
      git reset -q origin/voltiz-enterprise
      git branch -q --set-upstream-to=origin/voltiz-enterprise
    )
  )
) || echo Git tapilmadi - yalniz VS Code acilir.
rem 2) VS Code-da ac
where code >nul 2>&1 && (start "" code "%~dp0" & exit /b 0)
if exist "%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" (start "" "%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe" "%~dp0" & exit /b 0)
if exist "%ProgramFiles%\Microsoft VS Code\Code.exe" (start "" "%ProgramFiles%\Microsoft VS Code\Code.exe" "%~dp0" & exit /b 0)
echo VS Code tapilmadi.
pause
