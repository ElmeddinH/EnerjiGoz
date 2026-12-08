# Voltİz — vəziyyət, tarixçə və bilinən problemlər

> Claude Code: sessiyanın əvvəlində bu faylı oxu. Problem düzələndə "Bilinən problemlər"də statusu yenilə; yeni qərar olanda "Qərarlar"a bir sətir əlavə et.
> Son yenilənmə: 08.12.2026, 05:00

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

## 2. Qərarlar
- Voltİz EnerjiGöz-dən **ayrı** məhsuldur; `main` (Streamlit EnerjiGöz) ilə birləşdirilmir. Branch: `voltiz-enterprise`.
- UI dili: münsif üçün sadə Azərbaycan dili; texniki termin yalnız ⓘ izahı ilə. Kodlar (`WEEKEND` …) UI-da görünmür.
- Default zaman qrafiki — **həftəlik** (gündəlik xətt mişar dişi kimi oxunmurdu); natamam həftələr atılır.
- M&V qrafiki "israf vs qənaət" yox, **"tədbirdən əvvəl/sonra gündəlik artıq"** göstərir (fərqli uzunluqlu dövrləri müqayisə etmək yanıldıcı idi).
- Nümayiş axını: Hero → "İsraf haradan gəlir?" → №4 Çiller → M&V "Tədbir işlədimi?".
- Redaktə qaydası: bir anda **yalnız bir yerdə** (VS Code Claude Code **və ya** claude.ai söhbəti). Hər tamamlanmış işdən sonra commit + push.
- **3D bina parametrikdir, real kontur deyil.** Sahə, mərtəbə və otaq/mərtəbə sayından avtomatik qurulur (`voltiz/bina_qur.py`, fərziyyələr `bina.json → ferziyyeler`-də, sxem `docs/BINA_JSON.md`-də). Mərtəbə və avadanlıq yükü simulyasiyadır. Bölgüdə yeni əmsal yoxdur: paylanan yüklər mərtəbələrə bərabər, `ahu_vav` N+1 qurğuya bərabər, qalanları öz yerinə; cəm `typical_profiles`-ə bərabərdir (test).
- `/twin` cavabı dəyişdirilmir (qızıl nüsxədədir); 3D üçün yeni məlumat ayrıca `/floor_load`-dadır.
- Forensika → 3D vurğulama tapıntının `system` sahəsinə görədir (məs. `SIMUL_HC` → `ahu_vav`).

## 3. Bilinən problemlər
| # | Problem | Təsir | Status |
|---|---|---|---|
| P1 | **İki mühərrik, iki rəqəm:** Voltİz 88 829 kVt·s (7.4%), `main`-dəki EnerjiGöz 93 964 kVt·s (7.8%) | Münsif fərqli rəqəm görsə etibar itir | AÇIQ — komanda qərarı |
| P2 | `.env`-də Telegram tokeni boşdur → `/api/telegram/sync` 400 verir, hero-da dövrənin 2-ci addımı ✓ deyil | Nümayişdə "məsula getdi" addımı zəif görünür | AÇIQ — istifadəçi tokeni yazmalıdır (Claude Code `.env`-i oxuya bilməz) |
| P3 | Yeni datasetin ilk təhlili yavaşdır: Windows-da A ≈25–27 san, B ≈43–48 san. Səbəb: `baseline.py` grid search-də 13 605 (A) / 6 330 (B) `lstsq` çağırışı. B-də `work` sütunu hamısı False → bütün il bir 8760×27 NW rejimi. Əlavə: təhlil `async` handler-də sinxron gedir, ona görə həmin 25–45 san ərzində server **heç bir sorğuya** (`/api/health` daxil) cavab vermir | 11 dekabr canlı yükləmədə gözləmə | AÇIQ — qızıl nüsxə hazırdır; optimallaşdırma planı (proses hovuzu, memo, arxa fonda əvvəlcədən təhlil) təsdiq gözləyir |
| P4 | №1 Həftəsonu rejimi: "tədbir hələ görülməyib", qənaət 0 | Ən çox görünən tapıntının sübutu yoxdur | AÇIQ — nümayişdə №4-dən istifadə et |
| P5 | №5: qrafikdə "−95%", status isə "gözlənilir" (ölçmə günləri azdır) | Kiçik çaşqınlıq | AÇIQ |
| P6 | BES sinfi optimallaşdırmadan sonra da C (64.5 → 61.1 kVt·s/m², B üçün ≤58) | "Sinif dəyişmir" sualı | AÇIQ — izah sual-cavaba |
| P7 | "Gecələr gizli yük varmı?" (ACF/CUSUM) qrafiki sadələşdirilsə də statistik qalır | Münsif anlamaya bilər | AÇIQ — nümayişdə göstərmə |
| P8 | 3D əkiz simulyasiyadır. Əvvəl Plotly kubikləri idi, oxunmurdu | "Real ölçülüb?" sualı | QİSMƏN — Mərhələ A: real görünüşlü parametrik bina (fasad, mərtəbələr, dam/zirzəmi avadanlığı), mərtəbələr 14:00 simulyasiya yükü ilə rənglənir, üstdə həmişə "SİMULYASİYA · parametrik bina" nişanı. Qalır: saat sürgüsü, istifadəçi rəyi. Bilinən: qış tapıntısı (№7) yay gün tipində 0 kVt göstərir |
| P9 | İnsident cədvəlində tarix sahəsi brauzer dilinə görə `mm/dd/yyyy` göstərir | Kosmetik | AÇIQ |
| P10 | `requests` testlərdə istifadə olunur, amma `requirements.txt`-də yoxdur | Təmiz quraşdırmada testlər düşə bilər | AÇIQ — `/yoxla` göstərir; paket əlavə etmək qaydaya görə əvvəl soruşulmalıdır |
| P11 | Windows-da internetsiz ilk quraşdırma (wheels) hələ sınanmayıb | Final günü risk | AÇIQ |

## 4. Diaqnostika və jurnallar
| Nə | Harada |
|---|---|
| Bir əmrlik yoxlama | `.venv\Scripts\python scripts/yoxla.py [--tests] [--tez]` · `YOXLA.bat` · Claude Code: `/yoxla` |
| Nəticə dəyişməyibmi? | `.venv\Scripts\python scripts/qizil_nusxe.py --muqayise` → "FƏRQ YOX" (parametrsiz işlətmə qızıl nüsxəni yenidən yazır) |
| 3D binanı birbaşa açmaq | `http://127.0.0.1:8090/?bolme=twin` · fasadla: `&gorunus=fasad` · tapıntı ilə: `?tapinti=4` |
| Son yoxlamanın cədvəli | `logs/yoxlama_son.md` |
| Server xətaları (500, traceback) | `logs/server.log` |
| Brauzer JS xətaları + uğursuz API çağırışları | `logs/client_errors.log` (JSON sətirləri; `type`: js-error / promise / api) |
| Server sağlamlığı | `GET /api/health` |
`logs/` gitignore-dadır.
