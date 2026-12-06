# ⚡ EnerjiGöz — israfı tap, səbəbini de, qarşısını al

**ENERGY AI HACKATHON** üçün prototip. Binanın artıq mövcud olan saatlıq sayğac datasından, xarici temperaturdan
və binadakı insan sayından (turniket) istifadə edir. Yeni sensor tələb etmir.

```
sayğac + hava + turniket ──► baza model ("normal" nə qədərdir?) ──► gündəlik israf detektoru
     ──► "israf barmaq izi" (səbəb + tədbir + məsul) ──► operatora xəbərdarlıq + eskalasiya ──► qənaətin ölçülməsi
```

## 🆕 Rəsmi tapıntılar cədvəli: yeni data üçün bir əmr

Hakaton günü yeni dataset gələndə:

```bash
python run.py yeni_data.xlsx
```

Təxminən 35 saniyəyə `outputs/Tapintilar_cedveli.xlsx` yaranır. Bu fayl tapşırığın formatındadır: №, başlanğıc, son, günün hissəsi, kVt·saat, səbəb, sübut. Ən çox 25 sətir olur. İçində əlavə vərəqlər də var: "Ətraflı", "Qənaət (epizodlar)", "Qənaət (cəmi)", "Hökm". Eyni cədvəl tətbiqin **📋 Rəsmi cədvəl** tabında görünür və oradan yüklənir.

**Necə işləyir** (`enerjigoz/findings.py`):

| Addım | Nə edir | Hansı anomaliyanı tutur |
|---|---|---|
| Günün hissələri | İş günlərində 4 hissə var: gecə 23–04, səhər tezdən 05–07, iş saatları 08–17, axşam 18–22. Qeyri-iş günləri ayrıca hesablanır. Hər hissə üçün gündəlik artıq kVt·saat və robust z (median/MAD, normal günlər üzrə) hesablanır | hamısı |
| Mövsümi düzəliş | Hər hissənin qalığından ±30 günlük mövsümi meyl çıxılır, məsələn yayda gecə modelinin kiçik xətası | yanlış həyəcanın qarşısı |
| Blok detektoru | Hamarlanmış z ≥ 0,8 olan günlər blok yaradır. Blok Σz/√n ≥ 5 və ya bir gün z ≥ 6 olduqda qəbul edilir. Blokun ən güclü alt-intervalı seçilir (qaydaya görə sətir ≤ 2× uzun olmalıdır) | gecə kondisioneri, izahsız artım, freon sızması, qızdırıcılar |
| Saat profili | Pəncərədə 24 saatın orta qalığına baxılır. 07 və 18 saatları da yüksəkdirsə, yük sabitdir və ya periodikdir: **"bütün gün"** | periodik boyler/çaydan |
| Həftəlik həftəsonu testi | Eyni həftədə qeyri-iş günü gecəsi iş günü gecəsi ilə müqayisə olunur (hava eyni, 2–6 nəfər). Modeldən asılı deyil | həftəsonu rejimi (il boyu və ya bir neçə ay) |
| Saatlıq sıçrayış | (rejim, saat) üzrə robust z ≥ 6 və ya ardıcıl iki saat z ≥ 4,5 | qısa sıçrayış |
| İkinci keçid | Tapılan pəncərələr modelin təlimindən çıxarılır, model yenidən qurulur, aşkarlama təkrarlanır | uzun israfın modelə hopması, kVt·saat dəqiqliyi |
| Hökm | Heç nə həddi keçmirsə: "Əhəmiyyətli anomaliya tapılmadı" | anomaliyasız data |

Hədlər əl ilə yox, kor testlə seçilib. Sətrin "günün hissəsi" belə təyin olunur: aktiv saatlar 20+ olarsa "bütün gün", yalnız qeyri-iş günləridirsə "qeyri-iş günü", qalan hallarda ən böyük payı olan hissə.

## 🧪 Kor test (`tests/bench.py`)

```bash
python tests/bench.py --n 40 --jobs 2      # 0–5 anomaliyalı təsadüfi ssenarilər
python tests/bench.py --zero 12            # yalnız anomaliyasız ssenarilər
```

Kor test belə qurulur:
- A binasının "təmiz" versiyası yaradılır: baza model + normal günlərin real qalıqları, 7 günlük bloklarla, günlər arası asılılıq qorunur.
- Ona 8 tip anomaliya vurulur: münsiflərin 4 tipi iki dəfə tez-tez seçilir.
- Nəticə **rəsmi qaydalarla** qiymətləndirilir: dövr kəsişir, ≤2× uzundur, günün hissəsi düzdür, kVt·saat ±30%.

Nəticə (05.12.2026, 70 ssenari, 188 anomaliya):

| Tip | Say | Tapıldı | kVt·saat ±30% |
|---|---|---|---|
| Gecə kondisioneri | 29 | 100% | 100% |
| Periodik boyler/çaydan (hər 1/2/3 saat) | 39 | 95% | 90% |
| İzahsız artım (iş saatları) | 30 | 100% | 100% |
| Freon sızması (tədricən artan soyutma) | 34 | 88% | 79% |
| Fərdi qızdırıcılar | 16 | 100% | 94% |
| Axşam işıqları | 18 | 94% | 94% |
| Həftəsonu rejimi | 12 | 92% | 75% |
| Qısa sıçrayış | 10 | 90% | 90% |
| **Cəmi** | **188** | **95%** | **91%** |

Yanlış sətir ssenari başına orta 0,17 olub. 12 anomaliyasız ssenaridə bu rəqəm 0,08-dir.

**Məhdudiyyət:** test eyni binanın strukturunda və bizim qurduğumuz anomaliya formaları ilə aparılıb. Münsiflərin forması fərqli ola bilər. Tam 1 saatlıq dövriyyə saatlıq datada dövr kimi görünmür, "sutka boyu sabit əlavə yük" kimi görünür. Səbəb mətnində bu qeyd olunur.

## 📨 Telegram bildirişləri (`enerjigoz/notify.py`)

Xəbərdarlıq məsul şəxsin telefonuna gedir. Altında üç düymə olur: **✅ Səbəb tapıldı · ❓ Səbəb tapılmadı · ↩ Yanlış həyəcan**.
Cavablar `outputs/feedback.csv` jurnalına yazılır. Tədbir müddəti keçib israf davam edərsə, **⏫ eskalasiya** mesajı gedir.
Əlavə paket lazım deyil (standart `urllib`).

1. **Token.** @BotFather-dən alın. Kodda və ya çatda saxlamayın. `.env.example` faylını `.env` adı ilə kopyalayıb
   `ENERJIGOZ_TG_TOKEN=...` yazın, ya da tətbiqin sol panelində daxil edin (yalnız həmin sessiyada qalır). `.env` `.gitignore`-dadır.
2. **Abunə.** Telefonda botu açın (`assets/telegram_qr.png`), **/start** yazın. Tətbiqdə sol panel → 📨 Telegram → **🔄 Yenilə**.
   `/stop` abunəlikdən çıxarır.
3. **Göndərmə:**
   - "Canlı monitorinq": hər xəbərdarlıqda **📨 Telegram-a göndər** düyməsi var;
   - "Yeni xəbərdarlıqları avtomatik göndər" seçilsə, "Bu gün" sürgüsü irəli çəkiləndə yeni xəbərdarlıqlar və eskalasiyalar özü gedir;
   - "Rəsmi cədvəl": cədvəlin xülasəsi və ya hər sətir **mühəndis yoxlama siyahısı** ilə göndərilir.
4. Düymə cavablarını görmək üçün yenidən **🔄 Yenilə** basın.

**Diqqət:** eyni bot tokeni ilə iki proqram eyni vaxtda yeniləmə oxuya bilməz. Komanda yoldaşının köhnə prototipi işləyirsə,
onu bağlayın. Botda webhook qurulubsa, Telegram `getUpdates` sorğusunu rədd edir.

## 🔌 Elektrik itkiləri: "sutka boyu sabit yük"

Elektrik-mexanik mühəndisin siyahısından saatlıq kVt·saat datasında görünən hissə: yerə sızma cərəyanı, zəif torpaqlanma,
qoşulu qalan nasos/kompressor, motor dolaqlarının qızdırılması. Bunlar **gecə-gündüz eyni kVt** verir, havadan və insan sayından asılı deyil.
Belə sətir "bütün gün" kimi çıxır. "Ətraflı" vərəqində və Telegram mesajında **mühəndis yoxlaması** olur:
panel, УЗО/RCD, qoşulu avadanlıq, son həftədə qoşulan cihazlar.

Kor test: `python tests/bench.py --kinds sabit_yük --n 12`. Bu tip standart qarışığa daxil edilməyib ki, yuxarıdakı əsas rəqəmlər təkrarlana bilsin.
06.12.2026 ölçüsü (12 ssenari, +3–8 kVt, 7–30 gün): **tapıldı 83%, kVt·saat ±30% 75%, yanlış sətir 0**.
Tapılmayan 2 hal gecə hissəsi kimi işarələnib, çünki iş saatlarındakı küydə +4–5 kVt görünmür.

Gərginlik qeyri-stabilliyi, reaktiv enerji (cos φ), faza disbalansı, transformator və kabel qızması **kVt·saat sayğacında görünmür**.
Bunları görmək üçün 3 fazalı ağıllı sayğac lazımdır (V, I, cos φ, sızma cərəyanı). Bu, IoT mərhələsidir.

## 🏢 Bina modeli və avadanlıq iş saatları (`enerjigoz/building.py`)

Təşkilatçının məlumatı (07.12.2026): 18 600 m², **12 mərtəbə**, mərtəbələrin sahəsi eynidir (1 550 m²), hər mərtəbədə **55 otaq**
(cəmi 660 otaq, ≈28 m²). İş saatları B.e.–Cümə 08:00–18:00. Otaq sahəsi və avadanlıq iş saatları **simulyasiya** olunur:

- **Qrafiklər** ASHRAE 90.1 ofis qrafikləri məntiqi ilə qurulur, amma binanın öz datasından götürülür.
  - Datada 08:00-dan əvvəl əvvəlcədən işə salma yoxdur. 18:00–19:00-da yük insan sayı ilə birlikdə düşür. Gecə baza ≈40 kVt-dır.
  - Server 24/7 işləyir. Qazanxana nasosları isitmə mövsümündə işləyir. Çiller/VRF isti saatlarda işləyir.
  - İşıqlandırma və rozetkalar insan sayı ilə dəyişir, boş saatlarda ≈5–10% qalır.
- **Kalibrləmə:** qrafiklərin miqyası iki şərtə birlikdə uyğunlaşdırılır: normal saatlıq istehlak və alt-sayğacların illik payları.
  2025: saatlıq R² = 0.93; paylar ±3 bənd (çiller 32.6→29.4%, AHU 21.8→22.7%, qazanxana 14.3→14.8%, qızdırıcı/rozetka 12.5→13.2%,
  işıq/İT 10.3→10.9%, server 8.5→9.0%).
- **Nə verir:** hər tapıntı üçün ehtimal olunan avadanlıq qrupu və miqyas (mərtəbəyə kVt, otaq başına Vt).
  Fiziki ekvivalent də göstərilir: "≈30 fərdi qızdırıcı, otaqların ≈5%-i", "çiller eyni iş üçün +36% enerji".
  Bunlar Excel-in "Ətraflı" və "Bina və avadanlıq" vərəqlərində, Telegram mesajında və "Model" tabında görünür.
- `python run.py data.xlsx --equipment Avadanliqlar.xlsx --floors 12 --rooms 55`. Yeni avadanlıq faylı verilərsə, paylar ondan götürülür.

**Məhdudiyyət:** alt-sayğacların yalnız illik cəmi məlumdur. Saatlıq bölgü yoxlama istiqaməti verir, ölçmə deyil.

## 👥 "Binada az adam olur, amma istehlak azalmır"

Bu, texniki tapşırığın ilk cümləsidir. İş günlərində insan sayı il boyu medianın 95–105%-i aralığındadır,
ona görə "hər nəfər neçə kVt" əmsalı yalnız bu dar aralıqda müəyyən olunur. Adamın çox az olduğu saatlar modeli əyməsin deyə
baza model onlardan öyrənmir (`baseline.OCC_LOW_RATIO`). Belə tapıntı **LOW_OCC** səbəbi ilə çıxır:
"insan sayı normadan X% az, istehlak isə azalmayıb". Kor test: `python tests/bench.py --kinds az_adam`.
Düzəlişdən əvvəl 4 haldan 1-i, sonra 4/4 tapıldı. Əsas kor test dəyişmədi.

## 🧪 Stress testləri (07.12.2026)

Yeni dataset rəsmi Excel formatında qurulub `run.py` ilə tam işə salındı. Hər ssenaridə 2–6 anomaliya var.

| Ssenari | Nəticə |
|---|---|
| Fərqli il (2026), CSV formatı, 0.5× və 2× ölçülü bina, +3 °C iqlim, 1% boş dəyər və 2 itən gün | Hamısı işləyir. Tapılmayanlar yalnız <1 MVt·saatlıq kiçik freon halları oldu |
| Eyni dövrdə iki müstəqil problem (gecə + iş saatları) | İki ayrı sətir, ikisi də ±30% daxilində |
| 6 anomaliya | 6/6 |
| **Anomaliyasız data** | Əvvəl `run.py` çökürdü (boş Excel). Düzəldildi: "anomaliya yoxdur" hökmü, qənaət 0 |
| Səhər tezdən erkən start (05–07) və həftə sonu gündüz kondisioner | 8/8. Səhər tezdən halı üçün yeni səbəb: **EARLY_START** |
| Yarım il (yanvar–iyun) | Bir variantda sona yaxın, 8 gün aralıqla iki anomaliya bir sətirdə birləşdi (məhdudiyyət) |

**Kor test bu mühitdə (pandas 3.0, 07.12):** 70 ssenari, 194 anomaliya. Tapıldı **94%**, kVt·saat ±30% **90%**.
Yanlış sətir ssenari başına 0.09, anomaliyasız ssenarilərdə 0.42 (hamısı kiçik, "orta" etibarlılıq).
Son düzəliş: blokun içində ardıcıl ≥3 normal gün olarsa, blok bölünür (`findings.QUIET_SPLIT`).
Əvvəl iki ayrı problem bir sətirdə birləşə bilirdi. Rəsmi qaydaya görə bölünmüş sətirlər toplanır, birləşmiş sətir isə 2× qaydasını pozur.
Bu düzəliş tapılmanı 93%-dən 94%-ə, həcm dəqiqliyini 89%-dən 90%-ə qaldırdı.
05.12 nəticəsindən (95% / 91%) fərq ssenarilərin fərqli generasiyasındandır. **Slayd üçün rəqəmləri nümayiş noutbukunda yenidən ölçün.**

## ⚡ Nümayiş noutbuku: iki klik

| Fayl | Nə edir |
|---|---|
| `QURULUM.bat` | Python 3.10+ tapır, `.venv` yaradır, paketləri qurur (`wheels\` varsa internetsiz), oflayn ehtiyat paketi hazırlayır. Sonra testləri, `run.py`-ni (rəsmi cədvəl), tətbiqin yüklənməsini və Telegram botunu yoxlayır. Hesabat: `outputs\yoxlama_hesabati.txt` |
| `QURULUM.bat -Suretli` | Testləri ötürür (≈1 dəq) |
| `QURULUM.bat -KorTest` | Əlavə olaraq 30 ssenarili kor test. Slayd üçün rəqəmlər bu noutbukda ölçülür |
| `BASLAT.bat` | Tətbiqi açır (`streamlit run app.py`) |

## 🧾 Qənaət aktı (`enerjigoz/mv.py`) — "ölçülmüş qənaət"

Tapıntı bağlandıqdan sonra sistem israfın həqiqətən dayandığını ölçür (IPMVP Seçim C, bütöv bina sayğacı):
- bağlanandan sonrakı ≤30 gündə, həmin saatlarda və gün tipində, gündəlik artıq normal küy diapazonundadırsa akt **təsdiqlənir**;
- **qarşısı alınan enerji** = bağlanmadan əvvəlki gündəlik artıq × ölçülən gün − ölçmə dövründə qalan artıq.

Statuslar: ✅ təsdiqləndi · 🟡 qismən · ❌ təsdiqlənmədi · ⏳ gözlənilir (<5 gün) · 🔴 davam edir.
Akt "Rəsmi cədvəl" tabında, Excel-in "Qənaət aktları" vərəqində və Telegramda görünür.
Canlı rejimdə sürgü tapıntının bitməsindən 10 gün sonraya keçəndə akt avtomatik göndərilir.
2025: 5 tapıntının 5-i təsdiqləndi (bağlanandan sonra gündəlik artıq −4…+46 kVt·saat, küy ±88). Həftə sonu halı "davam edir".
Geriyə test qənaəti "əvvəldən işləsəydi nə qorunardı" sualına cavab verir. Akt isə "tədbirdən sonra israf dayandımı" sualına cavab verir:
Enerji Səmərəliliyi Fondunun "ölçülmüş azalma" tələbi məhz bunu soruşur.

Canlı monitorinqdə hər xəbərdarlığın altında **rəsmi cədvəldəki uyğun sətir** göstərilir.
İlk günün diaqnozu yekun səbəbdən fərqlidirsə, bu da qeyd olunur.

## 🎯 Məşq: gizli cavablı yeni datasetlər (`scripts/mesq.py`)

```bash
python scripts/mesq.py yarat --n 2                      # mesq/dataset_1.xlsx, _2.xlsx — təşkilatçının formatında, 0–5 anomaliya
python run.py mesq/dataset_1.xlsx --out mesq/netice_1     # komanda 11 dekabrdakı kimi işləyir
python scripts/mesq.py qiymetlendir 1                    # rəsmi qaydalarla bal: tapıldı, ±30%, artıq sətirlər
```
Cavab açarları `mesq/cavablar/` qovluğundadır və `.gitignore`-dadır. Məşqi aparan şəxs onları qiymətləndirmədən əvvəl açmamalıdır.
Sınaq (`--seed 4242`): 6/6 tapıldı, 6/6 ±30% daxilində, artıq sətir 0.

## 🗓️ Hakaton günü (11 dekabr)

1. Data verilən kimi: `python run.py yeni.xlsx` (≈35 san). `--fast` bayrağı ikinci keçidi ötürür (≈20 san).
2. `outputs/Tapintilar_cedveli.xlsx` faylını açın, "Hökm" və "Ətraflı" vərəqlərini yoxlayın. Etibarlılığı "orta" olan sətirlərin qrafikinə tətbiqdə baxın.
3. Slayd 1, 2 və 5-in rəqəmləri: cəmi kVt·saat, AZN, qənaət ("Qənaət (cəmi)" vərəqi).
4. Tətbiq: `streamlit run app.py`, sol paneldən yeni faylı yükləyin.

**İnternet olmasa:** əvvəlcədən `scripts/prepare_offline.ps1` (Windows) və ya `scripts/prepare_offline.sh` işə salınıb `wheels/` qovluğu hazırlanmalıdır. Sonra: `pip install --no-index --find-links wheels -r requirements.txt`.

## Nə edir

| Addım | Necə |
|---|---|
| 1. Normal istehlak | Hər rejim üçün (iş saatları / iş günü digər saatlar / qeyri-iş günü) dəyişmə nöqtəli reqressiya: saat sabiti + insan sayı + isitmə (T<Th) + soyutma (T>Tc). Model anomal günləri **özü** kənarlaşdırır, əl ilə etiket lazım deyil. A binasında iş saatları üçün CV(RMSE) 7,4%, NMBE 0,0%. Bu, normal sayılan günlərdə ölçülüb; ASHRAE Guideline 14 hədləri ≤30% və ±10%-dir. |
| 2. Detektor | Hər axşam günün artığı və z-balı hesablanır. Bir gün z≥4 və ya iki gün ardıcıl z≥2,5 olduqda xəbərdarlıq gedir. Detektor yalnız o günə qədərki datadan istifadə edir. |
| 3. Səbəb | Epizodun temperatur zonası (binanın öz balans nöqtələrinə görə), trendi (gündən-günə artırmı) və vaxtı (iş saatları / iş vaxtından kənar) kataloqdakı 6 "israf barmaq izi"nə uyğunlaşdırılır: fərdi qızdırıcılar, eyni vaxtda isitmə+soyutma, çiller pisləşməsi, setpoint, həddən artıq isitmə, gecə/həftə sonu rejimi. Diaqnoz epizod uzandıqca yenilənir (məsələn, çiller pisləşməsi ≈10 günlük trenddən sonra tanınır). |
| 4. Tədbir | Hər xəbərdarlıqda konkret tədbir, məsul şəxs, gündəlik itki (kVt·saat və AZN) və gələcəkdə təkrarlanmanın qarşısını alan qoruyucu göstərilir. **Eskalasiya:** tədbirdən 2 gün sonra israf davam edərsə, xəbərdarlıq avtomatik növbəti məsula (servis) ötürülür. |
| 5. Qənaət | 2025 üzrə geriyə test: sistem işləsəydi, xəbərdarlıq (və ya eskalasiya) + reaksiya müddətindən sonrakı israfın qarşısı alınardı. Üç ssenari var: konservativ, baza və yüksək. |

## İşə salma

```bash
pip install -r requirements.txt

# 1) Canlı nümayiş (brauzerdə açılır)
streamlit run app.py

# 2) Komanda sətri: bütün nəticələr outputs/ qovluğuna (~20 san)
python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx

# 3) Testlər: sintetik bina, dayanıqlıq və hakaton datası (11 test, ~1 dəq)
python -m unittest discover -s tests -v   # 16 test, ~3 dəq
```

**Başqa bina** tətbiqin sol panelindən yüklənir və ya `python run.py fayl.csv --building "B binası"` ilə işə salınır.
`.xlsx` və ya `.csv` fayl hakatonun Azərbaycan dilindəki başlıqları ilə və ya qısa adlarla ola bilər:

| Sütun | Format |
|---|---|
| `date` | YYYY-MM-DD və ya DD.MM.YYYY |
| `hour` | "08:00", "8:00" və ya 8 |
| `kwh` | saatlıq istehlak |
| `temp` | xarici temperatur |
| `occ` | binadakı insan sayı (istəyə bağlı) |
| `daytype` və ya `work` | "İş günü" / "Qeyri-iş günü", yaxud True/False |

Tətbiqi başqa nümunə faylla açmaq üçün: `ENERJIGOZ_DATA=fayl.csv streamlit run app.py`.

**Nümayiş faylı:** `data/demo_B_binasi.csv` sintetik "B binası"dır, tarixləri DD.MM.YYYY formatındadır. İçinə 3 məlum israf yerləşdirilib:

| Dövr | İsraf | Yerləşdirilən, kVt·saat | Sistemin ölçdüyü, kVt·saat |
|---|---|---|---|
| 03–14.02 | qızdırıcılar | 3 500 | 3 584 |
| 07–25.04 | isitmə+soyutma | 4 500 | 4 491 |
| 06–24.10 | gecə rejimi | 1 071 | 1 118 |

## A binası üzrə nəticə (`python run.py`)

| Dövr | Səbəb | Artıq, kVt·saat |
|---|---|---|
| 16.01–31.01 | Fərdi elektrik qızdırıcıları | 5 537 |
| 08.04–06.05 | Eyni vaxtda isitmə və soyutma | 13 001 |
| 23.06–16.07 | Çiller səmərəliliyinin pisləşməsi | 22 519 |
| 12.08–20.08, 25.08–26.09 | Soyutma setpointi aşağı | 23 520 |
| 04.11–28.11 | Həddən artıq isitmə | 9 763 |
| Hər qeyri-iş günü | Həftə sonu rejimi işləmir (+6,4 kVt, gecə fərqi 12 ayın hamısında müsbət) | ≈19 200/il |

Həftə sonu fərqi metoddan asılıdır: 5 fərqli hesablama 12–19 MVt·saat/il verir. Tapıntılar cədvəlində orta qiymət olaraq 15 500 götürülüb.

**Geriyə test (2025):** baza ssenaridə ≈76 600 kVt·saat/il, ≈9 570 AZN, ≈48 t CO₂. Bu, aşkar israfın ≈80%-idir. Konservativ ssenari 43 400, yüksək ssenari 83 100 kVt·saat/il verir.

Fərziyyələr:
- **Tarif:** 0,125 AZN/kVt·saat (Tarif Şurası, 29.12.2024, №19, qeyri-məişət "digər").
- **CO₂:** 0,63 kq/kVt·saat (Ember, 2024–2025).
- **Reaksiya müddəti:** "anomal gün" ilə sayılır.
- **Həftə sonu qənaəti:** ilk 8 qeyri-iş günündən sonra, yəni sistemin onu görə biləcəyi gündən sayılır.

**Kauzallıq yoxlaması:** baza model yalnız epizoddan əvvəlki datada öyrədildikdə də eyni artıq ölçülür. Bu, 23.06, 12.08, 25.08 və 12.11 kəsimlərində yoxlanıb: fərq −2,4%…+0,8%. Bax: `tests/`, `test_past_only_baseline_gives_same_excess`.

## Struktur

```
enerjigoz/data.py       oxuma və standart cədvəl (müxtəlif tarix/saat formatları)
enerjigoz/baseline.py   özünü-təmizləyən baza model + ASHRAE G14 metrikləri
enerjigoz/detect.py     gündəlik kauzal detektor, həftə sonu rejim müqayisəsi
enerjigoz/diagnose.py   israf barmaq izləri kataloqu (səbəb, tədbir, məsul, qoruyucu, eskalasiya)
enerjigoz/savings.py    geriyə test və ssenarilər
enerjigoz/pipeline.py   hamısını birləşdirir, xəbərdarlıq mətni
enerjigoz/findings.py   rəsmi tapıntılar cədvəli (+ mühəndis yoxlama siyahısı)
enerjigoz/export.py     Excel/CSV ixracı
enerjigoz/notify.py     Telegram: göndərmə, abunə, cavab jurnalı, eskalasiya
enerjigoz/building.py   bina (12 mərtəbə × 55 otaq) + avadanlıq iş saatları simulyasiyası
enerjigoz/mv.py         qənaət aktı: tədbirdən sonra ölçülmüş qənaət (IPMVP Seçim C)
scripts/mesq.py         məşq: gizli cavablı datasetlər + rəsmi qaydalarla qiymətləndirmə
QURULUM.bat / BASLAT.bat  nümayiş noutbukunda quraşdırma+yoxlama / tətbiqi açmaq
assets/telegram_qr.png  bota aparan QR (slayd üçün)
app.py                  Streamlit canlı nümayiş
run.py                  komanda sətri
tests/                  sintetik bina (məlum israflar), dayanıqlıq, hakaton datası
```

## Məhdudiyyətlər

- **Səbəb fərziyyədir:** sayğac datasından çıxarılır və yerində yoxlama ilə təsdiqlənməlidir. Alt-sayğaclar (çiller, AHU, qazanxana) qoşulsa, dəqiqlik artar.
- **Normal data tələbi:** baza model ən azı 2–3 aylıq "normal" data tələb edir. Yeni binada ilk həftələrdə xəbərdarlıqlar daha ehtiyatlıdır.
- **Model necə öyrədilir:** nümayişdə model 2025-in özündən öyrənilir (yuxarıdakı kauzallıq yoxlamasına bax). Canlı rejimdə əvvəlki ilin datası ilə öyrədilib hər ay yenilənir.
- **Qoruyucular** (mövsüm interloku, setpoint kilidi, təqvim sinxronu) BMS-ə yazma icazəsi tələb edir. Prototipdə onlar tövsiyə və qənaət ssenarisi kimi göstərilib, BMS-ə qoşulmayıb.
