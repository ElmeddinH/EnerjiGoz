# EnerjiGöz — nümayiş noutbukunda quraşdırma və tam yoxlama (Windows PowerShell 5.1+)
# İşə salmaq: QURULUM.bat faylına iki dəfə klik, və ya:
#   powershell -ExecutionPolicy Bypass -File scripts\qurulum_ve_yoxlama.ps1 [-Suretli] [-KorTest]
#   -Suretli : testləri ötür (yalnız quraşdırma + run.py)
#   -Fasilesiz : sonda Enter gözləmir (masaüstü başladıcısı üçün)
#   -KorTest : əlavə olaraq kor test (30 ssenari, ≈8–15 dəq) — slayd üçün rəqəmlər outputs\bench_summary.csv-yə yazılır
param([switch]$Suretli, [switch]$KorTest, [switch]$Fasilesiz)
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
New-Item -ItemType Directory -Force -Path outputs | Out-Null
$Log = Join-Path $Root 'outputs\yoxlama_hesabati.txt'
"EnerjiGöz yoxlama hesabatı — $(Get-Date -Format 'yyyy-MM-dd HH:mm')" | Out-File $Log -Encoding utf8
$Results = [ordered]@{}

function Step($name, [scriptblock]$body) {
    Write-Host ""
    Write-Host "=== $name" -ForegroundColor Cyan
    $t = Get-Date
    try {
        $ok = @(& $body)
        if ($ok.Count -eq 0 -or $ok[-1] -ne $true) { throw "uğursuz" }
        $Results[$name] = "OK ($([int]((Get-Date) - $t).TotalSeconds) san)"
        Write-Host "OK" -ForegroundColor Green
    } catch {
        $Results[$name] = "XƏTA: $_"
        Write-Host "XƏTA: $_" -ForegroundColor Red
    }
    "$name : $($Results[$name])" | Out-File $Log -Append -Encoding utf8
}

# 1. Python (3.10+)
$Py = $null
Step 'Python 3.10+' {
    foreach ($c in @('py -3.12', 'py -3.11', 'py -3.13', 'py -3.10', 'python')) {
        $parts = $c.Split(' '); $exe = $parts[0]; $pre = @($parts | Select-Object -Skip 1)
        try {
            $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v -and [version]$v -ge [version]'3.10') { $script:Py = $c; Write-Host "Python $v ($c)"; return $true }
        } catch {}
    }
    Write-Host 'Python 3.10+ tapılmadı: python.org-dan quraşdırın ("Add to PATH" seçin).'
    return $false
}
if (-not $Py) { $Results.GetEnumerator() | ForEach-Object { Write-Host "$($_.Key): $($_.Value)" }; if (-not $Fasilesiz) { Read-Host 'Enter' }; exit 1 }

# 2. Virtual mühit
$VPy = Join-Path $Root '.venv\Scripts\python.exe'
Step 'Virtual mühit (.venv)' {
    if (-not (Test-Path $VPy)) {
        $parts = $Py.Split(' '); $exe = $parts[0]; $pre = @($parts | Select-Object -Skip 1)
        & $exe @pre -m venv .venv | Out-Host
    }
    return (Test-Path $VPy)
}

# 3. Paketlər: wheels\ varsa oflayn, yoxsa internetdən
Step 'Paketlər (requirements.txt)' {
    if (Test-Path (Join-Path $Root 'wheels')) {
        Write-Host 'wheels\ tapıldı — oflayn quraşdırma'
        & $VPy -m pip install --no-index --find-links wheels -r requirements.txt | Out-Host
    } else {
        & $VPy -m pip install --upgrade pip --quiet | Out-Host
        & $VPy -m pip install -r requirements.txt | Out-Host
    }
    & $VPy -c "import pandas, numpy, openpyxl, streamlit, plotly; print('pandas', pandas.__version__, '| streamlit', streamlit.__version__)" | Out-Host
    return ($LASTEXITCODE -eq 0)
}

# 4. Oflayn paket (internet varsa, bir dəfə) — hakatonda internet olmasa lazım olacaq
Step 'Oflayn ehtiyat (wheels\)' {
    if (-not (Test-Path (Join-Path $Root 'wheels'))) {
        & $VPy -m pip download -r requirements.txt -d wheels --quiet | Out-Host
    }
    $n = (Get-ChildItem wheels -ErrorAction SilentlyContinue).Count
    Write-Host "wheels\: $n fayl"
    return ($n -gt 0)
}

# 5. Avtomatik testlər
if (-not $Suretli) {
    Step 'Avtomatik testlər (≈4 dəq)' {
        & $VPy -m unittest discover -s tests 2>&1 | Tee-Object -Variable out | Select-Object -Last 4 | Out-Host
        $code = $LASTEXITCODE
        ($out | Out-String) | Out-File $Log -Append -Encoding utf8
        return ($code -eq 0)
    }
}

# 6. Rəsmi cədvəl: hakaton datası (11 dekabrdakı əmr ilə eyni)
Step 'run.py → rəsmi cədvəl' {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & $VPy run.py data\Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx --out outputs\yoxlama 2>&1 | Tee-Object -Variable out | Select-String 'RƏSMİ|israf halı|baza |konservativ|Nəticələr' | Out-Host
    ($out | Out-String) | Out-File $Log -Append -Encoding utf8
    Write-Host "Vaxt: $([int]$sw.Elapsed.TotalSeconds) san"
    return (Test-Path 'outputs\yoxlama\Tapintilar_cedveli.xlsx')
}

# 7. Tətbiq açılırmı (başsız yoxlama)
Step 'Tətbiq (Streamlit) yüklənir' {
    & $VPy -c "from streamlit.testing.v1 import AppTest; at=AppTest.from_file('app.py', default_timeout=600); at.run(); import sys; print('xəta yoxdur' if not at.exception else at.exception); sys.exit(1 if at.exception else 0)" 2>&1 | Select-Object -Last 2 | Out-Host
    return ($LASTEXITCODE -eq 0)
}

# 8. Telegram (token .env-dədirsə; mesaj göndərmir, yalnız botu yoxlayır)
Step 'Telegram bot' {
    if (-not (Test-Path '.env') -and -not $env:ENERJIGOZ_TG_TOKEN) { Write-Host '.env yoxdur — .env.example-i .env kimi kopyalayıb YENİ tokeni yazın (ötürülür)'; return $true }
    & $VPy -c "from enerjigoz import notify; t=notify.load_token('.'); print('bot: @' + notify.bot_info(t)['username']) if t else print('token boşdur')" | Out-Host
    return ($LASTEXITCODE -eq 0)
}

# 9. Kor test (istəyə bağlı)
if ($KorTest) {
    Step 'Kor test (30 ssenari)' {
        & $VPy tests\bench.py --n 30 --jobs 2 2>&1 | Tee-Object -Variable out | Select-String 'CƏMİ|Yanlış|ssenari' | Out-Host
        $code = $LASTEXITCODE
        ($out | Out-String) | Out-File $Log -Append -Encoding utf8
        return ($code -eq 0)
    }
}

Write-Host ""
Write-Host "================ NƏTİCƏ ================" -ForegroundColor Yellow
$fail = 0
foreach ($k in $Results.Keys) {
    $v = $Results[$k]
    if ($v -like 'XƏTA*') { $fail++; Write-Host ("{0,-32} {1}" -f $k, $v) -ForegroundColor Red } else { Write-Host ("{0,-32} {1}" -f $k, $v) -ForegroundColor Green }
}
Write-Host "Hesabat: $Log"
if ($fail -eq 0) { Write-Host 'Hər şey hazırdır. Tətbiq: BASLAT.bat' -ForegroundColor Green } else { Write-Host "$fail addım uğursuz — hesabatı Elməddinə göndərin" -ForegroundColor Red }
if (-not $Fasilesiz) { Read-Host 'Bağlamaq üçün Enter' }
exit $fail
