# Növbəti tapşırıqlar (claude.ai auditi, 08.12.2026 06:15)

Qaydalar hər tapşırıqda: CLAUDE.md qaydaları; hər addımdan sonra `qizil_nusxe --muqayise` + `scripts/yoxla.py --tests` (0 xəta);
hər tapşırıq ayrıca commit; **hər tapşırıq bitəndə push** (ehtiyat) və mənə 3–5 sətirlik cədvəl hesabatı ver, sonra növbətisinə keç.
Qızıl nüsxəni dəyişən hər şeydə: əvvəl fərqi göstər, təsdiq gözlə.
Kontekst dolursa: bu faylda bitən tapşırığın qarşısına ✅ yaz, `/compact` et, davam et.

**İCRA SIRASI: T0 → T1 → T2 → T3 → T6 → T5 → T4.** (T6 "tətbiq və miqyas" meyarına — 20 bal — birbaşa işləyir, 3D düzəlişlərindən vacibdir.
T4 yalnız vaxt qalsa. Code freeze: 9 dekabr 22:00.)

---

## T0 — PUSH (ehtiyat)
P3 qəbul olundu, 1b-dəki dəyişiklik də. Hazırkı bütün commit-ləri push et.

## T1 — P12: "İş günü" (böyük İ) oxunmur · komanda qərarı: DÜZƏLT ✅
a) `ingest.py`: mətn müqayisəsi üçün bir normallaşdırma funksiyası yaz:
   `unicodedata` NFKD → birləşdirici işarələri (combining marks) at → `casefold` → boşluqları sıxışdır.
   Sütun adları və "iş günü / qeyri-iş / bayram" dəyərləri bu funksiyadan keçsin.
   Test: "İş günü", "İŞ GÜNÜ", "iş günü", " İş  günü " → hamısı iş günü.
b) Qoruyucu: iş günü sütunu yoxdursa və ya bütün saatlar eyni dəyərdədirsə (hamısı iş / hamısı qeyri-iş),
   təqvimdən çıxar (B.e.–Cümə iş günü), `logs/server.log`-a WARNING yaz və dashboard cavabına `data_warnings` sahəsi əlavə et.
   UI-da hero-nun altında sarı zolaq: "İş günü məlumatı datada tapılmadı — təqvimdən götürüldü".
   (Rəsmi bayramları hələ əlavə etmə — siyahını istifadəçi təsdiqləyəndən sonra.)
c) A-nın qızıl nüsxəsi FƏRQ YOX olmalıdır. B-nin qızıl nüsxəsini yenilə, amma ƏVVƏL göstər və DAYAN:
   B əvvəl/sonra — tapıntı sayı, israf kVt·s, %, ilk təhlil vaxtı. Təsdiqdən sonra yeni etalon kimi yaz.
d) Keş açarının dəyişdiyini yoxla (köhnə model_cache istifadə olunmamalıdır).
e) VEZIYYET.md: P12 → həll edildi; qərarlar bölməsinə sətir.

## T2 — DÜRÜSTLÜK: qənaət aktlarının statusu + təmiz demo bazası  (ən vacib məzmun məsələsi) ✅ (demo bazası hələ işlədilməyib — ən sonda)
Problem: M&V-də aktlar `intervention_date=null, actor=""` olduğu halda "təsdiqləndi" göstərir; İnsident-də isə hamısı "Açıq".
Hero "Qənaət sübut olundumu? 5/5 tədbir — tədbirdən sonra sayğacla ölçülüb" deyir. Münsif "hansı tədbir, kim gördü?" soruşsa, cavab yoxdur.
a) `mv_esco` statusunu ayır: **"normallaşdı"** (tədbir qeydi yoxdur, epizoddan sonra sayğac normala qayıdıb — tarixi data, IPMVP metodu)
   və **"təsdiqləndi"** (yalnız İnsident-də `intervention_date` + `actor` varsa, ölçmə həmin tarixdən).
   UI: "Normallaşdı (ölçülüb)" — boz-yaşıl pill; "Tədbirlə təsdiqləndi" — yaşıl pill.
   Hero KPI və loop-step 3 mətnləri buna uyğun (məs. "5/7 epizod normallaşdı · N tədbirlə təsdiq"). "Tədbir işlədimi?" qrafikində də.
   Qızıl nüsxədə yalnız status mətnləri dəyişməlidir, rəqəmlər yox — fərqi göstər, təsdiq gözlə.
b) `scripts/demo_hazirla.py` + `DEMO_HAZIRLA.bat`: `data/voltiz.db` → `data/_arxiv/voltiz_<tarix>.db`, təmiz baza, demo hekayəsi:
   №4 → fixed, 2025-07-17, actor "Soyutma servis podratçısı", qeyd "Kondensator təmizləndi, freon dolduruldu";
   №3 → fixed, 2025-05-06, actor "Baş energetik", qeyd "BMS-də isitmə/soyutma ölü zonası 2°C qoyuldu"; qalanları açıq.
   Audit jurnalında yalnız bu hadisələr. Testlər demo bazasına toxunmasın. CLAUDE.md-yə əmri əlavə et.

## T3 — UI düzəlişləri (brauzer auditi, 1568×717) ✅
1) `switchView`: bölmə dəyişəndə `window.scrollTo(0,0)`; yalnız konkret sətrə keçiddə (İş Sifarişinə Keç və s.) həmin sətrə sürüşdür.
   Rels tooltipi klikdən sonra gizlənsin (indi açıq qalıb məzmunu örtür).
2) İnsident: status seçimlərində ingilis mötərizələri yox ("Açıq", "Tədbir görüldü", ...); tarix GG.AA.İİİİ göstərilsin
   (API formatı dəyişməsin). Audit jurnalında hadisə növləri Azərbaycanca: incident_update → "Status dəyişdi", stress_test → "Canlı sınaq".
3) Rəsmi cədvəlin altında: "kVt·s rəsmi formata uyğun 10-a qədər yuvarlaqlaşdırılıb" (İş Masası ilə cədvəl arasındakı fərq — rəqəmlər API-dən).
4) Pareto mesajı həmişə ilk 3 problem: "Ən böyük 3 problem israfın N%-ni verir (≈ X AZN)".
5) "Tədbir işlədimi?" qrafikində hər sətrin sonunda iri mətn: "əvvəl → sonra kVt·s/gün · −N%" (bütün rəqəmlər API-dən).
6) Eyni kodlu təkrar tapıntılar (№5, №6): alt mətndə "təkrarlanıb".

## T4 — 3D əkiz Mərhələ A düzəlişləri (brauzer auditi) ✅
A) Təkər tələsi: canvas üstündə təkər səhifəni sürüşdürsün; zoom yalnız Ctrl+təkər; küncdə ipucu "Ctrl + təkər: yaxınlaşdır".
B) Vizual mesaj: 14:00-da yükün ≈82%-i damdakı çillerdədir, amma bütün mərtəbələr eyni rəngdə parlayır.
   (1) avadanlıq markerlərinin ölçüsü/parıltısı saatın yükünə mütənasib; (2) canvas yanında "İndi enerji haradadır" zolağı:
   Dam / Mərtəbələr / Zirzəmi / Server, % — rəqəmlər `/floor_load`-dan; (3) əfsanədə "mərtəbə yükü sahəyə görə bərabər bölünüb".
C) Tapıntı zolağı tapıntının öz rəqəmlərini göstərsin (+N kVt, gün sayı, kVt·s, AZN, "Nə etməli" bir sətir); vurğu #B8502F, yumşaq pulsasiya;
   gün tipi tapıntının dövründən avtomatik (noy–mar qış, iyn–sen yay); SIMUL_HC → chiller_vrf + boiler_pumps ikisi də, zolaqda
   "isitmə və soyutma eyni anda" (tapıntı→sistem xəritəsi siyahı).
D) Etiket toqquşması: şaquli sürüşdür; filtr/fokusda yalnız aid etiketlər.
E) Canvas hündürlüyü min(620px, 68vh).  F) Default rejim "Fasad"; fokusda "Daxili".
G) PCFSoftShadowMap → PCFShadowMap.  H) Daxili şkala #2E7D4F → #E3B341 → #B8502F.
+ `bina.json` ferziyyeler: ahu_vav qurğu sayına görə bölgü qaydası.  + `yoxla.py --temizle` (logs/ arxivləmə).

## T5 — P10 ✅
`requests`-i `requirements.txt`-ə əlavə et (artıq .venv-dədir, testlər üçün — icazə verilib), versiyanı .venv-dəki ilə sabitlə. P10-u bağla.

## T6 — NAZİRLİK PORTFEL PANELİ (xəritə + reytinq)  · əvvəl PLAN, təsdiq gözlə ✅
Məqsəd: Energetika Nazirliyi / EİS baxışı — "1 bina → 100 obyekt". Qanun 359-VIQ: ≥10 000 m² və ya ≥250 t n.e. obyektlər
məcburi enerji idarəetməsinə düşür; nazirliyin auditorları ildə bir hesabat görür. Panel: hansı obyektə ilk növbədə auditor göndərmək lazımdır.
QAYDALAR (pozma):
- **Rəqəm uydurma.** Portfeldəki hər obyektin nəticəsi Voltİz mühərrikinin REAL təhlilindən gəlir: A binasının datası əsasında
  sintetik variantlar yarat (sahə/mərtəbə miqyası, iqlim zonasına görə temperatur sürüşməsi, mövcud stresstest inyeksiyası ilə
  fərqli anomaliya tipləri və ya anomaliyasız "təmiz" obyektlər), sonra hər birini tam pipeline-dan keçir (ingest→baseline→forensics→mv).
  Nəticələr data/portfel/ altında keşlənir (gitignore), scripts/portfel_qur.py ilə BİR DƏFƏ əvvəlcədən hesablanır.
- **Real şirkət/zavod adı YOX.** Obyektlər anonimdir: "Obyekt-017 · Gəncə · inzibati bina · 12 400 m²". Yalnız real şəhər adları və koordinatları.
  A və B binaları real datasetlərdir — onlar xüsusi işarə ilə.
- Hər yerdə aydın nişan: "DEMO PORTFEL — sintetik obyektlər, hər biri Voltİz mühərriki ilə təhlil olunub".
- Sənaye obyektləri (zavod/fabrik): baza modeli istehsal həcmi tələb edir → xəritədə boz "qoşulmayıb — növbəti mərhələ (istehsal datası lazımdır)" kimi
  göstərilə bilər, nəticə uydurulmur.
- Oflayn: CDN/tile server yox. Azərbaycan sərhədi lokal GeoJSON (Natural Earth, public domain) static/vendor/geo/-də;
  xəritə Plotly ilə lon/lat oxlarında çəkilir. **Xəritə Azərbaycanın beynəlxalq tanınmış ərazisini tam göstərməlidir — Qarabağ və
  Naxçıvan daxil.** GeoJSON-u bu baxımdan yoxla və mənə göstər.
GÖRÜNÜŞ (yeni bölmə "Portfel", relsdə yeni ikon; mövcud id-lərə toxunma):
- Üstdə KPI: obyekt sayı · cəmi israf (MVt·s, AZN) · ölçülə bilən qənaət · BES sinfi paylanması (A–G).
- Xəritə: obyektlər nöqtə kimi; rəng = israf % (yaşıl→terra) və ya BES sinfi (seçim); ölçü = illik sərfiyyat; hover: ad, şəhər, tip, israf, sinif.
- Reytinq cədvəli: "Auditor üçün prioritet" (israf AZN × əminlik), filtr: şəhər, tip, sinif. Sətrə klik → həmin obyekt iş masasında açılır
  (A/B üçün real; sintetiklər üçün də, çünki təhlil keşdədir).
- "Portfeldə ən çox rast gələn problemlər" — kod üzrə say və AZN (codeLabel ilə), məs. "Həftəsonu rejimi: 23 obyekt, ≈ X AZN".
- Agro Invest üslubu: chip filtrlər, kartlar, sağda seçilmiş obyekt kartı.
MVP ölçüsü: 25–40 obyekt (precompute vaxtı ~5 san × N; noutbukda bir dəfə).
PLANDA VER: fayllar, sintetik variant metodikası (nə dəyişir, necə), precompute vaxtı, risk, vaxt təxmini. Təsdiq gözlə.


## T7 — Audit (Chrome, 08:00) düzəlişləri ✅ (1-ci bənd: qərar komandada)
1) Portfel əminliyi: formul A ilə eynidir → ⓘ izahı; 2) 61 = 51 + 7 + 2 + 1 dublikat (HESABAT); 3) "100 binaya tətbiq etsək" portfelin real orta israfı ilə;
4) portfel üfüqi overflow; 5) BES histoqramı; 6) xəritə etiketi + boş yer; 7) "≈ −100% (normal həddə)"; 8) 3D və portfel brauzerdə (headless Edge) yoxlandı.


## T8 — Audit 08:25 ✅
1) P13 dedup (eyni epizod → bir tapıntı, "əlaqəli səbəb"); 2) sintetik küy — A-nın qalıqlarından 7 günlük blok bootstrap, portfel yenidən hesablandı;
3) "100 binaya" — fərziyyə sahəsi (default 5%) + istinadlar API-dən; 4) xəritədə şəhər ətrafında deterministik səpələmə; 5) etiketlər (iş saatları xətası, CV ⓘ, avadanlıq bölgüsü R²).


## T9 — Yeni dataset dayanıqlığı və kor test ⛔ (2-ci bənddə DAYANDI)
1) Yeni dataset dayanıqlığı ✅ (8 variant, `tests/test_yeni_dataset.py`); 3) Rəsmi cədvəl testi + cli ≤60 san ✅;
2) Kor test ⛔ — Voltİz 61.3% tapma / 52.6% ±30% / 0.00 yanlış vs EnerjiGöz 94% / 90% / 0.10 → qayda üzrə dayandı, düzəliş edilmədi (komanda qərarı, P1).
 `DEMO_HAZIRLA.bat` işlət, server restart, mənə "Ctrl+F5 et" de. VEZIYYET.md-ni yenilə, push.

---

# claude.ai auditi 08.12.2026 14:20 — T10 → T11 → T12
Vəziyyət: T1–T9 ✅. Kor test: Voltİz 61.3% / 52.6% / 0.00 yanlış sətir; EnerjiGöz (main) 94% / 90% / 0.10. Komanda qərarı: P1 → **Variant C** (T11).
Code freeze: 9 dekabr 22:00. Final: 11 dekabr. **Avtopilot:** hər addımdan sonra `qizil_nusxe --muqayise` + `yoxla.py --tests` (0 xəta) →
ayrıca commit → push → burada ✅ → HESABAT-a cədvəl. Rəqəm dəyişirsə DAYAN (T11-də ayrıca icazə). Dayanma halları: icazəsiz rəqəm dəyişikliyi,
testi keçirmək üçün həddi yumşaltmaq, yeni paket, `.env` / `main` / `data/` orijinal datasetlər, eyni xəta 3 cəhddən sonra, T11 şərtləri ödənmir.

## T10 — Brauzer auditi düzəlişləri ✅
1) Pasport hüquqi istinadlar: (a) NK Qərar №168 (09.06.2026) = EEİS Əsasnaməsi — A–G başlığından çıxar; mənbə yoxdursa "Şərti A–G şkala (nümunəvi;
   rəsmi siniflər 'Binalar üçün minimum enerji effektivliyi Normaları'nda)"; (b) "EEF ≥20% kapital qrant" → "Enerji Effektivliyi Fondu (2024; idarəçi —
   Energetika Tənzimləmə Agentliyi): güzəştli kredit — 15 ilədək, illik 5%, 10 mln AZN-dək. Dünya Bankı Fondu Super ESCO kimi istifadəni təklif edib (iyun 2026)."; (c) "LBNL dünya medianı 4–9%" sil.
2) Forensika WEEKEND (№1): qeyri-iş günü gecə profili vs iş günü gecə profili (eyni insan sayı/temperatur zolağı) + fərq zolağı (+N kVt, API-dən). Digər kodlara toxunma.
3) Forensika: sol siyahının altındakı ~400px boşluq.
4) `?bolme=forensics&tapinti=N` Forensika-da həmin tapıntını açsın.
5) İnsident: "ENERJIGOZ_TG_TOKEN" UI-da görünməsin → "Telegram qoşulmayıb (administrator tokeni təyin etməlidir)"; offline-da Telegram düymələri deaktiv + tooltip.
6) İş Masası Gantt: "Dek" və "Yan 2026" toqquşması.
7) İş Masası "Saatlıq" (yalnız app.js): (a) defolt ən böyük tapıntının ilk 14 günü; rangeselector "1 həftə · 2 həftə · 1 ay · Bütün il";
   (b) əvvəl faktiki (qara 1.2px), sonra gözlənilən (#5F7A99 nöqtəli 1.6px); (c) faktiki > gözlənilən sahə terra 25% "Saatlıq israf";
   (d) № zolaqları; (e) "Bütün il"də gündəlik maks/min zərf, <31 gündə saatlıq.

## T11 — P1: EnerjiGöz mühərriki Voltİz-in içində (Variant C) ✅
1) `main`-dəki `enerjigoz/findings.py` + asılılıqları → `voltiz/engine_eg/` (kopya, başlıqda mənbə commit-i; main-ə toxunma). Yeni paket → DAYAN.
2) `voltiz/engine.py` adapter: `VOLTIZ_ENGINE=enerjigoz` (defolt) | `voltiz`. Sxemə çevirmə; yeni tiplər üçün codeLabel/codeShort, Forensika mətni, 3D xəritə.
   M&V aktları Voltİz baza modeli ilə həmin epizodlar üzərində.
3) Kor test `--engine enerjigoz`: tapma ≥92%, ±30% ≥88%, yanlış sətir ≤0.15 — ödənmirsə DAYAN.
4) A: 7 sətir, 93 964 kVt·s (±1%) — fərq >1% → DAYAN.
5) 3 və 4 ödənirsə A/B qızıl nüsxəsi yenilənir; HESABAT-a əvvəl/sonra; CLAUDE.md qayda 1; VEZIYYET P1 → həll edildi (Variant C).
6) Portfel yenidən; DEMO_HAZIRLA №3/№4 hekayəsi yeni nömrələrə.
7) T9 8 variant yeni mühərriklə; cli.py ≤60 san.
Ehtiyat: 9.12 14:00-a qədər şərtlər ödənməsə — `VOLTIZ_ENGINE=voltiz`, rəsmi cədvəl main-dən; VEZIYYET-ə yaz, DAYAN.

## T12 — Kor test kartı (yalnız T11 uğurlu olsa) ✅
Canlı Sınaq-da kart: tapma %, ±30% %, yanlış sətir/ssenari, anomaliyasız ssenarilərdə yanlış sətir, təsnifat %, zəif 0.5×/1×/2× — `data/kor_test.json`-dan;
fayl yoxdursa kart gizli. Alt mətn "70 təsadüfi ssenari, mühərrik cavabı bilmir". 61.3% UI-da göstərilməsin.

## SONDA
DEMO_HAZIRLA.bat → server restart → VEZIYYET + CLAUDE.md + HESABAT → push → YEKUN HESABAT (format promptdadır).

## T13 — Mentor tapşırığı (Nurlan müəllim, 08.12): "Ümumi simulyasiya + 3D-də nəticələr şəffaf" — T13-1..4 ✅ (364d8ff), T13-0 ✅ (eca151f), T13-5 ✅
Rəqəm icazəsi: dashboard/forensics/incidents/mv qızıl nüsxəsi FƏRQ YOX; yalnız twin-də yeni açar və `voxels[].anomaly_index` yeni metodla. 20:30 checkpoint, 22:00 code freeze.
- T13-0 Audit (09:30): P0 saatlıq uzlaşma Σ sim = baza + illik pay uyğunluğu; P1 WEEKEND bir ad bir rəqəm; "indi/canlı" auditi; M&V faktiki faiz. ✅ ("≤ sayğac × 1.05" A axşamlarında keçmir — qərar komandada)
- T13-1 Şəffaflıq qatı: anomaly_index sabitləri silinir → tapıntılardan sistem üzrə saatlıq israf → `compute_floor_load` qaydaları ilə node-lara → indeks = israf ÷ gözlənilən; invariant ±0.5%. Hər dəyərə mənşə (olculub | model | pay | ferziyye | norma). 3D klik → "Bu rəqəm necə alındı?" + `?bolme=forensics&tapinti=N`. Otaq səviyyəsi yox.
- T13-2 Canlı təkrar: `GET /replay?start&days≤31` (< 2 san), ▶/⏸, sürət, sürgü, pulsasiya, hadisə lenti, silinməz banner, Sensor planı kartı.
- T13-3 Tövsiyə kartı: `data/tovsiye/katalog.json` (şablon — mövcud mətnlər, menbe boş), qənaət M&V-dən, Telegram (token yoxdursa deaktiv).
- T13-4 Komanda faylları: `data/norma/cihaz_normalari.csv`, `data/norma/sensorlar.csv`, `data/kalibrasiya/ferziyye.json` — oxuyucu + validasiya; `docs/KOMANDA_FAYLLARI.md`.
- ✅ T13-5 (yalnız 1–4 bitibsə): what-if (setpoint +1 °C → model proqnozu ΔkVt·s, "ölçülməyib") + ASHRAE G14 kartı.
- Testlər: `tests/test_twin_seffaf.py`. HESABAT 7 bənd.

## T14 / T15 — 9.12 (claude.ai qərarları) · YENİ FUNKSİYA YOXDUR · 20:30 checkpoint, 22:00 code freeze
Qərarlar: forensika qızıl nüsxə dəyişikliyi (T13-0 WEEKEND) QƏBUL; düymə "▶ Saat-saat təkrar" QALIR; HESABAT-da T13-5 hash-i → ae370fe.
- ✅ T14-1 P15 (variant 3): "Σ ≤ sayğac × 1.05" yoxlaması silinir (baza modelinin meylini ölçür), "hər saat |Σsim − baza| ≤ 0.5%" qalır. Ölçü: tip gün × saat model meyli = baza ortası / sayğac ortası − 1 → HESABAT (ən böyük 5 saat + iş saatları ortası); "Bu rəqəm necə alındı?" panelində seçilmiş saat üçün "Model bu saatda sayğac ortasından X% yüksək/aşağıdır" (API, prov=model), |X| > 5% → kəhrəba nişan. VEZIYYET P15 → "qərar: göstərilir, düzəliş final sonrası".
- ✅ T14-2 P1 WEEKEND sübut mətni: engine_eg/detect.py:122 wd_night_kw filtrsizdir → adapterdə iki orta night_compare-in eyni seçimli ortaları ilə əvəz; "həftə-həftə cütlənmiş fərq" qalır. test_engine: yalnız WEEKEND sübutunda bu iki rəqəmə icazə; test: iki ortanın fərqi = qrafikdəki sadə fərq (±0.1).
- ✅ T14-3 P1 Təkrarda israfın saatlıq paylanması: hər tapıntının hər günündəki israf o günün tapıntı saatlarına max(faktiki − model, 0)-a mütənasib; çəkilər 0-dırsa bərabər. İnvariant 93 964.4. Əvvəl/sonra say HESABAT-a (hədd yox). UI: israf > ölçülən fərq → "epizod üzrə paylanma" qeydi.
- ✅ T14-4 P2 Hadisə lenti: "başladı"/"son gün" yalnız tapıntının start/end tarixi pəncərənin içindədirsə; əks halda "pəncərədə ilk görünmə"/"pəncərədə son görünmə".
- ✅ T14-5 P2 (vaxt qalsa): illik pay sapması — IPF/raking (saatlar → baza, sistemlər → illik pay), hər saat ≤ 0.5%, hər pay ≤ 0.5 p.b., ≤ 50 iterasiya; yığılmırsa DAYAN. twin qızıl nüsxəsi yenilənə bilər.
- ✅ T15-1 `scripts/final_mesq.py` + `FINAL_MESQ.bat`: kor_test generatoru ilə görünməmiş bina (yeni seed, 3–6 nasazlıq, 4 tip), keş sıfır, cli.py tam, mərhələ vaxtları, rəsmi cədvəl ↔ həqiqət (tapıldı / ±30% / yanlış sətir) → `exports/final_mesq/`; 3 seed → HESABAT.
- ✅ T15-2 P11 oflayn quraşdırma: `scripts/oflayn_paket.bat` (pip download, win_amd64, py3.12, yalnız binary → wheels/), `QURASDIRMA_OFLAYN.bat` (--no-index); wheels/ gitignore; sınaq təmiz .venv → server → /api/health.
- ✅ T15-3 yoxla --tests 0 xəta → DEMO_HAZIRLA → push → tag `final-0912` → HESABAT yekunu.

## T16 + F1 — claude.ai auditi (9.12 14:15) · aşkarlama mühərrikinə toxunma · ehtiyat: tag final-0912 · F3-ə keçmə
- ✅ T16-1 IPF geri alındı (revert dc39a51): yay 14:00-da server 4.69 kVt < gecə 03:00 9.73 kVt, işıq/İT 10.2, AHU 23.6 — fiziki cəhətdən mümkün deyil. Pay sapması (≈6.9 p.b.) "illik pay uyğunluğu"nda göstərilir.
- ✅ T16-2 Model meyli yalnız tapıntısız saatlarda (n < 10 → göstərmə); HESABAT əvvəl/sonra (ən böyük 5 saat).
- ✅ T16-3 What-if mətni: "setpoint" → "balans nöqtəsi (xarici temperatur)" + izah sətri; rəqəmlər dəyişmir.
- ✅ F1 Canlı sayğac axını: POST/GET /api/workspaces/{id}/live (SQLite live cədvəli), onlayn CUSUM (σ təmiz qalıq std, k 0.5σ, h 5σ), xəbərdarlıq → İnsident → Telegram; simulyator scripts/canli_sayqac.py + CANLI_SAYQAC.bat; UI (İş Masası, "CANLI" nişanı, 72 saat qrafik, lent); tests/test_live.py; HESABAT: gecikmə 3 növ, yanlış xəbərdarlıq.

## T17 + F3-mini — G1–G6 komanda faylları (9.12) · mühərrikə toxunma · qızıl nüsxə FƏRQ YOX · kor test dəyişməz
- ✅ T17-1 Yükləyicilər + sxem yoxlaması; boş norma_deyeri → "norma tapılmadı" (0 yox).
- ✅ T17-2 "Norma ilə müqayisə" paneli: çiller 21.0 ↔ 14/31; AHU+nasoslar 23.3 ↔ 30/60; orta_vt_m2 yalnız mətn.
- ✅ T17-3 Tövsiyə kartı katalog.json-dan (15 kod): kimə + nə vaxt + ilk addım, "ətraflı"; fərqlər HESABAT-da.
- ✅ T17-4 "Bunu birbaşa ölçən sensor" (1–2 sətir, ≈ X AZN / mövcud BMS nöqtəsi).
- ✅ T17-5 What-if slayderi (hədlər ferziyye.json), "termostat 1 °C ≈ balans nöqtəsi 1 °C" mətni.
- ✅ F3-mini HEATER kartında qaz müqayisəsi (VOLTIZ_QAZ), X=1000 → 89.2/125.0 AZN.
- ✅ CO₂ → 0.384: T18 P18-də tətbiq olundu (aşağıya bax).


## T17-0 + T18 — claude.ai (9.12) · mühərrikə və h = 5σ-ya toxunma · kor test və rəsmi rəqəmlər dəyişməz · F2-yə keçmə
- ✅ T17-0a Canlı insidentlər (№ ≥ 1001) heç bir sayğaca/M&V-yə düşmür (`interventions_map` filtri); test: 3 insident → rəsmi say 7.
- ✅ T17-0b `canli_sayqac.py --bina`: ilk 14 günlük tapıntısız pəncərə avtomatik (xroniki tapıntı nəzərə alınmır), tapılmazsa aydın xəta; `--pencere` əl ilə.
- ✅ T17-0c Xəbərdarlıq saatı şənbə/bazar/bayram → növ WEEKEND (gecə olsa belə); test.
- ✅ T17-0d DEMO_HAZIRLA sonda "canlı insident: 0".
- ✅ T18 P18 CO₂ 0.384 (IFI v3.2) `voltiz/config.py`; golden diff skripti `scripts/qizil_diff.py` — dəyişən yalnız 16 CO₂ sahəsi (nisbət 0.6076); test.
- ✅ T18 P19 katalog binadan asılı deyil (pay %, 12 mərtəbə, 660 otaq, 2–6 əməkdaş → ümumi söz); test (B kartında 660/12 mərtəbə yox).
- ✅ T18 Konsol: məsul + yoxlama siyahısı katalogdan, yalnız göstərmə qatı (insident datası və golden dəyişməyib).
