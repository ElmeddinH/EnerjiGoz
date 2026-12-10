Voltİz audit modulu (əvvəlki işçi adı: EnerjiGöz)

Təhvil cədvəli: netice\Tapintilar_cedveli_KhanVision.xlsx = `python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx --table outputs/Tapintilar_cedveli.xlsx` çıxışı, 1 dəyişikliklə: 28.05 bayram sətri (80 kVt·s, müstəqil yoxlamada təsdiqlənmədi) çıxarılıb, Voltİz TESLIM v3-dən 25.09–22.10 gecə sətri (1 470) əlavə olunub.

# ⚡ EnerjiGöz — israfı tap, səbəbini de, qarşısını al

**ENERGY AI HACKATHON** üçün prototip. Binanın artıq mövcud olan saatlıq sayğac datasından, xarici temperaturdan
və binadakı insan sayından (turniket) istifadə edir. Yeni sensor tələb etmir.

```
sayğac + hava + turniket ──► baza model ("normal" nə qədərdir?) ──► gündəlik israf detektoru
     ──► "israf barmaq izi" (səbəb + tədbir + məsul) ──► operatora xəbərdarlıq + eskalasiya ──► qənaətin ölçülməsi
```

## Nə edir

| Addım | Necə |
|---|---|
| 1. Normal istehlak | Hər rejim üçün (iş saatları / iş günü digər saatlar / qeyri-iş günü) dəyişmə nöqtəli reqressiya: saat sabiti + insan sayı + isitmə (T<Th) + soyutma (T>Tc). Model anomal günləri **özü** kənarlaşdırır, əl ilə etiket lazım deyil. A binasında iş saatları üçün CV(RMSE) 7,4%, NMBE 0,0% (normal sayılan günlərdə). Daha sərt yoxlama — hər ay növbə ilə kənara qoyulub, model həmin ayı görmədən proqnozlaşdırır: 7,5%, NMBE 0,3%. İsraf günləri də daxil olmaqla bütün günlərdə 16,6% (fərq məhz aşkarlanan israfdır). ASHRAE Guideline 14 hədləri ≤30% və ±10%-dir. Tətbiqin «Texniki məlumat» bölməsində hər fayl üçün hesablanır (`enerjigoz/validate.py`). |
| 2. Detektor | Hər axşam günün artığı və z-balı hesablanır. Bir gün z≥4 və ya iki gün ardıcıl z≥2,5 olduqda xəbərdarlıq gedir. Xəbərdarlıq hər gün yalnız o günə qədərki günlərə baxır. Normal model faylın normal günlərindən öyrənilir; yalnız keçmiş datada öyrədilən model də eyni artığı verir (aşağıda «Kauzallıq yoxlaması»). |
| 3. Səbəb | Epizodun temperatur zonası (binanın öz balans nöqtələrinə görə), trendi (gündən-günə artırmı) və vaxtı (iş saatları / iş vaxtından kənar) kataloqdakı 6 "israf barmaq izi"nə uyğunlaşdırılır: fərdi qızdırıcılar, eyni vaxtda isitmə+soyutma, çiller pisləşməsi, setpoint, həddən artıq isitmə, gecə/həftə sonu rejimi. Diaqnoz epizod uzandıqca yenilənir (məsələn, çiller pisləşməsi ≈10 günlük trenddən sonra tanınır). Qızdırıcı diaqnozunda səhər piki saatlıq profildən ölçülür və mesaja yalnız təsdiqlənəndə yazılır; pik yoxdursa, mesaj bunu açıq deyir. |
| 4. Tədbir | Hər xəbərdarlıqda konkret tədbir, məsul şəxs, gündəlik itki (kVt·saat və AZN) və gələcəkdə təkrarlanmanın qarşısını alan qoruyucu göstərilir. **Eskalasiya:** tədbirdən 2 gün sonra israf davam edərsə, xəbərdarlıq avtomatik növbəti məsula (servis) ötürülür. Tətbiqdə operator "Qəbul et" (iş sifarişi nömrəsi ilə) və ya "Yanlış siqnal" seçir; qərar `outputs/operator_log.csv` jurnalına yazılır. |
| 4a. Mühəndis yoxlaması | Səbəb kataloqa uyğun gəlmirsə (məsələn, iş saatlarındakı artıq yük gecə də eyni qalır, yəni bu, HVAC və ya insanlarla bağlı deyil), sistem yanlış səbəb uydurmur. Əvəzinə israfın formasına görə mühəndisə **yoxlama siyahısı** verir: daimi "gizli" yük (yerə sızma, torpaqlanma, qoşulu qalan işləməyən avadanlıq), elektrik təsərrüfatı (calaqların qızması, kabel kəsiyi, transformator, gərginlik və cos φ), HVAC və ya qəfil yeni yük. |
| 4b. Gecə baza yükü | İş günü gecələri (00–05, binada demək olar heç kim yoxdur) yükün 28 günlük ortası öz keçmişi ilə müqayisə olunur. 14 gün ardıcıl artım varsa (sızma, daimi qoşulmuş yeni avadanlıq, mühərrik qızdırıcıları), mühəndis yoxlaması tələb olunur. Yalnız əvvəlki data istifadə olunur. Sintetik binada gecə yükünün ≈12%-dən böyük artımını tapır, A və B binalarında yanlış həyəcan vermir. |
| 2a. Cədvəl yoxlaması | Hər gün təkrarlanan israfı gündəlik detektor görmür, çünki o "normal" günün özündədir. `audit.py` binanın gündəlik ritmini insanlarla müqayisə edir: iş günü səhər/axşam saatlarında yükün gündüz yükünə nisbəti (soyuq və isti günlər müqayisə olunsun deyə), binanın həmin saatları düzgün işlətdiyi "sübut həftələri", şənbə/bazar 08–18 yükü bayram günləri ilə müqayisədə, bayramda BMS-in səhər işə düşməsi və gecə baza yükünün pilləli artımı (sabit-orta seqmentlərə optimal bölmə). Hər tapıntı rəsmi günün hissəsi, kVt·saat və rəqəmli sübutla cədvələ düşür. |
| 5. Qənaət | 2025 üzrə geriyə test: sistem işləsəydi, xəbərdarlıq (və ya eskalasiya) + reaksiya müddətindən sonrakı israfın qarşısı alınardı. Üç ssenari var: konservativ, baza və yüksək. |

## İşə salma

```bash
pip install -r requirements.txt

# 1) Canlı nümayiş (brauzerdə açılır)
streamlit run app.py

# 2) Komanda sətri: bütün nəticələr outputs/ qovluğuna (~30 san)
python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx

# 2a) Tapıntılar cədvəli rəsmi formatda (№, tarixlər, günün hissəsi, kVt·saat, səbəb, sübut; ≤25 sətir)
python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx --table outputs/Tapintilar_cedveli.xlsx

# 3) Testlər: sintetik bina, dayanıqlıq, hakaton datası, köməkçi (181 test, ~8 dəq, internet tələb etmir)
python -m unittest discover -s tests -v
```

**Başqa bina** tətbiqin sol panelindən yüklənir və ya `python run.py fayl.csv --building "B binası"` ilə işə salınır.
Fayl hakatonun formatında olmaya da bilər, oxucu aşağıdakıları özü tanıyır:

| Nə | Necə |
|---|---|
| Sütun adları | Azərbaycanca, ingiliscə və ya qısa: `date`, `hour`/`h`, `kwh`, `temp`, `occ`, `daytype`/`work`, yaxud tək `timestamp` sütunu |
| Başlıq sətri | ilk 40 sətirin istənilən yerində; Excel-də istənilən vərəqdə |
| CSV | ayırıcı `,` `;` Tab və ya `\|`; UTF-8, Windows-1254 və ya Windows-1251 |
| Rəqəmlər | `47,81` (vergüllü), `1 234,5`, `1,234.5` |
| Tarix / saat | `2025-01-31`, `31.01.2025`, Excel tarixi; `08:00`, `8`, `08:00-08:59`; saat 1–24 kimi verilibsə 0–23-ə çevrilir |
| Saatdan qısa data | 15/30 dəqiqəlik oxunuşlar saatlığa cəmlənir |
| İş saatları | faylda `İş / qeyri-iş saatı` sütunu varsa, ondan götürülür (məs. 09:00–18:00); yoxdursa 08:00–18:00 |
| Gün növü sütunu yoxdur | bazar ertəsi–cümə iş günü sayılır; işçi sayı sütunu varsa, binada demək olar heç kim olmayan həftəiçi günlər bayram sayılır |
| İşçi sayı sütunu yoxdur | model onsuz qurulur (dəqiqlik bir qədər aşağı ola bilər) |
| Boş / oxunmayan xanalar, natamam günlər | atılır (22 saatdan az olan gün analizə girmir) |
| Yığılmış (kumulyativ) sayğac göstəricisi | avtomatik tanınır və saatlıq istehlaka çevrilir |
| Temperatur °F və ya Kelvin ilə | avtomatik °C-yə çevrilir; mümkün olmayan dəyərlərdə aydın xəta verilir |
| Mənfi kVt·saat, 60 gündən az data | mənfi dəyər boş sayılır; qısa datada illik qənaət göstərilmir |
| Günün hissəsi (tapıntılar cədvəli) | iş vaxtından kənar israf saatlıq profilə görə rəsmi hissələrə bölünür: gecə 23–05, səhər tezdən 05–08, axşam 18–23, bütün gün, qeyri-iş günü |

Oxucunun etdiyi hər fərziyyə tətbiqin sol panelində və komanda sətrində **qeyd kimi göstərilir**. Fayl oxunmursa
(məsələn, temperatur sütunu yoxdur və ya 14 tam gündən az data var), proqram nəyin çatışmadığını yazır.
Aşkarlanan israf istehlakın yarısından çox çıxarsa, proqram bunun ehtimal ki, data səhvi (vahid, sütun, tarix) olduğunu bildirir.
Model yalnız verilən faylın özündən öyrəndiyi üçün internet tələb olunmur.

Tətbiqi başqa nümunə faylla açmaq üçün: `ENERJIGOZ_DATA=fayl.csv streamlit run app.py`.

## Tətbiqdə nələri süzmək olar

- **Ümumi vəziyyət:** qrafiklərin dövrünü «7 / 14 / 30 / 90 gün / Bütün il» düymələri ilə və ya yanındakı «Tarix aralığı» sahəsində istənilən iki tarixlə seçin.
- **Xəbərdarlıqlar:** bütün xəbərdarlıqlar (kiçik hallar da) siyahıdadır; yuxarıda ciddiliyə görə say var. Siyahını **kateqoriyaya (ciddilik), aya və səbəbə** görə süzmək olar
  (bir neçə seçim mümkündür, süzgəclər birlikdə «və» kimi işləyir; boş buraxılan süzgəc heç nəyi gizlətmir), üstəgəl «Hamısı / yalnız açıq / yalnız bağlanmış».

## Telefona mesaj (Telegram, istəyə bağlı)

Xəbərdarlıq operatorun telefonuna Telegram botu ilə gedir. Əlavə paket lazım deyil, amma internet lazımdır.
İnternet yoxdursa, analiz yenə işləyir, mesajlar `outputs/alerts.txt`-də qalır.

1. Telegram-da **@BotFather**-ə yazın: `/newbot` → bota ad verin → **token** alın.
2. Mesaj alacaq hər administrator telefonundan bota `/start` yazır.
3. Onların **chat ID**-lərini tapın: `python -m enerjigoz.notify TOKEN` (və ya tətbiqdə "Chat ID tap" düyməsi).
   `TELEGRAM_CHAT_ID` administrator siyahısıdır, bir neçə ID vergüllə yazılır: `111,222`.
   Mesajlar **yalnız** bu ID-lərə gedir; bota `/start` yazan başqa adam heç bir bina məlumatı almır, ona yalnız öz ID-si deyilir.
4. Göndərin:
   - **Tətbiqdə:** sol paneldə "📨 Telegram" bölməsinə token və chat ID yazın → "Test mesajı" → hər xəbərdarlığın altındakı "📨 Telegram-a göndər".
   - **Komanda sətrində:** `TELEGRAM_BOT_TOKEN` və `TELEGRAM_CHAT_ID` mühit dəyişənlərini qoyun, sonra
     `python run.py fayl.xlsx --telegram new` (yalnız datanın son günü yaranan xəbərdarlıqlar; hər axşam planlaşdırıcı ilə işə salmaq üçün)
     və ya `--telegram all` (bütün xəbərdarlıqlar, nümayiş üçün).

Token və chat ID kodda (`enerjigoz/keys.py`) saxlanılır, ayarlardan «Yadda saxla» ilə dəyişdirilir (aşağıda «Açarlar kodun içindədir»). Token xəta mesajlarında və ekranda göstərilmir.

Pilotdan sonra rəsmi kanal kimi qurumun öz e-poçtu və ya elektron sənəd dövriyyəsi qoşula bilər: göndərici ayrıca moduldur (`notify.py`).

### Daimi bot: vəziyyəti soruşmaq və avtomatik xəbərdarlıq

```bash
python -m enerjigoz.bot data/fayl.xlsx --building "A binası"
```

- Administrator bota yazır: `/status` (bu gün, açıq israflar, ilin əvvəlindən israf, gecə yükü), `/alerts` (son xəbərdarlıqlar), `/id`.
- Bot data faylını izləyir. Fayl yeniləndikdə (sayğac sistemi faylı üzərinə yazanda və ya operator yeni faylı eyni yerə qoyanda) analizi yenidən aparır və **yalnız yeni** xəbərdarlıqları administratorlara özü göndərir. Heç kim aktiv olmasa da işləyir.
- İlk işə salınmada keçmiş xəbərdarlıqlar göndərilmir (`--send-existing` ilə göndərilir). Göndərilənlər `outputs/bot_state.json`-da saxlanılır, bot yenidən başlasa təkrar göndərmir.
- Bot işlədiyi kompüter açıq qalmalıdır. Real binada bu, sayğac datasının toplandığı server və ya binanın daimi işləyən kompüteridir.

**Nümayiş faylı:** `data/demo_B_binasi.csv` sintetik "B binası"dır, tarixləri DD.MM.YYYY formatındadır. İçinə 3 məlum israf yerləşdirilib:

| Dövr | İsraf | Yerləşdirilən, kVt·saat | Sistemin ölçdüyü, kVt·saat |
|---|---|---|---|
| 03–14.02 | qızdırıcılar | 3 500 | 3 584 |
| 07–25.04 | isitmə+soyutma | 4 500 | 4 491 |
| 06–24.10 | gecə rejimi | 1 071 | 1 118 |

## Köməkçiyə sual verin (süni intellekt, istəyə bağlı)

Köməkçi hər səhifədə **sağ aşağıdakı yuvarlaq düymədir**; basanda orta ölçülü söhbət pəncərəsi açılır (yenidən basanda və ya ✕ ilə bağlanır; söhbət səhifələr arasında saxlanılır). İstifadəçi adi dillə soruşur: «Aprel ayında nə baş verib?»,
«16.01.2025 tarixində niyə xəbərdarlıq gəlib?», «Ən böyük itki hansıdır?», «Nə qədər pul itirmişik?».

- **Rəqəmləri uydurmur.** Köməkçi (Google Gemini) faktları yalnız sistemin öz hesablama funksiyalarından alır
  (`enerjigoz/query.py`: ümumi vəziyyət, tarix aralığı, gün, ay, epizod, qənaət, model). Cavabdakı hər rəqəm bu
  nəticələrlə avtomatik yoxlanılır; təsdiqlənməyən rəqəm olarsa, cavab sistemin öz hesablamasından verilir.
- **İnternetsiz də işləyir.** Açar yoxdursa, internet kəsilibsə və ya pulsuz limit dolubsa, köməkçi sadə suallara
  (tarix, ay, ən böyük itki, qənaət, həftə sonu, pul) sistemin öz hazırladığı cavabı verir.
- **Qoşulma:** açarı pulsuz əldə edin — [aistudio.google.com](https://aistudio.google.com) → «Get API key». Sonra
  tətbiqdə «⚙️ Administrator ayarları → 🤖 Süni intellekt köməkçisi» bölməsinə yazın (açar `keys.py`-a yazılır) və ya mühit dəyişəni qoyun:
  `GEMINI_API_KEY=...` (istəyə görə `GEMINI_MODEL=...`; boşdursa, pulsuz limiti ən böyük olan Flash-Lite modeli seçilir).
- **Model seçimi:** eyni bölmədə «📋 Modellərin siyahısını göstər» düyməsi açarla istifadə oluna bilən Gemini modellərini gətirir (yalnız siyahı, sual göndərilmir);
  siyahıdan istədiyinizi əllə seçin. Seçilməyibsə, «🤖 Avtomatik seçim» pulsuz limiti ən böyük olan modeli götürür.
- **Məxfilik:** Google-a yalnız sual və sistemin hesabladığı gündəlik/epizod yekunları göndərilir; saatlıq xam data
  və şəxsi məlumat göndərilmir. Açar ekranda göstərilmir; kodda `enerjigoz/keys.py`-dadır (bax «Açarlar kodun içindədir»). Dövlət qurumunda istehsal rejimində
  ödənişli (məlumatla öyrətmə olmayan) rejim və ya qurumun öz serverində açıq model istifadə olunmalıdır.

## Açarlar kodun içindədir (`enerjigoz/keys.py`)

Gemini açarı, Telegram bot tokeni və chat ID **kodun özündə**, `enerjigoz/keys.py` faylında dayanır. Zip-i açan hər kəs
tətbiqi dərhal həmin açarlarla işlədir, heç nə yazmaq lazım deyil. Ayrıca qovluq və ya kompüter faylı yoxdur.

- **Dəyişmək:** sol paneldə «⚙️ Administrator ayarları» → «📨 Telegram» və ya «🤖 Süni intellekt köməkçisi». Sahəyə yeni dəyəri yazıb
  **«💾 Yadda saxla»** düyməsinə basın: `keys.py` faylı yenilənir və sahə təmizlənir. **«🗑 Koddan sil»** dəyəri boşaldır.
  Sahə heç vaxt doldurulmuş göstərilmir; yalnız «✅ kodda yazılıb (…son 4 simvol)» yazısı çıxır. Faylı əl ilə də redaktə etmək olar.
- **Üstünlük sırası:** sahəyə yazılan dəyər → `keys.py` → sistem ayarı (mühit dəyişəni `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
  Telegram botu (`python -m enerjigoz.bot`) da eyni `keys.py` faylını oxuyur.
- **Açıq deyək:** `keys.py` adi mətndir və zip-ə düşür. Bu, yalnız **pulsuz** açarlar üçün münasibdir. Faylı açıq (public) GitHub-a
  qoymayın: Google və Telegram belə açarları avtomatik aşkarlayıb ləğv edə bilər. GitHub-a qoymazdan əvvəl açarları silin və ya
  `keys.py`-ı `.gitignore`-a əlavə edin.
- Açar jurnala yazılmır, xəta mətnlərinə düşmür, ekranda göstərilmir (`enerjigoz/secrets_store.py`, 10 test).
  Yazma atomikdir (yarımçıq fayl qalmır) və dəyər kod kimi icra edilmir, yalnız mətn kimi oxunur.

## A binası üzrə nəticə — hakatonun v3 datası (`python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx`)

Data: 8 760 saat, boş və təkrar saat yoxdur; 240 iş günü, 125 qeyri-iş günü (21 həftəiçi bayram 2025 təqviminə uyğundur);
cəmi 1 988 289,8 kVt·saat — avadanlıq faylının cəmi ilə eynidir. **Diqqət:** datanın başlığında 27 900 m², 2 400 işçi,
3–9 növbətçi yazılıb, texniki tapşırıqda isə 18 600 m², 1 600 işçi, 2–6 növbətçi. Analiz faylın öz saatlıq rəqəmlərinə
əsaslanır, bu ziddiyyət nəticəni dəyişmir, amma təqdimatda qeyd olunmalıdır.

**1. Hər gün təkrarlanan israf (cədvəl yoxlaması, `enerjigoz/audit.py`)** — gündəlik detektor bunu görmür, çünki
"normal" günün özündədir. Sübut binanın öz düzgün həftələridir: o həftələrdə HVAC həmin saatlarda sönük olub, iş saatları
isə adi keçib.

| Dövr | Günün hissəsi | Nə baş verir | Artıq, kVt·saat |
|---|---|---|---|
| 06.01–11.03, 17.03–04.09, 22.09–30.12 | səhər tezdən | HVAC 06:00-da işə düşür, binada 18–74 nəfər var (gündüz ≈1 700). 12–14.03 və 05–19.09 həftələrində 06–08 yük gecə səviyyəsində idi | 62 103 |
| 06.01–31.01, 13.02–11.07, 28.07–30.12 | axşam | HVAC 20:00-a qədər işləyir. 03–12.02 və 14–25.07 həftələrində 19:00-da yük gündüzün cəmi 8%-i idi (adi günlərdə 40%) | 56 244 |
| 04.01–28.12 (93 şənbə/bazar) | qeyri-iş günü | 08:00–18:00 blok: yük gecədən +10,9 kVt, iş gününə düşən bayramlarda isə −3,7 kVt (fərq +12 kVt, 12 ayın hamısında) | 11 152 |
| 10.03, 28.05, 26.06, 11.11 | qeyri-iş günü | bayram günü BMS səhər 06–10 işə düşüb (binada ≤8 nəfər) | 513 |
| 24.06–10.07, 14–20.09, 11–21.11, 14–31.12 | bütün gün | gecə baza yükü +9…+12 kVt pillə ilə artıb, sonra qayıdıb | 12 568 |

**2. Epizodlar (gündəlik detektor):** soyutma setpointi 11–13.06, 24.06–04.07, 17–28.07, 05–13.08, 19–28.08;
eyni vaxtda isitmə+soyutma 12–17.09, 24.09–09.10, 15–30.10; qızdırıcılar 26.02–03.03; həddən artıq isitmə 27.03–03.04, 16–18.12.
Cədvəl yoxlamasının artıq izah etdiyi 15 gecə/həftə sonu epizodu və yalnız tədbir günündən (şənbə, 677 nəfər) ibarət 1 epizod
ayrıca sayılmır — heç bir kVt·saat iki dəfə sayılmır.

**Tapıntılar cədvəli:** `outputs/Tapintilar_cedveli.xlsx`, 25 sətir (≈180 000 kVt·saat, illik istehlakın ≈9%-i).
Limitdən çox sətir olduqda əvvəl cədvəl yoxlamasının tapıntıları, sonra ən böyük kVt·saat saxlanılır.

**Geriyə test (2025):** baza ssenari ≈162 300 kVt·saat, ≈20 290 AZN, ≈102 t CO₂; konservativ 90 800, yüksək 196 200 kVt·saat.
Cədvəl düzəlişi ilk tapıntıdan ≈2 həftə sonra tətbiq olunmuş sayılır (sonrakı dövrlərdə təkrarlanmır).

Fərziyyələr:
- **Tarif:** 0,125 AZN/kVt·saat (Tarif Şurası, 29.12.2024, №19, qeyri-məişət "digər").
- **CO₂:** 0,63 kq/kVt·saat (Ember, 2024–2025).
- **Reaksiya müddəti:** "anomal gün" ilə sayılır.

Əvvəlki v2 datası (`data/Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx`) da qalır: orada cədvəl yoxlaması heç nə tapmır və
əvvəlki nəticələr dəyişməyib (testlərdə yoxlanır).

**Kauzallıq yoxlaması:** baza model yalnız epizoddan əvvəlki datada öyrədildikdə də eyni artıq ölçülür. Bu, 23.06, 12.08, 25.08 və 12.11 kəsimlərində yoxlanıb: fərq −2,4%…+0,8%. Bax: `tests/`, `test_past_only_baseline_gives_same_excess`.

## Xarici real bina ilə yoxlama (LBNL Building 59)

Proqram hakaton datasından kənarda da yoxlanıb: ABŞ-dakı real ofis binası, açıq data
([Zenodo 5951008](https://zenodo.org/records/5951008), CC0). Sayğacın 15 dəqiqəlik kVt oxunuşları saatlığa çevrilib,
xarici temperatur əlavə olunub; insan sayı və gün növü verilməyib.

| İl | Oxundu | Model, CV(RMSE) iş saatları | Əhəmiyyətli epizod | Qeyd |
|---|---|---|---|---|
| 2019 | 8 014 saat (11 natamam gün atıldı) | 15,1% | 21 | yük il ərzində ≈74 → 49 kVt düşüb |
| 2020 | 8 784 saat | 9,6% | 15 | pandemiya ili, iş rejimi kəskin dəyişib |

Bu yoxlama zəif bir yeri üzə çıxardı və o düzəldildi. Bina il ərzində istehlakını kəskin dəyişəndə modelin özünü
təmizləməsi demək olar bütün günləri "anormal" sayırdı (2019-da iş günlərinin 94%-i). 2020-də qeyri-iş günü modeli
sıfıra çökürdü və hər həftə sonu saxta xəbərdarlıq verirdi (40 epizod). İndi belə halda model ən çox yarım günü atır,
proqram da "istehlak il ərzində kəskin dəyişib, xəbərdarlıqları ehtiyatla qiymətləndirin" qeydini göstərir. Hakaton
datasında bu qoruyucu işə düşmür və nəticələr dəyişməyib. Bu datada israf etiketləri olmadığı üçün tapılan epizodların
həqiqi israf olub-olmadığı yoxlanmayıb; yoxlama proqramın başqa formatda və başqa binada çökmədən işlədiyini göstərir.

## Struktur

```
enerjigoz/data.py       oxuma və standart cədvəl (müxtəlif tarix/saat formatları)
enerjigoz/baseline.py   özünü-təmizləyən baza model + ASHRAE G14 metrikləri
enerjigoz/detect.py     gündəlik kauzal detektor, həftə sonu rejim müqayisəsi
enerjigoz/audit.py      cədvəl yoxlaması: HVAC tez başlayır / gec bitir, həftə sonu bloku, bayram, baza yükü pilləsi
enerjigoz/diagnose.py   israf barmaq izləri kataloqu (səbəb, tədbir, məsul, qoruyucu, eskalasiya)
enerjigoz/savings.py    geriyə test və ssenarilər
enerjigoz/pipeline.py   hamısını birləşdirir, xəbərdarlıq mətni
enerjigoz/notify.py     Telegram göndəricisi (istəyə bağlı)
enerjigoz/bot.py        daimi Telegram botu: /status, /alerts, yeni israf olanda avtomatik mesaj
enerjigoz/table.py      tapıntılar cədvəli rəsmi formatda (günün hissəsi saatlıq profildən)
enerjigoz/validate.py   modelin dəqiqliyi: öyrənmə günləri, bütün günlər, ay-ay çarpaz yoxlama
enerjigoz/query.py      köməkçi üçün faktlar (yalnız sistemin öz hesablamaları)
enerjigoz/assistant.py  AI köməkçi: Gemini + rəqəm yoxlaması + internetsiz rejim
app.py                  Streamlit canlı nümayiş
run.py                  komanda sətri
tests/                  sintetik bina (məlum israflar), dayanıqlıq, hakaton datası
```

## Məhdudiyyətlər

- **Səbəb fərziyyədir:** sayğac datasından çıxarılır və yerində yoxlama ilə təsdiqlənməlidir. Alt-sayğaclar (çiller, AHU, qazanxana) qoşulsa, dəqiqlik artar.
- **Normal data tələbi:** baza model ən azı 2–3 aylıq "normal" data tələb edir. Yeni binada ilk həftələrdə xəbərdarlıqlar daha ehtiyatlıdır.
- **Rejim dəyişikliyi:** model bir dövr üçün bir "normal" öyrənir. Bina il ərzində istifadəsini kəskin dəyişibsə (pandemiya, icarəçi dəyişməsi, rekonstruksiya), proqram bunu qeyd edir, amma dəqiqlik aşağı düşür; modeli dəyişiklikdən sonrakı data ilə yenidən öyrətmək lazımdır.
- **Model necə öyrədilir:** nümayişdə model 2025-in özündən öyrənilir (yuxarıdakı kauzallıq yoxlamasına bax). Canlı rejimdə əvvəlki ilin datası ilə öyrədilib hər ay yenilənir.
- **AI köməkçi:** internet və Google Gemini açarı tələb edir; pulsuz rejimdə gündəlik sorğu limiti azdır (limit dolanda internetsiz cavablara keçir). Səbəb barədə cavablar da fərziyyədir.
- **Mesajların göndərilməsi:** Telegram göndəricisi var (yuxarıya bax), amma internet və bir dəfəlik bot qurulması tələb edir. E-poçt və SMS qoşulmayıb. Avtomatik göndərmə üçün bot (`python -m enerjigoz.bot`) daimi işləyən kompüterdə açıq qalmalıdır; prototipdə bot real Telegram hesabı ilə yox, avtomatik testlərlə yoxlanıb. Sayğac datasının fayla avtomatik yazılması binanın öz sisteminin işidir və prototipdə qurulmayıb.
- **Cədvəl yoxlaması** "sübut həftəsi" olmayan binada (HVAC heç vaxt düzgün işləməyibsə) yükü insan sayına mütənasib götürür; bu, daha az dəqiqdir. Bayram müqayisəsi üçün ildə ən azı 3 həftəiçi bayram lazımdır.
- **Mühəndis yoxlaması** yalnız harada axtarmağı göstərir; sızma, qızma və ya gərginlik problemini sayğac datası ilə təsdiqləmək mümkün deyil, yerində ölçmə lazımdır.
- **Qoruyucular** (mövsüm interloku, setpoint kilidi, təqvim sinxronu) BMS-ə yazma icazəsi tələb edir. Prototipdə onlar tövsiyə və qənaət ssenarisi kimi göstərilib, BMS-ə qoşulmayıb.
