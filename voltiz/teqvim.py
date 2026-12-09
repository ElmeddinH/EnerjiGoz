"""T19: bayram təqvimi (opsional komanda faylı `data/teqvim/bayramlar.csv`).

Kodda əvvəllər **bayram siyahısı yox idi** (T19 auditi): iş günü datasetin «İş / qeyri-iş günü» sütunundan oxunur
(`ingest.load_building_dataset`), sütun yoxdursa və ya məlumat vermirsə — yalnız B.e.–Cümə təqvimi (WORKDAY_CALENDAR).
Bu modul həmin ehtiyat yolunu bayramlarla tamamlayır:

  * fayl VARSA — təqvim ehtiyatında bayram günləri qeyri-iş sayılır; ön yoxlama (`voltiz/precheck.py`) datasetin
    bütün illərini əhatə edib-etmədiyini yoxlayır;
  * fayl YOXDURSA — köhnə davranış (yalnız şənbə-bazar), heç nə dəyişmir.

İş günü sütunu olan datasetlərdə (A, B, qızıl nüsxə) nəticə dəyişmir: data həmişə birincidir.

Format (UTF-8, vergül):  tarix,ad,tip,il,menbe   — tarix YYYY-MM-DD; il boşdursa tarixdən götürülür.
tip: bayram / kocurulmus_istirahet → qeyri-iş günü; **kocurulmus_is_gunu** (və ya tipdə "iş günü") → İŞ günü
(məs. istirahət günü ilə dəyişdirilmiş şənbə). Komanda faylı (T19): 2024–2027, mənbələr — Əmək Məcəlləsi m.105, NK qərarları.
"""
from __future__ import annotations

import csv
from datetime import date
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BAYRAM_FILE = ROOT / "data" / "teqvim" / "bayramlar.csv"
COLUMNS = ("tarix", "ad", "tip", "il", "menbe")


def load_holidays(path: str | Path | None = None) -> dict[str, Any]:
    """{status: yoxdur|ok|qusurlu, path, dates: {date: {ad, tip, menbe}}, years: [..], warnings: [..]}.
    Qüsurlu sətirlər atılır (xəbərdarlıqla); fayl ümumiyyətlə oxunmursa — status qusurlu, dates boş."""
    p = Path(path) if path else BAYRAM_FILE
    out: dict[str, Any] = {"status": "yoxdur", "path": str(p), "dates": {}, "years": [], "warnings": []}
    if not p.exists():
        return out
    try:
        text = p.read_text(encoding="utf-8-sig")
    except OSError as exc:
        out.update(status="qusurlu", warnings=[f"{p.name} oxunmadı: {exc}"])
        return out
    rows = list(csv.DictReader(text.splitlines()))
    if not rows or "tarix" not in (rows[0].keys() if rows else []):
        out.update(status="qusurlu", warnings=[f"{p.name}: başlıq sətri «{','.join(COLUMNS)}» olmalıdır"])
        return out
    dates: dict[date, dict[str, str]] = {}
    for i, r in enumerate(rows, start=2):
        raw = str(r.get("tarix") or "").strip()
        try:
            d = date.fromisoformat(raw)
        except ValueError:
            out["warnings"].append(f"{p.name}, sətir {i}: tarix «{raw}» YYYY-MM-DD deyil — atıldı")
            continue
        il = str(r.get("il") or "").strip()
        if il and il != str(d.year):
            out["warnings"].append(f"{p.name}, sətir {i}: il {il} tarixlə ({d}) uyğun deyil — tarix əsas götürüldü")
        tip = str(r.get("tip") or "").strip()
        dates[d] = {"ad": str(r.get("ad") or "").strip(), "tip": tip, "menbe": str(r.get("menbe") or "").strip(),
                    "is_gunu": is_workday_type(tip)}
    out.update(status="ok" if dates else "qusurlu", dates=dates, years=sorted({d.year for d in dates}))
    return out


def is_workday_type(tip: str) -> bool:
    """"kocurulmus_is_gunu", "Köçürülmüş iş günü" → True (həmin tarix iş günüdür); qalanları qeyri-iş."""
    from .ingest import norm_text  # dövri import yoxdur
    t = norm_text(tip).replace("_", " ")
    if re.search(r"qeyri|\bnon|istirahet|bayram|holiday", t):
        return False
    return bool(re.search(r"\bis gunu\b|workday|working day", t))


def calendar_flags(dates_index: Any, hol: dict[str, Any] | None = None) -> tuple[Any, int, int]:
    """B.e.–Cümə + təqvim: (iş günü massivi, qeyri-iş edilən həftəiçi gün sayı, iş edilən həftəsonu gün sayı)."""
    import numpy as np
    import pandas as pd
    hol = hol if hol is not None else load_holidays()
    d = pd.Series(pd.to_datetime(dates_index))
    work = (d.dt.day_of_week < 5).to_numpy()
    if hol.get("status") != "ok":
        return work, 0, 0
    days = d.dt.date
    off = {k for k, v in hol["dates"].items() if not v.get("is_gunu")}
    on = {k for k, v in hol["dates"].items() if v.get("is_gunu")}
    is_off, is_on = days.isin(off).to_numpy(), days.isin(on).to_numpy()
    n_off = int(pd.Series(days[is_off & work]).nunique())
    n_on = int(pd.Series(days[is_on & ~work]).nunique())
    return np.where(is_on, True, work & ~is_off), n_off, n_on


def coverage(years_needed: list[int], hol: dict[str, Any] | None = None) -> dict[str, Any]:
    """Datasetin illəri təqvimdə varmı? {ok, missing: [il], covered: [il], status}."""
    hol = hol if hol is not None else load_holidays()
    have = set(hol.get("years") or [])
    missing = [y for y in sorted(set(years_needed)) if y not in have]
    return {"ok": not missing and hol.get("status") == "ok", "missing": missing,
            "covered": [y for y in sorted(set(years_needed)) if y in have], "status": hol.get("status")}
