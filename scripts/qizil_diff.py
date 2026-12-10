#!/usr/bin/env python3
"""Qızıl nüsxə fərqi — sahə-sahə, limitsiz; yalnız icazəli sahələr dəyişibsə golden-i yeniləyir (P18).

  .venv\\Scripts\\python scripts/qizil_diff.py                          # bütün fərqlər (yol: köhnə → yeni)
  .venv\\Scripts\\python scripts/qizil_diff.py --co2 0.632 0.384         # yoxla: dəyişən YALNIZ CO₂ sahələridir, nisbət yeni/köhnə
  .venv\\Scripts\\python scripts/qizil_diff.py --co2 0.632 0.384 --yaz   # yoxlama keçərsə dəyişən golden fayllarını yaz
  .venv\\Scripts\\python scripts/qizil_diff.py --otaq [--yaz]             # M3: yalnız «; otaq başına N Vt (M otaq)» mətndən çıxıb

CO₂ sahəsi: açarında "co2" olan rəqəm (co2_tonnes, saved_co2_t_yr) və ya mətndə "… t CO₂" rəqəmi (akt mətni).
Rəqəm üçün: |yeni − köhnə × nisbət| ≤ yuvarlaqlaşdırma xətası (köhnənin onluq sayına görə). Mətn üçün: "t CO₂"-dan
əvvəlki rəqəm çıxarılanda mətnlər eynidir və rəqəm eyni qaydaya uyğundur. Başqa hər hansı fərq (kVt·s, AZN, say, …) →
"DAYAN", heç nə yazılmır. Hesablama qizil_nusxe.py ilə eyni mühitdə (_ortam.json insidentləri, müvəqqəti baza).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import qizil_nusxe as qn  # noqa: E402

CO2_TXT = re.compile(r"(\d+(?:[.,]\d+)?)(\s*t CO₂)")


def walk(old: Any, new: Any, path: str, out: list[tuple[str, Any, Any]]) -> None:
    if isinstance(old, dict) and isinstance(new, dict):
        if list(old) != list(new):
            out.append((path + " (açarlar)", sorted(old), sorted(new)))
            return
        for k in old:
            walk(old[k], new[k], f"{path}.{k}", out)
        return
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            out.append((path + " (uzunluq)", len(old), len(new)))
            return
        for i, (a, b) in enumerate(zip(old, new)):
            walk(a, b, f"{path}[{i}]", out)
        return
    num = (int, float)
    if isinstance(old, num) and isinstance(new, num) and not isinstance(old, bool) and not isinstance(new, bool):
        if not math.isclose(old, new, rel_tol=qn.REL_TOL, abs_tol=1e-12):
            out.append((path, old, new))
        return
    if type(old) is not type(new) or old != new:
        out.append((path, old, new))


def _decimals(x: Any) -> int:
    s = repr(x) if not isinstance(x, str) else x
    s = s.replace(",", ".")
    return len(s.split(".")[1]) if "." in s else 0


def _ratio_ok(old: float, new: float, ratio: float, dec: int) -> bool:
    step = 10.0 ** -dec
    return abs(new - old * ratio) <= step * (ratio + 1) / 2 + 1e-9


def classify(path: str, old: Any, new: Any, ratio: float) -> tuple[bool, str]:
    last = path.rsplit(".", 1)[-1].lower()
    if isinstance(old, (int, float)) and isinstance(new, (int, float)) and not isinstance(old, bool):
        if "co2" not in last:
            return False, "CO₂ sahəsi deyil"
        ok = _ratio_ok(float(old), float(new), ratio, _decimals(old))
        return ok, f"nisbət {new / old:.4f}" if old else "köhnə 0"
    if isinstance(old, str) and isinstance(new, str):
        mo, mn = CO2_TXT.findall(old), CO2_TXT.findall(new)
        if not mo or len(mo) != len(mn) or CO2_TXT.sub("#\\2", old) != CO2_TXT.sub("#\\2", new):
            return False, "mətn CO₂-dən başqa yerdə də dəyişib"
        for (a, _), (b, _) in zip(mo, mn):
            fa, fb = float(a.replace(",", ".")), float(b.replace(",", "."))
            if not _ratio_ok(fa, fb, ratio, _decimals(a)):
                return False, f"mətndə {a} → {b} nisbəti uyğun deyil"
        return True, "mətn: yalnız t CO₂ rəqəmi"
    return False, "tip/struktur fərqi"


def classify_otaq(path: str, old: Any, new: Any) -> tuple[bool, str]:
    """M3: icazəli dəyişiklik — mətndən yalnız «; otaq başına N Vt (M otaq)» çıxıb (engine._ROOM_RE), qalan hər şey eyni."""
    from voltiz.engine import _ROOM_RE
    if isinstance(old, str) and isinstance(new, str) and _ROOM_RE.search(old) and _ROOM_RE.sub("", old) == new:
        return True, "mətn: yalnız otaq ifadəsi çıxıb"
    return False, "otaq ifadəsindən başqa fərq"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--co2", nargs=2, type=float, metavar=("KOHNE", "YENI"), help="icazəli dəyişiklik: CO₂ əmsalı köhnə → yeni")
    ap.add_argument("--otaq", action="store_true", help="icazəli dəyişiklik: sübutdan «otaq başına … (N otaq)» çıxıb (M3)")
    ap.add_argument("--yaz", action="store_true", help="yoxlama keçərsə dəyişən golden fayllarını yaz")
    a = ap.parse_args()

    env = json.loads((qn.GOLDEN / "_ortam.json").read_text(encoding="utf-8"))["incidents"]
    with tempfile.TemporaryDirectory(prefix="voltiz_golden_", ignore_cleanup_errors=True) as tmp:
        results, _ = qn._run(env, Path(tmp))

    ratio = a.co2[1] / a.co2[0] if a.co2 else None
    all_diffs: list[tuple[str, str, Any, Any, bool, str]] = []
    changed_files = []
    for name, data in results.items():
        old = json.loads((qn.GOLDEN / f"{name}.json").read_text(encoding="utf-8"))
        diffs: list[tuple[str, Any, Any]] = []
        walk(old, data, name, diffs)
        if diffs:
            changed_files.append(name)
        for p, o, n in diffs:
            ok, why = classify(p, o, n, ratio) if ratio else classify_otaq(p, o, n) if a.otaq else (False, "")
            all_diffs.append((name, p, o, n, ok, why))

    print(f"Fərq: {len(all_diffs)} sahə, {len(changed_files)} fayl ({', '.join(changed_files) or '—'})")
    if ratio:
        print(f"Gözlənilən nisbət yeni/köhnə = {a.co2[1]}/{a.co2[0]} = {ratio:.4f}")
    for name, p, o, n, ok, why in all_diffs:
        so, sn = (str(o), str(n))
        if isinstance(o, str):
            mo, mn = CO2_TXT.findall(o), CO2_TXT.findall(n)
            so = "mətn: " + ", ".join(x + " t CO₂" for x, _ in mo) if mo else so[:80]
            sn = "mətn: " + ", ".join(x + " t CO₂" for x, _ in mn) if mn else sn[:80]
        mark = ("✓" if ok else "✗") if (ratio or a.otaq) else "·"
        print(f"  {mark} {p}: {so} → {sn}  {why}")
    if not (ratio or a.otaq):
        return 0 if not all_diffs else 1
    bad = [d for d in all_diffs if not d[4]]
    if bad:
        print(f"DAYAN: {len(bad)} sahə icazəli dəyişiklik deyil — golden yazılmadı.")
        return 1
    print(f"OK: dəyişən YALNIZ icazəli sahələrdir ({len(all_diffs)})" + (f", nisbət {ratio:.4f}." if ratio else " — otaq ifadəsi."))
    if a.yaz:
        for name in changed_files:
            (qn.GOLDEN / f"{name}.json").write_text(json.dumps(results[name], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"Golden yeniləndi: {', '.join(changed_files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
