# Voltİz — mənbə kodu: qurulma və işə salma

Komanda **Khan Vision** · Energy & AI Hackathon (Energetika Nazirliyi + SOCAR).
Voltİz saatlıq sayğac datasından enerji israfını tapır, hər tapıntı üçün dövr, günün hissəsi, artıq kVt·s, ehtimal olunan səbəb və sübut verir.
Hamısı oflayn işləyir: xarici API, CDN və ya bulud yoxdur.

## 1. Tələblər
- Windows 10/11, 64-bit
- **Python 3.12 (64-bit)** — paketə daxil deyil, ayrıca quraşdırılır
- Yeni paket lazım deyil: `requirements.txt` (numpy, pandas, openpyxl, starlette, uvicorn, python-multipart, requests)

## 2. Quraşdırma
İnternet varsa:
```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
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

Nəticə `teslim\<tarix_saat>\` qovluğuna yazılır:

| Fayl | Nə var |
|---|---|
| `tapintilar_KhanVision.xlsx` | 5 vərəq, bu sırada: **Tapıntılar** (№, başlanğıc, son, günün hissəsi, artıq kVt·s, orta / maks artıq kVt, forma, ehtimal olunan səbəb, sonra tip, izah, əminlik, AZN, CO2 t, bina, sübut, kimə, ilk addım, analitik qeyd; rəsmi 7 sütunlu cədvəlin hamısı buradadır, rəqəmlər `cli.py` ilə eynidir) · **Qənaət** (tapıntı üzrə aşağı / mərkəz / yuxarı kVt·s və AZN, CO₂, tədbir, sensor xərci, geri ödəmə; CƏM = iş masasındakı «Real nə qədər qənaət olar?») · **Xülasə** (KPI-lar, ən böyük 3 tapıntı, qrafik) · **Metod** (baza modeli, CV(RMSE), NMBE, hədlər, tarif və CO₂ mənbəsi, sütunların qaydası, sətir limiti) · **Dataset keyfiyyəti** (rəsmi bayram təqvimindən fərqlər «MƏLUMAT» kimi) |
| `tapintilar_KhanVision.csv` | «Tapıntılar» vərəqi: UTF-8 BOM, vergül ayırıcı, nöqtə onluq |
| `qisa_hesabat.html` | Bir səhifəlik xülasə (brauzerdə açılır, çap olunur) |
| `run_log.txt` | git commit, versiya, müddət, mərhələlər, Python və paket versiyaları, datasetin sha1-i |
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
Pəncərədə istənilən düymə serveri dayandırır; port məşğuldursa, köhnə serverin PID-ini göstərib dayanır.

## 5. Testlər və yoxlamalar
```bat
.venv\Scripts\python -m unittest discover -s tests          &rem bütün testlər, ≈6 dəq
.venv\Scripts\python scripts\yoxla.py --tests                &rem diaqnostika + testlər → logs\yoxlama_son.md
.venv\Scripts\python scripts\qizil_nusxe.py --muqayise       &rem nəticə dəyişməyibmi → "FƏRQ YOX"
.venv\Scripts\python scripts\tustu_testi.py yeni.xlsx        &rem bütün API-lər ayrı bazada, test portunda (8097)
.venv\Scripts\python scripts\mesq.py                         &rem gizli cavablı 3 məşq dataseti: təhvil + tüstü testi
```

## 6. Qeydlər
- Aşkarlama mühərriki `voltiz/engine_eg/`-dədir (EnerjiGöz, dəyişdirilməmiş kopya); `voltiz/engine.py` onu Voltİz-ə bağlayır.
- Ehtimal olunan səbəb fərziyyədir və sahədə yoxlanmalıdır. 3D əkiz və avadanlıq bölgüsü simulyasiyadır, ölçmə deyil.
- Telegram bildirişi istəyə bağlıdır və yalnız lokal `.env` faylındakı tokenlə işləyir. `.env` paketə daxil deyil.
- Sabitlər mənbələri ilə birlikdə `voltiz/config.py`-dadır (CO₂ 0.384 kq/kVt·s, UNFCCC IFI v3.2). Tarif 0.125 AZN/kVt·s-dir.
