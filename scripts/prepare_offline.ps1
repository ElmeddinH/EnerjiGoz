# EnerjiGöz — oflayn quraşdırma paketi (Windows PowerShell). İnternet olan yerdə bir dəfə işə salın.
# Sonra internetsiz: pip install --no-index --find-links wheels -r requirements.txt
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
python -m pip download -r requirements.txt -d wheels
Write-Host "Hazırdır: $(Get-Location)\wheels  ($((Get-ChildItem wheels).Count) fayl)"
Write-Host "Yoxlama: pip install --no-index --find-links wheels -r requirements.txt"
