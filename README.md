# Voltİz — bina enerji israfının aşkarlanması (Khan Vision)

Voltİz iki hissədən ibarətdir: **(1) audit modulu** — `enerjigoz_v3\` qovluğu (EnerjiGöz: komandanın ilk prototipinin adı, repo adı da ondandır); hakatona təhvil edilən cədvəli bu modul çıxarır. **(2) Platforma** — veb iş masası, 3D əkiz və xəbərdarlıq dövrəsi (repo kökü; kod tarixən `voltiz/` qovluğundadır).

## Hakatona təhvil — necə yoxlamaq

Tələb: Windows, Python 3.12 (`py -3.12`). Əmrlər `cmd`-də, repo kökündən başlayır.

**1. Təhvil cədvəli:** `enerjigoz_v3\netice\Tapintilar_cedveli_KhanVision.xlsx` (25 sətir, eyni məzmunlu `.csv` yanındadır).

**2. Cədvəli yaradan audit modulu (ƏSAS):**
```bat
cd enerjigoz_v3
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py data\Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx --table outputs\Tapintilar_cedveli.xlsx
```
Təxminən 1–1,5 dəqiqə çəkir. Çıxış 25 sətirdir. Təhvil cədvəlində bundan yalnız 1 düzəliş var (`enerjigoz_v3\README.md`-nin ən əvvəlində yazılıb).

**3. Platforma (veb UI, 3D, xəbərdarlıq),** repo kökündə:
```bat
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
TESLIM.bat enerjigoz_v3\data\Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx --equipment enerjigoz_v3\data\Avadanliqlar_Uzre_Illik_Istehlak_2025_v3.xlsx
NUMAYIS_BASLAT.bat teslim\<tarix_saat>
```
`TESLIM.bat` nəticəni `teslim\<tarix_saat>\`-ə yazır (≈1 dəq). `NUMAYIS_BASLAT.bat` serveri ayrıca pəncərədə açır, brauzerdə `http://127.0.0.1:8091` görünür. Serveri dayandırmaq üçün həmin pəncərədə istənilən düyməni basın.
`QURASDIRMA_OFLAYN.bat` yalnız `wheels\` qovluğu olan paketdə işləyir (internetsiz kompüter üçün). GitHub klonunda o qovluq yoxdur, yuxarıdakı `pip install` yolunu işlədin.

---

# Voltİz platforması (Enterprise) — Enerji Forensikası, Rəqəmsal Əkiz & IPMVP M&V İş Masası

**Voltİz Enterprise** dövlət və kommersiya binalarının saatlıq elektrik sayğac məlumatları üzərində qurulmuş **100% oflayn (on-prem)** analitik enerji iş masası, 6-detektorlu nasazlıq forensikası və **IPMVP Seçim C / ASHRAE Guideline 14** qənaət təsdiqləmə (M&V) sistemidir.

---

## 1. Sürətli Başlatma (Windows)

### Veb Analitik İş Masası (Məhsul İnterfeysi)
1. Qovluqdakı **`VoltIz_BASLAT.bat`** faylına iki dəfə klikləyin (və ya PowerShell-də aşağıdakı əmri işlədin):
   ```powershell
   .\.venv\Scripts\python.exe server.py
   ```
2. Brauzerdə bu ünvanı açın: **`http://127.0.0.1:8090`**

### Canlı Hakaton Finalı Üçün 1-Əmrli CLI (11 Dekabr)
Yeni saatlıq dataset verildikdə həm UI-dan **«+ Yeni Dataset Yüklə»** düyməsi ilə, həm də birbaşa terminaldan işlədə bilərsiniz:
```powershell
.\.venv\Scripts\python.exe cli.py yeni_dataset.xlsx --out exports\final_2026
```
Bu əmr avtomatik olaraq rəsmi 7-sütunlu **`Tapintilar_cedveli.xlsx`** (≤25 sətir) və 5-vərəqli **`VoltIz_Analitik_Hesabat.xlsx`** fayllarını yaradır.

---

## 2. Əsas Arxitektura və Fərqləndirici İnnovasiyalar

| Modul | Fayl | Funksionallıq |
|---|---|---|
| **Çevik Yükləyici** | `voltiz/ingest.py` | Metadatalı `.xlsx` və `.csv` cədvəllərini, müxtəlif AZ/EN sütun adlarını və avadanlıq pay cədvəllərini avtomatik tanıyır. |
| **Fiziki Baza Modeli** | `voltiz/baseline.py` | 3 rejim (`WH`, `WO`, `NW`) üzrə Tukey-bisquare IRLS + dəyişmə-nöqtəli (`Th`, `Tc`) özünü-təmizləyən reqressiya və **ASHRAE Guideline 14** (`CV(RMSE)`, `NMBE`, `R²`) yoxlaması. |
| **6-Detektorlu Forensika** | `voltiz/forensics.py` | 1) İş saatı blokları (normal gün boşluğunda avto-bölmə), 2) Gecə/Erkən start və 24/7 sabit sızma (`CONSTANT`), 3) Həftəlik soyutma meyli (`b`, freon sızması) vs kəsişmə (`a`, setpoint override) ayrımı, 4) İş-xarici ACF dövri boyler/kompressor detektoru, 5) Gecə CUSUM və qeyri-iş günü setback analizi, 6) Təmiz bina üçün sıfır-anomaliya qoruyucusu + Mühəndis Yoxlama Siyahıları. |
| **3D Rəqəmsal Əkiz** | `voltiz/twin.py` | Mərtəbə × 4 fasad zonası (`12×55 = 660` otaq) üzrə 3D intensivlik modeli və alt-sayğac balansına kalibrlənmiş 6 avadanlıq qrupu simulyasiyası (`Simulyasiya` qeydi ilə). |
| **Qapalı Dövrə & SQLite** | `voltiz/storage.py` | Hər tapıntı üzrə iş sifarişi statusu (`open`, `dispatched`, `fixed`, `escalated`, `muted`), mühəndis yoxlama bəndləri, müdaxilə tarixi və əməliyyat audit jurnalı. |
| **IPMVP M&V & BES Pasportu** | `voltiz/mv_esco.py` | Müdaxilə tarixindən sonrakı real sayğac datası ilə **IPMVP Seçim C** Qənaət Aktları, CUSUM əyriləri, Qaz sinerjisi (`0.285 AZN/m³`) What-If simulyatoru, **NK Qərar №168 (EEİS Əsasnaməsi) istinadı / şərti `A–G` şkala (nümunəvi)** və **Canlı Anomaliya İnyeksiyası («Özünü Sına»)**. |
| **Telegram Şlüzü** | `voltiz/telegram_gateway.py` | Yalnız `.env` daxilindəki `ENERJIGOZ_TG_TOKEN` ilə işləyir (kodda heç bir token saxlanılmır). |

---

## 3. Telegram Botunun Qoşulması (İstəyə Bağlı)

1. Qovluqdakı `.env` faylını açın və öz bot tokeninizi yazın:
   ```env
   ENERJIGOZ_TG_TOKEN=<bot_tokeni>
   ```
2. Botunuza Telegram-da `/start` göndərin, sonra Voltİz üst panelində **«↻ Telegram Sinxron»** düyməsini sıxın.
3. İnsident cədvəlindən istənilən tapıntını bir kliklə məsul mühəndisə göndərə və `/hell_edildi 1 2025-05-07` cavabı ilə IPMVP aktını yeniləyə bilərsiniz.

---

## 4. Avtomatik Testlərin İşlədilməsi

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
