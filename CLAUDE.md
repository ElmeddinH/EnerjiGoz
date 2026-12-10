# Voltİz Enterprise — Claude Code üçün kontekst

Komanda **Khan Vision** · **Energy & AI Hackathon** (Energetika Nazirliyi + SOCAR) · Final **11 dekabr 2026**.
Voltİz — EnerjiGöz-dən **ayrı**, sıfırdan qurulmuş məhsul versiyasıdır: analitik istifadəçinin işlətdiyi oflayn veb iş masası (Starlette + vanilla JS + Plotly).
Branch: `voltiz-enterprise` (repo: `ElmeddinH/EnerjiGoz`). `main` branch-ı Streamlit EnerjiGöz-dür — ona toxunma, birləşdirmə.

İstifadəçi ilə **Azərbaycan dilində**, qısa danış, cavabda cədvəl istifadə et. UI mətnləri də Azərbaycan dilindədir.

**Sessiyanın əvvəlində `docs/VEZIYYET.md`-ni oxu** — tarixçə, qərarlar və bilinən problemlər (P1–P11) oradadır.
Xəta axtaranda əvvəl `/yoxla` əmrini işlət (və ya `python scripts/yoxla.py`); düzəliş üçün `/duzelt <tapşırıq>`.

## İşə salma
```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt   # bir dəfə
.venv\Scripts\python server.py          # http://127.0.0.1:8090   (Windows: VoltIz_BASLAT.bat)
python -m unittest discover -s tests    # 225 test, ≈6 dəq (test_yeni_dataset: cli.py keşsiz × 9, hər biri ≈25 san)
python scripts/qizil_nusxe.py --muqayise  # nəticə dəyişməyibmi? → "FƏRQ YOX"
python cli.py data/Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx   # rəsmi cədvəl → exports/
python scripts/portfel_qur.py    # Nazirlik DEMO portfeli → data/portfel/ (bir dəfə, ~75 san)
python scripts/kor_test.py --engine enerjigoz   # kor test (EnerjiGöz bench metodikası): 70 + 12 anomaliyasız + zəif 3×20, ~15 dəq → exports/kor_test/enerjigoz/ + data/kor_test.json (UI kartı)
python tests/fixtures/qur.py     # T9: A-dan 8 yeni-dataset variantı (testlər özü də qurur)
python scripts/final_mesq.py     # (FINAL_MESQ.bat) T15-1: görünməmiş bina (3–6 nasazlıq) → keşsiz cli.py → rəsmi cədvəl ↔ həqiqət, 3 seed ≈1.5 dəq → exports/final_mesq/
scripts\oflayn_paket.bat         # T15-2: internetli kompüterdə wheels/ (lock .venv-dən); internetsiz: QURASDIRMA_OFLAYN.bat (Python 3.12 ayrıca lazımdır)
python scripts/canli_sayqac.py --nasazliq gece_ac --kvt 25   # (CANLI_SAYQAC.bat) F1: datasetdən saatları /live-a POST edir (server işləməlidir); --bina (pəncərə avtomatik: ilk 14 günlük tapıntısız), --pencere, --suret, --baslangic
python scripts/demo_hazirla.py   # (DEMO_HAZIRLA.bat) nümayiş bazası: köhnə data/voltiz.db → data/_arxiv/, A №3 və №4 tədbirlə; server bağlı olmalıdır
# T19 — təhvil boru kəməri (10.12: 12:00 dataset → 16:00 tapıntılar + mənbə kodu)
python scripts/dataset_yoxla.py yeni.xlsx   # ön yoxlama (~2 san): vərəq/sütun/vahid/dövr/boşluq/dublikat/DST/bina sayı/bayram ili → data/teslim/sutun_xeritesi.json (el_ile: true ilə əl ilə düzəlt)
TESLIM.bat yeni.xlsx                        # ön yoxlama + scripts/teslim.py → teslim/<tarix_saat>/ (tapintilar_KhanVision.xlsx: Tapıntılar, Qənaət, Xülasə, Metod, Dataset keyfiyyəti | .csv, qisa_hesabat.html, run_log.txt); 1 bina ≈20 san keşsiz
NUMAYIS_BASLAT.bat teslim\<qovluq>          # T20: nümayiş serveri öz pəncərəsində (və ya yeni.xlsx), port 8091 (VOLTIZ_NUMAYIS_PORT), ayrı baza exports/numayis/, brauzeri açır; düymə → dayanır
python scripts/tustu_testi.py yeni.xlsx --teslim teslim\<qovluq>   # bütün API-lər ayrı bazada (VOLTIZ_DB), port 8097; --port 8091 --keep --yalniz-oxu = nümayiş serveri
PAKET.bat                                   # git archive HEAD → voltiz_menbe_kodu.zip + sirr skanı (tapsa DAYAN); README_TESLIM.md paketdədir; T29: CLAUDE.md, HESABAT, VEZIYYET, .claude/ paketdə YOXDUR (`paket.DEV_ONLY`)
python scripts/teslim_yoxla.py teslim\<qovluq>   # T26: cavab faylı olmadan 11 ağlabatanlıq yoxlaması (vərəqlər, boş xana, dövr, AZN/CO2, Σ payı, orta ≤ maks, Qənaət CƏM, tip ↔ hissə, № ardıcıl, CSV BOM, run_log) → teslim_yoxla.md; exit 0 = XƏTA yox
python scripts/mesq.py                      # 3 gizli-cavablı məşq dataseti: TESLIM + tüstü testi, tapma % → exports/mesq/xulase.md
```
Server statik faylları birbaşa verir: frontend dəyişəndə restart lazım deyil, brauzerdə **Ctrl+F5** kifayətdir
(`index.html`-də `styles.css?v=N` / `app.js?v=N` versiyasını artır).

## Diaqnostika və jurnallar
| Nə | Harada |
|---|---|
| Bir əmrlik yoxlama (mühit, statik, bütün API-lər, ixrac, portfel, jurnallar) | `.venv\Scripts\python scripts/yoxla.py` · `--tests` testlərlə · `--tez` API-siz · `--temizle` jurnalları `logs/_arxiv/`-ə |
| Son nəticə | `logs/yoxlama_son.md` |
| Server xətaları (traceback) | `logs/server.log` |
| Brauzer JS xətaları və uğursuz API çağırışları | `logs/client_errors.log` — UI xətasını görmək üçün buranı oxu |
| Sağlamlıq | `GET /api/health` |
`.env` Claude Code üçün bağlıdır (`.claude/settings.json` deny) — tokeni yalnız istifadəçi yazır.

## Struktur
| Fayl | Nə edir |
|---|---|
| `server.py` | Starlette API + statik fayllar (port 8090). `/api/workspaces/{id}/dashboard|forensics|twin|incidents|mv`, ixrac |
| `voltiz/ingest.py` | Excel/CSV yükləmə, saatlıq dataset. CSV: başlıq sətri, ayırıcı (; , tab), onluq vergül avtomatik; saatdan qısa interval saatlığa yığılır; `data_warnings`: WORKDAY_CALENDAR, OCC_MISSING, DATA_GAP, INTERVAL_AGG; temperatur/sərfiyyat yoxdursa `DatasetError` (aydın mesaj) |
| `voltiz/baseline.py` | Fiziki baza model (WH/WO/NW rejimləri, ASHRAE G14 yoxlaması). Grid search proses hovuzunda (`VOLTIZ_SERIAL=1` söndürür), parametrlər `data/model_cache/`-də keşlənir (`VOLTIZ_MODEL_CACHE=0` söndürür); nəticə bit-bit eynidir |
| `voltiz/engine.py` | Mühərrik seçimi (`VOLTIZ_ENGINE=enerjigoz` defolt \| `voltiz`), EnerjiGöz cədvəli → `FindingRecord`, paralel grid axtarışı, keş `data/model_cache/eg_*.json` |
| `voltiz/engine_eg/` | main `fe414f6`-dəki EnerjiGöz mühərrikinin **dəyişdirilməmiş** kopyası (baseline, building, detect, findings) — redaktə etmə |
| `voltiz/config.py` | Sabitlər bir yerdə, mənbə ilə: `CO2_KG_PER_KWH = 0.384` (P18, UNFCCC IFI v3.2 CM) |
| `voltiz/forensics.py` | Voltİz-in 6 detektoru (ehtiyat mühərrik), tapıntı kataloqu, `build_bundle`, tapıntı kodları (`WEEKEND`, `HEATER`, `SIMUL_HC`, `CHILLER_DEGRADE`, `COOL_SETPOINT`, `OVERHEAT`, …) |
| `voltiz/mv_esco.py` | IPMVP Seçim C qənaət aktları, 3 ssenari, portfel, BES pasportu |
| `voltiz/twin.py` | Avadanlıq simulyasiyası: illik pay şablonu, **hər saat Σ sistemlər = baza modeli** (T13-0), `share_fit`; `compute_floor_load` (`/floor_load`); T13: `waste_map` — israf yalnız tapıntılardan, `node_shares` (= floor_load qaydaları), indeks = israf ÷ gözlənilən, hər dəyərdə `prov` (olculub/model/pay/ferziyye/norma/giris); `replay` (`/replay?start&days≤31`); `whatif` (`/whatif`, yalnız proqnoz) |
| `voltiz/komanda.py` | T13: komanda faylları (opsional): `data/norma/cihaz_normalari.csv`, `data/norma/sensorlar.csv`, `data/kalibrasiya/ferziyye.json`, `data/tovsiye/katalog.json`, `data/qaz/qaz_parametrleri.json` (T17: komandanın G1–G6 faylları) — oxuyucu + validasiya, yoxdursa "gözlənilir"; tövsiyə kartları (`/tovsiye`: katalog + sensor + HEATER qaz müqayisəsi, `VOLTIZ_QAZ`), `/komanda` (`norm_panel`). Sxem: `docs/KOMANDA_FAYLLARI.md` |
| `voltiz/bina_qur.py` | Parametrik 3D bina (yalnız stdlib): sahə/mərtəbə/otaq → GLB + bina.json; keş `data/bina_cache/`. Sxem: `docs/BINA_JSON.md` |
| `voltiz/portfel.py` | DEMO portfel (T6): A-nın baza modelindən sintetik obyektlər (küy: A-nın təmiz gün qalıqlarından 7 günlük blok bootstrap; sahə, şəhər temperaturu, səmərəlilik, `mv_esco.inject_fault`), seed 2025; hər biri tam pipeline-dan keçir. `scripts/portfel_qur.py` → `data/portfel/portfel.json`; API `/api/portfolio`, `/api/portfolio/{id}/open` |
| `voltiz/storage.py` | SQLite (`data/voltiz.db`, gitignore) — insidentlər, yoxlama siyahısı, audit; F1: `live_readings`, `live_alerts`; canlı insidentlər № ≥ 1001 (`LIVE_NO_BASE`, `sync_incidents` silmir, qızıl nüsxəyə, M&V-yə və sayğaclara düşmür) |
| `voltiz/live.py` | F1: canlı axın — `validate` (aydın 400), `process` (baza modeli proqnozu, refit yox; Page CUSUM σ vahidində, σ = təmiz qalıq std rejim üzrə, k 0.5σ, h 5σ, xəbərdarlıqdan sonra sıfırlanır; eyni tip ≤ 36 sim-saat → birləşir), `guess_kind` (fərziyyə, kVt·s çəkisi ilə), `snapshot`. API `POST/GET /api/workspaces/{id}/live` (`?reset=1`, `?hours=`) |
| `voltiz/telegram_gateway.py` | Telegram bot (yalnız `.env` tokeni ilə) |
| `voltiz/exporter.py` | Rəsmi 7 sütunlu cədvəl və tam M&V Excel |
| `voltiz/precheck.py` | T19: datasetin ön yoxlaması, bina aşkarlama (vərəq / «Bina» sütunu / bir neçə sərfiyyat sütunu), sütun xəritəsi (`data/teslim/sutun_xeritesi.json`), kanonik CSV; birbaşa yol (1 bina, kVt·s, ingest-in öz seçimi) = cli.py ilə eyni |
| `voltiz/teslim.py` | T19/T20: TESLIM — hər bina cli.py zənciri ilə; `tapintilar_KhanVision.xlsx` 5 vərəq (Tapıntılar — T36: ilk 7 sütun = texniki tapşırıq §4: №, Başlanğıc tarixi, Son tarix, Günün hissəsi (saatlardan, mühərrikin `_label`-i), Artıq istehlak kVt·saat (= rəsmi cədvəl), Ehtimal olunan səbəb, Sübut (qısa); sonra Orta / maks artıq kVt, Forma (`FORMA` xəritəsi), Tip, İzah, Əminlik, AZN, CO2 t…; CSV də eyni; Rəsmi cədvəl ayrıca vərəq deyil), Qənaət (`mv_esco` = UI hero), Xülasə, Metod, Dataset keyfiyyəti), csv (UTF-8 BOM), qisa_hesabat.html, run_log.txt; Qənaət CƏM boşdursa XƏBƏRDARLIQ; >25 sətir → əminliyə görə kəsmə |
| `voltiz/qenaet_vereqi.py`, `izah.py`, `xulase_vereqi.py` | T20 (qenaet-izah merge): Qənaət vərəqi (interval = mv_esco episode_breakdown; ssenarisiz → «—», CƏM-ə düşmür), izah cümləsi, Xülasə (KPI + Pareto + qrafik) |
| `voltiz/deyer_yoxla.py` | T31b: dəyər yoxlamaları — ön yoxlama, kanonik CSV və ingest eyni `transform`-u çağırır. XƏTA + hazır əmr: MVt·s (`--vahid kvts\|mvts\|vts`), kumulyativ (`--kumulyativ`), ≥ 21 gün boşluq (`--boslugu-qebul-et`). Avtomatik + XƏBƏRDARLIQ: °F (bütün sütun və ya ay/7 gün dövrü; `--temperatur-vahidi c` söndürür), ≥ 3 saat 0 / mənfi → NaN, 1–3 saat sıçrayış → interpolasiya, ≥ 12 saat əmsal ×2/×0.5/×10 → ÷k, dövr < 330 gün («dövr üzrə (N gün)»). Flag-lar env ilə (`VOLTIZ_VAHID` …), TESLIM.bat bütün arqumentləri ötürür. Saat 24:00 — `ingest.hour_offsets` |
| `voltiz/teqvim.py` | T19: `data/teqvim/bayramlar.csv` (tarix,ad,tip,il,menbe) — yalnız iş günü sütunu olmayanda (təqvim ehtiyatı); yoxdursa köhnə B.e.–Cümə. Komanda faylı 2024–2027 (Əmək Məcəlləsi m.105, NK qərarları); `kocurulmus_is_gunu` → iş günü |
| `static/index.html`, `styles.css`, `app.js` | SPA: 8 bölmə (İş Masası — hero altında F1 "Canlı sayğac" paneli, 2 san sorğu, Forensika, 3D Əkiz, İnsident, M&V, Pasport, Canlı Sınaq, Nazirlik Portfeli). `?bolme=twin`, `?bolme=portfolio`, `?tapinti=4` |
| `static/twin3d.js` | three.js 3D bina görünüşü (ES modul, `app.js` onu `import()` ilə yükləyir; WebGL yoxdursa Plotly qalır) |
| `static/vendor/geo/azerbaijan.geojson` | Natural Earth 1:10m admin-0 (public domain), Naxçıvan və Qarabağ daxil — `tests/test_portfel.py` yoxlayır |
| `static/vendor/three/` | three.js r186 (MIT) + OrbitControls, GLTFLoader; `index.html`-də importmap. CDN yoxdur |
| `tests/test_voltiz.py` | 9 test (API, ixrac, oflayn/token invariantları, portfel proyeksiyası) |
| `tests/test_bina.py` | 6 test (GLB başlığı/node-lar/extras, ölçü < 3 MB, fərziyyələr, yük cəmi, endpoint < 5 san) |
| `tests/test_baseline_parallel.py`, `tests/test_model_cache.py` | 9 test: paralel = ardıcıl (bit-bit), fallback; keş miss→hit eyni, açar data/kod ilə dəyişir |
| `tests/test_portfel.py` | 11 test: sərhəd nöqtələri, səpələmə (≤0.08°, quruda), sabit seed + anonim adlar, anomaliyalı/təmiz obyekt real pipeline, CV 8–12%, Obyekt-076 epizodu bir tapıntı, dedup (`forensics._dedup_candidates`), portfel API |
| `tests/test_yeni_dataset.py` | 6 test (T9): 8 variant (başlıq 3/10-cu sətir, ingiliscə, `;`/onluq vergül, 15 dəq, 48 saat boşluq, insan/iş günü/temperatur yoxdur) — ingest + `cli.py` (≤60 san) + server upload/dashboard, `data_warnings` |
| `tests/test_engine.py` | 11 test: mühərrik seçimi, kopya başlıqları, A = main (7 sətir, ±1%, rəsmi cədvəl main CSV ilə eyni), voltiz ehtiyatı, paralel = ardıcıl, keş, `/api/kor-test` (fayl yoxdursa 404, 61.3 UI-da yox) |
| `tests/test_twin_seffaf.py` | 13 test (T13): tapıntısız → indeks 0, israf invariantı, floor_load qaydaları, hər dəyərdə mənşə, replay forması/400/< 2 san, saatlıq uzlaşma, tövsiyə kartı, katalog şablonu, qüsurlu komanda faylı, what-if yalnız proqnoz |
| `tests/test_data_files.py` | 13 test (T17, P18 CO₂, P19 katalog binadan asılı deyil): G1–G6 sxemi, boş norma ≠ 0, katalog 15 kod, sensor 10 kod, ferziyye/qaz diapazonları, F3 (X=1000 → 89.2/125.0 AZN, yalnız HEATER, `VOLTIZ_QAZ=0`), norma paneli (A 21.0 / 23.3) |
| `tests/test_live.py` | 8 test (F1, T17-0): validasiya, tapıntısız 14 gün → 0 xəbərdarlıq, gecə +25 kVt ≤ 48 sim-saat + insident (sync-dən sonra qalır), token yoxdur → Telegram cəhdi yox, POST < 200 ms; qeyri-iş günü → WEEKEND; avtomatik pəncərə; 3 canlı insident → rəsmi say 7 |
| `tests/test_tarix.py` | 8 test (T21 BUG-1): tək tarix parseri `ingest.parse_datetimes` (GG.AA.İİİİ gün ≤/> 12, ISO, Tarix+Saat köhnə yol), qoruyucu `date_order_problem`, precheck/ingest/dataset_yoxla eyni hökm |
| `tests/test_ustuste.py` | 8 test (T21 BUG-2, T24 BUG-2b): üst-üstə düşən saatlar bir dəfə (`forensics._dedup_overlap_hours`, `finding_hours`), ortaq saatda cəm ≤ ölçülən artıq (`overlap_total` invariantı, sintetik M < S / M > S), D9 forması, twin/mv_esco eyni maska |
| `tests/test_tesnifat.py` | 9 test (T23, T24): imza qaydası (qutu → UNEXPLAINED, hava ilə dəyişən/az gün/başqa tiplər qalır, İzah qeydi), alternativ tip bir qatda (CONSTANT ↔ CYCLING → «aşağı»), A və B tipləri + Əminlik dəyişmir |
| `tests/test_fraqment.py` | 4 test (T27): fraqment — S-in saatlarının ≥ 80%-i B-dədir + kVt·s(S) < 10% → B-yə (Σ eyni, «əlaqəli: …», № ardıcıl), WEEKEND gün tipi ilə udmur, A üzərində build_bundle |
| `tests/test_resmi_cedvel.py` | 3 test: rəsmi cədvəl 7 sütun (ad, sıra, vahid), format, ≤25 sətir (`forensics.OFFICIAL_MAX_ROWS`) |
| `tests/test_qenaet_izah.py` | 18 test: Qənaət/izah/Xülasə vərəqləri |
| `tests/test_teslim.py` | 35 test (T23: VERSION — zip nüsxədə run_log hash) (T19, T20 format: 5 vərəq, ilk 8 sütun, cli ilə eyni, boş/NaN yox, Qənaət CƏM = UI, qoruyucu, təqvim MƏLUMAT, Forma/saat aralığı): bayram təqvimi (fayl yox/var, köçürülmüş iş günü, ehatə), ingest buqları (saatı ≠ iş günü, Day type, Vt·s, reaktiv), ön yoxlama (A OK, 2 vərəq + boşluq + dublikat + Vt, «Bina» sütunu, DST, xəta + nə etməli, əl ilə xəritə), TESLIM A (7 sətir, 93 964, rəsmi cədvəl = cli), >25 kəsmə, «anomaliya yoxdur», Telegram kataloqdan, paket skanı |
| `scripts/kor_test.py` | Kor test — EnerjiGöz `tests/bench.py` metodikası (main, oxunub), Voltİz mühərriki; zəif nasazlıq və səbəb təsnifatı əlavəsi |
| `tests/test_ingest_norm.py` | 7 test: "İş günü"/"İŞ GÜNÜ" normallaşdırma (`norm_text`), sütun nümunələri kiçik hərflə, iş günü sütunu yoxdur/eyni dəyər → təqvim + `data_warnings` |
| `scripts/teslim_yoxla.py`, `tests/test_teslim_yoxla.py` | T26: TESLIM çıxışının ağlabatanlıq yoxlaması (yalnız oxuyur; gözlənilən dəyərlər müstəqil yazılıb); 3 test: A → 0 XƏTA, pozulmuş nüsxə (AZN, boş İzah) → XƏTA/exit 1, tip ↔ hissə → XƏBƏRDARLIQ |
| `scripts/tustu_testi.py`, `scripts/mesq.py`, `scripts/paket.py` | T19: tüstü testi (server env: `VOLTIZ_DB`, `VOLTIZ_PORT`, `VOLTIZ_LOG_DIR`, `VOLTIZ_UPLOAD_DIR`, `VOLTIZ_DEFAULTS=0`), məşq, mənbə paketi |
| `scripts/qizil_nusxe.py`, `tests/golden/` | Qızıl nüsxə: optimallaşdırmadan əvvəlki API nəticələri; `--muqayise` |
| `scripts/qizil_diff.py` | Golden ilə sahə-sahə limitsiz fərq; `--co2 KÖHNƏ YENİ [--yaz]` — yalnız CO₂ sahələri dəyişibsə yazır, əks halda DAYAN |
| `scripts/yoxla.py` | Diaqnostika (yuxarıya bax) |
| `.vscode/` | Tapşırıqlar (server, diaqnostika, testlər), debug konfiqurasiyası, `.venv` interpretatoru |

## Dizayn sistemi (08.12.2026)
Videodakı "Agro Invest" üslubu: meşə yaşılı ikon relsi (72px), lime vurğu `#CDF26B`, nanə fonu `#EEF3EC`, ağ kartlar radius 20, pill düymələr.
Tokenlər `styles.css` başındakı `:root`-dadır. Qrafik rəngləri: faktiki `#12261A`, gözlənilən `#5F7A99` (nöqtəli), israf `#B8502F`, qənaət `#2E7D4F`.
Əlavə imkanlar: açılış ekranı, Ctrl+K komanda palitrası, hero-da 3 addımlı dövrə (israf tapıldı → məsula getdi → qənaət ölçüldü), ⓘ termin izahları (`GLOSSARY` in `app.js`).
Köhnə UI ehtiyat nüsxəsi: `_backup_ui_v1/` (gitignore-dadır, yalnız lokal).

## Qaydalar (pozma)
1. **Rəqəm əl ilə yazılmır** — UI-dakı hər rəqəm API-dən gəlir. 2025 datası üçün nəticə (09.12, T11 — EnerjiGöz mühərriki Voltİz-in içində):
   **7 tapıntı, 93 964 kVt·s (7.8%), ≈11 746 AZN**, qənaət 4 563–7 707 AZN/il, aktlar 5/5; B binası 3 tapıntı, 9 103 kVt·s.
   (Əvvəlki Voltİz mühərriki: 93 646 kVt·s, ≈11 706 AZN, 4 980–8 222 AZN/il — `VOLTIZ_ENGINE=voltiz` ehtiyatdır.)
   M&V statusu: **"normallaşdı"** — tədbir qeydi yoxdur, sayğac normala qayıdıb; **"təsdiqləndi"** — yalnız İnsident-də tədbir tarixi + icraçı varsa.
   "Qənaət" sözü yalnız tədbirlə təsdiqlənmiş üçün (`verified_savings_*`); qalanı "özü normallaşan (ölçülüb)" (`normalized_*`).
   **Bir mühərrik, bir rəqəm (P1 Variant C):** aşkarlama `voltiz/engine_eg/` (main-dəki EnerjiGöz-ün dəyişdirilməmiş kopyası) +
   `voltiz/engine.py` adapteri; rəsmi cədvəl main-in `outputs/Tapintilar_cedveli.csv`-i ilə 7 sütunda eynidir (`tests/test_engine.py`).
   Qrafiklər, M&V və 3D Voltİz baza modeli ilə həmin epizodlar üzərində. `VOLTIZ_ENGINE=enerjigoz` (defolt) | `voltiz`.
2. **Hər dəyişiklikdən sonra** `python scripts/yoxla.py --tests` 0 xəta ilə keçməlidir.
3. **Oflayn**: CDN, xarici şrift, xarici API yoxdur (test_07 `https://cdn.` və `fonts.googleapis` axtarır). Plotly `static/vendor/`-dadır.
4. **Token heç vaxt koda/commit-ə düşmür** — yalnız `.env` (gitignore). test_07 token regex-i ilə yoxlayır; koda 8–11 rəqəmli + `:` ardıcıllığı yazma.
5. **test_08** `GET /` cavabında "Voltİz" sözünü axtarır — `<title>`-da qalmalıdır.
6. Mövcud DOM ID-lərini silmə/adını dəyişmə: `app.js` onlara bağlıdır.
7. Portfeldəki obyektlər **sintetikdir** (A və B istisna) — "DEMO PORTFEL" nişanı qalmalıdır; real şirkət/zavod adı yazılmır, sənaye obyektinə nəticə uydurulmur.
   Səbəb **fərziyyədir**, 3D əkiz və avadanlıq bölgüsü **simulyasiyadır** — UI-da "ölçülüb" kimi göstərmə. 3D bina **parametrikdir, real kontur deyil**; "SİMULYASİYA" nişanı qalmalıdır.
8. UI mətni münsif üçün sadə olmalıdır: texniki termin lazımdırsa, yanına `tip("açar")` ilə izah qoy; kod adları (`WEEKEND`) əvəzinə `codeLabel()` / `codeShort()`.
9. Yeni paket əlavə etmə (nümayiş noutbuku internetsizdir); lazımdırsa, əvvəl soruş.

## Vəziyyət (09.12.2026, T15 — tag final-0912)
Görülüb: dizayn, oxunaqlılıq qatı; T1–T9; T10 (brauzer auditi düzəlişləri), T11 (EnerjiGöz mühərriki Voltİz-in içində, kor test 94.3%), T12 (kor test kartı). T13 (3D şəffaflıq qatı, saat-saat təkrar, tövsiyə kartı, komanda faylları, audit T13-0, what-if); T14 (P15 meyl göstərilir, WEEKEND mətni, lent; IPF T16-1-də geri alındı), T15 (final məşqi, oflayn quraşdırma); T16 (IPF geri, meyl tapıntısız saatlarda, balans nöqtəsi mətni); F1 (canlı sayğac axını, CUSUM, simulyator); T17+F3 (G1–G6 komanda faylları, norma paneli, tövsiyə/sensor kartları, what-if slayderi, qaz müqayisəsi); T17-0 (F1 düzəlişləri), T18 (CO₂ 0.384, katalog binadan asılı deyil, konsol katalogdan). 97 test. Ətraflı: `docs/HESABAT.md`.
T19 (10.12 təhvil boru kəməri): ön yoxlama, TESLIM, PAKET, tüstü testi, məşq (3 dataset, 15/16 tapıldı), tag `teslim-hazir-0912`. 125 test.
T20: qenaet-izah merge, TESLIM KhanVision formatı (5 vərəq, Qənaət CƏM A: 36 504 / 49 079 / 61 654 kVt·s = UI 4 563–7 707 AZN), NUMAYIS_BASLAT.bat, qırmızı komanda d1 KEÇDİ. 150 test.
T22: `--tarix-formati auto|dmy|mdy|iso` (TESLIM.bat, cli.py, dataset_yoxla.py; `VOLTIZ_TARIX_FORMATI`), README_TESLIM (zip sınağı keçdi), təsnifat: tip dəyişmir, qonşu tip yaxındırsa eksportda Əminlik «aşağı» + «alternativ» (`teslim.alternativ_tip`). 173 test.
T23: `VERSION` faylı (paket.py → zip; run_log .git yoxdursa ondan), təsnifat imza qaydası `forensics._apply_signature_rules` (imzasız SIMUL_HC → UNEXPLAINED, bir yer: UI = Excel; D14 №5 düzəldi, D11 CYCLING qalır — ACF 0.16 > 0.15). 182 test.
T21 (qırmızı komanda AG Məşq 1): BUG-1 tarix parseri + qoruyucu, BUG-2 üst-üstə düşən saatlar, BUG-3 başlıq norm_text, BUG-5 maks ≤ ölçülən artıq, UI-1 dövr etiketi. 166 test.
T24: BUG-2b ortaq saatda cəm ≤ ölçülən artıq (`forensics.overlap_total`, `measured_excess` bir funksiya; D9 −16.4% pəncərə sonundandır, dedup-dan deyil), əminlik bir qatda (`forensics._apply_alternative_type`: UI = rəsmi cədvəl = Excel, D14 №2). 185 test.
T27: fraqment qaydası `forensics._merge_fragments` (≥ 80% saat örtüyü + < 10% kVt·s → böyüyə, Σ eyni; d15 5 → 4, D14 9 → 9), `.gitignore` gelen/ gonder/, dataset_yoxla hazır əmrdə istifadəçinin yolu. Qırmızı komanda 13/13. 193 test. Tag `teslim-1012`.
T29: dürüstlük — cli IPMVP cümləsi (normala qayıtdı ≠ təsdiqləndi), mv_esco yoxlanmamış EEF/Super ESCO iddiaları çıxdı (+ `status`, `capex_qeyd`; golden yalnız mətn), paketdən AI iş qeydləri çıxdı, sahəsiz bina XƏBƏRDARLIĞI tək binada da. 195 test.
T31b (branch `t31b`): səssiz yanlışlar səsli — saat 24:00, MVt·s, kumulyativ, °F (avtomatik, dövr-dövr), ≥ 21 gün boşluq, sıfır/mənfi + sayğac sıçrayışı/əmsalı, natamam il, mühərrik > 25 kəsməsi Metod/Xülasə-də, tarif config-də. `tests/test_sessiz.py`, `tests/test_saat24.py`. 225 test; A/B/fixtures/d1–d15-də heç biri işə düşmür.
Qalır: `.env`-ə Telegram tokeni (dövrənin 2-ci addımı), №1 (həftəsonu) üçün tədbir/ölçmə, Python 3.12 quraşdırıcısı fleşkaya, real ekranda nümayiş məşqi; final sonrası P15/P16; qırmızı komandanın qalan datasetləri (hamisini_yoxla.ps1).
Nümayiş axını: Hero → "İsraf haradan gəlir?" → №4 Çiller (3D fokus) → M&V "Tədbir işlədimi?" → Nazirlik Portfeli. Əvvəlcə `DEMO_HAZIRLA.bat` (server bağlı), sonra `VoltIz_BASLAT.bat`.
