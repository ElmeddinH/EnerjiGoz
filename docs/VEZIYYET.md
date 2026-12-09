# Voltİz — vəziyyət, tarixçə və bilinən problemlər

> Claude Code: sessiyanın əvvəlində bu faylı oxu. Problem düzələndə "Bilinən problemlər"də statusu yenilə; yeni qərar olanda "Qərarlar"a bir sətir əlavə et.
> Son yenilənmə: 09.12.2026

## 1. Tarixçə (qısa)
| Tarix | Harada | Nə edildi |
|---|---|---|
| 04–07.12 | Antigravity (Gemini Carbon) | EnerjiGöz analiz edildi; Voltİz Enterprise sıfırdan quruldu (Starlette + vanilla JS + Plotly, 7 bölmə, SQLite, Telegram, IPMVP M&V, 3D əkiz) |
| 08.12 02:30 | Antigravity (Claude Opus) | WhatsApp videosundakı "Agro Invest" UI üslubu analiz edildi; dizayn planı; `styles.css` və `index.html` yenidən yazıldı; limit bitdi |
| 08.12 02:45 | Claude (claude.ai, bulud) | Dizayn tamamlandı: loop-steps, açılış ekranı, Ctrl+K, toast; brauzerdə 7 bölmə yoxlanıldı |
| 08.12 03:00 | Claude (claude.ai, bulud) | Oxunaqlılıq auditi və tətbiqi: sual formalı KPI-lar, ⓘ izahlar, həftəlik qrafik, Pareto, problem təqvimi, M&V əvvəl/sonra, AZ ay adları |
| 08.12 03:12 | Claude (claude.ai, bulud) | GitHub: `ElmeddinH/EnerjiGoz` → `voltiz-enterprise` branch (commit 844c635); lokal qovluq bu branch-a bağlandı; CLAUDE.md |
| 08.12 03:25 | Claude (claude.ai, bulud) | Claude Code mühiti: xəta jurnalları (`logs/`), `/api/health`, `/api/client-log`, `scripts/yoxla.py`, `/yoxla` və `/duzelt` əmrləri, `.vscode` tapşırıqları, bu sənəd |
| 08.12 03:40 | Claude Code (VS Code) | P3 hazırlıq: `scripts/qizil_nusxe.py` + `tests/golden/` (commit abdcac5); profil: vaxtın >90%-i `baseline.py` grid search-də `lstsq`; optimallaşdırma planı təsdiq gözləyir |
| 08.12 05:00 | Claude Code (VS Code) | 3D əkiz Mərhələ A: `voltiz/bina_qur.py` (parametrik GLB + bina.json), `/model.glb`, `/bina.json`, `/floor_load`, three.js görünüşü (`static/twin3d.js`, `static/vendor/three/`), Forensika → 3D vurğulama, `docs/BINA_JSON.md`. Commit-lər 1f88cfd, 45a4d4f, a4ee953, 6268272. Saat sürgüsü (`twinHour`) sonraya qalır |
| 08.12 05:20 | Claude Code (VS Code) | P3 həll edildi: dizayn matrisi bir dəfə (43980f2), təkrar fit/nöqtə yox (7cae0f7), proses hovuzu (5635d19), arxa fonda əvvəlcədən təhlil + kilid + `/api/health` mərhələsi (809a3b6), model disk keşi (bcd7979). İlk təhlil A 24.5 → 5.6 san, B 45.9 → 8.0 san; keşdən A 0.8, B 0.3 san. Hər addımda qızıl nüsxə FƏRQ YOX, nəticə bit-bit eyni. Testlər 14 → 23 |
| 08.12 07:01 | Claude Code (VS Code) | T1 / P12: `ingest.norm_text` (NFKD → casefold), iş günü sütunu yoxdur/eyni dəyərdədir → təqvim + `data_warnings` + hero altında sarı zolaq. A-nın da sütun adı oxunmurdu (21 bayram iş günü sayılırdı): A 88 829 → 93 646 kVt·s (7.8%), B 2 679 → 8 076 kVt·s; qızıl nüsxə komanda təsdiqi ilə yeniləndi. №1 UI adı "Həftəsonu və bayram günləri rejimi". Testlər 23 → 30 |
| 08.12 07:18–07:23 | Claude Code (VS Code) | T2 (8bca9eb): M&V statusu "normallaşdı" / "tədbirlə təsdiqləndi", İcraçı sahəsi, qənaət ikiyə bölündü, `demo_hazirla.py`. T3 (4b92a46): naviqasiya, GG.AA.İİİİ tarix, İnsident statusu/audit AZ, Pareto top-3, "təkrarlanıb". T5 (3a718dd): `requests` pin |
| 08.12 07:37 | Claude Code (VS Code) | T6 (7be036d): Nazirlik DEMO portfeli — 30 sintetik obyekt + A/B, oflayn xəritə (Natural Earth), prioritet = israf × əminlik; 51/51 yerləşdirilən nasazlıq tapıldı, 6 təmiz obyektdə 0 tapıntı. Bölmə 8 |
| 08.12 07:43 | Claude Code (VS Code) | T4 (70ec9f8): 3D — Ctrl+təkər zoom, yük qabarcıqları, "İndi enerji haradadır?", tapıntı zolağında öz rəqəmləri, Fasad default; `yoxla --temizle`. Testlər 30 → 37 |
| 08.12 07:45 | Claude Code (VS Code) | Nümayiş bazası `demo_hazirla.py` ilə quruldu (köhnə DB → `data/_arxiv/`): A №3 və №4 tədbirlə təsdiqli, "7 epizoddan 5-də normala qayıtdı · 2-i tədbirlə təsdiqli"; server yenidən açıldı |
| 08.12 08:15 | Claude Code (VS Code) | T7 audit düzəlişləri: portfel əminlik ⓘ, "100 binaya" portfelin real orta israfı ilə (`portfolio_real`), ⓘ balonu overflow-u (34px), BES histoqramı, xəritə etiketi, "≈ −100% (normal həddə)"; headless Edge ilə 1366×768/1568×717 ekran yoxlaması. Testlər 37 → 38 |
| 08.12 11:05 | Claude Code (VS Code) | T8: P13 dedup (eyni epizod → bir tapıntı + "əlaqəli səbəb"), sintetik küy A-nın qalıqlarından 7 günlük blok bootstrap (CV 2.6 → 10.5%, A 10.8%), "100 binaya" yenə fərziyyə (simulyatorda sahə, default 5%) + istinadlar, xəritədə şəhər ətrafında səpələmə, etiketlər (iş saatları xətası, avadanlıq bölgüsü R²). Testlər 38 → 43 |
| 08.12 14:17 | Claude Code (VS Code) | T9: yeni dataset dayanıqlığı (8 variant; 15 dəq datası əvvəl səssizcə 4× az kVt·s verirdi — düzəldi), rəsmi cədvəl testi, kor test (EnerjiGöz metodikası) — Voltİz 61% tapma vs EnerjiGöz 94% → DAYANDI. Testlər 43 → 52 |
| 08.12 14:45 | Claude Code (VS Code) | T10 (e11b452): brauzer auditi — pasport istinadları (NK №168 = EEİS Əsasnaməsi, şərti A–G, EEF kredit şərtləri, LBNL silindi), WEEKEND gecə müqayisəsi, Forensika sticky siyahı + `?bolme=forensics&tapinti=N`, Telegram düymələri deaktiv, Gantt oxu, Saatlıq qrafik (14 gün, rangeselector, israf sahəsi) |
| 09.12 08:20 | Claude Code (VS Code) | T11 (5c3abde): P1 Variant C — EnerjiGöz aşkarlama mühərriki `voltiz/engine_eg/` + `voltiz/engine.py`; kor test 94.3 / 90.2 / 0.10; A 93 964 kVt·s = main; qızıl nüsxə və portfel yeniləndi; Canlı Sınaq Ssenari 2 komanda qərarı ilə dəyişdi (P14). Testlər 52 → 61 |
| 09.12 09:00 | Claude Code (VS Code) | T12 (55ebb75): Canlı Sınaq-da kor test kartı (`/api/kor-test` ← `data/kor_test.json`). Testlər 61 → 63. `demo_hazirla.py` yenidən (A №3, №4 tədbirlə), server EnerjiGöz mühərriki ilə açıq |
| 09.12 10:45 | Claude Code (VS Code) | T13 (Nurlan müəllim): 3D şəffaflıq — indeks tapıntılardan (sabitlər silindi), hər dəyərdə mənşə, klik → "necə alındı", saat-saat təkrar (`/replay`), tövsiyə kartı, komanda faylları (364d8ff); T13-0 audit: simulyasiya hər saat baza modelinə uzlaşır, WEEKEND bir ad bir rəqəm, "indi/canlı" auditi, M&V faktiki faiz (eca151f); T13-5 what-if + G14. Testlər 63 → 76 |

## 2. Qərarlar
- Voltİz EnerjiGöz-dən **ayrı** məhsuldur; `main` (Streamlit EnerjiGöz) ilə birləşdirilmir. Branch: `voltiz-enterprise`.
- UI dili: münsif üçün sadə Azərbaycan dili; texniki termin yalnız ⓘ izahı ilə. Kodlar (`WEEKEND` …) UI-da görünmür.
- Default zaman qrafiki — **həftəlik** (gündəlik xətt mişar dişi kimi oxunmurdu); natamam həftələr atılır.
- M&V qrafiki "israf vs qənaət" yox, **"tədbirdən əvvəl/sonra gündəlik artıq"** göstərir (fərqli uzunluqlu dövrləri müqayisə etmək yanıldıcı idi).
- Nümayiş axını: Hero → "İsraf haradan gəlir?" → №4 Çiller (3D-də fokus) → M&V "Tədbir işlədimi?" → Nazirlik Portfeli (miqyas). Nümayişdən əvvəl `DEMO_HAZIRLA.bat` (server bağlı).
- Redaktə qaydası: bir anda **yalnız bir yerdə** (VS Code Claude Code **və ya** claude.ai söhbəti). Hər tamamlanmış işdən sonra commit + push.
- **3D bina parametrikdir, real kontur deyil.** Sahə, mərtəbə və otaq/mərtəbə sayından avtomatik qurulur (`voltiz/bina_qur.py`, fərziyyələr `bina.json → ferziyyeler`-də, sxem `docs/BINA_JSON.md`-də). Mərtəbə və avadanlıq yükü simulyasiyadır. Bölgüdə yeni əmsal yoxdur: paylanan yüklər mərtəbələrə bərabər, `ahu_vav` N+1 qurğuya bərabər, qalanları öz yerinə; cəm `typical_profiles`-ə bərabərdir (test).
- **İş günü datadan oxunur, təqvim yalnız ehtiyatdır.** Mətnlər `norm_text`-dən keçir ("İ".lower() problemi); sütun yoxdursa və ya bütün saatlar eyni dəyərdədirsə — B.e.–Cümə təqvimi, `server.log`-da WARNING, dashboard-da `data_warnings` (yalnız xəbərdarlıq olanda), UI-da sarı zolaq. Rəsmi bayram siyahısı hələ əlavə edilmir. A və B-nin yeni nəticələri etalondur (08.12 təsdiq).
- **M&V statusu dürüstdür (T2):** "təsdiqləndi" yalnız İnsident-də tədbir tarixi + icraçı olanda; tədbir qeydi yoxdursa "normallaşdı (ölçülüb)". UI icraçını avtomatik yazmır (əvvəl "Baş analitik" yazırdı). Qənaət ikiyə bölünür: tədbirlə təsdiqlənmiş qənaət və özü normallaşan; köhnə açarlar (`confirmed_acts` və s.) qalır. Nümayiş bazası `scripts/demo_hazirla.py` ilə qurulur.
- **Nazirlik portfeli DEMO-dur (T6):** 30 sintetik inzibati obyekt A-nın baza modelindən qurulur (sahə 0.4–2.5×, şəhər temperatur sürüşməsi, səmərəlilik 0.85–1.25×, canlı sınaq nasazlıqları; 6-sı təmiz), hər biri tam pipeline-dan keçir; 4 sənaye obyekti "qoşulmayıb". Adlar anonimdir, yalnız real şəhər koordinatları. Sərhəd: Natural Earth admin-0 (Naxçıvan və Qarabağ daxil, testlə). Prioritet = israf AZN × əminlik (yüksək 1.0, orta 0.7, aşağı 0.4). T8: küy — A-nın baza modelinin təmiz gün qalıqlarından 7 günlük blok bootstrap (iş/qeyri-iş ayrı, ±45 gün mövsüm), hər obyektin öz RNG-si; koordinatlar şəhər mərkəzi ətrafında deterministik səpələnir (≤0.08°, quruda), "dəqiq ünvan yoxdur".
- **Portfel əminliyi (T7)** bütün obyektlərdə eyni formuladır: tapıntıların etibarlılıq səviyyəsinin israfa görə çəkili ortası. Model CV formulaya daxil deyil; ⓘ-də ayrıca göstərilir (CV(RMSE), iş saatları). T8-dən sonra sintetik küy realdır (CV A-ya yaxın), əminlik yenə əsasən 1.00 — yerləşdirilmiş nasazlıqlar güclüdür.
- **"100 binaya tətbiq etsək" (T8):** israf faizi **fərziyyədir** — simulyatorda "Orta israf %, fərziyyə" (default 5%; API-nin parametrsiz dəyəri 6% qızıl nüsxə üçün qalır, UI həmişə sahəni göndərir). Alt mətndə istinad: A binası (real) və demo portfel (sintetik) faizləri `/api/portfolio`-dan. T7-dəki portfel ortası (1.2%) silindi: sintetik obyektlərə qısa nasazlıqlar yerləşdirildiyi üçün o, real binanı təmsil etmir.
- **Yeni dataset (T9):** CSV başlıq/ayırıcı/onluq vergül avtomatik; 15 dəq → saatlıq (kVt·s cəm); boşluq, insan sayı, iş günü yoxluğu — xəbərdarlıq və davam; temperatur və ya sərfiyyat yoxdursa — `DatasetError` (aydın mesaj, CLI kod 2, server 400). Rəsmi cədvəl ≤25 sətir (`OFFICIAL_MAX_ROWS`).
- **Bir mühərrik, bir rəqəm (T11, Variant C):** aşkarlama — `voltiz/engine_eg/` (main `fe414f6`-in dəyişdirilməmiş kopyası, hər faylda mənbə sətri), adapter `voltiz/engine.py`; `VOLTIZ_ENGINE=enerjigoz` defolt, `voltiz` ehtiyatdır. Qrafiklər, M&V və 3D Voltİz baza modeli ilə həmin epizodlar üzərində qurulur. EnerjiGöz grid axtarışı Voltİz proses hovuzunda paralel (nəticə ardıcılla eyni, test), keş `data/model_cache/eg_*.json`.
- **Canlı Sınaq Ssenari 2 (T11, komanda qərarı):** "dövri boyler" sutka boyu hər 3 saat, hissə "bütün gün", günlər 58–75 (28.02–17.03) — Novruzu kəsən pəncərə EnerjiGöz-də −31% verirdi (P14, 10 pəncərə yoxlanıb).
- **Kor test kartı (T12):** UI yalnız `data/kor_test.json`-u göstərir (`kor_test.py --engine enerjigoz` tam qaçışı yazır); köhnə Voltİz rəqəmi (61.3%) UI-da göstərilmir.
- **3D şəffaflığı (T13):** israf 3D-də yalnız tapıntılardan gəlir (sabit "bal" yoxdur), bölgü `node_shares` = `compute_floor_load` qaydaları; simulyasiya hər saat baza modelinə bərabərdir, israf ayrıca qatdır. Hər dəyərin mənşəyi API-də (`prov`) və UI-da nişanla. "Canlı" sözü yalnız həqiqətən o an hesablananda; 2025 datasının oynadılması "saat-saat təkrar"dır. Komanda araşdırması kodsuz fayl kimi qoşulur (`docs/KOMANDA_FAYLLARI.md`), fayl yoxdursa heç nə uydurulmur.
- `/twin` cavabının köhnə açarları dəyişdirilmir (T13-də yalnız yeni açarlar və `anomaly_index` metodu, T13-0-da `calibration_r2` → `share_fit`) (qızıl nüsxədədir); 3D üçün yeni məlumat ayrıca `/floor_load`-dadır.
- Forensika → 3D vurğulama tapıntının `system` sahəsinə görədir; istisnalar `app.js → FINDING_SYSTEMS`-dədir (T4: `SIMUL_HC` → çiller + qazanxana, "isitmə və soyutma eyni anda"). Gün tipi tapıntının dövründən avtomatik seçilir; default görünüş Fasad, fokusda Daxili.
- **P3 sürəti nəticəni dəyişmir — bit-bit eynidir.** Proses hovuzunda işçilər BLAS-ı 1 iş axını ilə işlədir, azaldılma əsas prosesdə orijinal sıra ilə gedir; model keşi JSON-dur (`float.hex`), yazmazdan əvvəl geri oxunuş yoxlanır. Yeni paket yoxdur (numba/polars yox), Cholesky yox.
- Rejim datası işçilərə `initializer` ilə deyil, **paylaşılan yaddaşla** gedir: hovuz bir dəfə açılır, data isə hər rejimdə/hər datasetdə fərqlidir. Hər rejim axtarışı üçün data bir dəfə yazılır, tapşırıqda yalnız rejim açarı və (Th, Tc) gedir; işçi datanı bir dəfə köçürür və keşləyir.

## 3. Bilinən problemlər
| # | Problem | Təsir | Status |
|---|---|---|---|
| P1 | **İki mühərrik, iki rəqəm:** Voltİz 88 829 kVt·s (7.4%), `main`-dəki EnerjiGöz 93 964 kVt·s (7.8%) | Münsif fərqli rəqəm görsə etibar itir | HƏLL EDİLDİ (Variant C, 09.12 — T11): EnerjiGöz aşkarlama mühərriki `voltiz/engine_eg/`-də (main `fe414f6`-dən dəyişdirilmədən kopya), adapter `voltiz/engine.py`, `VOLTIZ_ENGINE=enerjigoz` defolt. A: 7 sətir, 93 964 kVt·s — rəsmi cədvəl main-in `outputs/Tapintilar_cedveli.csv`-i ilə 7 sütunda eyni. Kor test (`--engine enerjigoz`, main ilə eyni ssenarilər): 94.3% / 90.2% / 0.10 yanlış sətir. UI, rəsmi cədvəl, M&V, 3D, İnsident eyni tapıntılardan. Qrafiklər və M&V Voltİz baza modeli ilə (HESABAT T11). Ehtiyat: `VOLTIZ_ENGINE=voltiz` |
| P2 | `.env`-də Telegram tokeni boşdur → `/api/telegram/sync` 400 verir, hero-da dövrənin 2-ci addımı ✓ deyil | Nümayişdə "məsula getdi" addımı zəif görünür | AÇIQ — istifadəçi tokeni yazmalıdır (Claude Code `.env`-i oxuya bilməz) |
| P3 | Yeni datasetin ilk təhlili yavaş idi: A ≈25 san, B ≈46 san (`baseline.py` grid search-də 13 605 / 6 330 `lstsq`); təhlil zamanı server heç bir sorğuya cavab vermirdi | 11 dekabr canlı yükləmədə gözləmə | HƏLL EDİLDİ — ilk təhlil A 5.6 san, B 8.0 san (8 işçili proses hovuzu, açılışı 1.2–1.9 san daxil); təkrar açılışda model keşdən: A 0.8, B 0.3 san; default iş mühitləri server açılanda arxa fonda təhlil olunur; təhlil zamanı `/api/health` 3–8 ms-də cavab verir və mərhələni göstərir, UI açılış ekranında mərhələni yazır. Nəticə bit-bit eynidir (qızıl nüsxə + `tests/test_baseline_parallel.py`, `tests/test_model_cache.py`). Söndürmək: `VOLTIZ_SERIAL=1`, `VOLTIZ_MODEL_CACHE=0` |
| P4 | №1 Həftəsonu rejimi: "tədbir hələ görülməyib", qənaət 0 | Ən çox görünən tapıntının sübutu yoxdur | AÇIQ — nümayişdə №4-dən istifadə et |
| P5 | №5: qrafikdə "−95%", status isə "gözlənilir" (ölçmə günləri azdır) | Kiçik çaşqınlıq | AÇIQ |
| P6 | BES sinfi optimallaşdırmadan sonra da C (64.5 → 61.1 kVt·s/m², B üçün ≤58) | "Sinif dəyişmir" sualı | AÇIQ — izah sual-cavaba |
| P7 | "Gecələr gizli yük varmı?" (ACF/CUSUM) qrafiki sadələşdirilsə də statistik qalır | Münsif anlamaya bilər | AÇIQ — nümayişdə göstərmə |
| P8 | 3D əkiz simulyasiyadır. Əvvəl Plotly kubikləri idi, oxunmurdu | "Real ölçülüb?" sualı | QİSMƏN — Mərhələ A + T4: parametrik bina, "SİMULYASİYA" nişanı, yük qabarcıqları və "İndi enerji haradadır?" zolağı (dam ≈81% yayda 14:00), tapıntı zolağında öz rəqəmləri, gün tipi tapıntıdan avtomatik (qış tapıntısı artıq 0 kVt göstərmir). Qalır: saat sürgüsü, brauzerdə vizual yoxlama |
| P9 | İnsident cədvəlində tarix sahəsi brauzer dilinə görə `mm/dd/yyyy` göstərir | Kosmetik | HƏLL EDİLDİ (T3) — GG.AA.İİİİ mətn sahəsi, API ISO qalır |
| P10 | `requests` testlərdə istifadə olunur, amma `requirements.txt`-də yoxdur | Təmiz quraşdırmada testlər düşə bilər | HƏLL EDİLDİ (T5) — `requests==2.34.2` `requirements.txt`-də (.venv versiyası, icazə ilə) |
| P11 | Windows-da internetsiz ilk quraşdırma (wheels) hələ sınanmayıb | Final günü risk | AÇIQ |
| P12 | ~~B binasında~~ A və B binalarında (`demo_B_binasi.csv`) `work` sütunu hamısı False → bütün il bir NW rejimi kimi modelləşir. Səbəb (`ingest.py` ~186): CSV-də `İş günü` yazılıb, Python-da `"İ".lower()` → `"i̇"` (i + birləşən nöqtə U+0307), `"iş günü"` ilə uyğun gəlmir; 6192 iş saatı NW sayılır | B-nin tapıntıları və baza modeli yanlış rejimdədir | HƏLL EDİLDİ (T1) — `norm_text` dəyərləri və sütun adlarını normallaşdırır. A-da da səhv var idi: "İş / qeyri-iş günü" sütunu tapılmırdı, təqvim işlənirdi və 21 həftəiçi bayram iş günü sayılırdı (indi 5760 iş saatı). B-də 6192 iş saatı oxunur, model WH/WO/NW. Qızıl nüsxə yeniləndi (A 93 646, B 8 076 kVt·s); `tests/test_ingest_norm.py` |
| P13 | **Dublikat tapıntı:** Obyekt-076 — bir gecə epizodu (11–26 iyun) həm NIGHT_AC, həm CYCLING kimi tapılırdı, israf ikiqat sayılırdı | Portfel cəmi ≈3 600 kVt·s çox | HƏLL EDİLDİ (T8) — `forensics._dedup_candidates`: fərqli kod, üst-üstə düşmə uzun epizodun >50%-i + saat kəsişməsi + gün tipi uyğun → böyük israflı qalır, digəri `related` ("Əlaqəli səbəb"), kVt·s bir dəfə. A/B qızıl nüsxəsi FƏRQ YOX (yalnız boş `related` açarı); testlər `TestDedup`, Obyekt-076 |
| P14 | **Çoxgünlük bayramı kəsən sutka boyu yük (EnerjiGöz):** mühərrik iş və qeyri-iş günlərini ayrı ardıcıllıqlarda axtarır; yük Novruz (20–24.03) kimi bloku kəsəndə sətir bayramdan əvvəl bitir, bayram günlərinin payı ayrıca qeyri-iş sətri olur və ya itir | Canlı Sınaq Ssenari 2 köhnə pəncərədə (07–24.03) −31% verirdi (±30% keçmir); 10 pəncərədən 2-si (hər ikisi Novruzu kəsir) uğursuz, 8-i keçir (HESABAT T11) | AÇIQ — ssenari pəncərəsi 28.02–17.03-ə çəkildi (komanda qərarı: ssenari main-in "periodik boyler" tipinə uyğunlaşdırıldı); mühərrikə toxunulmadı (main ilə eynilik) |
| P15 | **Baza modelinin axşam meyli (T13-0):** A-da iş günü 20–23-də Voltİz baza modeli sayğac ortasından 3–9% yüksəkdir (yay 20:00 1.08, qış 23:00 1.09). 3D simulyasiya hər saat baza modelinə bərabər olduğundan "Σ ≤ sayğac × 1.05" şərti bu saatlarda keçmir | 3D-də axşam yükü bir qədər çox görünür | QƏRAR (9.12, T14-1): göstərilir, düzəliş final sonrası. "Σ ≤ sayğac × 1.05" yoxlaması silindi (P0-dan sonra simulyasiyanı yox, baza modelinin meylini ölçür); qoruyucu "hər saat \|Σsim − baza\| ≤ 0.5%" qalır. Meyl API-də (`typical_profiles.*.model_bias`, prov=model) və "Bu rəqəm necə alındı?" panelində; \|meyl\| > 5% → kəhrəba nişan. A: yay iş saatlarında −11% (tapıntısız saatlarda −1…+0.2% — fərq tapıntıların israfıdır), axşam +7…9%; B: hər saat ≤ 5% |
| P16 | **№1 Həftəsonu kVt·s-i ilə Voltİz baza modelinin uzlaşmaması (T14-3):** mühərrik 20 340 kVt·s verir (həftə-həftə cütlənmiş fərq), Voltİz modelinə görə həmin saatlarda ölçülən artıq 4 486 kVt·s-dir (4.5×) | Təkrarda №1 saatlarında israf ölçülən fərqdən böyük görünür (A, 23.06–06.07: 53 saat) | QİSMƏN — UI-da "epizod üzrə paylanma" nişanı; rəqəm dəyişmir (bir mühərrik, bir rəqəm); "gün-gün" paylanma ölçüldü, pisləşdirir (53 → 123) — final sonrası |

### P1 kor test (`scripts/kor_test.py [--engine enerjigoz]`; ətraflı — HESABAT T9, T11)

| Göstərici | Voltİz köhnə (08.12) | Voltİz + EnerjiGöz mühərriki (09.12, T11) | EnerjiGöz (main, 07.12) |
|---|---|---|---|
| Ssenari / həqiqi anomaliya | 70 / 194 | 70 / 194 | 70 / 194 |
| Tapılma % | **61.3%** | **94.3%** | 94.0% |
| kVt·s ±30% daxilində % | **52.6%** | **90.2%** | 90.0% |
| Ssenari başına yanlış sətir | **0.00** | **0.10** | 0.10 |
| Anomaliyasız ssenarilərdə yanlış sətir (12) | **0.00** | **0.42** | 0.42 |
| Səbəb təsnifatı % (uyğun kodu olan tiplər, 86 tapılmış) | 58.1% | 68.9% (183 tapılmış) | ölçülməyib |
| Zəif nasazlıq tapma % (0.5× / 1× / 2× küy std, 40 hər biri) | 2.5% / 37.5% / 50.0% | 7.5% / 82.5% / 97.5% | ölçülməyib |
| 70 ssenarinin ümumi vaxtı | 222.9 san (3.2 san/ssenari, keşsiz) | 405.2 san (5.8 san/ssenari, keşsiz) | — |

Köhnə Voltİz-in səbəbləri: CYCLING "gecə" etiketi (rəsmi qayda "bütün gün" — 15 tapıntı sayılmır), axşam və sıçrayış detektoru yoxdur, qismən-il həftəsonu rejimi. T11-də Variant C ilə həll edildi.

## 4. Diaqnostika və jurnallar
| Nə | Harada |
|---|---|
| Bir əmrlik yoxlama | `.venv\Scripts\python scripts/yoxla.py [--tests] [--tez]` · `YOXLA.bat` · Claude Code: `/yoxla` |
| Nəticə dəyişməyibmi? | `.venv\Scripts\python scripts/qizil_nusxe.py --muqayise` → "FƏRQ YOX" (parametrsiz işlətmə qızıl nüsxəni yenidən yazır) |
| 3D binanı birbaşa açmaq | `http://127.0.0.1:8090/?bolme=twin` · fasadla: `&gorunus=fasad` · tapıntı ilə: `?tapinti=4` |
| Son yoxlamanın cədvəli | `logs/yoxlama_son.md` |
| Server xətaları (500, traceback) | `logs/server.log` |
| Brauzer JS xətaları + uğursuz API çağırışları | `logs/client_errors.log` (JSON sətirləri; `type`: js-error / promise / api) |
| Server sağlamlığı | `GET /api/health` → `analysis` (hər iş mühitinin mərhələsi: queued / running + step / ready + seconds, model_cache), `pool` (işçi sayı, açılış vaxtı, fallback) |
| Paralelliyi söndürmək | `VOLTIZ_SERIAL=1` (nəticə eynidir, sadəcə yavaş) |
| Model keşini söndürmək / təmizləmək | `VOLTIZ_MODEL_CACHE=0` · `data/model_cache/` qovluğunu sil (gitignore) |
`logs/` gitignore-dadır.
