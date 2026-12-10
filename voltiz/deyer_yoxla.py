"""T31b: səssiz yanlışları səsli et — dəyər yoxlamaları (ön yoxlama, ingest və kanonik CSV eyni funksiyanı çağırır).

Aşkarlama mühərrikinə və baza modelinə toxunmur: yalnız mühərrikə gedən sərfiyyat/temperatur seriyasını yoxlayır və
istifadəçi açıq flag verəndə çevirir. Hər şübhə XƏTA-dır (təhvil dayanır) və «Nə etməli»-də hazır əmr göstərilir —
tarix formatı (T22) nümunəsi ilə. Flag-lar mühit dəyişəni ilə ötürülür ki, ön yoxlama, kanonik CSV və ingest eyni
qaydanı görsün (TESLIM.bat → dataset_yoxla.py + teslim.py, cli.py):

  --vahid kvts|mvts|vts        sərfiyyatın vahidi (ad nə desə də); mvts → ×1000, vts → ×0.001       VOLTIZ_VAHID

Hədlər A, B, tests/fixtures və qırmızı komandanın d1–d15 datasetlərində işə düşmür (T31b ölçüsü: median ≥ 11.8 kVt·s,
addımların ≤ 87%-i ≥ 0, temperatur ≤ 32 °C, sıfır ardıcıllığı/mənfi yoxdur, dövr 365 gün, ən uzun boşluq 14 gün).
"""
from __future__ import annotations

import os
from typing import Any

import numpy as np
import pandas as pd

ENV_VAHID = "VOLTIZ_VAHID"

VAHIDLER = ("kvts", "mvts", "vts")
VAHID_KEY = {"kvts": "kVt", "mvts": "MVt", "vts": "Vt"}  # ingest.KWH_UNIT_FACTOR açarları

MVT_MEDIAN_MAX = 1.0       # saatlıq median < 1 kVt·s → vahid MVt·s ola bilər

# cli.py dayanır (exit 2), server və TESLIM ön yoxlaması bunları XƏTA kimi göstərir
BLOCKING = frozenset({"KWH_UNIT_SUSPECT"})


# ------------------------------------------------------------------------------------------------ flag-lar
def settings() -> dict[str, Any]:
    """Aktiv flag-lar (mühitdən). Qeyri-düzgün dəyər → ValueError (aydın mesaj)."""
    v = (os.environ.get(ENV_VAHID) or "").strip().lower() or None
    if v is not None and v not in VAHIDLER:
        raise ValueError(f"--vahid «{v}» tanınmır — mümkün dəyərlər: {', '.join(VAHIDLER)}")
    return {"vahid": v}


OFF = {"vahid": None}


def add_args(ap: Any) -> None:
    """TESLIM.bat / teslim.py / dataset_yoxla.py / cli.py üçün eyni flag-lar."""
    ap.add_argument("--vahid", default=None, choices=VAHIDLER,
                    help="Sərfiyyatın vahidi: kvts (kVt·s, olduğu kimi) | mvts (MVt·s → ×1000) | vts (Vt·s → ×0.001)")


def apply_args(a: Any) -> None:
    """argparse nəticəsi → mühit (ön yoxlama, kanonik CSV, ingest eyni qaydanı görür)."""
    if getattr(a, "vahid", None):
        os.environ[ENV_VAHID] = a.vahid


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


# ------------------------------------------------------------------------------------------------ hamısı bir yerdə
def transform(ts: Any, kwh: pd.Series, temp: pd.Series, temp_col: str, s: dict[str, Any]) -> tuple[pd.Series, pd.Series, dict[str, Any]]:
    """Ön yoxlama, kanonik CSV və ingest üçün eyni ardıcıllıq. kwh — vahidi artıq kVt·s-ə çevrilmiş (adla və ya --vahid ilə).
    Qaytarır: (kwh, temp, hesabat) — çevrilmiş seriyalar (eyni index) və şübhələr/çevirmələr."""
    rep: dict[str, Any] = {"mvt": None, "median": None}
    kwh = pd.Series(kwh, dtype=float).copy()
    temp = pd.Series(temp, dtype=float).copy()
    med = float(np.nanmedian(kwh)) if kwh.notna().any() else float("nan")
    rep["median"] = med if np.isfinite(med) else None
    if s.get("vahid") is None and np.isfinite(med) and med < MVT_MEDIAN_MAX:
        rep["mvt"] = med
    return kwh, temp, rep


# ------------------------------------------------------------------------------------------------ mətnlər
def msg_mvt(med: float) -> str:
    return (f"Saatlıq median {med:.3g} kVt·s (< {MVT_MEDIAN_MAX:g}) — vahid MVt·s ola bilər (inzibati bina üçün saatda 1 kVt·s-dən az "
            "real deyil); belə qalsa bütün kVt·s, AZN 1000× az çıxar")
