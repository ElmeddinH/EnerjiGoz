@echo off
chcp 65001 >nul
rem demo-11: nümayişdən əvvəl tez yoxlama — server 8090-da işləməlidir (VoltIz_BASLAT.bat)
cd /d "%~dp0"
set PY=py -3.12
if exist "%~dp0.venv\Scripts\python.exe" set PY="%~dp0.venv\Scripts\python.exe"
%PY% -c "import json,urllib.request as u;j=json.load(u.urlopen('http://127.0.0.1:8090/api/tehvil',timeout=10));ok=j.get('say')==25 and j.get('cəm_kvts')==181544;print(('OK   ' if ok else 'XƏTA ')+'Təhvil paneli: %%s tapıntı, %%s kVt·s'%%(j.get('say'),j.get('cəm_kvts')))"
%PY% -c "import json,urllib.request as u;r=u.Request('http://127.0.0.1:8090/api/sual',data=json.dumps({'sual':'Ən böyük israf hansıdır?','menbe':'audit'}).encode(),headers={'Content-Type':'application/json'});j=json.load(u.urlopen(r,timeout=20));c=j.get('cavab','');print(('OK   ' if '27 598' in c else 'XƏTA ')+'Chatbot ('+str(j.get('rejim'))+'): '+c[:90])"
echo.
echo Server işləmirsə: əvvəl VoltIz_BASLAT.bat, sonra bu faylı yenidən aç.
pause
