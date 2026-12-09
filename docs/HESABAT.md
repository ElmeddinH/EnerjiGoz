# Voltİz — avtopilot hesabatı

> Hər tapşırıqdan sonra əlavə olunur: tarix-saat, commit, qısa cədvəl, açıq risklər. Qızıl nüsxədə yalnız mətn/yeni açar
> fərqi olduqda etalon avtomatik yenilənir və fərqin xülasəsi burada yazılır; rəqəm dəyişərsə iş dayanır.

## T1 — P12: İ/i normallaşdırma · 08.12.2026 07:01 · `ed7acd1`
| | |
|---|---|
| Nəticə | A 88 829 → 93 646 kVt·s (7.8%), ≈11 706 AZN (21 həftəiçi bayram datadan oxunur); B 2 679 → 8 076 kVt·s |
| Qızıl nüsxə | komanda təsdiqi ilə yeniləndi; FƏRQ YOX |
| Testlər | 30/30; test_02 WH R² həddi 0.94 → 0.90 (təsdiqlə) |
| Açıq risk | Telegram tokeni boşdur (client_errors.log, 08.12 04:38:35) |

## T2 — Dürüstlük: status + demo bazası · 08.12.2026 07:18 · `8bca9eb`
| | |
|---|---|
| Status | "təsdiqləndi" yalnız tədbir tarixi + icraçı olanda; qalanı "normallaşdı (ölçülüb)". Qızıl mühitdə A: 7 epizoddan 5-də sayğac normala qayıtdı · 1-i tədbirlə təsdiqli; B: 2/2 · 0 |
| Qənaət bölgüsü | A: tədbirlə təsdiqlənmiş 11 828.4 kVt·s (1 478.5 AZN) + özü normallaşan 57 266.0 (7 158.3 AZN) = köhnə cəm 69 094.4 ✓; B: 0 + 12 027.6 |
| İnsident | yeni "İcraçı" sahəsi (`inc-actor-<№>`), avtomatik "Baş analitik" silindi (app.js, server.py), boş icraçı + fixed → ipucu; Telegram → "Telegram: <istifadəçi>" |
| Demo bazası | `scripts/demo_hazirla.py` + `DEMO_HAZIRLA.bat` — müvəqqəti surətdə sınandı: A №3, №4 təsdiqləndi, audit-də 2 hadisə. Real baza hələ toxunulmayıb (ən sonda) |
| Qızıl nüsxə | avtomatik yeniləndi — 12 mətn fərqi (status + akt mətni), 35 yeni açar (`*_acts`, `verified_savings_*`, `normalized_*`, `with_intervention`); rəqəm fərqi 0. Testlər 31/31; test_08 artıq müvəqqəti bazada işləyir |

Açıq risklər: demo bazası server bağlı olanda qurulmalıdır (skript yoxlayır); `.env` tokeni boşdur.

## T3 — UI düzəlişləri · 08.12.2026 07:21 · `4b92a46`
| | |
|---|---|
| Naviqasiya | bölmə dəyişəndə səhifə yuxarıdan açılır; "İş sifarişinə keç" sətrə sürüşdürür; rels ipucu klikdən sonra gizlənir |
| İnsident | statuslar ingiliscə mötərizəsiz; tarix GG.AA.İİİİ (mətn sahəsi, API ISO qalır, yanlış tarixdə xəbərdarlıq); audit jurnalı: "Status dəyişdi", "Canlı sınaq", tarixlər GG.AA.İİİİ (P9 da həll olunur) |
| M&V / Pareto | "Tədbir işlədimi?" — hər sətrin sonunda "əvvəl → sonra kVt·s/gün · −N%" + status; Pareto mesajı həmişə ilk 3 problem |
| Digər | rəsmi cədvəlin altında yuvarlaqlaşdırma qeydi; təkrar kodlu tapıntılarda "təkrarlanıb" (İş Masası və Forensika) |
| Yoxlama | qızıl nüsxə FƏRQ YOX (backend dəyişməyib); 31/31; `node --check` + tarix funksiyaları node-da sınandı |

Açıq risk: brauzerdə vizual yoxlama bu sessiyada edilməyib (brauzer aləti yoxdur) — Ctrl+F5 ilə bax: M&V sətir sonu mətnləri sağ kənara sığırmı.

## T5 — P10: requests · 08.12.2026 07:23 · `3a718dd`
| | |
|---|---|
| Dəyişiklik | `requirements.txt`: `requests==2.34.2` (.venv versiyası; asılılıqları artıq quraşdırılıb) |
| Sənəd | VEZIYYET: P10 və P9 həll edildi |
| Yoxlama | qızıl nüsxə FƏRQ YOX; 31/31; yoxla.py "paket requests: 2.34.2" |

## T6 — Nazirlik portfel paneli · 08.12.2026 07:36 · `7be036d`
| | |
|---|---|
| Nə | Yeni bölmə "Nazirlik Portfeli" (rels ikonu, `?bolme=portfolio`): KPI, oflayn xəritə (Plotly lon/lat, CDN/tile yox), "Auditor üçün prioritet" reytinqi, ən çox rast gələn problemlər, sağda obyekt kartı, chip filtrlər (şəhər/tip/sinif), rəng: israf % / BES sinfi |
| Portfel | 36 obyekt: 30 sintetik inzibati (6-sı təmiz) + 4 sənaye (boz, "qoşulmayıb — istehsal datası lazımdır", nəticə yox) + A (real, Bakı — datada şəhər var, dəqiq ünvan yox) + B (real, ünvan yoxdur → xəritədə yox) |
| Precompute | `scripts/portfel_qur.py`: 73.1 san (30 obyekt, orta 2.4 san/obyekt, 8 işçili hovuz) → `data/portfel/` (gitignore); seed 2025 — təkrarlanan |
| Mühərrikin yoxlanışı | 51 yerləşdirilmiş nasazlığın 51-i tapıldı (dövr üst-üstə), kVt·s xətası median 1%, 51/51 ≤30%; 6 təmiz obyektdə 0 tapıntı; artıq tapıntı 0 |
| Cəmi (32 təhlil olunan) | israf 610 210.4 kVt·s ≈ 76 276 AZN · BES: A 1, B 10, C 20, D 1 · prioritet №1: A binası (10 984), sonra Obyekt-034 Sumqayıt (6 933) |
| Sərhəd | Natural Earth 1:10m admin-0 (public domain) → `static/vendor/geo/azerbaijan.geojson` (20 KB, 6 poliqon, Naxçıvan daxil). Avtomatik test: Naxçıvan, Xankəndi, Şuşa, Bakı + 10 şəhər koordinatı poliqonun içində ✓ |
| Ardıcıllıq | portfeldən açılan obyekt İş Masasında eyni rəqəmi verir (Obyekt-006/018/020 və A yoxlandı), model keşdən: 0.4 san |
| Testlər | `tests/test_portfel.py` 6 test (sərhəd, seed/anonim adlar, anomaliyalı və təmiz obyekt real pipeline, API); cəmi 37/37; qızıl nüsxə FƏRQ YOX; `yoxla.py` portfeli və GeoJSON-u yoxlayır |
| Refaktor | `mv_esco.inject_fault` canlı sınaqdan çıxarıldı — canlı sınağın 4 növü köhnə kodla bit-bit eyni (yoxlanıb) |

**Qərar (geri qaytarıla bilər):** təsdiqlənmiş dəyişənlərə (sahə 0.4–2.5×, şəhər temperaturu, nasazlıqlar) **səmərəlilik əmsalı 0.85–1.25×** əlavə etdim
(`voltiz/portfel.py`, bir sətir) — onsuz bütün obyektlər A-nın EUI-ni təkrarlayır və BES paylanması tək sinif olurdu. Nəticədə sinif B–D arasında paylanır.
İsraf faizi sintetiklərdə (0–2.3%) A-dan (7.8%) aşağıdır: etalon "təmiz" proqnozdur, A-nın öz həftəsonu israfı köçürülmür — dürüst nəticədir.

Açıq risklər: brauzerdə vizual yoxlama edilməyib (Ctrl+F5 + server restart lazımdır — işləyən server köhnə koddadır, 07:33-də `404 /api/portfolio` jurnalda var);
təmiz quraşdırmada portfel üçün `python scripts/portfel_qur.py` bir dəfə işlədilməlidir (~75 san).

<details><summary>30 sintetik obyekt (prioritet sırası ilə)</summary>

| # | Obyekt | Şəhər | m² | Yerləşdirilib | Tapıldı | İsraf kVt·s (%) | AZN | BES | Prioritet |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Obyekt-034 | Sumqayıt | 42 200 | freon sızması + isitmə+soyutma + gecə kondisioner | 3 | 55 461.4 (2.07%) | 6 932.7 | C | 6 932.7 |
| 2 | Obyekt-076 | Naxçıvan | 35 000 | freon sızması + boyler dövriyyəsi + gecə kondisioner | 4 | 53 572.8 (2.08%) | 6 696.6 | D | 6 696.6 |
| 3 | Obyekt-074 | Xankəndi | 38 000 | boyler dövriyyəsi + isitmə+soyutma + freon sızması | 3 | 42 503.0 (2.11%) | 5 312.9 | B | 5 312.9 |
| 4 | Obyekt-021 | Şəki | 29 200 | isitmə+soyutma + freon sızması + boyler dövriyyəsi | 3 | 36 546.9 (2.23%) | 4 568.3 | B | 4 568.3 |
| 5 | Obyekt-073 | Bakı | 32 300 | freon sızması + isitmə+soyutma + gecə kondisioner | 3 | 33 353.6 (1.60%) | 4 169.2 | C | 4 169.2 |
| 6 | Obyekt-025 | Bakı | 35 800 | freon sızması | 1 | 32 085.3 (1.58%) | 4 010.7 | B | 4 010.7 |
| 7 | Obyekt-033 | Quba | 29 400 | isitmə+soyutma + freon sızması | 2 | 28 071.2 (1.54%) | 3 508.8 | C | 3 508.8 |
| 8 | Obyekt-081 | Gəncə | 21 800 | gecə kondisioner + freon sızması + isitmə+soyutma | 3 | 24 415.3 (2.00%) | 3 052.0 | B | 3 052.0 |
| 9 | Obyekt-006 | Naxçıvan | 15 800 | isitmə+soyutma + gecə kondisioner + freon sızması | 3 | 22 558.1 (2.33%) | 2 819.7 | C | 2 819.7 |
| 10 | Obyekt-022 | Bakı | 23 100 | gecə kondisioner + freon sızması | 2 | 20 766.9 (1.28%) | 2 595.8 | C | 2 595.8 |
| 11 | Obyekt-020 | Şuşa | 23 100 | freon sızması + boyler dövriyyəsi | 2 | 19 178.6 (1.41%) | 2 397.4 | C | 2 397.4 |
| 12 | Obyekt-044 | Bakı | 17 000 | gecə kondisioner + freon sızması | 2 | 17 786.2 (1.71%) | 2 223.3 | C | 2 223.3 |
| 13 | Obyekt-043 | Şəki | 14 900 | gecə kondisioner + freon sızması | 2 | 17 129.8 (1.95%) | 2 141.2 | C | 2 141.2 |
| 14 | Obyekt-030 | Naxçıvan | 33 100 | isitmə+soyutma + boyler dövriyyəsi | 2 | 16 255.2 (0.82%) | 2 031.9 | C | 2 031.9 |
| 15 | Obyekt-018 | Gəncə | 13 600 | boyler dövriyyəsi + freon sızması + gecə kondisioner | 3 | 16 246.8 (1.84%) | 2 030.8 | C | 2 030.8 |
| 16 | Obyekt-052 | Mingəçevir | 15 500 | freon sızması + gecə kondisioner | 2 | 16 083.5 (1.93%) | 2 010.5 | B | 2 010.5 |
| 17 | Obyekt-042 | Şuşa | 11 900 | isitmə+soyutma + gecə kondisioner + freon sızması | 3 | 15 428.6 (2.16%) | 1 928.5 | C | 1 876.5 |
| 18 | Obyekt-056 | Bakı | 24 200 | isitmə+soyutma + boyler dövriyyəsi | 2 | 10 254.8 (0.59%) | 1 281.8 | C | 1 281.8 |
| 19 | Obyekt-086 | Gəncə | 21 100 | isitmə+soyutma + gecə kondisioner | 2 | 8 138.0 (0.61%) | 1 017.2 | C | 1 017.2 |
| 20 | Obyekt-064 | Lənkəran | 29 800 | isitmə+soyutma | 1 | 7 932.3 (0.39%) | 991.5 | C | 991.5 |
| 21 | Obyekt-050 | Sumqayıt | 33 000 | boyler dövriyyəsi | 1 | 5 161.9 (0.30%) | 645.2 | B | 645.2 |
| 22 | Obyekt-037 | Lənkəran | 44 900 | boyler dövriyyəsi | 1 | 4 394.1 (0.16%) | 549.3 | C | 549.3 |
| 23 | Obyekt-058 | Quba | 25 100 | gecə kondisioner | 1 | 2 941.0 (0.21%) | 367.6 | B | 367.6 |
| 24 | Obyekt-078 | Bakı | 23 400 | boyler dövriyyəsi | 1 | 2 223.1 (0.16%) | 277.9 | C | 277.9 |
| 25 | Obyekt-035 | Lənkəran | 41 600 | təmiz | 0 | 0.0 (0.00%) | 0.0 | B | 0.0 |
| 26 | Obyekt-046 | Xankəndi | 21 600 | təmiz | 0 | 0.0 (0.00%) | 0.0 | C | 0.0 |
| 27 | Obyekt-061 | Sumqayıt | 46 200 | təmiz | 0 | 0.0 (0.00%) | 0.0 | B | 0.0 |
| 28 | Obyekt-085 | Mingəçevir | 8 700 | təmiz | 0 | 0.0 (0.00%) | 0.0 | C | 0.0 |
| 29 | Obyekt-089 | Bakı | 46 300 | təmiz | 0 | 0.0 (0.00%) | 0.0 | B | 0.0 |
| 30 | Obyekt-098 | Gəncə | 17 100 | təmiz | 0 | 0.0 (0.00%) | 0.0 | C | 0.0 |

</details>

## T4 — 3D əkiz Mərhələ A düzəlişləri · 08.12.2026 07:43 · `70ec9f8`
| | |
|---|---|
| A. Təkər | adi təkər səhifəni sürüşdürür, zoom yalnız Ctrl + təkər (toxunuşda iki barmaq); küncdə ipucu |
| B. Enerji haradadır | avadanlıq üzərində yük qabarcıqları (ölçü və rəng saatın yükünə, ən böyük qurğuya nisbətdə); "İndi enerji haradadır?" zolağı: Dam / Mərtəbələr / Zirzəmi / Server, % — `/floor_load`-dan (A, yay 14:00: dam ≈81%); əfsanədə "mərtəbə yükü sahəyə görə bərabər bölünüb" |
| C. Tapıntı zolağı | tapıntının öz rəqəmləri (+N kVt orta, gün, kVt·s, AZN) + "Nə etməli" (checklist[0]), vurğu #B8502F, yumşaq pulsasiya; gün tipi dövrdən avtomatik (noy–apr qış, may–okt yay, həftəsonu → qeyri-iş); SIMUL_HC → çiller + qazanxana birlikdə, "isitmə və soyutma eyni anda" |
| D–H | fokusda yalnız aid etiketlər/qabarcıqlar; hündürlük min(620px, 68vh); default Fasad, fokusda Daxili (`?gorunus=daxili`); PCFShadowMap; daxili şkala artıq #2E7D4F → #E3B341 → #B8502F idi |
| Əlavə | bina.json → `ferziyyeler.ahu_vav_qurgu_sayi` / `ahu_vav_bolgu` (N+1, generator v3, testlə); `yoxla.py --temizle` jurnalları `logs/_arxiv/<tarix>/`-ə köçürür (müvəqqəti qovluqda sınandı, açıq fayl da) |
| Yoxlama | qızıl nüsxə FƏRQ YOX (`/twin` dəyişməyib); 37/37; `node --check` |

Qeyd: keçid ayları üçün qərar — aprel qış profilinə (SIMUL_HC №3 aprel–may: qazanxana görünür), may/oktyabr yay profilinə. P8-dəki "qış tapıntısı yay gün tipində 0 kVt" problemi bununla həll olunur.
Açıq risk: 3D vizual yoxlama brauzerdə edilməyib (qabarcıq ölçüsü/şəffaflığı göz ilə tənzimlənə bilər: `twin3d.js` → `span * 0.075`).

## Yekun · 08.12.2026 07:47
| Addım | Nəticə |
|---|---|
| Tapşırıqlar | T1 `ed7acd1`, T2 `8bca9eb`, T3 `4b92a46`, T5 `3a718dd`, T6 `7be036d`, T4 `70ec9f8` — hamısı push edilib |
| Nümayiş bazası | `demo_hazirla.py`: köhnə DB → `data/_arxiv/voltiz_20261208_074426.db`; A 7 tapıntı, №3 və №4 tədbirlə təsdiqli; "7 epizoddan 5-də normala qayıtdı · 2-i tədbirlə təsdiqli" |
| Server | yenidən açıldı; `/api/health` ok, A və B keşdən hazır; A: 93 646.4 kVt·s (7.8%), 11 705.8 AZN, aktlar 5/7; portfel 36 obyekt; `app.js?v=17`, `styles.css?v=15` |
| Açıq risklər | brauzerdə vizual yoxlama edilməyib (3D, portfel); Telegram tokeni boşdur (400, 401 deyil); `client_errors.log`-da köhnə serverdən 404 /api/portfolio qeydləri — `yoxla.py --temizle`; təmiz quraşdırmada `portfel_qur.py` bir dəfə |

## T7 — Audit (Chrome, 08:00) düzəlişləri · 08.12.2026 08:15 · `ce06de0`
| Bənd | Nəticə |
|---|---|
| 1. Əminlik | Formul hamı üçün eynidir (`portfel.summarize`): əminlik = Σ(tapıntı israfı × çəki) / Σ israf, çəki yüksək 1.0 / orta 0.7 / aşağı 0.4; səviyyəni detektor verir (məs. WEEKEND: z ≥ 6 → yüksək, əks halda orta). A: 6 tapıntı "yüksək", №1 WEEKEND "orta" (19 241 kVt·s) → 0.938. Sintetiklər: 52 tapıntının 51-i "yüksək" (Obyekt-042-də bir NIGHT_SCHED "orta" → 0.973), qalan hamısı 1.00. Model CV formulaya **daxil deyil**; daxil edilsəydi də dəyişməzdi: sintetik CV(RMSE) 2.1% (Obyekt-076), A 10.8%, B oxşar — sintetik data küysüzdür (σ = 3.2 kVt × sahə əmsalı). Ⓘ izahı (`pfconf`) əlavə olundu, rəqəmləri API-dən. **Formul dəyişdirilmədi — DAYANIRAM, qərar komandada** |
| 2. 61 tapıntı | 51 yerləşdirilmiş + A 7 + B 2 + **1 dublikat**: Obyekt-076 (Naxçıvan), 11–26 iyun gecə — yerləşdirilmiş bir `night_ac` həm NIGHT_AC (3 730 kVt·s), həm CYCLING (3 595 kVt·s) kimi tapılır. Yanlış həyəcan deyil (həmin dövrdə real artıq var), sintetik baza artefaktı da deyil — **detektorlar arası dublikat**: forensikada kodlar arası üst-üstə düşmə yoxlaması yoxdur → israf ≈3 595 kVt·s ikiqat sayılır. VEZIYYET-də P13. "51/51" UI-da yoxdur (grep: `static/` boş) |
| 3. 100 bina | `/mv → portfolio_real`: portfel keşi varsa orta israf = cəmi israf / cəmi istehlak (32 obyekt) = **1.2%** → A üçün 632 070 → **125 956 AZN/il**; keş yoxdursa 6% + "fərziyyə" nişanı. Köhnə `portfolio` açarı dəyişmir; qızıl nüsxəyə yalnız yeni açar əlavə olundu (fərziyyə variantı, `qizil_nusxe` portfelsiz hesablayır). ⓘ `portorta`; test_06c |
| 4. Overflow | Səbəb: gizli ⓘ balonu (`opacity:0`, en 260px) layout-da yer tuturdu → sağ kartdakı ⓘ səhifəni **34px** enə itələyirdi (1366 → 1400, 1568 → 1602). Balon yalnız hover/focus-da render olunur, kənarda içəri çevrilir (`tip-r`/`tip-l`). İndi 1366 → 1366, 1568 → 1568; digər 5 bölmədə də overflow yoxdur |
| 5–7 | BES histoqramı hündürlüyü 34 → 54px (rəqəm başlığa dəymir); "A binası (real)" — ağ fonlu, kənar xətli annotasiya, oxla markerlərdən kənarda; obyekt kartında ilk 4 tapıntı + "+N tapıntı daha", grid `align-items:start`, xəritə 520px → panel 618 / kart 620px; aktlarda küy həddindədirsə "≈ −100%" + alt sətirdə "(normal həddə)" (`noise_band_kwh`, API) |
| 8. Brauzer | **Yoxlandı** — headless Edge (DevTools protokolu, stdlib skript, scratchpad; repo-ya düşmür), WebGL SwiftShader ilə: portfel 1366×768 və 1568×717, 3D Fasad və `?tapinti=4` fokus, M&V. 3D render olunur, SİMULYASİYA nişanı, "İndi enerji haradadır?", fokus zolağı görünür. Real GPU və real ekranda yoxlanmayıb |
| Yoxlama | qızıl nüsxə FƏRQ YOX (yeni açardan sonra); 38/38; `node --check`; `styles.css?v=17`, `app.js?v=20` |

Açıq risklər: (1) əminlik formulu — model CV-ni əlavə etmək komanda qərarıdır; (2) P13 dublikat — düzəliş A/B rəqəmlərini dəyişə bilər, ona görə toxunulmadı; (3) "100 binaya" rəqəmi 5 dəfə azaldı (6% → 1.2%): sintetik obyektlərə yalnız 1–3 qısa nasazlıq yerləşdirilib, real binalarda (A 7.8%, B 1.6%) faiz fərqlidir — münsifə izah lazımdır.

## T8 — Audit 08:25 · 08.12.2026 11:05 · `11b5ea8`
| Bənd | Nəticə |
|---|---|
| 1. P13 dedup | `forensics._dedup_candidates` (filtr ayrıca funksiyaya çıxarıldı, məntiq eyni): fərqli kod + üst-üstə düşmə **uzun** epizodun >50%-i + saatlar kəsişir + gün tipi uyğun → böyük israflı kod qalır, kiçiyi `related` ("Əlaqəli səbəb", Forensika kartında və portfel kartında), kVt·s bir dəfə. İllik WEEKEND qısa gecə epizodunu udmur (test). A/B qızıl nüsxəsi: yalnız yeni boş `related` açarı → FƏRQ YOX. Köhnə datada Obyekt-076: NIGHT_AC 3 730 + CYCLING 3 595 → bir tapıntı (NIGHT_AC, əlaqəli CYCLING) |
| 2. Sintetik küy | Ağ küy (σ = 3.2 kVt × sahə) → A-nın baza modelinin təmiz günlərdəki saatlıq qalıqlarından **7 günlük blok bootstrap** (hovuz: 97 iş günü, 98 qeyri-iş günü; ±45 gün mövsüm; sahə × səmərəlilik ilə miqyas); hər obyektin öz RNG-si (`SEED+1`, nömrə). Plan (sahə, səmərəlilik, nasazlıqlar) dəyişməyib. Əminlik formulasına toxunulmayıb |
| 3. 100 bina | `portfolio_real` silindi; simulyatorda "Orta israf %, fərziyyə" (`#wiWastePct`, default 5) — UI ilk yükləmədə də POST ilə göndərir. API-nin parametrsiz dəyəri 6% qalır (qızıl nüsxə dəyişmir). Alt mətn: "İstinad: A binası 7.8% (ölçülüb) · demo portfel 1.0% (sintetik)" — `/api/portfolio`-dan. A üçün 5%-də: 526 725 AZN/il |
| 4. Xəritə | `portfel.scatter_positions`: şəhərdə nömrə sırası ilə günəbaxan spiralı, radius ≤ 0.08° (cos(enlik) düzəlişi), şəhərə görə sabit bucaq; dənizə düşsə radius ×0.75 (Bakı, Lənkəran sahili). RNG çəkilişləri olduğu kimi → sahə/nasazlıqlar eyni (yoxlandı). Hover və kartda "Şəhər mərkəzi ətrafında göstərilib — dəqiq ünvan yoxdur" |
| 5. Etiketlər | Hero: "Xəta 7.37% (iş saatları; icazə ≤30%)"; rels başlığında da; portfel ⓘ: "Model xətası — CV(RMSE), iş saatları (əminliyə daxil deyil): A 7.4%, B 8.2%, sintetiklər 6.7–7.8%" (API, `cv_wh_pct`); kartda "əminlik 0.94 · xəta 7.4%"; 3D: "Avadanlıq bölgüsü R² 0.70 (simulyasiya)" |
| Yoxlama | qızıl nüsxə FƏRQ YOX; 43/43 (+5: CV 8–12%, Obyekt-076, 2 dedup, səpələmə); `yoxla` 0 xəta; headless Edge: M&V, hero, 3D, portfel 1366×768 — overflow yox |

Portfel: əvvəl / sonra (30 sintetik obyekt)

| Göstərici | Əvvəl (ağ küy) | Sonra (blok bootstrap) | A binası |
|---|---|---|---|
| CV(RMSE), bütün saatlar | median 2.57% (2.11–3.02) | median **10.50%** (9.59–10.93) | 10.78% |
| CV(RMSE), iş saatları | median 0.97% (0.81–1.13) | median **7.50%** (6.74–7.78) | 7.37% |
| Əminlik paylanması | 1.00 × 23, 0.97 × 1, 0 × 6 (təmiz) | 1.00 × 22, 0.97 × 1, **0.70 × 1**, 0 × 6 (təmiz) | 0.94 |
| Yerləşdirilmiş / tapılmış | 51 / 51 | 51 / 51 | — |
| Tapıntı sayı | 52 (1 dublikat — P13) | 51 (dublikat yox) | 7 |
| Yanlış tapıntı (yerləşdirilmişlə üst-üstə düşməyən) | 0 | 0 | — |
| Təmiz 6 obyektdə tapıntı | 0 | 0 | — |
| Sintetik cəmi israf | 508 488 kVt·s | 500 874 kVt·s | — |

Qeyd: tapma 51/51 qaldı — yerləşdirilən nasazlıqlar A-nın qalıq küyündən xeyli böyükdür (amp = sahə × 0.7–1.3). Təsnifat dəyişdi: 16 freon sızmasının 2-si indi "Soyutma həddən aşağı qurulub" (COOL_SETPOINT) kimi, 1 SIMUL_HC "orta" əminliklə tapılır — tapılıb, amma kod fərqlidir; "51/51" iddiası UI-da yoxdur.

Açıq risklər: (1) yerləşdirilən nasazlıqlar güclüdür → əminlik yenə əsasən 1.00; daha incə nasazlıqlar (amp < 0.5) sınanmayıb; (2) dedup qaydası real binada iki müstəqil, eyni vaxtlı problemi birləşdirə bilər (kVt·s əlaqəli səbəbdə görünür, itmir); (3) API-nin parametrsiz `portfolio_waste_pct` dəyəri 6%, UI 5% — sənədləşdirilib.

## T9 — Yeni dataset dayanıqlığı və kor test · 08.12.2026 14:17 · ⛔ 2-ci bənddə DAYANDI
| Bənd | Nəticə |
|---|---|
| 1. Yeni dataset | `tests/fixtures/qur.py` A-dan 10 fayl (8 variant; a və c iki faylla) qurur (gitignore). **Əvvəl:** başlıq 10-cu sətirdə CSV — çökürdü (ParserError); `;` CSV və dırnaqlı onluq vergül — xəta; **15 dəqiqəlik data səssizcə səhv idi (kVt·s 4 dəfə az — hər saatın ilk rübü qalırdı)**; boşluq və insan sayı yoxluğu — xəbərdarlıqsız; temperatur yoxdur — qarışıq mesaj. **İndi** (`ingest`): CSV başlıq sətri / ayırıcı / onluq vergül avtomatik; saatdan qısa interval saatlığa yığılır (INTERVAL_AGG); DATA_GAP (dövr + saat sayı), OCC_MISSING; `DatasetError` aydın mesajla; `cli.py` xətada traceback-siz, kod 2, xəbərdarlıqları çap edir. a/b/c/d → A ilə eyni rəsmi cədvəl (7 tapıntı, 93 646 kVt·s); e 93 511, f 90 791, g 88 829 kVt·s (xəbərdarlıqla). Server: upload → dashboard 200, `data_warnings` düz; h → 400 + mesaj. A/B yolu dəyişməyib (qızıl nüsxə FƏRQ YOX) |
| 3. Rəsmi cədvəl | `tests/test_resmi_cedvel.py`: 7 sütun adı və sırası, "kVt·saat" vahidi, `#,##0` format, № ardıcıl, ISO tarixlər, günün hissəsi siyahıdan, kVt·s tam ədəd (≥200 → onluğa), səbəb "(fərziyyə)"; ≤25 sətir — `forensics.OFFICIAL_MAX_ROWS`, `official_dataframe`-də də qoruyucu (30 tapıntılı bundle → 25). `cli.py` keşsiz: **7.3–9.8 san** (daxili ölçmə, 9 variant), testdə hər biri ≤60 san (divar vaxtı) |
| 2. Kor test | `scripts/kor_test.py` — EnerjiGöz `tests/bench.py` (main, `git show` ilə oxundu, toxunulmadı) metodikası: eyni seed-lər (1000–1069), eyni 8 tip və çəkilər, eyni inyeksiya və rəsmi qiymətləndirmə; təmiz bina Voltİz baza modelindən. **Nəticə EnerjiGöz-dən pisdir → DAYANDIM, düzəltməyə çalışmadım** |
| Yoxlama | qızıl nüsxə FƏRQ YOX; 52/52 (+9); `yoxla` 0 xəta. `test_ingest_norm` fixture-una `occ` sütunu əlavə olundu (yoxlamalar eyni qaldı — yeni OCC_MISSING xəbərdarlığı iş günü testinə qarışmasın) |

Kor test — yan-yana:

| Göstərici | Voltİz (08.12, `scripts/kor_test.py`) | EnerjiGöz (main, 07.12) |
|---|---|---|
| Ssenari / həqiqi anomaliya | 70 / 194 | 70 / 194 |
| Tapılma % | **61.3%** | 94.0% |
| kVt·s ±30% daxilində % | **52.6%** | 90.0% |
| Ssenari başına yanlış sətir | **0.00** | 0.10 |
| Anomaliyasız ssenarilərdə yanlış sətir (12) | **0.00** | 0.42 |
| Səbəb təsnifatı % (uyğun kodu olan tiplər, 86 tapılmış) | 58.1% | ölçülməyib |
| Zəif nasazlıq tapma % (0.5× / 1× / 2× küy std, 40 hər biri) | 2.5% / 37.5% / 50.0% | ölçülməyib |
| 70 ssenarinin ümumi vaxtı | 222.9 san (3.2 san/ssenari, keşsiz) | — |

Tip üzrə (Voltİz):

| Tip | Say | Tapıldı | Təsnifat düz | Qeyd |
|---|---|---|---|---|
| izahsız artım | 33 | 33 (100%) | — | Voltİz-də "izahsız" kodu yoxdur; temperatura görə SIMUL_HC 11, OVERHEAT 8, COOL_SETPOINT 8, HEATER 6 |
| qızdırıcılar | 12 | 12 (100%) | 11/12 | |
| freon sızması | 33 | 25 (76%) | 14/25 | 11-i COOL_SETPOINT kimi; 8 buraxılıb (avq–sen, kiçik) |
| gecə kondisioneri | 29 | 18 (62%) | 13/18 | 11 buraxılıb (8–25 kVt, gecə həddi 900 kVt·s / z 2.8) |
| həftəsonu rejimi | 20 | 12 (60%) | 12/12 | qismən il (60–180 gün) — 8 buraxılıb; WEEKEND yalnız bütün il üçün |
| periodik boyler | 41 | 19 (46%) | 0/19 | **15-də CYCLING tapılıb, amma hissə "gecə"** — rəsmi qayda "bütün gün" tələb edir → sayılmır |
| axşam işığı | 17 | 0 (0%) | — | Voltİz-də axşam (18–22) pəncərəsi yoxdur |
| sıçrayış | 9 | 0 (0%) | — | Voltİz-də bir günlük sıçrayış detektoru yoxdur |

Qeyd: fərqin əsas hissəsi (a) rəsmi "günün hissəsi" etiketindən — CYCLING həmişə "gecə" yazılır, (b) Voltİz-də olmayan detektorlardan (axşam, sıçrayış), (c) qismən-il həftəsonu rejimindən gəlir. Yanlış sətir Voltİz-də 0-dır (EnerjiGöz 0.10 / 0.42). Zəif nasazlıq: 0.5× küydə praktik olaraq görünmür, 2×-də yarısı.

Açıq risklər / komanda qərarı (P1): rəsmi cədvəl hansı mühərrikdən? Kor testə görə EnerjiGöz tapmada xeyli üstündür (94% vs 61%), Voltİz yanlış həyəcanda üstündür (0 vs 0.10). Düzəliş yolları (edilməyib, təsdiq gözləyir): CYCLING üçün "bütün gün" hissəsi, axşam pəncərəsi, sıçrayış detektoru, qismən-il WEEKEND — hər biri A/B qızıl nüsxəsini dəyişə bilər. Sonluq addımları (DEMO_HAZIRLA, server restart) DAYAN səbəbindən icra edilmədi; server T8 kodu ilə işləyir, demo bazası T8-dəndir.


## T10 — Brauzer auditi düzəlişləri · 08.12.2026 14:45 · `e11b452`
| Bənd | Nəticə |
|---|---|
| 1. Pasport | (a) NK Qərar №168 (09.06.2026) — "Enerji effektivliyi informasiya sisteminin (EEİS) Əsasnaməsi"; A–G başlığından çıxarıldı → "Şərti A–G şkala (nümunəvi)", alt mətn: rəsmi siniflər "Binalar üçün minimum enerji effektivliyi Normaları"ndadır (sinif hədlərinin mənbəyi kodda yoxdur). "✓ Tam Uyğun" → "Məlumat hazırlığı" (EEİS formatına ixrac iddiası yoxlanmayıb). (b) "EEF ≥20% kapital qrant" silindi → Fond (2024, ETA): güzəştli kredit 15 ilədək, 5%, 10 mln AZN-dək; Dünya Bankı Super ESCO təklifi (iyun 2026) — API `recommendation`, UI, tam Excel etiketi, README. (c) "LBNL dünya medianı 4–9%" silindi. Açar adı `eef_20pct_analysis` (və `eef_threshold_pct: 20.0`) uyğunluq üçün qalıb, UI-da göstərilmir |
| 2. WEEKEND qrafiki | Yeni `forensics.weekend_night_compare` → `hourly_profile.night_compare` (yalnız WEEKEND): gecə saatları, insan sayı və temperatur zolağı = iki qrupun 10–90% kvantil kəsişməsi (datadan), yalnız hər iki qrupda olan saatlar. A: 4–6 nəfər, 0.2…24.5°C, 125 qeyri-iş / 228 iş günü, saat 00–07 (axşam iş günləri insan sayı zolaqdan kənardır), fərq **+6.6 kVt**. UI: iki xətt + terra fərq zolağı + "Fərq: +N kVt", y oxu 0-dan. Tapıntının özü (19 241 kVt·s) dəyişmədi. Sübut mətnindəki +6.4 kVt baza modelindən, +6.6 xam ölçmədən — yaxın, eyni deyil |
| 3. Boşluq | Sol "Problemlər" paneli sticky (`top:12px`, `max-height: 100vh−24px`), dar ekranda statik |
| 4. Keçid | `?bolme=forensics&tapinti=N` Forensika-da N-i açır; `?tapinti=N` (bölməsiz) və `?bolme=twin&tapinti=N` əvvəlki kimi 3D |
| 5. Telegram | UI, server 400 mesajı, gateway xətası: "Telegram qoşulmayıb (administrator tokeni təyin etməlidir)"; hero 2-ci addım "Telegram qoşulmayıb"; `#btnSyncTg` və hər sətrin "Telegram" düyməsi deaktiv + tooltip (headless Edge-də yoxlandı) |
| 6. Gantt | x oxu datanın dövrü ilə bitir (`date_end 23:59`) — "Yan 2026" işarəsi yoxdur |
| 7. Saatlıq | Defolt — ən böyük (WEEKEND-dən başqa) tapıntının ilk 14 günü (A: №4, 23.06–07.07); rangeselector "1 həftə · 2 həftə · 1 ay · Bütün il"; çəkiliş sırası: israf sahəsi (terra 25%, "Saatlıq israf") → faktiki (qara 1.2px) → gözlənilən (#5F7A99 nöqtəli 1.6px); № zolaqları; ≥31 gün görünəndə gündəlik maks/min zərf, qısa aralıqda saatlıq; gün işarələri AZ ay adları ilə; rəqəmlər `hourly_series`-dən |
| Yoxlama | qızıl nüsxə: yalnız mətn (EEF) + yeni açar (`night_compare`) → yeniləndi, FƏRQ YOX; 52/52; `yoxla` 0 xəta (1 xəbərdarlıq — P2 tokeni); headless Edge (CDP): Forensika №1, Saatlıq 14 gün və Bütün il, Pasport, İnsident; `styles.css?v=19`, `app.js?v=23` |

## T11 — P1 Variant C: EnerjiGöz mühərriki Voltİz-in içində · 09.12.2026 · `5c3abde`
| Bənd | Nəticə |
|---|---|
| 1. Kopya | `voltiz/engine_eg/{baseline,building,detect,findings}.py` — main `fe414f6`-dən **dəyişdirilmədən** (`git show`), hər faylın 1-ci sətrində mənbə; yalnız numpy/pandas — yeni paket yoxdur. main-ə toxunulmayıb |
| 2. Adapter | `voltiz/engine.py`: `VOLTIZ_ENGINE=enerjigoz` (defolt) \| `voltiz`; `forensics.run_forensics` seçir. EnerjiGöz cədvəli → Voltİz `FindingRecord` (kod, dövr, hissə, saatlar, kVt·s, səbəb + "(fərziyyə)", sübut, əminlik, xəbərdarlıq günü EnerjiGöz `savings`-dən). Yoxlama siyahısı, məsul, "nə etməli", 3D sistemi — Voltİz kataloqundan; yeni kodlar NIGHT_HEAT, LOW_OCC, UNEXPLAINED, SPIKE kataloqa, `CODE_INFO`-ya və `FINDING_SYSTEMS`-ə əlavə olundu. Qrafiklər (gün profili, hava, WEEKEND gecə müqayisəsi), M&V aktları və 3D Voltİz baza modeli ilə həmin epizodlar üzərində. `/api/health → engine` |
| Sürət | EnerjiGöz baza modeli ardıcıl 69 san (A) idi. Grid axtarışı (`_search`, vaxtın ~75%-i `lstsq`) Voltİz-in proses hovuzunda paralel: hər nöqtə eyni funksiyalarla, ən yaxşı nöqtə orijinal sıra ilə seçilir (test: paralel = ardıcıl). A 14 san, B 6 san (keşsiz); nəticə diskdə keşlənir (`data/model_cache/eg_*.json`) |
| 3. Kor test | `scripts/kor_test.py --engine enerjigoz` — təmiz bina main `tests/bench.py` ilə eyni üsul (EnerjiGöz baza modeli − həftəsonu fərqi), eyni seed/inyeksiya. **94.3% / 90.2% / 0.10** (şərt ≥92 / ≥88 / ≤0.15 ✓) |
| 4. A binası | 7 sətir, **93 964 kVt·s** — main ilə 0% fərq; rəsmi cədvəlin 7 sütunu main-in `outputs/Tapintilar_cedveli.csv`-i ilə hərf-hərf eyni (səbəbə yalnız "(fərziyyə)" əlavə olunur) — `tests/test_engine.py` |
| 5. Qızıl nüsxə | A və B yeni mühərrik nəticəsi ilə yeniləndi (icazə: 3 və 4 ödənib); CLAUDE.md qayda 1, VEZIYYET P1 → həll edildi |
| 6. Portfel | `portfel_qur.py` yenidən: 205 san. 51/51 yerləşdirilmiş nasazlıq tapıldı; tapıntı sayı 51 → 79 (EnerjiGöz yükü hissələrə bölür: gecə/axşam/səhər); **13 sətir heç bir yerləşdirilmiş nasazlıqla üst-üstə düşmür** (əsasən 190–460 kVt·s "axşam", bir CONSTANT 1 104 kVt·s); 6 təmiz obyektdən 5-də 0, Obyekt-046-da 1 kiçik sətir (NIGHT_AC axşam, 221 kVt·s). Sintetik cəmi israf 500 874 → 529 481 kVt·s. DEMO_HAZIRLA: №3 SIMUL_HC və №4 CHILLER_DEGRADE nömrələri dəyişmədi |
| 7. Yeni dataset | 8 variant (+h xəta) `test_yeni_dataset` keçir; `cli.py` keşsiz **24.8–28.4 san** (əvvəl 7–10 san); a/b/c/d → 93 964, e 93 795, f 94 187 (8 sətir), g 88 918 (14 sətir — iş günü təqvimdən), h → kod 2 |
| Canlı Sınaq | Ssenari 2 "dövri boyler" EnerjiGöz ilə ±30% keçmirdi (yük gecə/axşam/səhər sətirlərinə bölünür, "gecə" sətri −72%). Komanda qərarı: ssenari main-in "periodik boyler" tipinə uyğunlaşdırıldı (sutka boyu hər 3 saat, hissə "bütün gün"). Köhnə pəncərə (07–24.03) Novruzu kəsir → −31%; pəncərə 7 gün əvvələ (28.02–17.03) çəkildi. Sürüşmə ölçməsi (10 pəncərə): −28 g +1.7%, −14 g −15.9%, −7 g −2.8%, 0 −31.0% ✗, +7 g −20.8%, +14 g −32.9% ✗, +28 g +2.3%, +60 g −1.0%, +120 g −13.4%, +200 g +0.7% — uğursuzların hər ikisi Novruzu kəsir (VEZIYYET P14). 4 ssenarinin hamısı keçir |
| Yoxlama | qızıl nüsxə FƏRQ YOX (yeniləndikdən sonra); **61/61** (+9 `test_engine`); `yoxla` 0 xəta |

Kor test — yan-yana:

| Göstərici | Voltİz köhnə (08.12) | Voltİz + EnerjiGöz mühərriki (09.12) | main EnerjiGöz (07.12) |
|---|---|---|---|
| Tapma % | 61.3 | **94.3** | 94.0 |
| kVt·s ±30% % | 52.6 | **90.2** | 90.0 |
| Yanlış sətir / ssenari | 0.00 | **0.10** | 0.10 |
| Anomaliyasız ssenarilərdə yanlış sətir (12) | 0.00 | **0.42** | 0.42 |
| Səbəb təsnifatı % | 58.1 (86 tapılmış, uyğun kodu olan) | **68.9** (183 tapılmış, ciddi kod uyğunluğu) | ölçülməyib |
| Zəif nasazlıq 0.5× / 1× / 2× | 2.5 / 37.5 / 50.0 | **7.5 / 82.5 / 97.5** | ölçülməyib |
| 70 ssenari vaxtı | 222.9 san | 405.2 san (5.8 san/ssenari, keşsiz) | — |

Tip üzrə (EnerjiGöz mühərriki): axşam işığı 17 — 100% / ±30% 100% / təsnifat 7/17; freon 33 — 79 / 73 / 14/26 (12-si COOL_SETPOINT); gecə kondisioneri 29 — 100 / 100 / 29/29; həftəsonu 20 — 95 / 85 / 19/19; izahsız artım 33 — 100 / 100 / 8/33 (temperatura görə SIMUL_HC/OVERHEAT/COOL_SETPOINT yazılır); periodik boyler 41 — 93 / 83 / 33/38; qızdırıcılar 12 — 100 / 100 / 11/12; sıçrayış 9 — 100 / 100 / 5/9. 94.3 vs 94.0: təmiz bina Voltİz ingest-i ilə oxunur (main `data.load`), fərq bir anomaliyadır.

A və B əvvəl / sonra:

| Göstərici | A əvvəl (Voltİz) | A sonra (EnerjiGöz) | B əvvəl | B sonra |
|---|---|---|---|---|
| Tapıntı sayı | 7 | 7 (kodlar eyni; №2 16→21.01, №7 04→12.11 başlayır) | 2 | 3 (+ NIGHT_SCHED gecə 06–24.10, 942 kVt·s) |
| kVt·s | 93 646 | 93 964 | 8 076 | 9 103 |
| % | 7.8 | 7.8 | 1.6 | 1.9 |
| AZN | ≈11 706 | ≈11 746 | ≈1 009 | ≈1 138 |
| Qənaət (ehtiyatlı–gözlənilən), AZN/il | 4 980–8 222 | 4 563–7 707 | 480–814 | 549–919 |
| Aktlar | 7 epizod: 5 ölçülən — 3 normallaşdı, 2 tədbirlə təsdiq | eyni | 2: 2 normallaşdı | 3: 3 normallaşdı |

## T12 — Kor test kartı · 09.12.2026 · `55ebb75`
| Bənd | Nəticə |
|---|---|
| Kart | Canlı Sınaq bölməsinin başında `#korTestCard` (defolt `hidden`): tapma %, kVt·s ±30% %, yanlış sətir/ssenari + anomaliyasız ssenarilərdə, səbəb təsnifatı %, zəif nasazlıq 0.5× / 1× / 2×; hər birinə ⓘ izah. Alt mətn: "{N} təsadüfi ssenari, mühərrik cavabı bilmir · {M} yerləşdirilmiş nasazlıq" — N və M də fayldan |
| Mənbə | `GET /api/kor-test` ← `data/kor_test.json` (yalnız `kor_test.py --engine enerjigoz` tam qaçışı — 70/12/20 — yazır). Fayl yoxdursa və ya `engine ≠ enerjigoz` → 404, kart gizli: köhnə 61.3% UI-da göstərilə bilməz (test) |
| Yoxlama | qızıl nüsxə FƏRQ YOX; 63/63 (+2); `yoxla` 0 xəta; headless Edge: kart görünür, 94.3 / 90.2 / 0.10 / 68.9 / 7.5·82.5·97.5; `styles.css?v=20`, `app.js?v=25` |

## Sonda — nümayiş bazası və yekun yoxlama · 09.12.2026
| Addım | Nəticə |
|---|---|
| `demo_hazirla.py` | server bağlı; köhnə baza → `data/_arxiv/voltiz_20261209_090029.db`; A 7, B 3 tapıntı; №3 tədbir 06.05.2025 (Baş energetik), №4 tədbir 17.07.2025 (Soyutma servis podratçısı) → M&V "7 epizoddan 5-də sayğac normala qayıtdı · 2-i tədbirlə təsdiqli" |
| Server | yenidən açıldı; `/api/health` ok, `engine.active = enerjigoz` (mənbə `fe414f6`) |
| Uyğunluq (A) | Dashboard, Forensika, İnsident, M&V aktları və `cli.py` — eyni 7 tapıntı (kod, başlanğıc, son) |

## T13-1..4 — 3D şəffaflıq qatı, saat-saat təkrar, tövsiyə kartı, komanda faylları · 09.12.2026 · `364d8ff`
Qeyd: T13-0 (audit) T13-1..4 bitib test olunduqdan sonra gəldi — ona görə T13-0 ayrıca commit kimi bunun **üzərinə** gəlir (aşağıda).

| Bənd | Nəticə |
|---|---|
| 1. Şəffaflıq | `twin.py`: `anomaly_index` sabitləri (25+70·…, 12.0, 18+65·…, 15+55·…) silindi. İsraf **yalnız tapıntılardan**: hər tapıntının kVt·s-i öz saatlarına (dövr ∩ `hours_list` ∩ `wd_in/nw_in`) ölçülmüş artığa mütənasib paylanır (cəm dəqiq `waste_kwh`), sistemə (kataloq; SIMUL_HC 50/50), node-lara `node_shares` ilə (= `compute_floor_load` qaydaları, test). İndeks = israf ÷ gözlənilən, %. Tapıntı yoxdursa 0 (test). İnvariant A: tapıntılar 93 964.4 = node-lar 93 964.4 kVt·s; B: 9 103.1 = 9 103.1 |
| Mənşə | Hər dəyərin yanında `prov`: `olculub`, `model`, `pay`, `ferziyye`, `norma` + `giris` (sahə/mərtəbə/otaq — bunlar ölçülmür, fərziyyə də deyil, ona görə 6-cı nişan). UI: 3D altında legend, cədvəl başlıqlarında, klik panelində, hadisə lentində rəngli nişanlar |
| Klik | 3D-də mərtəbə (Daxili görünüş) və ya avadanlıq → "Bu rəqəm necə alındı?": gözlənilən / israf / indeks, israf zənciri, gözlənilən istehlak, norma (fayl varsa), `Forensika-da aç →` (`?bolme=forensics&tapinti=N`). Otaq səviyyəsi yox — "sensor lazımdır" |
| 2. Təkrar | `GET /api/workspaces/{id}/replay?start=YYYY-MM-DD&days=N` (N 1–31, əks halda 400). A, 14 gün: 336 saat, 77 KB, **0.02 san**. UI: ▶/⏸, sürət (1 gün/san, 1 həftə/san), tarix, sürgü; mərtəbə/avadanlıq rəngi saat-saat, aktiv tapıntının sistemi terrakota pulsasiya (kamera tərpənmir), hadisə lenti (başladı / günün zirvəsi / son gün + tövsiyə), silinməz SİMULYASİYA banneri |
| 3. Tövsiyə | `GET /tovsiye`: hər tapıntı üçün kimə, nə etməli, nə vaxt, necə yoxlanır, qoruyucu qayda, gözlənilən qənaət (M&V `episode_breakdown` ehtiyatlı–gözlənilən, "proqnoz; ölçülmüş qənaət deyil"), mənbə hər sahədə. Forensika-da kart; "Telegram-a göndər" token yoxdursa deaktiv. Şablon `data/tovsiye/katalog.json`: 15 kod, mətnlər kataloqdan, `menbe` boş → status "şablon" |
| 4. Komanda faylları | `voltiz/komanda.py` + `GET /komanda`; başlıqlı boş şablonlar `data/norma/cihaz_normalari.csv`, `data/norma/sensorlar.csv`, `data/kalibrasiya/ferziyye.json`; `docs/KOMANDA_FAYLLARI.md`. Fayl yoxdursa "komanda faylı gözlənilir"; `menbe` boş sətir rədd; qüsurlu JSON → "qüsurlu", çökmə yox (test) |
| Yoxlama | qızıl nüsxə: yalnız twin (yeni açarlar `provenance`, `waste_map`, `prov`, `index_basis`; `anomaly_index` yeni metod) → yeniləndi; dashboard/forensics/incidents/mv FƏRQ YOX. 74/74 test (+11 `test_twin_seffaf`), `yoxla` 0 xəta |

## T13-0 — Audit düzəlişləri (Chrome 09.12 09:30) · 09.12.2026
### P0 — 3D simulyasiya sayğacla saatlıq uzlaşır
`twin.simulate_columns`: illik pay miqyasından sonra hər saat əmsalı = baza(saat) ÷ Σ şablon(saat) → Σ sistemlər = baza modeli (max nisbi xəta 6·10⁻¹⁶). Yeni sabit yoxdur. İsraf ayrıca qatdır (T13-1). `calibration_r2` silindi → `building_meta.share_fit` (illik pay uyğunluğu) və `share_fit_max_abs_pp`.

| Göstərici (yay iş günü, iyun–avqust, 14:00) | A əvvəl | A sonra | B əvvəl | B sonra |
|---|---|---|---|---|
| Σ 6 sistem (3D), kVt | 718.4 | **494.7** | 281.8 | **217.0** |
| Çiller/VRF, kVt | 575.2 | 395.5 | 222.9 | 171.5 |
| Sayğac ortası (eyni tip gün/saat), kVt | 555.0 | 555.0 | 215.5 | 215.5 |
| Baza modeli ortası, kVt | 494.7 | 494.7 | 217.0 | 217.0 |
| R² (köhnə) → max pay fərqi | 0.704 | 6.87 f.b. | 0.846 | 4.83 f.b. |

Auditdəki 523.9 / 467.2 kVt fərqli kəsikdir (profil adı "İyul" idi, hesablama isə iyun–avqust ortasıdır) — profil adları düzəldildi: "Yay iş günü (iyun–avqust)", "Qış iş günü (dekabr–fevral)", "Qeyri-iş günü (həftəsonu və bayram)". Brauzerdə 3D 14:00 cəmi **495 kVt** (≤ 524 ✓).

İllik pay: alt-sayğac → simulyasiya (faiz bəndi):

| Sistem | A alt-sayğac | A sim | fərq | B alt-sayğac | B sim | fərq |
|---|---|---|---|---|---|---|
| Çiller/VRF | 32.57 | 25.70 | −6.87 | 32.60 | 27.77 | −4.83 |
| AHU/VAV | 21.83 | 26.95 | +5.12 | 21.80 | 26.26 | +4.46 |
| Qazanxana/nasoslar | 14.29 | 11.02 | −3.27 | 14.30 | 11.54 | −2.76 |
| Fərdi qızdırıcılar | 12.47 | 13.25 | +0.78 | 12.50 | 13.57 | +1.07 |
| İşıq/lift/İT | 10.36 | 13.21 | +2.84 | 10.30 | 12.25 | +1.95 |
| Server | 8.48 | 9.88 | +1.40 | 8.50 | 8.61 | +0.11 |

UI: 3D alt başlığında "illik paylar alt-sayğacdan ən çox N faiz bəndi fərqlənir", avadanlıq cədvəlində hər sistem üçün "simulyasiyada X% (±f.b.)".

**⛔ Bir yoxlama keçmir — test əlavə edilmədi, qərar komandada:** "tipik profillərdə hər saat Σ ≤ sayğac ortası × 1.05". Σ sim = baza modeli olduğundan bu, baza modelinin özünü yoxlayır: A-da iş günü axşamları Voltİz baza modeli sayğac ortasından yüksəkdir — yay 20:00 47.2 / 43.9 = **1.08**, 21:00 1.03; qış 21:00 1.07, 22:00 1.07, 23:00 **1.09**. B: max 1.024 (keçir). Həddi yumşaltmaq qadağandır, baza modelinə toxunmaq rəqəmləri dəyişir → dayandım (bax: yekun mesaj).

### P1 — WEEKEND sübutunda bir ad, bir rəqəm
| | Əvvəl | Sonra |
|---|---|---|
| Sübut mətni (adapter, engine_eg toxunulmayıb) | "…orta 46.3 kVt, iş günü gecəsi 38.5 kVt; **fərq +6.8 kVt** × 24 saat…" | "…orta 46.3 kVt, iş günü gecəsi 38.5 kVt; **həftə-həftə cütlənmiş fərq +6.8 kVt** × 24 saat…" |
| Qrafik başlığı | "Fərq: +6.6 kVt" (sadə orta, 4–6 nəfər, 00–07) | "**Həftə-həftə cütlənmiş fərq: +6.8 kVt**" (`engine_gap_kw`, sübut mətnindən) |
| Qrafikin öz fərqi | — | "iki orta arasındakı sadə fərq: +6.3 kVt" (`mean_diff_kw`, 00–04, 2–6 nəfər, −0.8…23.5 °C) |
`test_engine`: "həftə-həftə cütlənmiş" yeganə icazəli əlavədir, qalan 7 sütun main ilə hərf-hərf eyni; qrafik rəqəmi = sübut rəqəmi (test).
Qızıl nüsxə: forensics-də yalnız WEEKEND sübut mətni və `night_compare` (qrafik datası: `gap_kw` → `mean_diff_kw` + `engine_gap_kw`, saatlar 00–04, 2–6 nəfər) dəyişdi; tapıntıların bütün başqa sahələri (kVt·s, AZN, tarix) eynidir (yoxlanıb). Bu, P1-in özünün tələbidir.

### P3 — "indi / canlı / real vaxt" auditi
| Yer | Əvvəl | Qərar |
|---|---|---|
| 3D "İndi enerji haradadır?" | statik | "Enerji haradadır? · Tipik yay iş günü (iyun–avqust) · 14:00 — simulyasiya" (profil və saatdan); təkrarda "2025 datasının təkrarı · 27.06 14:00 — simulyasiya" |
| T13 təkrar düyməsi/legend | "Canlı təkrar" | "Saat-saat təkrar", "Təkrar (2025 datası)" — canlı deyil |
| İş Masası eyebrow | "Canlı analiz · On-Prem" | "Lokal analiz · On-Prem" |
| app.js şərhi | "hamısı canlı datadan" | "hamısı sayğac datasından" |
| Canlı Sınaq bölməsi, "▶ Canlı İnyeksiya Sınağını Başlat", audit "Canlı sınaq" | — | qalır: düymə basılanda həqiqətən o an hesablanır |
| M&V "…portfel miqyası canlı yenilənir" | — | qalır: sahə dəyişəndə o an yenilənir |
| "11 dekabr canlı dataseti/hakaton faylı", "C binası — Canlı Final" | — | qalır: final günü canlı veriləcək fayl |
| "real vaxtda otaq səviyyəsi üçün sensorlar lazımdır" | — | qalır: real vaxtın OLMADIĞINI deyir |

### P4 — M&V "Tədbir işlədimi?"
Faiz həmişə faktiki: №2 "569 → 26 kVt·s/gün · **−95%**" (əvvəl "≈ −100%"). "✓ normal həddə" ayrıca yaşıl nişan kimi statusun yanında, faizi əvəz etmir.

### setPointerCapture jurnal qeydləri
`logs/client_errors.log`-dakı 6 "setPointerCapture … No active pointer" xətası ekran yoxlamasında JS-dən göndərilmiş **süni** `PointerEvent`-lərdən idi (OrbitControls həmin pointerId-ni tapmır). Jurnal arxivləndi (`logs/_arxiv/20261209_095253/`), yoxlama CDP `Input.dispatchMouseEvent` ilə **real siçan klikləri** ilə təkrarlandı: Mərtəbə 12, Mərtəbə 5 və "Çiller + VRF · dam" klikləri "Bu rəqəm necə alındı?" panelini açdı (Çiller: gözlənilən 288 832, israf 52 875 kVt·s, indeks 18.3%, 4 tapıntı zənciri) — `client_errors.log` yaranmadı (0 qeyd).
Klik zəncirində "baza modeli × alt-sayğac payı 32.6%" mətni P0-dan sonra yanlış idi → "baza modeli hər saat sistemlərə bölünüb (illik pay: simulyasiyada 25.7%, alt-sayğacda 32.6%)" (rəqəmlər `share_fit`-dən).

## T13-5 — What-if və model etibarlılığı kartı · 09.12.2026
| Bənd | Nəticə |
|---|---|
| What-if | `GET /api/workspaces/{id}/whatif` (`twin.whatif`): baza modelinin Th/Tc balans nöqtələri sürüşdürülür, β əmsalları eyni — **yeni fit yoxdur** (test: model dəyişmir). Addımlar ±1, ±2 °C; `ferziyye.json`-da komanda diapazonu varsa onun min/max-ı da əlavə olunur (nişan "norma"). Nişan: "MODEL PROQNOZU — ÖLÇÜLMƏYİB", mənşə model + fərziyyə (balans nöqtəsi setpoint ilə 1:1 sürüşür). 0.04 san |
| A nəticəsi | soyutma +1 °C → **−25 187 kVt·s/il (−2.24%, ≈ −3 148 AZN)**; +2 °C → −48 004; isitmə −1 °C → −14 151 (−1.26%); baza 1 123 853 kVt·s/il |
| B nəticəsi | soyutma +1 °C → −12 579 (−2.61%); isitmə −1 °C → −7 872 (−1.63%) |
| İş qrafiki | ±saat üçün proqnoz **verilmir** — baza modelində iş saatları rejim sərhədidir, sürüşdürmək yeni fit tələb edir (UI-da yazılıb) |
| G14 kartı | Rejimlər üzrə CV(RMSE), NMBE, R², saat, keçir/keçmir — mövcud `model.validation` dəyərləri (A: iş saatları 7.37% / 0.015%, bütün saatlar 10.78% / 0.002%, hamısı keçir); hədlər baseline.py ilə eyni (CV ≤ 30%, |NMBE| ≤ 10%) |

## T13 — yekun (7 bənd)
**1) Commit-lər**
| Addım | Commit |
|---|---|
| T13-1..4 (şəffaflıq, təkrar, tövsiyə, komanda faylları) | `364d8ff` |
| T13-0 (audit: saatlıq uzlaşma, WEEKEND, "indi/canlı", M&V faiz) | `eca151f` |
| T13-5 (what-if, G14) + sənədlər | ae370fe |

**2) anomaly_index əvvəl / sonra (A, mərtəbə × qanad)**
| Mərtəbə | Şimal | Cənub | Şərq | Qərb/Server | → T13-1 (hamısı) | → T13-0 (hamısı) |
|---|---|---|---|---|---|---|
| 1 | 35.3 | 75.8 | 36.2 | 12.0 | 1.48 | **1.26** |
| 2 | 36.1 | 77.5 | 36.2 | 36.2 | 4.99 | **4.18** |
| 6 | 39.0 | 84.5 | 36.2 | 36.2 | 4.99 | **4.18** |
| 12 | 43.5 | 95.0 | 36.2 | 36.2 | 4.99 | **4.18** |
Əvvəl 12–95 arası sabitlərlə uydurulmuş "bal" idi; indi israf ÷ gözlənilən, % — mərtəbədə yalnız WEEKEND (AHU payı 1/13) və HEATER (qızdırıcı payı 1/12) var, çiller/qazan israfı dam/zirzəmi node-larındadır (çiller 18.3%, qazanxana 12.4%). Qanadlar eynidir: qanad üzrə bölgü üçün məlumat yoxdur (`index_basis`). 1-ci mərtəbə aşağıdır — gözlənilən yükə server otağı daxildir.

**3) Təkrar vaxtı** — `/replay?start=2025-06-23&days=14`: 336 saat, 77 KB, 0.02 san (hədd < 2 san); 32 gün → 400.

**4) Klik zənciri nümunəsi (real siçan, Çiller + VRF · dam)** — gözlənilən 288 832 kVt·s [model, pay, fərziyyə], israf 52 875 [ölçülüb, fərziyyə], indeks 18.3%:
№3 Eyni anda isitmə və soyutma 13 583 kVt·s [ölçülüb: faktiki − baza] → sistem çiller × 50% [fərziyyə] → bu node-a 100% [fərziyyə: bina.json "damdakı çiller/VRF markerinə"] = 6 791; №4 22 557 → 100% → 100% = 22 557; №5 4 946; №6 18 580; cəmi 52 875 · hər birində "Forensika-da aç →".

**5) Komanda faylları** — oxunur: `data/tovsiye/katalog.json` (status "şablon": 15 kod, mənbə boş). Gözlənilir (yalnız başlıq): `data/norma/cihaz_normalari.csv`, `data/norma/sensorlar.csv`, `data/kalibrasiya/ferziyye.json`. Qüsurlu fayl testlə yoxlanıb (rədd + xəbərdarlıq, çökmə yox).

**6) Nə edilmədi və niyə**
| Nə | Niyə |
|---|---|
| "Σ ≤ sayğac ortası × 1.05" testi | A-da iş günü axşamları (20–23) baza modeli sayğacdan 3–9% yüksəkdir (Σ sim = baza). Həddi yumşaltmaq qadağan, baza modelini dəyişmək rəqəmləri dəyişir → qərar komandada (P15) |
| Otaq səviyyəsi | tapşırıq üzrə yox — "sensor lazımdır" |
| Qanad üzrə bölgü | məlumat yoxdur; voxel qanadları mərtəbə dəyərini təkrarlayır |
| İş qrafiki what-if | yeni fit tələb edir (T13-5 "yeni fit yox") |
| Norma müqayisəsi, sensor planı | kod hazırdır; komanda faylları boşdur → UI "gözlənilir" |
| Forensics qızıl nüsxəsi "FƏRQ YOX" | P1 WEEKEND mətni və qrafik datasını dəyişməyi özü tələb edir — tapıntı rəqəmləri eyni |

**7) Dürüstlük** — UI-da "ölçülüb" nişanı yalnız baş sayğac dəyərlərində (faktiki, faktiki − model) var; mərtəbə/avadanlıq israfı həmişə "ölçülüb + **fərziyyə**" (test: hər node-da fərziyyə). Qalan risklər: (a) israfın saatlara paylanması Voltİz baza modelinin artığına mütənasibdir, kVt·s isə EnerjiGöz mühərrikindəndir — cəm dəqiq eynidir, saat forması Voltİz modelindəndir; (b) hadisə lentindəki "gözləniləndən +N%" sistem səviyyəsində simulyasiya payına nisbətdir (gecə saatlarında böyük faiz çıxa bilər, məs. WEEKEND 02:00 +235%) — nişanı "ölçülüb, model, pay, fərziyyə"; (c) SIMUL_HC 50/50 bölgüsü fərziyyədir; (d) what-if "1:1 balans nöqtəsi" fərziyyəsidir; (e) 3D bina parametrikdir, "SİMULYASİYA" nişanı və banner qalır.

## T14 — 9.12 (claude.ai qərarları; yeni funksiya yoxdur)
Qərarlar: T13-0 WEEKEND forensika qızıl nüsxə dəyişikliyi qəbul; düymə "▶ Saat-saat təkrar" qalır; T13-5 hash-i ae370fe yazıldı (3991ce0).

### T14-1 — P15: model meyli göstərilir (variant 3)
"Σ ≤ sayğac × 1.05" yoxlaması testlərə heç əlavə olunmamışdı (T13-0-da keçmədiyi üçün) — indi qəti olaraq yoxdur; `test_08` "hər saat |Σsim − baza| ≤ 0.5%" qoruyucusunu saxlayır və əlavə yoxlayır: hər tipik profilin saatlıq cəmi = baza ortası, meyl = baza ÷ sayğac − 1.
API: `twin.typical_profiles.<gün tipi>.model_bias` = {meter_kw, base_kw, bias_pct, warn_abs_pct 5, prov [model, olculub]}. UI: "Bu rəqəm necə alındı?" panelində "Model bu saatda (yay iş günü, 14:00) sayğac ortasından 10.9% aşağıdır" (A), |X| > 5% → kəhrəba "model meyli" nişanı. Twin qızıl nüsxəsi: yalnız yeni açar (`model_bias`), qalanları FƏRQ YOX.

Ölçü (test deyil). "Tapıntısız saatlar" sütunu izah üçündür: tapıntıların israfı sayğac ortasına daxildir, baza modelinə yox.

**A binası** — iş günü 08–18 orta meyl: −6.1% · |meyl| > 5%: 14 / 72 saat

| Gün tipi | Saat | Sayğac ortası, kVt | Baza ortası, kVt | Meyl | Meyl, tapıntısız saatlar |
|---|---|---|---|---|---|
| Yay iş günü | 17:00 | 508.8 | 451.4 | −11.3% | +0.2% |
| Yay iş günü | 12:00 | 529.3 | 469.9 | −11.2% | −0.9% |
| Yay iş günü | 16:00 | 553.9 | 492.8 | −11.0% | −1.0% |
| Yay iş günü | 13:00 | 526.6 | 468.5 | −11.0% | −1.0% |
| Yay iş günü | 15:00 | 556.9 | 495.6 | −11.0% | +0.2% |

Axşam (iş günü, |meyl| > 5%): yay 20:00 +7.7%, qış 21:00 +7.0%, 22:00 +7.4%, 23:00 +8.8% — bu, baza modelinin həqiqi meylidir (tapıntısız saatlarda da qalır).

**B binası** — iş günü 08–18 orta meyl: −1.4% · |meyl| > 5%: 0 / 72 saat (ən böyük: qış iş günü 17:00 −4.9%, tapıntısız −1.9%).

Nəticə: yay günündəki −11% model xətası deyil, №4 Çiller və digər tapıntıların sayğacdakı izidir; axşam +7…9% isə modelin özünün meylidir — göstərilir, düzəliş final sonrası (VEZIYYET P15).

### T14-2 — P1: WEEKEND sübut mətni seçim iddiasına uyğun
Səbəb: `engine_eg/detect.py:122` `wd_night_kw` = bütün iş günü gecələri (filtrsiz), mətn isə "eyni hava və 2–6 nəfərlə" deyir. `engine_eg`-ə toxunulmadı; adapter (`engine.py`) iki ortanı `forensics.weekend_night_compare`-in EYNİ seçimli ortaları ilə əvəz edir (gecə 00–04, 2–6 nəfər, temperatur zolağı, tapıntının dövrü). "həftə-həftə cütlənmiş fərq +6.8" (mühərrikin rəqəmi, kVt·s bunun üzərindədir) qalır.

| | Qeyri-iş gecəsi | İş günü gecəsi | Fərq | Qrafikdə sadə fərq |
|---|---|---|---|---|
| Əvvəl | 46.3 kVt | 38.5 kVt | 7.8 | 6.3 — uyğunsuz |
| Sonra | 45.6 kVt | 39.3 kVt | 6.3 | 6.34 — eyni |

Test (`test_engine`): mətndəki iki ortanın fərqi = `night_compare.mean_diff_kw` (±0.1); rəsmi cədvəl main ilə hərf-hərf eyni, yalnız WEEKEND sübutunda iki orta və "həftə-həftə cütlənmiş" əlavəsi icazəlidir. Qızıl nüsxə: A forensics — yalnız WEEKEND sübut mətni (2 yer) və `night_compare`-də 2 yeni açar; kVt·s, tarixlər, dashboard/incidents/mv/twin FƏRQ YOX. B-də WEEKEND yoxdur.

### T14-3 — P1: təkrarda israfın saatlıq paylanması — ölçüldü, paylanma DƏYİŞMƏDİ (səbəb aşağıda), UI qeydi əlavə olundu
Diaqnoz (A, 23.06–06.07, 146 israf saatı): paylanma artıq bərabər deyildi — `finding_waste_series` tapıntının kVt·s-ini epizodun saatlarına max(faktiki − model, 0)-a mütənasib paylayır. İsrafın fərqi keçməsinin səbəbi tapıntının kVt·s-i ilə Voltİz baza modelinin həmin saatlardakı ölçülən artığının fərqidir:

| Tapıntı | Tapıntının kVt·s-i (mühərrik) | Σ max(faktiki − model, 0) epizodun saatlarında | Nisbət | Pəncərədə israf > fərq + 0.5 kVt |
|---|---|---|---|---|
| №1 Həftəsonu (WEEKEND) | 20 340 | 4 486 | 4.5× | 53 saat (bütün №1 saatları; məs. 28.06 05:00: fərq +0.94, israf 4.27) |
| №4 Çiller | 22 557 | 22 519 | 1.002× | 0 |

№1-in kVt·s-i mühərrikin həftə-həftə cütlənmiş fərqindən gəlir (qeyri-iş rejiminin modeli ilə iş günü gecəsi modelinin fərqi), Voltİz baza modelinin qeyri-iş rejimi isə həmin yükün çoxunu "normal" sayır. Cəm 4.5 dəfə böyük olduğundan heç bir saatlıq paylanma israfı ölçülən fərqin altına sala bilməz.

Spesifikasiyadakı variant ölçüldü: hər tapıntının günlük payı bərabər, gün içində max(faktiki − model, 0)-a mütənasib, çəkilər 0-dırsa bərabər:

| | İsraf saatı | israf > fərq + 0.5 kVt | israf > fərq + 0.1 kVt | 28.06 05:00 israf | Σ |
|---|---|---|---|---|---|
| İndiki (epizod üzrə mütənasib) | 146 | **53** | 134 | 4.27 | 93 964.4 |
| Gün-gün (spesifikasiya) | 146 | 123 | 125 | 7.08 | 93 964.4 |

Gün-gün bölgü №4-ün günlər arasındakı mütənasibliyini pozur (artığı az olan günə də eyni pay düşür), ona görə vəziyyət pisləşir. Qərar: paylanma dəyişdirilmədi (twin qızıl nüsxəsi FƏRQ YOX, invariant 93 964.4 qorunur). UI: təkrarın status sətrində israf ölçülən fərqi keçəndə (israf > max(fərq, 0) × 1.01 + 0.1 kVt — yalnız göstərmə üçün yuvarlaqlaşdırma dözümü, test həddi deyil) kəhrəba "epizod üzrə paylanma" nişanı və izah çıxır. №1-in kVt·s-inin Voltİz modeli ilə uzlaşması — final sonrası (P1 ailəsi; VEZIYYET-ə bax).

### T14-4 — P2: hadisə lentində "başladı/son gün" yalnız pəncərənin içində
`replay.events[].kind`: `start`/`end` yalnız tapıntının start/end tarixi pəncərənin [start, start+days) içindədirsə; əks halda `first_seen`/`last_seen` → UI "pəncərədə ilk görünmə"/"pəncərədə son görünmə" (qırıq xətli kənar). A, 23.06–06.07: əvvəl "№4 … son gün" (04.07), sonra "№4 … pəncərədə son görünmə" (№4 16.07-də bitir); №4 "başladı" 23.06 08:00 (pəncərədədir); №1 (01.01–31.12) "pəncərədə ilk/son görünmə". Test: `test_05` (№4 ilk = start, son = last_seen, `end` yoxdur; hər start/end tarixi pəncərədə).

## T15 — Final hazırlığı (alətlər)

### T15-1 — Final məşqi: `scripts/final_mesq.py` + `FINAL_MESQ.bat`
Görünməmiş bina (kor test generatoru, EnerjiGöz metodikası; seed-lər kor testdə istifadə olunmayıb: 9101–9103), münsiflərin 4 tipindən 3–6 nasazlıq → rəsmi dataset formatında CSV → keşsiz (`VOLTIZ_MODEL_CACHE=0`) `cli.py` → `Tapintilar_cedveli.csv` ↔ həqiqət (kor_test.score: dövr kəsişir, ≤2× uzun, günün hissəsi düz; ±30%; həqiqi nasazlıqla kəsişməyən sətir — yanlış). `cli.py` indi mərhələ vaxtlarını da çap edir.

| Seed | Yerləşdirilib | Rəsmi cədvəl sətri | Tapıldı | ±30% | Yanlış sətir | cli.py (keşsiz) | Baza modeli | Aşkarlama |
|---|---|---|---|---|---|---|---|---|
| 9101 | 5 | 5 | 4 | 4 | 1 | 19.9 san | 5.4 san | 10.4 san |
| 9102 | 6 | 8 | 6 | 5 | 0 | 18.8 san | 6.2 san | 8.4 san |
| 9103 | 3 | 4 | 3 | 3 | 1 | 18.5 san | 7.6 san | 8.8 san |
| **Cəmi** | **14** | 17 | **13 (93%)** | **12 (86%)** | **2 (0.67/bina)** | maks 19.9 san | | |

Tapılmayan: 9101 freon sızması 16.08–10.09 (2 373 kVt·s, kiçik). ±30%-dən kənar: 9102 gecə kondisioneri 25–31.05 (həqiqi 1 791, tapılan 1 190 = −34%). Kor testlə müqayisə (70 ssenari): tapma 94.3%, ±30% 90.2%, yanlış sətir 0.10/ssenari — burada hər binada 3–6 nasazlıq var (kor testdə orta 2.5), yanlış sətir şansı çoxdur; 3 bina statistika deyil, axının sınağıdır. Nəticə faylları: `exports/final_mesq/seed_*/` (bina CSV, `heqiqet.csv`, `cli/`, `muqayise.csv`, `cli_cixis.txt`), `exports/final_mesq/xulase.csv`.

### T15-2 — P11: internetsiz quraşdırma
- `scripts/oflayn_paket.bat` (internetli kompüterdə): sınanmış `.venv`-in versiyaları `pip freeze` → `wheels/requirements-lock.txt`, `pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312` → 18 wheel, ≈25 MB. `requirements.txt` `>=` olduğundan birbaşa ondan yükləmək sınanmamış yeni versiyalar gətirə bilərdi — ona görə lock faylı.
- `QURASDIRMA_OFLAYN.bat [venv yolu]`: Python 3.12-ni tapır (`py -3.12` və ya `python`), yeni venv, `pip install --no-index --find-links wheels -r wheels\requirements-lock.txt`, import yoxlaması.
- `wheels/` `.gitignore`-dadır.
- Sınaq (09.12): müvəqqəti qovluqda təmiz venv → 18 paket `--no-index` ilə quruldu, "Paketler yoxlandi: OK"; həmin venv-lə server (port 8092, `server.py` 8090-a bağlıdır və orada işləyən server var idi — `uvicorn.run(server.app)` eyni tətbiq): `/api/health` 200, A dashboard 200 (405 KB), `GET /` 200 və "Voltİz" var.
- **Python quraşdırıcısı paketə daxil DEYİL**: nümayiş noutbukunda Python 3.12 (64-bit) əvvəlcədən olmalıdır, yoxdursa python.org quraşdırıcısını (`python-3.12.x-amd64.exe`) ayrıca fleşkaya köçürün. Sınaq internetli kompüterdə aparıldı (şəbəkəni kəsmədən); `--no-index` pip-in indeksə müraciətini qadağan edir.

### T14-5 — P2: illik pay sapması — IPF/raking (twin qızıl nüsxəsi yeniləndi)
`twin.rake_columns`: növbə ilə sistem sütunları → illik alt-sayğac payı, saat sətirləri → baza modeli (son addım saatlardır — saatlıq uzlaşma dəqiq qalır). Yeni sabit yoxdur: hədəflər alt-sayğac payları və baza modelidir. Hədd: pay ≤ 0.5 p.b., saat ≤ 0.5%, ≤ 50 iterasiya — yığılmasa `converged=False` (testdə xəta). Nəticə `building_meta.share_rake`-də.

| | İterasiya | Maks pay sapması əvvəl | Sonra | Maks saat xətası | İnvariant (israf) |
|---|---|---|---|---|---|
| A | 7 | 6.87 p.b. (çiller 25.7% vs 32.6%) | 0.40 p.b. | 0.0000% | 93 964.4 = 93 964.4 |
| B | 5 | 4.83 p.b. | 0.43 p.b. | 0.0000% | 9 103.1 = 9 103.1 |

A, sistem üzrə illik pay (alt-sayğac → simulyasiya əvvəl → sonra): çiller 32.6% → 25.7% → 32.2%; AHU 21.8 → 26.9 → 21.9; qazanxana 14.3 → 11.0 → 14.4; qızdırıcılar 12.5 → 13.2 → 12.6; işıq/İT 10.4 → 13.2 → 10.4; server 8.5 → 9.9 → 8.5.

Yan təsir (açıq yazılır): payı düzəltmək üçün IPF yay saatlarında çillerin payını artırır, digər sistemləri sıxır. A, yay iş günü 14:00 (Σ = 494.7 kVt dəyişmir): çiller 395.5 → 449.0, AHU 52.3 → 23.6, işıq/İT 23.4 → 10.2, server 9.9 → 4.7 kVt. Aylıq orta diapazon genişlənir (məs. işıq/İT 10.7–26.6 → 6.7–24.7 kVt). Səbəb: fiziki şablon formaları ilə alt-sayğac payları tam uyğun deyil, IPF fərqi saatlara yayır. Bu, simulyasiyadır (SİMULYASİYA nişanı qalır); geri qaytarmaq bir commit-dir. Çiller node-u (3D): gözlənilən 288 832 → 361 612 kVt·s, israf indeksi 18.3% → 14.6%; mərtəbə indeksləri A 1.26/4.18 → 1.48/4.97%. Dashboard/forensics/incidents/mv qızıl nüsxəsi FƏRQ YOX.

### T15-3 — Yekun (09.12, 14:10) · tag `final-0912`
Ardıcıllıq: `yoxla.py --tests` 0 xəta (76 test, 217 san) → köhnə server (10:02-dən köhnə kodla işləyirdi) dayandırıldı → `scripts/demo_hazirla.py` (köhnə baza `data/_arxiv/voltiz_20261209_140446.db`, A 7 / B 3 tapıntı, №3 və №4 tədbirlə — M&V "təsdiqləndi", 5/7 epizodda sayğac normala qayıtdı) → server `.venv` ilə yenidən açıldı, `yoxla.py` canlı serverdə 0 xəta → push → tag.

| Commit | Tapşırıq |
|---|---|
| 3991ce0 | NOVBETI: T14/T15 + qərarlar; HESABAT T13-5 hash-i ae370fe |
| 0c2e69a | T14-1 P15: model meyli göstərilir (kəhrəba nişan > 5%) |
| 87e7ea4 | T14-2 P1: WEEKEND sübut mətni — iki orta qrafiklə eyni seçimdən |
| acf25f5 | T14-3 P1: təkrarda israf paylanması ölçüldü (dəyişmədi, səbəb yuxarıda) + "epizod üzrə paylanma" nişanı |
| 8f5a3cf | T14-4 P2: hadisə lenti — pəncərədə ilk/son görünmə |
| 125e22e | T15-1: final məşqi (final_mesq.py, FINAL_MESQ.bat) |
| 910bc27 | T15-2 P11: oflayn quraşdırma |
| dc39a51 | T14-5 P2: IPF — illik pay ≤ 0.5 p.b. |
| (bu commit) | T15-3: yekun, VEZIYYET, NOVBETI |

| Yoxlama | Nəticə |
|---|---|
| Testlər | 76/76 OK, `yoxla.py --tests` 0 xəta (1 xəbərdarlıq: Telegram tokeni boşdur) |
| Qızıl nüsxə | dashboard / incidents / mv FƏRQ YOX bütün gün; forensics yalnız WEEKEND sübut mətni (T14-2, icazəli); twin yeni açarlar (T14-1) və IPF (T14-5, icazəli) |
| Rəsmi rəqəm (A) | 7 tapıntı, 93 964 kVt·s (7.8%), ≈11 746 AZN — dəyişməyib |
| Kor test (EnerjiGöz mühərriki, 70 ssenari) | tapma 94.3%, ±30% 90.2%, yanlış sətir 0.10/ssenari (T11; aşkarlama mühərriki T14-də dəyişmədi) |
| Final məşqi (3 görünməmiş bina, 14 nasazlıq) | tapıldı 13 (93%), ±30% 12 (86%), yanlış sətir 2; keşsiz cli.py ≤ 19.9 san |
| Oflayn quraşdırma | təmiz venv `--no-index` → 18 paket, server /api/health 200 |

Açıq risklər:
1. P2 — Telegram tokeni `.env`-də yoxdur: hero dövrəsinin 2-ci addımı (məsula getdi) ✓ olmur. Yalnız istifadəçi yaza bilər.
2. P4 — №1 Həftəsonu üçün tədbir/ölçmə yoxdur ("davam edir"); nümayişdə №4 istifadə olunur.
3. P15 — baza modelinin axşam meyli (A, iş günü 20–23: +7…9%) — UI-da göstərilir, düzəliş final sonrası.
4. P16 — №1-in kVt·s-i (20 340) Voltİz modelinin ölçülən artığından 4.5× böyükdür; təkrarda "epizod üzrə paylanma" nişanı.
5. T14-5 yan təsiri — IPF yay saatlarında çiller payını artırır (14:00: 449 kVt, işıq/İT 10 kVt); simulyasiyadır, geri qaytarmaq bir commit (dc39a51).
6. Python 3.12 quraşdırıcısı oflayn paketə daxil deyil — fleşkaya ayrıca.
7. 3D və portfelin insan gözü ilə brauzer yoxlaması və nümayiş məşqi — headless Edge ekran görüntüləri ilə yoxlanılıb, real ekranda məşq qalır.

## T16 + F1 — claude.ai auditi (9.12 14:15)

### T16-1 — IPF geri alındı (revert dc39a51)
Səbəb (audit): A, yay iş günü 14:00-da server_ac 4.69 kVt, qeyri-iş günü 03:00-da 9.73 kVt — ən isti saatda gecədən az; işıq/İT 10.2, AHU 23.6 kVt — fiziki cəhətdən mümkün deyil. Kod və twin qızıl nüsxəsi T14-4 vəziyyətinə qayıtdı (`--muqayise` FƏRQ YOX); pay sapması (A maks 6.87 p.b., B 4.83 p.b.) "illik pay uyğunluğu"nda (share_fit) açıq göstərilir. T14-5 bölməsi tarixçə kimi yuxarıda qalır. Yay 14:00 A: çiller 395.5, AHU 52.3, işıq/İT 23.4, server 9.9 kVt (Σ 494.7).

### T16-2 — Model meyli yalnız tapıntısız saatlarda
`model_bias` indi hər tapıntının aktiv saatlarını (`finding_mask`: dövr ∩ saatlar ∩ gün tipi) çıxır; `n_hours` API-də, n < 10 → `null` (UI göstərmir). Mətn: "baza modeli ÷ sayğac − 1, tapıntısız saatlarda (n=…)". Twin qızıl nüsxəsi: yalnız `model_bias` (dəyərlər + `n_hours`, `min_n`); dashboard/forensics/incidents/mv FƏRQ YOX.

A, əvvəl ən böyük 5 saat → sonra:

| Gün tipi | Saat | Meyl əvvəl (bütün saatlar) | Meyl sonra (tapıntısız) | n |
|---|---|---|---|---|
| Yay iş günü | 17:00 | −11.3% | +0.2% | 32 |
| Yay iş günü | 12:00 | −11.2% | −0.9% | 32 |
| Yay iş günü | 16:00 | −11.0% | −0.9% | 32 |
| Yay iş günü | 13:00 | −11.0% | −1.0% | 32 |
| Yay iş günü | 15:00 | −11.0% | +0.1% | 32 |

A, sonra ən böyük 5: qış iş günü 23:00 +8.8%, yay 20:00 +7.7%, qış 22:00 +7.4%, qış 21:00 +7.0% (n=61 hər biri), yay 23:00 −3.9%. |meyl| > 5%: 14 → 4 saat (yalnız axşam — P15 real meyli). A qeyri-iş günü: 24 saatın hamısı göstərilmir (n=0 — №1 Həftəsonu bütün il qeyri-iş saatlarını əhatə edir). B: əvvəl maks −4.9% (qış 17:00) → sonra maks +2.4% (yay 08:00); > 5% heç biri.
Nəticə: yay günündəki "−10.9%" israfın izi idi, model meyli deyil — indi panel yay 14:00 üçün tapıntısız saatlarda meyli göstərir.

### T16-3 — What-if: "setpoint" → "balans nöqtəsi (xarici temperatur)" (Nüsrətin düzəlişi)
9 °C / 22.5 °C termostat setpointi deyil, modelin xarici temperatur üzrə balans nöqtələridir. Kart başlığı "What-if: balans nöqtəsi dəyişsə?"; sətirlər "Soyutma balans nöqtəsi +1.0 °C (xarici temperatur)"; izah sətri (fərziyyə nişanı ilə, API `thermostat_note`): "Otaq termostatının təsirini ölçmək üçün daxili temperatur sensoru lazımdır; burada balans nöqtəsinin sürüşməsi termostat dəyişikliyinin təqribi kimi götürülür (fərziyyə)." Rəqəmlər dəyişməyib (A: soyutma +1 °C → −25 187 kVt·s). `ferziyye.json` açar adları (`*_setpoint_c`) uyğunluq üçün qalır, mənası `docs/KOMANDA_FAYLLARI.md`-də izah olundu.

### F1 — Canlı sayğac axını (yeni paket yoxdur: stdlib + mövcud paketlər)
**Nə qurulub.** `POST /api/workspaces/{id}/live` (bir sətir və ya massiv, ≤ 1000; `ts` dəqiq "YYYY-MM-DD HH:00", kwh/temp/occ ədəd və aralıqda, `work` true|false; səhvdə aydın 400; `?reset=1` axını sıfırlayır) → SQLite `live_readings`/`live_alerts` → `GET …/live?hours=72`. Gözlənilən = mövcud baza modelinin proqnozu (refit yoxdur). Onlayn Page CUSUM: S = max(0, S + qalıq/σ − 0.5), S > 5 → xəbərdarlıq, sonra S = 0. Xəbərdarlıq → İnsident (№ ≥ 1001, "Növbətçi energetik") → Telegram (token yoxdursa cəhd yox, lentdə "Telegram qoşulmayıb"). Simulyator `scripts/canli_sayqac.py` / `CANLI_SAYQAC.bat` (urllib; `--suret`, `--nasazliq gece_ac|soyutma|hefte_sonu --kvt N --baslangic "YYYY-MM-DD HH"`). UI: İş Masası, hero altında "Canlı sayğac" paneli — "CANLI" nişanı (son 2 dəq data), 72 saat faktiki/gözlənilən + CUSUM (σ) zolağı h = 5σ xətti ilə, xəbərdarlıq lenti (dövr, növ + fərziyyə nişanı, kVt, insident №, Telegram vəziyyəti), k/h/σ ⓘ (mətn API-dən), qaynaq sətri; 2 san sorğu yalnız İş Masası görünəndə. 3D setLoads — atlandı (vaxt).

**Spesifikasiyadan fərqlər (səbəbi ilə):**
| Fərq | Niyə |
|---|---|
| σ rejim üzrə (iş saatı / iş saatından kənar / qeyri-iş günü), CUSUM σ vahidində | A: σ iş saatı 24.5, gecə 4.2, qeyri-iş 3.0 kVt. Bir ümumi σ ilə gecə nasazlığı gec, iş saatı küyü tez həyəcan verirdi; kVt-da toplayıb cari saatın σ-sı ilə müqayisə isə çoxlu yanlış həyəcan verdi (düzəldildi) |
| Eyni tipli xəbərdarlıq ≤ 36 sim-saat ərzində birləşir (yeni insident/Telegram yox, "N dəfə təkrarlanıb") | Hər gecə təkrarlanan nasazlıq 14 gündə ~80 insident açırdı |
| Tip kVt·s çəkisi ilə (saat sayı ilə yox) | Gecə nasazlığından sonra CUSUM "quyruğu" 07:00-da həddi keçəndə tip "iş saatı" çıxırdı |
| "14 təmiz gün → 0" testi tapıntısız pəncərədə (A 15.10–28.10) | Real il üzrə yanlış xəbərdarlıq sıfır deyil (aşağıda) — h yumşaldılmayıb |

**Ölçmə** (`live.process` ilə, il boyu tapıntısız 14 günlük pəncərələr, 7 gündən bir; nasazlıq 3-cü gündən +25 kVt; gecikmə nasazlığın ilk saatından, sim-saat):
| Bina | Nasazlıq | Pəncərə | Tapıldı | Gecikmə median / maks | İlk xəbərdarlığın tipi |
|---|---|---|---|---|---|
| A | gece_ac | 22 | 22 | 0 / 1 | gecə 21, soyutma 1 |
| A | soyutma (iş günü 10–17) | 22 | 22 | 14.5 / 79 | soyutma 5, isitmə 7, iş saatı 7, qeyri-iş 3 |
| A | hefte_sonu | 22 | 22 | 0 / 0 | gecə 20, isitmə 1, soyutma 1 |
| B | gece_ac | 37 | 37 | 0 / 0 | gecə 34, soyutma 3 |
| B | soyutma | 37 | 37 | 2 / 7 | soyutma 21, isitmə 11, iş saatı 5 |
| B | hefte_sonu | 37 | 37 | 0 / 6 | gecə 32, soyutma 4, qeyri-iş 1 |

Yanlış xəbərdarlıq (nasazlıqsız axın, unikal xəbərdarlıq): **A 1.64 / 14 gün** (22 pəncərədən 6-da 0), **B 0.24 / 14 gün** (37-dən 30-da 0). A-da iş saatı σ böyükdür (24.5 kVt), soyutma artımı +25 kVt ≈ 1σ — ona görə gec (median 14.5 saat). Tip — fərziyyə: həftəsonu nasazlığının ilk saatı şənbə 00:00-dır, o anda gecə nasazlığından fərqlənmir ("gecə"); gündüz saatları sonra ayrıca "qeyri-iş günü" xəbərdarlığı verir. Qışda iş saatına +25 kVt "isitmə" kimi təsnif olunur (xarici temperatur < balans nöqtəsi). POST ≈ 12–13 ms (test: < 200 ms).

**Nümayiş:** server açıq (`VoltIz_BASLAT.bat`) → `CANLI_SAYQAC.bat --nasazliq gece_ac --kvt 25` (defolt: A, 15.10-dan tapıntısız pəncərə, 1 sim-saat/san, nasazlıq 3-cü gün 00:00) → İş Masası: "CANLI", 00:00-da xəbərdarlıq, İnsident №1001. Tez: `--suret 0`.
Testlər: `tests/test_live.py` (5). Qızıl nüsxə FƏRQ YOX (canlı insidentlər `finding_no < 1000` süzgəci ilə xaricdir).

## T17 + F3-mini — G1–G6 komanda faylları (9.12)
Mənbə: `voltiz-data-G1-G6.zip` → `data/norma/cihaz_normalari.csv`, `data/norma/sensorlar.csv`, `data/tovsiye/katalog.json`, `data/kalibrasiya/ferziyye.json` (T13 şablonlarının yerinə), `data/qaz/qaz_parametrleri.json` (yeni). Aşkarlama mühərrikinə toxunulmayıb; qızıl nüsxə FƏRQ YOX; kor test yenidən işlədi — dəyişməyib: aşkarlama 94.3%, kVt·s ±30% 90.2%, yanlış/ssenari 0.10 (anomaliyasız 0.42, təsnifat 68.9%, zəif 7.5/82.5/97.5%).

| Alt-tapşırıq | Nə edildi | Harada |
|---|---|---|
| T17-1 | Yükləyicilər: boş `norma_deyeri` → `null` ("norma tapılmadı", 0 yox; rəqəm olmayan dəyər yenə rədd); `read_qaz` (rəqəm + mənbə yoxlaması); 5 faylın hamısı "oxundu", rədd edilən sətir 0 | `komanda.py`, 3D → komanda faylları |
| T17-2 | "Norma ilə müqayisə" paneli: A çiller/VRF **21.0** ↔ 14 (yaxşı təcrübə) / 31 (tipik); AHU + isitmə nasosları **23.3** ↔ 30 / 60 (ECON 19-da fan + nasos + idarəetmə birlikdədir). Başlıq: "İllik həcm normadan yaxşıdır — israf vaxtdadır (gecə/həftəsonu)" — hər iki qrup tipik normadan aşağı olduqda (yoxsa başqa başlıq). `orta_vt_m2` (3.01, 5.38, 6.67 Vt/m²) yalnız mətnlə; norması tapılmayan 3 sətir (isitmə nasosları, işıq/İT illik, server) "norma tapılmadı". B: 12.9 / 14.3 | 3D bölməsi, `komanda.norm_panel` |
| T17-3 | Tövsiyə kartı: kimə + nə vaxt + ilk addım; "ətraflı"da qalan addımlar, necə yoxlanır, mənbə. Katalog 15 kodun hamısında Voltİz kataloqunu üstələyir | Forensika → tövsiyə kartı |
| T17-4 | "Bunu birbaşa ölçən sensor": kod üzrə 1–2 sətir, "≈ X AZN (vahid qiymət, quraşdırmasız, AMB 09.12.2026)", boş qiymət → "mövcud BMS nöqtəsi" (SIMUL_HC, NIGHT_SCHED-in 2-ci sətri) | Forensika → tövsiyə kartı |
| T17-5 | What-if slayderi: hədlər `ferziyye.json`-dan (soyutma −1…+2 °C, isitmə −1…+1 °C, addım 0.5); mətn "termostat 1 °C ≈ balans nöqtəsi 1 °C (iş saatları, fiziki yaxınlaşma)"; fayl yoxdursa köhnə cədvəl | 3D → What-if, `twin.whatif.slider` |
| F3-mini | Yalnız HEATER kartı (`VOLTIZ_QAZ`, defolt açıq): "Elektrik qızdırıcının istiliyi 0.125 AZN/kVt·s, qazanxana istiliyi ≈0.036 (η=0.83) — 3.5× baha"; xalis qənaət alt = X·(0.125 − 0.285/(0.83·9.6)), üst = X·0.125. A №2: X = 5 355 kVt·s → **478–669 AZN**. Fərziyyə nişanı + mənbə tooltipi. İsitmə nasoslarının kVt·s-i qaza çevrilmir (test) | Forensika → №2 |

**Katalog ↔ köhnə mətn (katalog qalib gəlir — yalnız tövsiyə kartı və 3D lentində):** 15 kodun hamısında `kime` dəyişib (məs. HEATER: "Qazanxana operatoru + mərtəbə məsulları" → "İnzibati-təsərrüfat şöbəsi və yanğın təhlükəsizliyi məsulu…"; OVERHEAT: "Qazanxana operatoru" → "BMS operatoru (qazanxana istismar mühəndisi ilə birgə)"; CYCLING: "Elektrik-mexanik mühəndisi" → "İnzibati-təsərrüfat şöbəsi…"; SPIKE: "Növbətçi mühəndis" → "Baş energetik və BMS operatoru"; EARLY_START eyni qalıb). Addım sayı: CHILLER_DEGRADE 4 → 3; NIGHT_SCHED, SPIKE, EARLY_START, NIGHT_HEAT 2 → 3. `ne_vaxt`: köhnə "reaksiya müddəti N gün" → "24 saat" (WEEKEND, HEATER, SIMUL_HC, NIGHT_AC, NIGHT_SCHED, NIGHT_HEAT, UNEXPLAINED) və ya "3 iş günü" (qalanı).
**Toqquşma qalır (qızıl nüsxə səbəbindən dəyişdirilmədi):** İnsident konsolundakı məsul və sahə yoxlama siyahısı hələ Voltİz kataloqundandır (`incidents` qızıl nüsxəsinə daxildir).
**Katalogda A binasına xas rəqəmlər:** alt-sayğac payları (çiller 32.6%, AHU 21.8%, nasoslar 14.3%, qızdırıcılar 12.5%, işıq/İT 10.4%, server 8.5%) və "12 mərtəbənin 660 otağı" — B binası (8 mərtəbə × 40 otaq) üçün kartda eyni mətn görünür. Komanda faylıdır, dəyişdirilməyib.

**CO₂:** repoda elektrik əmsalı `voltiz/forensics.py: CO2_KG_PER_KWH = 0.632` kq/kVt·s — **mənbəsizdir** (kodda və git tarixində mənbə yoxdur; ilk dəfə 844c635). Tapşırığa görə 0.384 (UNFCCC IFI v3.2 CM) qoyulmalı idi, lakin bu, M&V qızıl nüsxəsində 16 CO₂ sahəsini dəyişir (A ssenariləri 23.07/38.97/59.39 → 14.02/23.68/36.08 t; akt mətnlərindəki "t CO₂"; portfel `saved_co2_t_yr` A 2 985.5 → 1 814.0; B analoji). kVt·s/AZN dəyişmir. "Qızıl nüsxə FƏRQ YOX" qırmızı xətti ilə toqquşduğu üçün **tətbiq edilmədi — qərar gözlənilir**. Qaz CO₂ əmsalı (1.94 kq/m³, IPCC 2006) faylda var, istifadə olunmur.
Testlər: `tests/test_data_files.py` (8); `test_twin_seffaf.test_07` şablon yoxlamasından "katalog qalib gəlir" yoxlamasına dəyişdi; `/komanda` faylları siyahısına `qaz` əlavə olundu.

## T17-0 — F1 canlı axın düzəlişləri (9.12) · mühərrikə və h = 5σ-ya toxunulmayıb · qızıl nüsxə FƏRQ YOX

| Alt-tapşırıq | Nə edildi | Yoxlama |
|---|---|---|
| a) Sayğaclar | Bütün "N tapıntı" sayğacları (hero, loop-step, nav, forensika, rəsmi cədvəl, Excel ixracı, portfel) `bundle.findings`-dən gəlir — insident cədvəlini saymırdı. PDF/HTML hesabat funksiyası yoxdur. Yeganə sızma yolu: `storage.interventions_map` canlı insident "tədbir görüldü" olsa onu M&V-yə ötürərdi → `finding_no < LIVE_NO_BASE` filtri | `test_live.TestLiveNotCounted`: 3 canlı insident + biri "fixed" (tarix + icraçı) → dashboard 7 tapıntı, kVt·s/AZN, aktlar eyni; forensika 7, rəsmi cədvəl 7, `official.xlsx` 7 sətir; insident API: 7 + 3 |
| b) Pəncərə | `canli_sayqac.py --bina <ws>` (`--ws` da işləyir): dataset serverin iş mühitindən; pəncərə avtomatik — `/forensics` tapıntılarının [start, end] dövrləri ilə kəsişməyən ilk tam 14 günlük ardıcıl pəncərə. Datasetin ≥ 90%-ni əhatə edən xroniki tapıntı (A №1 həftəsonu, 01.01–31.12) nəzərə alınmır — əks halda A-da heç bir pəncərə qalmır. Tapılmazsa aydın xəta (`--pencere` və ya `--saat` təklifi). `--pencere` (`--tarix`) əl ilə | A → 2025-01-01, B → 2025-01-01. `test_06_auto_window` (A + sintetik: 21-dən / None / qısa dataset) |
| c) Növ | Xəbərdarlıq saatı (run-un son saatı) şənbə, bazar və ya bayram (iş günü bayrağı = yox) → növ WEEKEND ("qeyri-iş günü yükü"), gecə saatı olsa belə; API `code` sahəsi (WEEKEND / NIGHT / LIVE) | `test_05_weekend_kind_even_at_night`: şənbə 01–03, bazar 23:00, bayram cümə axşamı, cümə→şənbə keçidi → WEEKEND; iş günü gecəsi → gecə |
| d) DEMO_HAZIRLA | Sonda "canlı insident: N" (`storage.count_live_incidents`) — təmiz bazada 0 | test: boş baza → 0, 3 insident → 3 |

**Avtomatik pəncərədə yanlış xəbərdarlıq (P17 davam edir):** A 01.01–14.01 pəncərəsində 3 xəbərdarlıq: 01.01 və 03.01 — WEEKEND (bayram günləri; xroniki №1-in özü — həqiqi israf), 09.01 — isitmə (yanlış). B pəncərəsində 0. Köhnə sabit pəncərə (A 15.10) 0 verirdi — nümayişdə təmiz axın lazımdırsa `--pencere "2025-10-15 00"`.

## T18 — P18: CO₂ 0.384 (IFI v3.2) · ayrıca commit · kVt·s / AZN / say dəyişməyib
`voltiz/config.py` (yeni, sabitlərin bir yeri): `CO2_KG_PER_KWH = 0.384` kq/kVt·s — UNFCCC Harmonized IFI Default Grid Factors v3.2, Azerbaijan, Combined Margin (Energy Efficiency); yuxarı hədd 0.4066 — Azərenerji CDM PDD. `forensics` (geriyə uyğunluq) və `mv_esco` oradan oxuyur. Köhnə əmsal kodda, UI-da, README-də qalmayıb (repoda slayd faylı yoxdur).
Sübut: `scripts/qizil_diff.py --co2 0.632 0.384` — golden ilə limitsiz sahə-sahə fərq; hər fərq ya açarında "co2" olan rəqəmdir, ya da mətndə yalnız "… t CO₂" rəqəmi dəyişib, nisbət yuvarlaqlaşdırma dəqiqliyində 0.384/0.632 = 0.6076. Başqa sahə dəyişsəydi — "DAYAN", yazılmırdı. Nəticə: **16 sahə, 2 fayl (A və B `mv`)**, dashboard/forensics/twin/incidents fərqsiz.

| Sahə | Köhnə | Yeni |
|---|---|---|
| A `scenarios[konservativ].co2_tonnes` | 23.07 | 14.02 |
| A `scenarios[baza].co2_tonnes` | 38.97 | 23.68 |
| A `scenarios[tavan].co2_tonnes` | 59.39 | 36.08 |
| A akt №2 mətni (t CO₂) | 6.34 | 3.85 |
| A akt №3 mətni | 7.48 | 4.54 |
| A akt №4 mətni | 13.83 | 8.40 |
| A akt №6 mətni | 9.07 | 5.51 |
| A akt №7 mətni | 8.03 | 4.88 |
| A `portfolio.saved_co2_t_yr` | 2985.5 | 1814.0 |
| B `scenarios[konservativ].co2_tonnes` | 2.77 | 1.69 |
| B `scenarios[baza].co2_tonnes` | 4.65 | 2.82 |
| B `scenarios[tavan].co2_tonnes` | 5.75 | 3.5 |
| B akt №1 mətni | 4.25 | 2.58 |
| B akt №2 mətni | 3.35 | 2.04 |
| B akt №3 mətni | 0.89 | 0.54 |
| B `portfolio.saved_co2_t_yr` | 1503.7 | 913.6 |

Test: `test_data_files.TestCo2Factor` (3) — dəyər + mənbə, köhnə əmsal kod/UI/README-də yoxdur, golden ssenarilərində co2 = kVt·s × 0.384 / 1000.

## T18 — P19: katalog binadan asılı deyil + konsol (göstərmə qatı)
`data/tovsiye/katalog.json`: 25 sətir dəyişib, 15 kod qalır; mənbə, hədd və °C rəqəmlərinə toxunulmayıb (ASHRAE, AzDTN, LBNL "97.5% pik − 2.5% baza", 0.3 l/s·m² və s. yerindədir).

| Nə idi | Nə oldu |
|---|---|
| Pay mötərizələri "(21.8% yük)", "(32.6%)", "(14.3%)", "(10.4% yük)", "(14.3% pay)" | silindi |
| Mətn içində "çiller/VRF 32.6% alt-sayğacı", "server otağının 8.5% yükü", "dəqiq kondisionerləri 8.5%" | rəqəm silindi ("çiller/VRF alt-sayğacı") |
| "rozetka alt-sayğacı — 12.5% pay)" | "rozetka alt-sayğacı)" |
| "ən böyük alt-sayğac payı olan 32.6% çiller/VRF sistemində" | "çiller/VRF sistemində" |
| "12 mərtəbənin bütün …", "12 mərtəbənin AHU …", "1–12-ci mərtəbələrin" | "bütün mərtəbələrin …" |
| "12 mərtəbənin 660 (ofis) otağında" | "bütün mərtəbələrin ofis otaqlarında" |
| "qalan 660 otağın" | "qalan ofis otaqlarının" |
| "növbətçilik edən 2–6 əməkdaşı" (A-nın həftəsonu doluluğu — spesifikasiyada yox idi, eyni ruhda) | "növbətçilik edən əməkdaşları" |
"1 600 işçi", "18 600 m²" kataloqda yox idi. Test: `TestKatalogBuildingIndependent` (2) — ifadələr yoxdur, mənbələr qalır; B kartlarında "660" və "12 mərtəbə" yoxdur.

**Konsol (yalnız göstərmə qatı, `app.js`):** İnsident konsolunda "Məsul" sütunu, Forensika kartında "Məsul" və mühəndis yoxlama siyahısı — katalogdan (`/tovsiye` kartı, mənbə "komanda faylı" olanda); katalog yoxdursa və canlı insidentlərdə (№ ≥ 1001) — insidentin öz mətni. SQLite insident qeydi, Telegram mesajı (server tərəfi, `f.owner`/`f.checklist`) və qızıl nüsxə dəyişməyib. Yoxlama siyahısı işarələri indekslə saxlanır — indi katalog addımlarına aiddir; bazada əvvəldən heç bir işarə yox idi (10 insident, hamısı `[]`).

## T23 — VERSION faylı + təsnifat imza qaydası (9.12) · aşkarlama, pəncərə, kVt·s dəyişmir · golden FƏRQ YOX · kor test eyni
**1. VERSION.** `scripts/paket.py` zip-ə `voltiz/VERSION` yazır (commit, commit tarixi, versiya, branch, paketləmə vaxtı). `teslim.version_info`: qovluğun öz git kökü varsa git, yoxdursa VERSION, o da yoxdursa «?» (zip başqa repo içində açılıbsa, həmin repo sayılmır). Test: zip → temp qovluğa aç → nüsxədə TESLIM → run_log `git_commit` = HEAD («VERSION faylından»).

**2. İmza qaydası** (`forensics._apply_signature_rules`, `build_bundle`-da üst-üstə saat düzəlişindən sonra — UI, rəsmi cədvəl, Excel, M&V eyni tipi oxuyur): SIMUL_HC + |r(artıq, T)| < 0.20 + gün CV < 0.06 + saat CV < 0.06 (≥ 5 gün) → UNEXPLAINED, əminlik «orta», sübutda və İzah-da rəqəmlər. `teslim.alternativ_tip`-dən SIMUL_HC şaxəsi çıxarıldı; CONSTANT ↔ CYCLING qeydi qalır (D14 №2).

| Tapıntı (bizim №) | r | CV gün / saat | Nəticə |
|---|---|---|---|
| D14 №9 (həqiqət №5) | 0.07 | 0.03 / 0.03 | SIMUL_HC → **UNEXPLAINED** |
| A №3 | 0.12 | 0.40 / 0.26 | SIMUL_HC qalır |
| B №2 | 0.18 | 0.11 / 0.09 | SIMUL_HC qalır |

**D11 diaqnozu:** bütün gün, dövr 4 saat, mühərrikin ACF +0.16 (hədd > 0.15; Voltİz qalığı ilə 0.153), CV gün/saat 0.05 / 0.15, r 0.16. CYCLING imzası (ACF ≥ hədd) var → prinsip onu UNEXPLAINED-ə aparmır; mühərrik CYCLING-i yalnız bu şərtlə seçdiyi üçün CYCLING şaxəsi ölü kod olardı — əlavə edilmədi. D11 CYCLING qalır.

Qırmızı komanda (`hamisini_yoxla.ps1 -Only d1,d9,d10,d11,d12,d14`): 6/6 KEÇDİ, recall və həcm xətası əvvəlki kimi. UI↔Excel tip (API, ayrı baza): A 7/7, D14 9/9 uyğun. Kor test (`--engine enerjigoz`) xam `engine.eg_rows` oxuyur (tipi də ölçür — 68.9%), qat ona təsir etmir: 94.3 / 90.2 / 0.10 / 0.42 / 68.9% eyni. 182 test.

## T24 — BUG-2b + əminlik bir qatda (10.12) · aşkarlama, pəncərə dəyişmir · golden FƏRQ YOX · kor test eyni
**1. BUG-2b** (335334c, `forensics._dedup_overlap_hours`): ortaq saatda p_big = artıq sayılmış pay, p_small = kiçiyin payı, M = `forensics.measured_excess` = max(0, sayğac − baza) (BUG-5 ölçüsü, `teslim.orta_maks_kw` və `twin.finding_waste_series` də ondan). Yekun = max(p_big, min(p_big + p_small, M)) (`overlap_total`): böyükdə p_big, kiçiyə yekun − p_big; kiçiyin cəmi 0 → əlaqəli səbəb. `related`-də `kept_kwh` və `excluded` (kiçiyin heç nə saxlamadığı saatlar, yığcam bloklar) — `finding_hours`, twin, mv_esco eyni maska. Testlər: invariant (5 000 təsadüfi saat), sintetik M < S → əlaqəli səbəb, M > S → qalıq saxlanır, cəm ≤ max(p_big, M).

**D9 diaqnozu — dəyişmir, səbəb dedup deyil:**

| Ölçü | kVt·s |
|---|---|
| CYCLING (mühərrik, 03.03–03.19) | 3 156 |
| Həmin pəncərədə ΣM (bütün ölçülən artıq) | 3 146 |
| M > p_big olan saat | 0 |
| Pəncərədən kənar 03.20–03.23 (ΣM) | 720 |
| Həqiqət 3 780 − bizim 3 160 | 620 |

OVERHEAT-ı qaytarmaq ikiqat sayma olardı. −16.4% mühərrikin epizodu 4 gün tez bağlamasındandır (pəncərə — qırmızı xətt). README_TESLIM §6: «Pəncərənin sonu».

**2. Əminlik bir qatda** (52e5726): `teslim.alternativ_tip` → `forensics.alternativ_tip` + `_apply_alternative_type` (build_bundle, imza qaydasından sonra). CONSTANT ↔ CYCLING, ACF 0.15 ± 0.075 → confidence «aşağı», Sübut-a «tip qəti deyil — alternativ: …»; Excel İzah `forensics.alternative_code`-dan. UI-da «Aşağı» pill. D14 №2: əvvəl UI «yüksək» ↔ Excel «aşağı», indi hər ikisi «aşağı».

| Yoxlama | Nəticə |
|---|---|
| Qırmızı komanda d1 / d9 / d11 / d12 / d14 həcm xətası (əvvəl = sonra) | +0.0 / −16.4 / +4.2 / −2.0 / −2.3% (D14 CHILLER −2.46, NIGHT_AC +3.1) |
| UI (API, ayrı baza) ↔ Excel: tip + Əminlik + kVt·s + qənaət CƏM | A 7/7, D9 1/1, D14 9/9 uyğun; A 4 563 / 7 707 AZN = Excel |
| A və B Əminlik | dəyişmir (test, golden) |
| Kor test (`--engine enerjigoz`) | 94.3% / 90.2% / 0.10 — eyni |
| Testlər | 185, `yoxla.py --tests` 0 xəta |

## T27 — fraqment sətirlər + 2 kiçik düzəliş (10.12) · aşkarlama, hədd, pəncərə dəyişmir · golden FƏRQ YOX
**1. Fraqment** (95bc4e6, `forensics._merge_fragments`, build_bundle-da imza qaydasından sonra — UI = rəsmi cədvəl = Excel): kiçik S, böyük B — S-in saatlarının ≥ 80%-i B-nin saatlarıdır (dedup-dan əvvəlki `hour_mask`: dövr ∩ saatlar ∩ gün tipi; tarix pəncərəsi yox — A №1 WEEKEND iş saatı tapıntılarını udmur) VƏ kVt·s(S) < 10% × kVt·s(B) → S-in kVt·s-i B-yə (Σ dəyişmir), B-nin «Analitik qeyd»/Sübut-unda «əlaqəli: tip, N kVt·s», № yenidən ardıcıl; UI-da «Daxil edilən kiçik tapıntı» sətri; Metod vərəqində «Fraqment». `tests/test_fraqment.py` (4).
**2.** (41c9b97) `.gitignore`: `gelen/`, `gonder/`. **3.** (9b42b4e) `dataset_yoxla.py` hazır əmri istifadəçinin yolunu saxlayır («TESLIM.bat gelen\\x.xlsx»); TESLIM.bat orijinal arqumenti `VOLTIZ_DS_ARG`-a yazır.

| Yoxlama | Nəticə |
|---|---|
| D14 sətir sayı (əvvəl → sonra) | 9 → 9: heç bir cüt şərti ödəmir. 07-07 «qısa sıçrayış» (64) mühərrikin çiller epizodundan (07-09–08-08) kənardadır — örtük 0%; NIGHT_AC «axşam» (48) ↔ «gecə» örtük 20%, EARLY_START (4) ↔ «gecə» 33% |
| d15 sətir sayı (cavab faylı yox) | 5 → 4: №4 COOL_SETPOINT 62 kVt·s → №3 CYCLING (örtük 100%, 1.7%); Σ 13 254 kVt·s eyni; Qənaət CƏM 5 130 → 5 068 kVt·s (COOL_SETPOINT-in öz M&V ssenarisi idi); teslim_yoxla 0 XƏTA |
| Qırmızı komanda d1–d12, d14 | 13/13 KEÇDİ, FP 0, həcm xətası əvvəlki kimi |
| UI (API, ayrı baza) ↔ Excel: №, tarix, kVt·s, Əminlik | A 7/7, D14 9/9, d15 4/4 uyğun |
| A / B | 7 / 3 sətir, golden FƏRQ YOX |
| Kor test (`--engine enerjigoz`) | 94.3% / 90.2% / 0.10 — eyni (xam `eg_rows`, qat təsir etmir) |
| Testlər | 193, `yoxla.py --tests` 0 xəta |

## T29 — dürüstlük düzəlişləri (10.12) · rəqəm və aşkarlama dəyişmir · static/ toxunulmayıb · tag dəyişmir
| # | Commit | Nə |
|---|---|---|
| 1 | e6e5180 | `cli.py`: «N aktdan M-i təsdiqləndi» (M = normallaşdı + təsdiqləndi — yanlış) → «IPMVP Seçim C: 5 ölçülə bilən epizoddan 5-də sayğac normala qayıtdı, 0-ı tədbirlə təsdiqləndi» (şəkilçi sait ahəngi ilə). TESLIM çıxışlarında (Metod, run_log, qisa_hesabat) bu səhv yox idi |
| 2 | 4cf5c53 | `mv_esco`: EEF şərtləri (2024, idarəçi, 15 il, 5%, 10 mln AZN) və «(iyun 2026)» çıxarıldı → «güzəştli maliyyələşmə imkanı (şərtlər yoxlanmalıdır)», «Dünya Bankı Super ESCO modeli təklif mərhələsindədir (status yoxlanmalıdır)»; passport `status`: «dizayn prinsipi, sertifikat deyil»; `capex_qeyd`: «nümunə investisiya, fərziyyə» (4000 dəyişmir). Golden: yalnız 6 mətn sahəsi (A, B × capex_qeyd, passport.status, eef recommendation), rəqəm fərqi 0 — yeniləndi |
| 3 | 64f992c | PAKET: `paket.DEV_ONLY` — .claude/, .vscode/, CLAUDE.md, docs/HESABAT.md, docs/VEZIYYET.md, docs/KONTEKST.md, GIT_BAGLA.bat, VSCode_AC.bat zip-ə düşmür (pathspec + skanda qoruyucu); README.md, README_TESLIM.md qalır; README_TESLIM §7 AI agent sətri. Test `TestPaketTerkibi` |
| 4 | 930d47a | precheck: sahə yoxdursa «Sahə tapılmadı — 18 600 m² (A binası) götürüldü …» + «Brifinqdə sahə varsa … sahe_m2 yaz»; əvvəl yalnız bir neçə binada çıxırdı, indi tək binada da. A, d15 OK |

Yoxlama: `yoxla.py --tests` 0 xəta, 195 test; golden FƏRQ YOX; kor test 94.3 / 90.2 / 0.10 eyni.

