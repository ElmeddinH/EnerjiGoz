# EnerjiGöz — Claude Code üçün kontekst

Komanda **Khan Vision**. Layihə **Energy & AI Hackathon** (Energetika Nazirliyi + SOCAR) üçündür. Final **11 dekabr 2026**. **Code freeze 9 dekabr, 22:00.**
Məhsul binanın saatlıq sayğac datasında enerji israfını tapır, səbəbini deyir və məsul şəxsə göndərir (Telegram). Sonra qənaəti ölçür (IPMVP qənaət aktı).
İstifadəçi ilə **Azərbaycan dilində**, qısa danış. Cavabda cədvəldən istifadə et. UI mətnləri də Azərbaycan dilindədir.

**Sessiyanın əvvəlində `docs/KONTEKST.md`-ni oxu.** Orada yarışın tələbləri, münsif brifinqi, dünya təcrübəsi, komanda,
verilmiş qərarlar və səbəbləri, rəqəmlərin tarixçəsi var. Münsif sualları: `docs/sual_cavab_banki.md`.
Yeni vacib qərar verilsə, `docs/KONTEKST.md`-nin 5-ci bölməsinə bir sətir əlavə et.

## Münsif meyarları
Aşkarlama 20 · texniki işləklik 20 · qənaət 25 · tətbiq və miqyas 20 · innovasiya 10 · təqdimat 5.
11 dekabrda YENİ dataset verilir, quruluşu eynidir. `python run.py yeni.xlsx` rəsmi cədvəli (≤25 sətir) avtomatik çıxarmalıdır.

## Struktur
| Fayl | Nə edir |
|---|---|
| `app.py` | Streamlit tətbiqi. Sol panel: fayl yükləmə, bina parametrləri, "Bu gün" sürgüsü, Telegram. Tablar: 📋 Rəsmi cədvəl · 📡 Canlı monitorinq · 🔍 Tapıntılar · 💰 Qənaət · ⚙️ Model |
| `run.py` | Komanda sətri → `outputs/` (rəsmi Excel cədvəli, qənaət, aktlar) |
| `enerjigoz/baseline.py` | Fiziki baza model (ASHRAE G14: hava + insan sayı + rejim) |
| `enerjigoz/findings.py` | Rəsmi cədvəl detektoru (bloklar, hissələr, həftə sonu testi, spayklar) |
| `enerjigoz/detect.py`, `diagnose.py`, `pipeline.py` | Gündəlik canlı xəbərdarlıq mühərriki + səbəb kataloqu |
| `enerjigoz/mv.py` | Qənaət aktı (IPMVP Seçim C), operatorun tədbir tarixindən ölçür |
| `enerjigoz/loop.py` | Qapalı dövrə: ✅ düzəldildi → akt; ❓ tapılmadı → eskalasiya; ↩ yanlış → 14 gün susdurma |
| `enerjigoz/notify.py` | Telegram (@EnerjiGozKhanBot). Yalnız `urllib`. Komandalar: /start /status /help /stop |
| `enerjigoz/building.py` | 12 mərtəbə × 55 otaq bina modeli + avadanlıq simulyasiyası |
| `tests/` | 38 test. `bench.py` kor testdir (unittest deyil) |

## Əmrlər
```bash
streamlit run app.py                                         # tətbiq (Windows: BASLAT.bat / EnerjiGoz_BASLAT.bat)
python run.py data/Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx  # rəsmi cədvəl → outputs/
python -m unittest discover -s tests                         # 38 test, ≈4 dəq
python -m unittest tests.test_app_loop                       # yalnız UI + Telegram uçdan-uca (≈40 san)
python tests/bench.py --n 70 --jobs 2                        # kor test, ≈10 dəq (yalnız detektor dəyişəndə)
```

## Qaydalar (pozma)
1. **Rəqəmlər vahiddir.** 2025 datası üçün: 7 sətir, **93 964 kVt·saat (7.8%)**, qənaət konservativ **49 273** / baza **79 905**, aktlar: ölçülə bilən 6-dan 5-i, kor test **94% / 90%**. UI-da rəqəm əl ilə YAZILMIR: hər rəqəm koddan hesablanır. Detektor və ya qənaət kodu dəyişibsə, `run.py`-ni işlət və bu rəqəmlərin dəyişib-dəyişmədiyini istifadəçiyə açıq de.
2. **Hər dəyişiklikdən sonra testlər keçməlidir.** UI dəyişəndə ən azı `tests.test_app_loop` işlət.
   Bu test sol paneldəki `select_slider`-ə ("Bu gün"), etiketində **"avtomatik"** sözü olan checkbox-a və Telegram axınına güvənir. Bunları dəyişsən, testi də yenilə.
3. **Detektor hədləri** (`findings.py` yuxarısındakı sabitlər) yalnız kor testlə (`bench.py`) dəyişir. Nəticə 94/90-dan aşağı düşməməlidir.
4. **Token heç vaxt koda, README-yə və ya commit-ə düşmür.** Token yalnız `.env` faylında saxlanır (`.gitignore`-dadır). `tests/test_notify.py` kodda tokenə bənzər sətir axtarır.
5. **Yeni paket əlavə etmə.** Nümayiş noutbuku internetsiz quraşdırılır (`wheels/`, Python 3.12, Windows). Paket mütləq lazımdırsa, əvvəl soruş.
6. **Oflayn işləmə qorunmalıdır:** CDN, xarici şrift və xarici API olmaz. Yalnız Telegram istisnadır (isteğə bağlı).
7. Səbəb **fərziyyədir**, avadanlıq bölgüsü **simulyasiyadır**. UI-da bunu "ölçülüb" kimi göstərmə.
8. UI-da nümayiş axını işləməyə davam etməlidir: sürgü 01.04 → "avtomatik göndər" → 10.04 (xəbərdarlıq) → "✅ Düzəldildi" → 07.05 → 20.05 (qənaət aktı).

## Vəziyyət (07.12.2026 axşam)
Görülüb: qapalı dövrə, öz bot, gecə yükü üçün fiziki hədlər, birləşən problemlərin bölünməsi, sual-cavab bankı (`docs/sual_cavab_banki.md`).
Qalır: Windows-da ilk quraşdırma sınağı, mentor sualları, slaydlar v3, məşqlər (`scripts/mesq.py`).
