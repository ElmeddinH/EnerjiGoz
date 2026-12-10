#!/usr/bin/env python3
"""T19-b: təhvil — yeni dataset → teslim/<tarix_saat>/ (tapintilar_KhanVision.xlsx/.csv — 5 vərəq, qisa_hesabat.html, run_log.txt, ön yoxlama).

    .venv\\Scripts\\python scripts/teslim.py yeni.xlsx [--equipment avadanliq.xlsx] [--out teslim] [--tarix-formati auto|dmy|mdy|iso]
    TESLIM.bat yeni.xlsx
Çıxış kodu: 0 hazır, 2 dataset xətası (aydın mesaj, nə etməli).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import deyer_yoxla, ingest, teslim  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz — təhvil boru kəməri")
    ap.add_argument("dataset")
    ap.add_argument("--equipment", default=None, help="Avadanlıqlar üzrə illik istehlak (.xlsx, istəyə bağlı)")
    ap.add_argument("--out", default=str(ROOT / "teslim"))
    ap.add_argument("--stamp", default=None, help="qovluq adı (defolt: tarix_saat)")
    ap.add_argument("--tarix-formati", default="auto", choices=ingest.DATE_FORMATS, help="Tarix formatı: auto (defolt, avtomatik aşkarlama) | dmy (GG.AA.İİİİ) | mdy (AA/GG/İİİİ) | iso (İİİİ-AA-GG)")
    deyer_yoxla.add_args(ap)  # T31b: --vahid, --kumulyativ, --temperatur-vahidi, --boslugu-qebul-et
    a = ap.parse_args()
    if a.tarix_formati != "auto":  # T22: ön yoxlama və ingest bu dəyəri mühitdən oxuyur
        os.environ[ingest.DATE_FORMAT_ENV] = a.tarix_formati
    deyer_yoxla.apply_args(a)
    try:
        res = teslim.run(a.dataset, out_root=Path(a.out), stamp=a.stamp, equipment=a.equipment)
    except teslim.TeslimError as exc:
        print(f"XƏTA: {exc}", file=sys.stderr)
        return 2
    rep = res["report"]
    print("=" * 88)
    print(f"Voltİz təhvil — {rep['fayl']} · ön yoxlama: {rep['status']} · {res['seconds']:.1f} san")
    for m in res["manifest"]["binalar"]:
        print(f"  {m['ad']}: {m['tapinti']} tapıntı, " + f"{m['israf_kvts']:,.0f}".replace(",", " ") + " kVt·s")
    if res["cut"]["kesildi"]:
        print(f"  Cədvəl {teslim.MAX_ROWS} sətrə kəsildi ({res['cut']['kesildi']} sətir) — qayda Metod vərəqində")
    if teslim.kesilme_metni(res["cut"]):  # T31b
        print(f"  Mühərrik cədvəli kəsdi: {teslim.kesilme_metni(res['cut'])} — Metod və Xülasə vərəqlərində")
    q = res["qenaet"]
    print("  Qənaət CƏM (aşağı / mərkəz / yuxarı): " + " / ".join(f"{x:,.0f}".replace(",", " ") for x in q["qenaet_cem_kwh"]) + " kVt·s · "
          + " / ".join(f"{x:,.0f}".replace(",", " ") for x in q["qenaet_cem_azn"]) + " AZN")
    print(f"Qovluq: {res['out_dir']}")
    for f in sorted(res["out_dir"].iterdir()):
        if f.is_file():
            print(f"  {f.name:30s} {f.stat().st_size / 1024:8.1f} KB")
    print("=" * 88)
    if res["xeberdarliq"]:
        os.system("")  # Windows konsolunda ANSI rəngləri aktiv et
        for w in res["xeberdarliq"]:
            print(f"\033[1;31mXƏBƏRDARLIQ: {w}\033[0m")
        print("\033[1;31m(run_log.txt-də də yazılıb)\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
