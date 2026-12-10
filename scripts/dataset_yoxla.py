#!/usr/bin/env python3
"""T19-a: yeni datasetin ön yoxlaması (təhvildən ƏVVƏL, ~5 san).

    .venv\\Scripts\\python scripts/dataset_yoxla.py yeni.xlsx          # ekranda cədvəl + data/teslim/sutun_xeritesi.json
    .venv\\Scripts\\python scripts/dataset_yoxla.py yeni.xlsx --json   # tam hesabat JSON

Yoxlanır: vərəqlər, sütunlar (az/en, hərf/boşluq tolerant), vahid (kVt/Vt), dövr, saat addımı, boşluqlar, dublikatlar,
DST izi, bina sayı, bayram təqviminin illəri. Sütun xəritəsini əl ilə düzəltmək: sutun_xeritesi.json-da dəyiş,
"el_ile": true yaz, yenidən işlət. Çıxış kodu: 0 OK/XƏBƏRDARLIQ, 2 XƏTA.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voltiz import deyer_yoxla, ingest, precheck  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz — dataset ön yoxlaması")
    ap.add_argument("dataset")
    ap.add_argument("--json", action="store_true", help="tam hesabatı JSON kimi çap et")
    ap.add_argument("--tarix-formati", default="auto", choices=ingest.DATE_FORMATS, help="Tarix formatı: auto (defolt, avtomatik aşkarlama) | dmy (GG.AA.İİİİ) | mdy (AA/GG/İİİİ) | iso (İİİİ-AA-GG)")
    deyer_yoxla.add_args(ap)  # T31b
    a, _rest = ap.parse_known_args()  # TESLIM.bat teslim.py-nin arqumentlərini (--equipment …) də ötürür
    if a.tarix_formati != "auto":  # T22
        os.environ[ingest.DATE_FORMAT_ENV] = a.tarix_formati
    deyer_yoxla.apply_args(a)
    rep = precheck.run(a.dataset)
    print(precheck.to_json(rep) if a.json else precheck.to_markdown(rep))
    if rep.get("xerite"):
        print(f"Sütun xəritəsi: {rep['xerite']['fayl']} ({rep['xerite']['menbe']})")
    if rep.get("status") == precheck.ERR:
        print("NƏTİCƏ: XƏTA — təhvil başlamamalıdır. Yuxarıdakı «Nə etməli» sütununa bax.", file=sys.stderr)
        return 2
    print(f"NƏTİCƏ: {rep['status']} — {teslim_emri(a.dataset)} ilə davam etmək olar.")
    return 0


def teslim_emri(dataset: str) -> str:
    """T27: hazır əmrdə istifadəçinin verdiyi yol olduğu kimi (məs. «TESLIM.bat gelen\\x.xlsx»), yalnız fayl adı yox.
    TESLIM.bat yolu tam yola çevirib ötürür — orijinal arqument VOLTIZ_DS_ARG-dadır. Boşluq varsa dırnaqda.
    T31b: verilmiş flag-lar (--tarix-formati, --vahid, …) əmrdə qalır."""
    arg = os.environ.get("VOLTIZ_DS_ARG") or dataset
    flags = deyer_yoxla.active_flags()
    tail = (" " + " ".join(flags)) if flags else ""
    return (f'TESLIM.bat "{arg}"' if " " in arg else f"TESLIM.bat {arg}") + tail


if __name__ == "__main__":
    sys.exit(main())
