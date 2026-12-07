@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>&1 || (echo Git tapilmadi. Evvel Git for Windows qurasdirin. & pause & exit /b 1)
if exist .git (
  echo .git artiq movcuddur - yalniz status gosterilir.
  goto :status
)
git init -q
git remote add origin https://github.com/ElmeddinH/EnerjiGoz.git
git fetch -q origin voltiz-enterprise || (echo GitHub-a qosulmaq olmadi. & pause & exit /b 1)
git checkout -q -b voltiz-enterprise
git reset -q origin/voltiz-enterprise
git branch -q --set-upstream-to=origin/voltiz-enterprise
:status
git status --short
echo.
echo Hazir: bu qovluq GitHub-dakı voltiz-enterprise branch-ina baglidir.
echo Bundan sonra: git add -A ^&^& git commit -m "..." ^&^& git push
pause
