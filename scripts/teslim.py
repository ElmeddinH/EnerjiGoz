#!/usr/bin/env python3
"""T19-b: təhvil — yeni dataset → teslim/<tarix_saat>/ (tapintilar.xlsx/.csv, qisa_hesabat.html, run_log.txt, ön yoxlama).

    .venv\\Scripts\\python scripts/teslim.py yeni.xlsx [--equipment avadanliq.xlsx] [--out teslim]
    TESLIM.bat yeni.xlsx
Çıxış kodu: 0 hazır, 2 dataset xətası (aydın mesaj, nə etməli).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import teslim  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz — təhvil boru kəməri")
    ap.add_argument("dataset")
    ap.add_argument("--equipment", default=None, help="Avadanlıqlar üzrə illik istehlak (.xlsx, istəyə bağlı)")
    ap.add_argument("--out", default=str(ROOT / "teslim"))
    ap.add_argument("--stamp", default=None, help="qovluq adı (defolt: tarix_saat)")
    a = ap.parse_args()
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
    print(f"Qovluq: {res['out_dir']}")
    for f in sorted(res["out_dir"].iterdir()):
        if f.is_file():
            print(f"  {f.name:28s} {f.stat().st_size / 1024:8.1f} KB")
    print("=" * 88)
    return 0


if __name__ == "__main__":
    sys.exit(main())
