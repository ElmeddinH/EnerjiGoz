---
description: Təsdiqlənmiş problemi düzəlt, testlə, commit et (push etmə)
---
Tapşırıq: $ARGUMENTS

1. Əvvəl əlaqəli faylları oxu, kiçik plan ver (cədvəl: nə dəyişir · fayl · risk) və təsdiq gözlə.
2. CLAUDE.md-dəki 9 qaydaya əməl et (rəqəm əl ilə yazılmır, oflayn, token yoxdur, DOM id-ləri qalır, fərziyyə/simulyasiya etiketi).
3. Frontend dəyişibsə `static/index.html`-də `?v=N` versiyasını artır.
4. `.venv\Scripts\python scripts/yoxla.py --tests` işlət — 0 xəta olmalıdır.
5. `docs/VEZIYYET.md`-də müvafiq sətri yenilə, sonra `git add -A && git commit` (mesaj Azərbaycan dilində). Push etmə — istifadəçi deyəndə et.
