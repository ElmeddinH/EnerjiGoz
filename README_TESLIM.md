# Voltİz — mənbə kodu: qurulma və işə salma

Komanda **Khan Vision** · Energy & AI Hackathon (Energetika Nazirliyi + SOCAR).
Voltİz saatlıq sayğac datasından enerji israfını tapır, hər tapıntı üçün dövr, günün hissəsi, artıq kVt·s, ehtimal olunan səbəb və sübut verir.
Hamısı oflayn işləyir: xarici API, CDN və ya bulud yoxdur.

## 1. Tələblər
- Windows 10/11, 64-bit
- **Python 3.12 (64-bit)** — paketə daxil deyil, ayrıca quraşdırılır
- Yeni paket lazım deyil: `requirements.txt` (numpy, pandas, openpyxl, starlette, uvicorn, python-multipart, requests)

## 2. Quraşdırma
Paketi (`voltiz_menbe_kodu.zip`) boş qovluğa açın və içindəki `voltiz` qovluğuna keçin — bütün əmrlər oradan işlədilir:
```bat
cd C:\yol\voltiz
```
İnternet varsa (≈1 dəq):
```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
`python --version` 3.12 deyilsə (kompüterdə bir neçə Python var), venv-i `py -3.12 -m venv .venv` ilə yaradın.
Yoxlama: `.venv\Scripts\python scripts\qizil_nusxe.py --muqayise` → «FƏRQ YOX».
`.bat` faylları istənilən qovluqdan (boşluq, ə/ş/ı, uzun yol, iç-içə qovluq) və istənilən cwd-dən işləyir. Python belə seçilir (`scripts\python_tap.bat`): `VOLTIZ_PYTHON` → `.venv` → `py -3.12` → `python`; paketləri olmayan Python atlanır, heç biri yoxdursa nə etmək lazım olduğu yazılır. Server xətası: `logs\server.log`; başqa port: `set VOLTIZ_PORT=8097`.
İnternet yoxdursa (oflayn wheel):
```bat
rem internetli kompüterdə, bir dəfə:
scripts\oflayn_paket.bat          &rem → wheels\ (lock faylı + .whl)
rem internetsiz kompüterdə (wheels\ qovluğu ilə birlikdə köçürün):
QURASDIRMA_OFLAYN.bat
```

## 3. Bir əmr: dataset → tapıntılar
```bat
TESLIM.bat yeni.xlsx
```
və ya `.venv\Scripts\python scripts\teslim.py yeni.xlsx`. Əvvəlcə ön yoxlama işləyir (`scripts\dataset_yoxla.py`); dataset XƏTA verərsə, təhvil başlamır və nə etmək lazım olduğu yazılır.
`.xlsx` və `.csv` qəbul olunur. Başlıq sətri, ayırıcı (`;` `,` tab), onluq vergül, az/en sütun adları, Vt·s/kVt·s, 15 dəqiqəlik interval və bir neçə bina (vərəq, «Bina» sütunu) avtomatik tanınır.

**Tarix formatı (`--tarix-formati`).** Defolt `auto`: tək tarix-vaxt sütununda `GG.AA.İİİİ` (gün birinci) və `İİİİ-AA-GG` (ISO)
avtomatik tanınır, Excel tarix tipi olduğu kimi oxunur. Ön yoxlama «Tarix formatı qeyri-müəyyən» XƏTA-sı verərsə (gün və ay yerləri
qarışıb, məs. `01/13/2025` kimi ay birinci), formatı əl ilə verin — XƏTA mesajı hazır əmri göstərir:
```bat
TESLIM.bat yeni.xlsx --tarix-formati mdy      &rem AA/GG/İİİİ (ay birinci)
TESLIM.bat yeni.xlsx --tarix-formati dmy      &rem GG.AA.İİİİ (gün birinci)
TESLIM.bat yeni.xlsx --tarix-formati iso      &rem İİİİ-AA-GG
```
Eyni flag `cli.py` və `scripts\dataset_yoxla.py`-da da var. Seçilmiş formata uyğun gəlməyən sətirlər oxunmur və ön yoxlamada sayılır.

Nəticə `teslim\<tarix_saat>\` qovluğuna yazılır:

| Fayl | Nə var |
|---|---|
| `tapintilar_KhanVision.xlsx` | 5 vərəq, bu sırada: **Tapıntılar** (№, başlanğıc, son, günün hissəsi, artıq kVt·s, orta / maks artıq kVt, forma, ehtimal olunan səbəb, sonra tip, izah, əminlik, AZN, CO2 t, bina, sübut, kimə, ilk addım, analitik qeyd; rəsmi 7 sütunlu cədvəlin hamısı buradadır, rəqəmlər `cli.py` ilə eynidir) · **Qənaət** (tapıntı üzrə aşağı / mərkəz / yuxarı kVt·s və AZN, CO₂, tədbir, sensor xərci, geri ödəmə; CƏM = iş masasındakı «Real nə qədər qənaət olar?») · **Xülasə** (KPI-lar, ən böyük 3 tapıntı, qrafik) · **Metod** (baza modeli, CV(RMSE), NMBE, hədlər, tarif və CO₂ mənbəsi, sütunların qaydası, sətir limiti) · **Dataset keyfiyyəti** (rəsmi bayram təqvimindən fərqlər «MƏLUMAT» kimi) |
| `tapintilar_KhanVision.csv` | «Tapıntılar» vərəqi: UTF-8 BOM, vergül ayırıcı, nöqtə onluq |
| `qisa_hesabat.html` | Bir səhifəlik xülasə (brauzerdə açılır, çap olunur) |
| `run_log.txt` | git commit (zip nüsxədə `VERSION` faylından), versiya, müddət, mərhələlər, Python və paket versiyaları, datasetin sha1-i |
| `dataset_yoxlama.md` / `.json` | Ön yoxlama: vərəqlər, sütunlar, vahid, dövr, saat addımı, boşluqlar, dublikatlar, DST, bina sayı, bayram təqvimi |
| `sutun_xeritesi.json` | Tanınan sütunlar. Əl ilə düzəltmək olar: `data\teslim\sutun_xeritesi.json`-da dəyişin, `"el_ile": true` yazın və yenidən işlədin |
| `_giris\` | Yalnız normallaşdırma lazım olanda: hər bina üçün mühərrikin oxuduğu kanonik CSV |

Anomaliya yoxdursa, cədvəldə «anomaliya yoxdur» sətri olur. Sətir sayı 25-dən çox olarsa, sətirlər əminliyə görə sıralanır, sonra kəsilir; kəsmə həddi «Metod» vərəqində yazılır.

Rəsmi 7 sütunlu cədvəl (bir bina üçün) həm də belə alınır: `.venv\Scripts\python cli.py yeni.xlsx` → `exports\`.

## 4. Veb iş masası (nümayiş)
```bat
VoltIz_BASLAT.bat            &rem → http://127.0.0.1:8090
```
Yeni datasetin yüklənməsi: iş masasında «Yeni dataset» düyməsi.

Nümayiş serveri (ayrı pəncərə, port 8091, ayrı baza — `data\voltiz.db`-yə toxunmur, brauzeri özü açır): `NUMAYIS_BASLAT.bat teslim\<tarix_saat>` və ya `NUMAYIS_BASLAT.bat yeni.xlsx`.
Pəncərədə istənilən düymə serveri dayandırır. **Port məşğuldursa** skript köhnə serverin PID-ini göstərib dayanır. Onda ya köhnə
pəncərəni bağlayın (və ya `taskkill /PID <PID> /T /F`), ya da başqa portda açın:
```bat
set VOLTIZ_NUMAYIS_PORT=8092
NUMAYIS_BASLAT.bat teslim\<tarix_saat>
```

## 5. Testlər və yoxlamalar
```bat
.venv\Scripts\python -m unittest discover -s tests          &rem bütün testlər, ≈6 dəq
.venv\Scripts\python scripts\yoxla.py --tests                &rem diaqnostika + testlər → logs\yoxlama_son.md
.venv\Scripts\python scripts\qizil_nusxe.py --muqayise       &rem nəticə dəyişməyibmi → "FƏRQ YOX"
.venv\Scripts\python scripts\teslim_yoxla.py teslim\<qovluq>  &rem TESLIM çıxışının ağlabatanlığı (cavab faylı olmadan, 11 yoxlama) → teslim_yoxla.md; exit 0 = XƏTA yoxdur
.venv\Scripts\python scripts\tustu_testi.py yeni.xlsx        &rem bütün API-lər ayrı bazada, test portunda (8097)
.venv\Scripts\python scripts\mesq.py                         &rem gizli cavablı 3 məşq dataseti: təhvil + tüstü testi
```

## 6. Məhdudiyyətlər
- **Minimum aşkarlanan həcm.** Mühərrik nasazlığı saatlıq qalıqların küyü ilə müqayisə edir; həddlər dəyişdirilmir. Kor testdə
  (`scripts\kor_test.py`, `data\kor_test.json`) əlavə yük həmin saatların normal küyünün (std) 0.5 qatı olanda 7.5%, 1 qatı olanda
  82.5%, 2 qatı olanda 97.5% hallarda tapılır. Küyün yarısından kiçik, xüsusən kiçik binada uzun və zəif nasazlıq (məs. tədricən freon
  sızması) qaçırıla bilər.
- **Səbəb fərziyyədir.** «Ehtimal olunan səbəb» və «Tip» saatlıq profil, temperatur asılılığı və gün tipindən çıxarılır; avadanlıq
  ölçülmür. Hər tapıntı operator (BMS / baş energetik) tərəfindən sahədə təsdiqlənməlidir; «Kimə» və «İlk addım» bunun üçündür.
- **Bir saat bir dəfə sayılır.** İki tapıntı eyni saatı tutarsa, böyük tapıntının payı dəyişmir. Kiçik tapıntıya yalnız həmin saatda
  ölçülən artığın (sayğac − baza modeli) böyüyün payından artıq qalan hissəsi yazılır. Ortaq saatın cəmi ölçülən artıqdan çox olmur.
  Kiçiyə heç nə qalmırsa, o ayrıca sətir olmur, böyük tapıntıya «əlaqəli səbəb» kimi yazılır. Hər ikisi «Analitik qeyd»də göstərilir.
- **Fraqment birləşir.** Saatlarının ≥ 80%-i böyük tapıntının saatlarında olan və kVt·s-i onun 10%-indən az kiçik tapıntı ayrıca sətir olmur: kVt·s böyüyə əlavə olunur (cəm dəyişmir), «Analitik qeyd»də «əlaqəli: tip, N kVt·s».
- **Pəncərənin sonu.** Mühərrik epizodu ehtiyatla bağlayır: sübut zəifləyən son günlər pəncərəyə düşməyə bilər, ona görə həcm həqiqi
  dəyərdən az çıxa bilər. Qırmızı komanda D9-da pəncərə 4 gün tez bağlanır (03.19, həqiqi son 03.23). Nəticədə həcm −16.4% çıxır,
  halbuki pəncərə içində ölçülən artığın hamısı tapıntıya daxildir. Pəncərə və həddlər dəyişdirilmir.
- **Əminlik «aşağı».** Mühərrik «daimi yük» ilə «dövri yük» arasında həddə yaxın seçim edəndə (periodiklik ACF 0.15 ± 0.075) tip
  dəyişmir, amma Əminlik «aşağı» olur və alternativ tip göstərilir. Bu, veb iş masasında, rəsmi cədvəlin «Sübut» sütununda və Excel-də eynidir.
- Mühərrik saatlıq data tələb edir (saatdan qısa interval saatlığa yığılır, uzun interval XƏTA verir); xarici temperatur mütləqdir.
- 3D əkiz və avadanlıq bölgüsü simulyasiyadır; Nazirlik portfelindəki obyektlər (A və B-dən başqa) sintetik DEMO-dur.

## 7. Qeydlər
- Aşkarlama mühərriki `voltiz/engine_eg/`-dədir (EnerjiGöz, dəyişdirilməmiş kopya); `voltiz/engine.py` onu Voltİz-ə bağlayır.
- Ehtimal olunan səbəb fərziyyədir və sahədə yoxlanmalıdır. 3D əkiz və avadanlıq bölgüsü simulyasiyadır, ölçmə deyil.
- Telegram bildirişi istəyə bağlıdır və yalnız lokal `.env` faylındakı tokenlə işləyir. `.env` paketə daxil deyil.
- Sabitlər mənbələri ilə birlikdə `voltiz/config.py`-dadır (CO₂ 0.384 kq/kVt·s, UNFCCC IFI v3.2). Tarif 0.125 AZN/kVt·s-dir.
- İnkişaf AI kod agentləri ilə aparılıb; arxitektura, metod, yoxlama və nəticələr komandanındır.
