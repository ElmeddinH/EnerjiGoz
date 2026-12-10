#!/usr/bin/env python3
"""T26: TESLIM çıxışının ağlabatanlıq yoxlaması — cavab faylı OLMADAN (10.12 runbook, 12:20 addımı).

    .venv\\Scripts\\python scripts/teslim_yoxla.py teslim\\20261210_1215
    .venv\\Scripts\\python scripts/teslim_yoxla.py teslim\\20261210_1215\\tapintilar_KhanVision.xlsx

Yalnız oxuyur: mühərrik, eksport və TESLIM faylları dəyişmir. Gözlənilən dəyərlər (vərəq sırası, brifinq sütunları,
tarif 0.125, CO₂ 0.384) burada müstəqil yazılıb — eksport dəyişsə, yoxlama bunu tutur.
Hər yoxlama: OK / XƏBƏRDARLIQ / XƏTA + səbəb. Nəticə: konsolda cədvəl + <qovluq>/teslim_yoxla.md.
Çıxış kodu: 0 — XƏTA yoxdur (xəbərdarlıq ola bilər), 1 — XƏTA var.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

import openpyxl

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

OK, WARN, ERR = "OK", "XƏBƏRDARLIQ", "XƏTA"
XLSX_NAME = "tapintilar_KhanVision.xlsx"
CSV_NAME = "tapintilar_KhanVision.csv"
RESMI_XLSX, RESMI_CSV = "tapintilar_resmi_KhanVision.xlsx", "tapintilar_resmi_KhanVision.csv"  # T37
SHEETS = ["Tapıntılar", "Qənaət", "Xülasə", "Metod", "Dataset keyfiyyəti"]
# T36: texniki tapşırığın §4 «Tapıntılar cədvəlinin formatı» — ilk 7 sütun dəqiq bu ad və sırada
BRIEF_COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]
ALIAS = {"Başlanğıc": "Başlanğıc tarixi", "Son": "Son tarix", "Artıq kVt·s": "Artıq istehlak, kVt·saat", "Sübut": "Sübut (qısa)"}
TARIFF = 0.125            # AZN / kVt·s
CO2 = 0.384               # kq / kVt·s (voltiz/config.py, UNFCCC IFI v3.2)
SHARE_WARN = 20.0         # Σ artıq / ümumi istehlak, %
MAX_ROWS = 25
NO_ANOMALY = "anomaliya yoxdur"
DASH = "—"
BAD_TEXT = ("nan", "none", "null", "inf", "-inf", "#div/0!", "#value!", "#ref!", "#n/a", "#name?", "#num!")
# Tip (UI adı) → gözlənilən Günün hissəsi. NIGHT_AC «iş vaxtından sonra»dır: mühərrik 18–22 saatlarını «axşam» adlandırır.
TIP_PART = {
    "İş vaxtından sonra kondisioner açıq qalır": {"gecə", "axşam"},
    "Həftəsonu və bayram günləri rejimi": {"qeyri-iş günü"},
    "Fərdi elektrik qızdırıcıları": {"iş saatları"},
}


def _bad(v: Any) -> bool:
    """Boş, NaN, None, #DIV/0 və s."""
    if v is None:
        return True
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return True
    return isinstance(v, str) and (not v.strip() or v.strip().lower() in BAD_TEXT or "#div/0" in v.lower())


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def _day(v: Any) -> date | None:
    if hasattr(v, "date"):
        return v.date()
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def _rows(ws: Any) -> tuple[list[Any], list[list[Any]]]:
    """Başlıq + məlumat sətirləri (ilk tam boş sətrə qədər — Qənaət-dəki alt qeyd sayılmır)."""
    it = ws.iter_rows(values_only=True)
    head = list(next(it, []) or [])
    out = []
    for r in it:
        if all(x is None for x in r):
            break
        out.append(list(r) + [None] * (len(head) - len(r)))
    return head, out


class Yoxlama:
    def __init__(self) -> None:
        self.items: list[tuple[str, str, str, str]] = []

    def add(self, no: str, ad: str, status: str, sebeb: str) -> None:
        self.items.append((no, ad, status, sebeb))

    def errors(self) -> int:
        return sum(1 for x in self.items if x[2] == ERR)

    def warnings(self) -> int:
        return sum(1 for x in self.items if x[2] == WARN)


def _worst(problems: list[tuple[str, str]], ok_text: str) -> tuple[str, str]:
    """[(status, mətn)] → bir sətir: ən ağır status, ilk 4 səbəb."""
    if not problems:
        return OK, ok_text
    st = ERR if any(s == ERR for s, _ in problems) else WARN
    txt = "; ".join(t for _, t in problems[:4]) + (f" (+{len(problems) - 4})" if len(problems) > 4 else "")
    return st, txt


def check(folder: Path, xlsx: Path) -> Yoxlama:
    y = Yoxlama()
    if not xlsx.exists():
        y.add("0", "Fayl", ERR, f"{xlsx.name} tapılmadı ({folder})")
        return y
    wb = openpyxl.load_workbook(xlsx, data_only=True, read_only=True)

    # 1. Vərəqlər və brifinq sütunları
    pr = []
    if wb.sheetnames != SHEETS:
        pr.append((ERR, f"vərəqlər {wb.sheetnames}, gözlənilən {SHEETS}"))
    if "Tapıntılar" not in wb.sheetnames:
        y.add("1", "Vərəqlər, sütun sırası", ERR, "«Tapıntılar» vərəqi yoxdur")
        return y
    head, rows = _rows(wb["Tapıntılar"])
    if head[:7] != BRIEF_COLS:
        pr.append((ERR, f"Tapıntılar ilk 7 sütun {head[:7]}, gözlənilən (texniki tapşırıq §4) {BRIEF_COLS}"))
    y.add("1", "Vərəqlər, sütun sırası", *_worst(pr, f"{len(SHEETS)} vərəq düzgün sırada, ilk 7 sütun texniki tapşırığın formatı"))
    col = {h: i for i, h in enumerate(head)}

    def get(r: list[Any], name: str) -> Any:
        name = ALIAS.get(name, name)
        return r[col[name]] if name in col else None

    none_rows = [r for r in rows if get(r, "Tip") == NO_ANOMALY]
    real = [r for r in rows if get(r, "Tip") != NO_ANOMALY]

    # 2. Boş / NaN / None / #DIV/0; İzah boş deyil
    pr = []
    for i, r in enumerate(rows, start=2):
        for h, v in zip(head, r):
            if _bad(v):
                pr.append((ERR, f"Tapıntılar sətir {i}, «{h}» boşdur və ya {v!r}"))
        iz = get(r, "İzah")
        if isinstance(iz, str) and iz.strip() == DASH:
            pr.append((ERR, f"Tapıntılar sətir {i}: İzah «—»"))
    q_head, q_rows = _rows(wb["Qənaət"]) if "Qənaət" in wb.sheetnames else ([], [])
    q_total = next((r for r in q_rows if len(r) > 1 and r[1] == "CƏM"), None)
    for i, r in enumerate(q_rows, start=2):
        cols = range(2, 10) if r is q_total else range(len(q_head))  # CƏM: Tədbir və Əminlik boş ola bilər
        for k in cols:
            if k < len(r) and _bad(r[k]):
                pr.append((ERR, f"Qənaət sətir {i}, «{q_head[k]}» boşdur və ya {r[k]!r}"))
    if not q_rows and real:
        pr.append((ERR, "Qənaət vərəqi boşdur"))
    y.add("2", "Boş / NaN / #DIV/0, İzah", *_worst(pr, f"Tapıntılar {len(rows)} sətir, Qənaət {len(q_rows)} sətir — boş xana yoxdur"))

    # 3. Tarixlər datasetin dövründə
    dq_path = folder / "dataset_yoxlama.json"
    periods: dict[str, tuple[date, date]] = {}
    total_kwh = None
    if dq_path.exists():
        dq = json.loads(dq_path.read_text(encoding="utf-8"))
        for b in dq.get("binalar", []):
            st = b.get("stats") or {}
            a, z = _day(st.get("baslangic")), _day(st.get("son"))
            if a and z:
                periods[str(st.get("bina") or (b.get("spec") or {}).get("ad"))] = (a, z)
            if _num(st.get("kwh_cemi")) is not None:
                total_kwh = (total_kwh or 0.0) + float(st["kwh_cemi"])
    pr = []
    if not periods:
        pr.append((WARN, "dataset_yoxlama.json yoxdur və ya dövr yazılmayıb — yalnız Başlanğıc ≤ Son yoxlandı"))
    for r in real:
        no, a, z = get(r, "№"), _day(get(r, "Başlanğıc")), _day(get(r, "Son"))
        if not a or not z:
            pr.append((ERR, f"№{no}: tarix oxunmur ({get(r, 'Başlanğıc')!r} / {get(r, 'Son')!r})"))
            continue
        if a > z:
            pr.append((ERR, f"№{no}: Başlanğıc {a} > Son {z}"))
        per = periods.get(str(get(r, "Bina"))) or (next(iter(periods.values())) if len(periods) == 1 else None)
        if periods and per is None:
            pr.append((WARN, f"№{no}: bina «{get(r, 'Bina')}» dataset_yoxlama.json-da yoxdur"))
        elif per and not (per[0] <= a and z <= per[1]):
            pr.append((ERR, f"№{no}: {a}–{z} datasetin dövründən ({per[0]}–{per[1]}) kənardır"))
    dv = ", ".join(f"{k}: {a}–{z}" for k, (a, z) in periods.items())
    y.add("3", "Tarixlər dövr daxilində", *_worst(pr, f"{len(real)} tapıntı, Başlanğıc ≤ Son, dövr {dv}"))

    # 4. AZN və CO2 t
    pr = []
    for r in real:
        no, kwh, azn, co2 = get(r, "№"), _num(get(r, "Artıq kVt·s")), _num(get(r, "AZN")), _num(get(r, "CO2 t"))
        if kwh is None or azn is None or co2 is None:
            pr.append((ERR, f"№{no}: kVt·s / AZN / CO2 t rəqəm deyil"))
            continue
        if abs(azn - kwh * TARIFF) > 0.01:
            pr.append((ERR, f"№{no}: AZN {azn} ≠ {kwh:g} × {TARIFF} = {kwh * TARIFF:.2f}"))
        if abs(co2 - kwh * CO2 / 1000.0) > 0.001:
            pr.append((ERR, f"№{no}: CO2 t {co2} ≠ {kwh:g} × {CO2} / 1000 = {kwh * CO2 / 1000:.3f}"))
    y.add("4", "AZN = kVt·s × 0.125, CO2", *_worst(pr, f"{len(real)} sətirdə AZN (±0.01) və CO2 t (±0.001) uyğundur"))

    # 5. Σ artıq < ümumi istehlak
    s = sum(_num(get(r, "Artıq kVt·s")) or 0.0 for r in real)
    if not total_kwh:
        y.add("5", "Σ artıq / ümumi istehlak", WARN, f"Σ artıq {s:,.0f} kVt·s; ümumi istehlak dataset_yoxlama.json-da yoxdur".replace(",", " "))
    else:
        pct = 100.0 * s / total_kwh
        txt = f"Σ artıq {s:,.0f} / ümumi {total_kwh:,.0f} kVt·s = {pct:.2f}%".replace(",", " ")
        st = ERR if s >= total_kwh else WARN if pct > SHARE_WARN else OK
        y.add("5", "Σ artıq / ümumi istehlak", st, txt + (f" (> {SHARE_WARN:g}% — şübhəli dərəcədə böyük)" if st == WARN else ""))

    # 6. 0 < Orta ≤ maks
    pr = []
    for r in real:
        no, v = get(r, "№"), str(get(r, "Orta / maks artıq kVt"))
        m = re.fullmatch(r"\s*(-?[\d.]+)\s*/\s*(-?[\d.]+)\s*", v)
        if not m:
            pr.append((ERR, f"№{no}: «{v}» oxunmur"))
            continue
        orta, maks = float(m.group(1)), float(m.group(2))
        if not (0 < orta <= maks):
            pr.append((ERR, f"№{no}: orta {orta} / maks {maks} (0 < orta ≤ maks pozulub)"))
    y.add("6", "0 < Orta ≤ maks", *_worst(pr, f"{len(real)} sətirdə 0 < orta ≤ maks"))

    # 7. Qənaət CƏM
    if not real:
        y.add("7", "Qənaət CƏM", OK, "anomaliya yoxdur — Qənaət CƏM tələb olunmur")
    elif q_total is None:
        y.add("7", "Qənaət CƏM", ERR, "Qənaət vərəqində «CƏM» sətri yoxdur")
    else:
        kv, az = [_num(x) for x in q_total[3:6]], [_num(x) for x in q_total[6:9]]
        if any(x is None for x in kv + az) or sum(kv) <= 0:
            y.add("7", "Qənaət CƏM", ERR, f"CƏM boşdur: kVt·s {q_total[3:6]}, AZN {q_total[6:9]}")
        elif not (kv[0] <= kv[1] <= kv[2] and az[0] <= az[1] <= az[2]):
            y.add("7", "Qənaət CƏM", ERR, f"aşağı ≤ mərkəz ≤ yuxarı pozulub: kVt·s {kv}, AZN {az}")
        else:
            y.add("7", "Qənaət CƏM", OK, f"kVt·s {kv[0]:,.0f} / {kv[1]:,.0f} / {kv[2]:,.0f}; AZN {az[0]:,.0f} / {az[1]:,.0f} / {az[2]:,.0f} "
                                     "(aşağı ≤ mərkəz ≤ yuxarı)".replace(",", " "))

    # 8. Tip ↔ Günün hissəsi
    pr = []
    for r in real:
        exp = TIP_PART.get(str(get(r, "Tip")))
        part = str(get(r, "Günün hissəsi"))
        if exp and part not in exp:
            pr.append((WARN, f"№{get(r, '№')}: «{get(r, 'Tip')}» — «{part}» (gözlənilən: {' / '.join(sorted(exp))})"))
    n_chk = sum(1 for r in real if str(get(r, "Tip")) in TIP_PART)
    y.add("8", "Tip ↔ Günün hissəsi", *_worst(pr, f"{n_chk} sətir yoxlandı (gecə kondisioneri, həftəsonu, qızdırıcı) — uyğundur"))

    # 9. Sətir sayı və № ardıcıllığı
    pr = []
    if not rows:
        pr.append((ERR, "Tapıntılar boşdur (nə tapıntı, nə «anomaliya yoxdur»)"))
    elif len(rows) > MAX_ROWS:
        pr.append((ERR, f"{len(rows)} sətir > {MAX_ROWS}"))
    nums = [get(r, "№") for r in rows if get(r, "№") != DASH]
    if nums and [(_num(x)) for x in nums] != [float(i) for i in range(1, len(nums) + 1)]:
        pr.append((ERR, f"№ ardıcıl deyil: {nums}"))
    if none_rows and real and len({str(get(r, 'Bina')) for r in rows}) == 1:
        pr.append((ERR, "eyni binada həm tapıntı, həm «anomaliya yoxdur»"))
    ok_txt = (f"{len(rows)} sətir, № 1–{len(nums)} ardıcıl" if real else "«anomaliya yoxdur» sətri")
    y.add("9", "Sətir sayı, № ardıcıl", *_worst(pr, ok_txt))

    # 10. CSV
    cp = folder / CSV_NAME
    if not cp.exists():
        y.add("10", "CSV", ERR, f"{CSV_NAME} yoxdur")
    else:
        raw = cp.read_bytes()
        with cp.open(encoding="utf-8-sig", newline="") as fh:
            lines = list(csv.reader(fh))
        n_csv = max(0, len(lines) - 1)
        pr = []
        if not raw.startswith(b"\xef\xbb\xbf"):
            pr.append((ERR, "UTF-8 BOM yoxdur (Excel Azərbaycan hərflərini pozar)"))
        if lines and lines[0][:7] != BRIEF_COLS:
            pr.append((ERR, f"CSV ilk 7 sütun {lines[0][:7]}, gözlənilən (texniki tapşırıq §4) {BRIEF_COLS}"))
        if n_csv != len(rows):
            pr.append((ERR, f"CSV {n_csv} sətir ≠ xlsx {len(rows)} sətir"))
        y.add("10", "CSV", *_worst(pr, f"BOM var, {n_csv} sətir = xlsx"))

    # 11. run_log
    lp = folder / "run_log.txt"
    if not lp.exists():
        y.add("11", "run_log", ERR, "run_log.txt yoxdur")
    else:
        log = lp.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^git_commit:\s*(\S+)", log, flags=re.M)
        pr = []
        if not m or m.group(1) in ("?", "-", DASH):
            pr.append((ERR, "git_commit yoxdur"))
        bad = [ln.strip() for ln in log.splitlines() if "XƏTA" in ln]
        if bad:
            pr.append((ERR, f"jurnalda XƏTA: {bad[0][:120]}"))
        dirty = "commit olunmamış" in log
        y.add("11", "run_log", *_worst(pr, f"git_commit {m.group(1)[:10] if m else '?'}"
                                       + (" (+ commit olunmamış dəyişikliklər)" if dirty else "") + ", XƏTA yoxdur"))

    # 12. T37: rəsmi təhvil faylları — dəqiq 7 sütun, sətirlər = Tapıntılar-ın ilk 7 sütunu
    def norm(v: Any) -> str:
        x = _num(v)
        return f"{x:g}" if x is not None and not isinstance(v, bool) else str(v if v is not None else "").strip()

    want = [[norm(c) for c in r[:7]] for r in rows]
    pr = []
    rx, rc = folder / RESMI_XLSX, folder / RESMI_CSV
    for f in (rx, rc):
        if not f.exists():
            pr.append((ERR, f"{f.name} yoxdur"))
    if rx.exists():
        rwb = openpyxl.load_workbook(rx, read_only=True, data_only=True)
        try:
            if rwb.sheetnames != ["Tapıntılar"]:
                pr.append((ERR, f"{RESMI_XLSX}: vərəqlər {rwb.sheetnames}, gözlənilən ['Tapıntılar']"))
            rh, rr = _rows(rwb[rwb.sheetnames[0]])
        finally:
            rwb.close()
        if rh != BRIEF_COLS:
            pr.append((ERR, f"{RESMI_XLSX}: başlıq {rh}, gözlənilən dəqiq {BRIEF_COLS}"))
        if [[norm(c) for c in r] for r in rr] != want:
            pr.append((ERR, f"{RESMI_XLSX}: sətirlər Tapıntılar-ın ilk 7 sütunu ilə eyni deyil ({len(rr)} ↔ {len(rows)})"))
    if rc.exists():
        raw = rc.read_bytes()
        with rc.open(encoding="utf-8-sig", newline="") as fh:
            lines = list(csv.reader(fh))
        if not raw.startswith(b"\xef\xbb\xbf"):
            pr.append((ERR, f"{RESMI_CSV}: UTF-8 BOM yoxdur"))
        if not lines or lines[0] != BRIEF_COLS:
            pr.append((ERR, f"{RESMI_CSV}: başlıq {lines[0] if lines else []}, gözlənilən dəqiq {BRIEF_COLS}"))
        elif [[norm(c) for c in r] for r in lines[1:]] != want:
            pr.append((ERR, f"{RESMI_CSV}: sətirlər Tapıntılar-ın ilk 7 sütunu ilə eyni deyil ({len(lines) - 1} ↔ {len(rows)})"))
    y.add("12", "Rəsmi fayl (7 sütun)", *_worst(pr, f"{RESMI_XLSX} + .csv: dəqiq 7 sütun, {len(rows)} sətir = Tapıntılar"))
    wb.close()
    return y


def render(y: Yoxlama, folder: Path) -> tuple[str, str]:
    hokm = f"{y.errors()} XƏTA, {y.warnings()} XƏBƏRDARLIQ"
    w = max(len(x[1]) for x in y.items)
    con = [f"TESLIM yoxlaması: {folder}", f"{'№':>2} | {'Yoxlama':<{w}} | {'Status':<11} | Səbəb", "-" * (w + 60)]
    con += [f"{no:>2} | {ad:<{w}} | {st:<11} | {sb}" for no, ad, st, sb in y.items]
    con.append(f"YEKUN: {hokm}")
    md = [f"# TESLIM yoxlaması — {folder.name}", "", f"**{hokm}** (cavab faylı olmadan, `scripts/teslim_yoxla.py`)", "",
          "| № | Yoxlama | Status | Səbəb |", "|---|---|---|---|"]
    md += [f"| {no} | {ad} | {st} | {sb.replace('|', '/')} |" for no, ad, st, sb in y.items]
    return "\n".join(con), "\n".join(md) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="TESLIM çıxışının ağlabatanlıq yoxlaması (cavab faylı olmadan)")
    ap.add_argument("yol", help="teslim\\<qovluq> və ya oradakı xlsx")
    a = ap.parse_args(argv)
    p = Path(a.yol)
    folder, xlsx = (p.parent, p) if p.suffix.lower() == ".xlsx" else (p, p / XLSX_NAME)
    y = check(folder, xlsx)
    con, md = render(y, folder)
    print(con)
    if folder.is_dir():
        (folder / "teslim_yoxla.md").write_text(md, encoding="utf-8")
        print(f"→ {folder / 'teslim_yoxla.md'}")
    return 1 if y.errors() else 0


if __name__ == "__main__":
    sys.exit(main())
