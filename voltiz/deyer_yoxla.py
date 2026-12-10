"""T31b: səssiz yanlışları səsli et — dəyər yoxlamaları (ön yoxlama, ingest və kanonik CSV eyni funksiyanı çağırır).

Aşkarlama mühərrikinə və baza modelinə toxunmur: yalnız mühərrikə gedən sərfiyyat/temperatur seriyasını yoxlayır və
istifadəçi açıq flag verəndə çevirir. Hər şübhə XƏTA-dır (təhvil dayanır) və «Nə etməli»-də hazır əmr göstərilir —
tarix formatı (T22) nümunəsi ilə. Flag-lar mühit dəyişəni ilə ötürülür ki, ön yoxlama, kanonik CSV və ingest eyni
qaydanı görsün (TESLIM.bat → dataset_yoxla.py + teslim.py, cli.py):

  --vahid kvts|mvts|vts        sərfiyyatın vahidi (ad nə desə də); mvts → ×1000, vts → ×0.001       VOLTIZ_VAHID
  --kumulyativ                 sütun kumulyativ sayğac göstəricisidir → ardıcıl fərq                VOLTIZ_KUMULYATIV

Hədlər A, B, tests/fixtures və qırmızı komandanın d1–d15 datasetlərində işə düşmür (T31b ölçüsü: median ≥ 11.8 kVt·s,
addımların ≤ 87%-i ≥ 0, temperatur ≤ 32 °C, sıfır ardıcıllığı/mənfi yoxdur, dövr 365 gün, ən uzun boşluq 14 gün).
"""
from __future__ import annotations

import os
from typing import Any

import numpy as np
import pandas as pd

ENV_VAHID = "VOLTIZ_VAHID"
ENV_KUMULYATIV = "VOLTIZ_KUMULYATIV"

VAHIDLER = ("kvts", "mvts", "vts")
VAHID_KEY = {"kvts": "kVt", "mvts": "MVt", "vts": "Vt"}  # ingest.KWH_UNIT_FACTOR açarları

MVT_MEDIAN_MAX = 1.0       # saatlıq median < 1 kVt·s → vahid MVt·s ola bilər
CUM_NONNEG = 0.98          # addımların ≥ 98%-i ≥ 0 …
CUM_RATIO = 100.0          # … və max > 100 × median(fərq) → kumulyativ sayğac

# cli.py dayanır (exit 2), server və TESLIM ön yoxlaması bunları XƏTA kimi göstərir
BLOCKING = frozenset({"KWH_UNIT_SUSPECT", "CUMULATIVE_SUSPECT"})


# ------------------------------------------------------------------------------------------------ flag-lar
def settings() -> dict[str, Any]:
    """Aktiv flag-lar (mühitdən). Qeyri-düzgün dəyər → ValueError (aydın mesaj)."""
    v = (os.environ.get(ENV_VAHID) or "").strip().lower() or None
    if v is not None and v not in VAHIDLER:
        raise ValueError(f"--vahid «{v}» tanınmır — mümkün dəyərlər: {', '.join(VAHIDLER)}")
    return {"vahid": v, "kumulyativ": os.environ.get(ENV_KUMULYATIV) == "1"}


OFF = {"vahid": None, "kumulyativ": False}


def add_args(ap: Any) -> None:
    """TESLIM.bat / teslim.py / dataset_yoxla.py / cli.py üçün eyni flag-lar."""
    ap.add_argument("--vahid", default=None, choices=VAHIDLER,
                    help="Sərfiyyatın vahidi: kvts (kVt·s, olduğu kimi) | mvts (MVt·s → ×1000) | vts (Vt·s → ×0.001)")
    ap.add_argument("--kumulyativ", action="store_true",
                    help="Sərfiyyat sütunu kumulyativ sayğac göstəricisidir → ardıcıl fərq (mənfi fərq = sıfırlanma → boşluq)")


def apply_args(a: Any) -> None:
    """argparse nəticəsi → mühit (ön yoxlama, kanonik CSV, ingest eyni qaydanı görür)."""
    if getattr(a, "vahid", None):
        os.environ[ENV_VAHID] = a.vahid
    if getattr(a, "kumulyativ", False):
        os.environ[ENV_KUMULYATIV] = "1"


def active_flags(exclude: tuple[str, ...] = ()) -> list[str]:
    """Hazır əmrdə artıq verilmiş flag-lar da qalsın (tarix formatı daxil). exclude: flag adları (məs. "--vahid")."""
    out: list[str] = []
    tf = (os.environ.get("VOLTIZ_TARIX_FORMATI") or "auto").strip().lower()
    if tf != "auto":
        out += ["--tarix-formati", tf]
    try:
        s = settings()
    except ValueError:
        s = OFF
    if s["vahid"]:
        out += ["--vahid", s["vahid"]]
    if s["kumulyativ"]:
        out.append("--kumulyativ")
    res, skip = [], False
    for i, x in enumerate(out):
        if skip:
            skip = False
            continue
        if x in exclude:
            skip = i + 1 < len(out) and not out[i + 1].startswith("--")
            continue
        res.append(x)
    return res


def hazir_emr(fayl: str, flag: str, cli: bool = False) -> str:
    """Hazır əmr: TESLIM.bat "<fayl>" <aktiv flag-lar> <flag> (cli=True → python cli.py <fayl> …)."""
    name = flag.split()[0]
    parts = active_flags(exclude=(name,)) + flag.split()
    tail = (" " + " ".join(parts)) if parts else ""
    return f'python cli.py "{fayl}"{tail}' if cli else f'TESLIM.bat "{fayl}"{tail}'


# ------------------------------------------------------------------------------------------------ köməkçilər
def _ordered(ts: Any, x: Any) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(vaxt, dəyər) zaman sırası ilə, vaxtı və dəyəri olan sətirlər; təkrar vaxtda ilki (ingest kimi). Qaytarır:
    (vaxt, dəyər, orijinal index etiketləri) — hamısı eyni sırada."""
    xs = pd.Series(np.asarray(x, dtype=float), index=getattr(x, "index", None))
    t = pd.Series(pd.to_datetime(pd.Series(ts).to_numpy()), index=xs.index)
    ok = t.notna() & xs.notna()
    order = t[ok].sort_values(kind="stable")
    order = order[~order.duplicated()]
    return order.reset_index(drop=True), xs[order.index].reset_index(drop=True), pd.Series(order.index)


def step_of(ts: Any) -> pd.Timedelta:
    u = pd.Series(np.sort(pd.Series(pd.to_datetime(pd.Series(ts).to_numpy())).dropna().unique()))
    d = u.diff().dropna()
    d = d[d > pd.Timedelta(0)]
    return d.median() if len(d) else pd.Timedelta(hours=1)


# ------------------------------------------------------------------------------------------------ 2) kumulyativ
def cumulative_suspect(ts: Any, kwh: Any) -> dict[str, float] | None:
    """Addımların ≥ 98%-i ≥ 0 və max > 100 × median(fərq) → kumulyativ sayğac göstəricisi (saatlıq sərfiyyat deyil)."""
    _, x, _ = _ordered(ts, kwh)
    if len(x) < 3 or float(x.max()) <= float(x.min()):
        return None
    d = x.diff().dropna()
    nonneg = float((d >= 0).mean())
    med = float(d.median())
    if nonneg >= CUM_NONNEG and float(x.max()) > CUM_RATIO * med:
        return {"nonneg": nonneg, "max": float(x.max()), "median_diff": med}
    return None


def cumulative_to_interval(ts: Any, kwh: Any) -> tuple[pd.Series, dict[str, int]]:
    """Kumulyativ göstərici → interval sərfiyyatı (ardıcıl fərq, zaman sırası ilə). Mənfi fərq = sayğac sıfırlanması → NaN;
    boşluqdan sonrakı fərq (addım > nominal) bir neçə saatın cəmidir → NaN; ilk sətir NaN. Eyni index qaytarılır."""
    t, x, lab = _ordered(ts, kwh)
    d = x.diff()
    dt = t.diff()
    step = step_of(t)
    reset = d < 0
    after_gap = (dt > step * 1.5) & ~reset & d.notna()
    d[reset | after_gap] = np.nan
    kwh = pd.Series(kwh, dtype=float)
    out = pd.Series(np.nan, index=kwh.index, dtype=float)
    out.loc[lab.to_numpy()] = d.to_numpy()
    return out, {"sifirlanma": int(reset.sum()), "bosluqdan_sonra": int(after_gap.sum())}


# ------------------------------------------------------------------------------------------------ hamısı bir yerdə
def transform(ts: Any, kwh: pd.Series, temp: pd.Series, temp_col: str, s: dict[str, Any]) -> tuple[pd.Series, pd.Series, dict[str, Any]]:
    """Ön yoxlama, kanonik CSV və ingest üçün eyni ardıcıllıq. kwh — vahidi artıq kVt·s-ə çevrilmiş (adla və ya --vahid ilə).
    Qaytarır: (kwh, temp, hesabat) — çevrilmiş seriyalar (eyni index) və şübhələr/çevirmələr."""
    rep: dict[str, Any] = {"kumulyativ": None, "kumulyativ_cevrildi": None, "mvt": None, "median": None}
    kwh = pd.Series(kwh, dtype=float).copy()
    temp = pd.Series(temp, dtype=float).copy()
    if s.get("kumulyativ"):
        kwh, info = cumulative_to_interval(ts, kwh)
        rep["kumulyativ_cevrildi"] = info
    else:
        rep["kumulyativ"] = cumulative_suspect(ts, kwh)
    if rep["kumulyativ"] is None:  # kumulyativ göstəricidə median mənasızdır
        med = float(np.nanmedian(kwh)) if kwh.notna().any() else float("nan")
        rep["median"] = med if np.isfinite(med) else None
        if s.get("vahid") is None and np.isfinite(med) and med < MVT_MEDIAN_MAX:
            rep["mvt"] = med
    return kwh, temp, rep


# ------------------------------------------------------------------------------------------------ mətnlər
def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def msg_mvt(med: float) -> str:
    return (f"Saatlıq median {med:.3g} kVt·s (< {MVT_MEDIAN_MAX:g}) — vahid MVt·s ola bilər (inzibati bina üçün saatda 1 kVt·s-dən az "
            "real deyil); belə qalsa bütün kVt·s, AZN 1000× az çıxar")


def msg_cum(c: dict[str, float]) -> str:
    return (f"Sərfiyyat demək olar həmişə artır: addımların {c['nonneg']:.1%}-i ≥ 0, maksimum {_n(c['max'])} = median fərqin "
            f"{(c['max'] / c['median_diff']) if c['median_diff'] > 0 else float('inf'):,.0f}×-i — sütun kumulyativ sayğac göstəricisidir, "
            "saatlıq sərfiyyat deyil").replace(",", " ")


def msg_cum_done(info: dict[str, int]) -> str:
    return (f"Kumulyativ göstərici ardıcıl fərqə çevrildi (--kumulyativ): {info['sifirlanma']} mənfi fərq (sayğac sıfırlanması) və "
            f"{info['bosluqdan_sonra']} boşluqdan sonrakı fərq (bir neçə saatın cəmi) boşluq kimi götürüldü")
