---
name: voltiz
description: Bina sərfiyyat datasetini (xlsx/csv) Voltİz mühərriki ilə analiz edir və nəticəni Azərbaycanca izah edir — nə tapıldı, kim nə etməli, neçə manat. Enerji israfı, anomaliya, Voltİz soruşulanda istifadə et.
---
# Voltİz — Claude üçün iş qaydası
Rəqəmləri HƏMİŞƏ Voltİz hesablayır; sən yalnız işə salırsan və izah edirsən.
1. Ön yoxlama: `.venv\Scripts\python scripts\dataset_yoxla.py <fayl>`. Tarix XƏTASI olarsa çıxışdakı flag-ı əlavə et (`--tarix-formati dmy|mdy|iso`).
2. Analiz: `$env:VOLTIZ_NOPAUSE="1"; .\TESLIM.bat <fayl> [flag-lar]` → `teslim\<tarix_saat>\`.
3. Yoxlama: `.venv\Scripts\python scripts\teslim_yoxla.py teslim\<qovluq>` → 0 XƏTA olmalıdır.
4. `tapintilar_KhanVision.xlsx` (Tapıntılar, Qənaət, Xülasə, Metod, Dataset keyfiyyəti) və `run_log.txt`-i python ilə oxu.
5. Cavab (Azərbaycanca, qısa, cədvəllə): nə tapıldı (dövr, günün hissəsi, kVt·s) → kim nə etməli ("Kimə", "İlk addım") → neçə manat (Qənaət: aşağı/baza/yuxarı; əvvəl aşağı həddi de).
Qaydalar:
- Rəqəm yalnız Excel/run_log-dan; hesablama, təxmin, uydurma YOX. Cavab fayllarda yoxdursa: "Voltİz bunu hesablamır".
- Səbəb fərziyyədir — sistemin yazdığı kimi "(fərziyyə)" ilə ver.
- "Dataset keyfiyyəti"ndəki "data problemi" sətirləri israf deyil, qənaətə qatma.
- run_log-da XƏBƏRDARLIQ (saat 24, °F, sayğac xətası) varsa göstər və söndürmə flag-ını de (`--temperatur-vahidi c`, `--sayqac-xetasi-yox`); yenidən işə salmağı istifadəçi qərar verir.
- Excel-i, həddləri, kodu dəyişmə.
