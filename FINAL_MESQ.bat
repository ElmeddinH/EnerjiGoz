@echo off
rem T15-1: final mesqi - gorunmemis bina (3-6 nasazliq) -> kessiz cli.py -> resmi cedvel <-> heqiqet. Netice: exports\final_mesq\
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" scripts\final_mesq.py %*
pause
