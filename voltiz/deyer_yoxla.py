"""T31b: səssiz yanlışları səsli et — dəyər yoxlamaları (ön yoxlama, ingest və kanonik CSV eyni funksiyanı çağırır).

Aşkarlama mühərrikinə və baza modelinə toxunmur: yalnız mühərrikə gedən sərfiyyat/temperatur seriyasını yoxlayır və
istifadəçi açıq flag verəndə çevirir. Hər şübhə XƏTA-dır (təhvil dayanır) və «Nə etməli»-də hazır əmr göstərilir —
tarix formatı (T22) nümunəsi ilə. Flag-lar mühit dəyişəni ilə ötürülür ki, ön yoxlama, kanonik CSV və ingest eyni
qaydanı görsün (TESLIM.bat → dataset_yoxla.py + teslim.py, cli.py):

  --vahid kvts|mvts|vts        sərfiyyatın vahidi (ad nə desə də); mvts → ×1000, vts → ×0.001       VOLTIZ_VAHID
  --kumulyativ                 sütun kumulyativ sayğac göstəricisidir → ardıcıl fərq                VOLTIZ_KUMULYATIV
  --temperatur-vahidi f|c      temperaturun vahidi; f → (x − 32) × 5/9                             VOLTIZ_TEMPERATUR_VAHIDI
  --boslugu-qebul-et           ≥ 21 günlük boşluqla davam et (XƏBƏRDARLIQ olaraq qalır)            VOLTIZ_BOSLUGU_QEBUL_ET

Avtomatik (flag-sız): ≥ 3 saat ardıcıl dəqiq 0 və bütün mənfi dəyərlər → boşluq (NaN) + XƏBƏRDARLIQ; dövr < 330 gün →
XƏBƏRDARLIQ (hesabatda «illik» → «dövr üzrə (N gün)», rəqəm çevrilmir); < 60 gün → «nəticə etibarsızdır».
Hədlər A, B, tests/fixtures və qırmızı komandanın d1–d15 datasetlərində işə düşmür (T31b ölçüsü: median ≥ 11.8 kVt·s,
addımların ≤ 87%-i ≥ 0, temperatur ≤ 32 °C, sıfır ardıcıllığı/mənfi yoxdur, dövr 365 gün, ən uzun boşluq 14 gün).
"""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Any

import numpy as np
import pandas as pd

ENV_VAHID = "VOLTIZ_VAHID"
ENV_KUMULYATIV = "VOLTIZ_KUMULYATIV"
ENV_TEMP = "VOLTIZ_TEMPERATUR_VAHIDI"
ENV_BOSLUQ = "VOLTIZ_BOSLUGU_QEBUL_ET"

VAHIDLER = ("kvts", "mvts", "vts")
VAHID_KEY = {"kvts": "kVt", "mvts": "MVt", "vts": "Vt"}  # ingest.KWH_UNIT_FACTOR açarları
TEMP_VAHIDLER = ("f", "c")

MVT_MEDIAN_MAX = 1.0       # saatlıq median < 1 kVt·s → vahid MVt·s ola bilər
CUM_NONNEG = 0.98          # addımların ≥ 98%-i ≥ 0 …
CUM_RATIO = 100.0          # … və max > 100 × median(fərq) → kumulyativ sayğac
F_MEAN = 35.0              # ≥ 90 gün data və orta > 35 → °F
F_MEAN_DAYS = 90
F_MAX = 60.0               # max > 60 → °F
ZERO_RUN_H = 3             # ≥ 3 saat ardıcıl dəqiq 0 → boşluq
PERIOD_MIN_DAYS = 330      # < 330 gün → natamam il
PERIOD_TOO_SHORT = 60      # < 60 gün → baza modeli üçün data azdır
GAP_ERR_DAYS = 21          # ≥ 21 gün boşluq → XƏTA (flag ilə XƏBƏRDARLIQ)

# cli.py dayanır (exit 2), server və TESLIM ön yoxlaması bunları XƏTA kimi göstərir
BLOCKING = frozenset({"KWH_UNIT_SUSPECT", "CUMULATIVE_SUSPECT", "TEMP_F_SUSPECT", "DATA_GAP_LONG"})

_F_NAME = re.compile(r"°\s*f\b|\(\s*f\s*\)|fahrenheit|farenheyt")


def _norm(value: Any) -> str:
    t = unicodedata.normalize("NFKD", str(value))
    return " ".join("".join(ch for ch in t if not unicodedata.combining(ch)).casefold().split())


# ------------------------------------------------------------------------------------------------ flag-lar
def settings() -> dict[str, Any]:
    """Aktiv flag-lar (mühitdən). Qeyri-düzgün dəyər → ValueError (aydın mesaj)."""
    v = (os.environ.get(ENV_VAHID) or "").strip().lower() or None
    t = (os.environ.get(ENV_TEMP) or "").strip().lower() or None
    if v is not None and v not in VAHIDLER:
        raise ValueError(f"--vahid «{v}» tanınmır — mümkün dəyərlər: {', '.join(VAHIDLER)}")
    if t is not None and t not in TEMP_VAHIDLER:
        raise ValueError(f"--temperatur-vahidi «{t}» tanınmır — mümkün dəyərlər: {', '.join(TEMP_VAHIDLER)}")
    return {"vahid": v, "kumulyativ": os.environ.get(ENV_KUMULYATIV) == "1", "temp": t,
            "bosluq": os.environ.get(ENV_BOSLUQ) == "1"}


OFF = {"vahid": None, "kumulyativ": False, "temp": None, "bosluq": False}


def add_args(ap: Any) -> None:
    """TESLIM.bat / teslim.py / dataset_yoxla.py / cli.py üçün eyni flag-lar."""
    ap.add_argument("--vahid", default=None, choices=VAHIDLER,
                    help="Sərfiyyatın vahidi: kvts (kVt·s, olduğu kimi) | mvts (MVt·s → ×1000) | vts (Vt·s → ×0.001)")
    ap.add_argument("--kumulyativ", action="store_true",
                    help="Sərfiyyat sütunu kumulyativ sayğac göstəricisidir → ardıcıl fərq (mənfi fərq = sıfırlanma → boşluq)")
    ap.add_argument("--temperatur-vahidi", default=None, choices=TEMP_VAHIDLER,
                    help="Temperaturun vahidi: f (°F → °C) | c (°C, olduğu kimi)")
    ap.add_argument("--boslugu-qebul-et", action="store_true",
                    help="≥ 21 günlük boşluqla davam et (XƏBƏRDARLIQ olaraq qalır)")


def apply_args(a: Any) -> None:
    """argparse nəticəsi → mühit (ön yoxlama, kanonik CSV, ingest eyni qaydanı görür)."""
    if getattr(a, "vahid", None):
        os.environ[ENV_VAHID] = a.vahid
    if getattr(a, "kumulyativ", False):
        os.environ[ENV_KUMULYATIV] = "1"
    if getattr(a, "temperatur_vahidi", None):
        os.environ[ENV_TEMP] = a.temperatur_vahidi
    if getattr(a, "boslugu_qebul_et", False):
        os.environ[ENV_BOSLUQ] = "1"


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
    if s["temp"]:
        out += ["--temperatur-vahidi", s["temp"]]
    if s["bosluq"]:
        out.append("--boslugu-qebul-et")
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


def period_days(ts: Any) -> int:
    """Dövr, gün: (son − ilk + addım) ÷ 1 gün, yuvarlaq (A 2025: 365)."""
    t = pd.Series(pd.to_datetime(pd.Series(ts).to_numpy())).dropna()
    if t.empty:
        return 0
    return int(round((t.max() - t.min() + step_of(t)) / pd.Timedelta(days=1)))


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


# ------------------------------------------------------------------------------------------------ 3) °F
def temp_f_reason(col: str, ts: Any, temp: Any) -> str | None:
    """Temperatur °F ola bilər: sütun adında °F/(F)/fahrenheit, və ya (≥ 90 gün və orta > 35), və ya max > 60."""
    if _F_NAME.search(_norm(col)):
        return f"sütun adı «{str(col).strip()}» Fahrenheit göstərir"
    t = pd.to_numeric(pd.Series(np.asarray(temp, dtype=float)), errors="coerce")
    if t.notna().sum() == 0:
        return None
    days = period_days(pd.Series(pd.to_datetime(pd.Series(ts).to_numpy()))[t.notna().to_numpy()])
    mean, mx = float(t.mean()), float(t.max())
    if mx > F_MAX:
        return f"maksimum {mx:.1f}° > {F_MAX:g}"
    if days >= F_MEAN_DAYS and mean > F_MEAN:
        return f"{days} gündə orta {mean:.1f}° > {F_MEAN:g}"
    return None


def f_to_c(temp: Any) -> pd.Series:
    return (pd.Series(temp, dtype=float) - 32.0) * 5.0 / 9.0


# ------------------------------------------------------------------------------------------------ 4) sıfır / mənfi
def zero_neg(ts: Any, kwh: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    """≥ 3 saat ardıcıl dəqiq 0 və bütün mənfi dəyərlər → boşluq. Qaytarır: (NaN ediləcək index etiketləri, dövrlər
    [{nov, baslangic, son, saat, setir}]). Ardıcıllıq zaman sırası ilədir; boşluq (addım > nominal) ardıcıllığı qırır."""
    t, x, lab = _ordered(ts, kwh)
    if x.empty:
        return [], []
    step = step_of(t)
    labels: list[Any] = []
    periods: list[dict[str, Any]] = []
    for kind, mask in (("sıfır", (x == 0).to_numpy()), ("mənfi", (x < 0).to_numpy())):
        i, n = 0, len(x)
        while i < n:
            if not mask[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and mask[j + 1] and (t[j + 1] - t[j]) <= step * 1.5:
                j += 1
            hours = (t[j] - t[i] + step) / pd.Timedelta(hours=1)
            if kind == "mənfi" or hours >= ZERO_RUN_H:
                labels += lab[i:j + 1].tolist()
                periods.append({"nov": kind, "baslangic": t[i], "son": t[j], "saat": round(float(hours), 2), "setir": j - i + 1})
            i = j + 1
    periods.sort(key=lambda p: p["baslangic"])
    return labels, periods


# ------------------------------------------------------------------------------------------------ hamısı bir yerdə
def transform(ts: Any, kwh: pd.Series, temp: pd.Series, temp_col: str, s: dict[str, Any]) -> tuple[pd.Series, pd.Series, dict[str, Any]]:
    """Ön yoxlama, kanonik CSV və ingest üçün eyni ardıcıllıq. kwh — vahidi artıq kVt·s-ə çevrilmiş (adla və ya --vahid ilə).
    Qaytarır: (kwh, temp, hesabat) — çevrilmiş seriyalar (eyni index) və şübhələr/çevirmələr."""
    rep: dict[str, Any] = {"kumulyativ": None, "kumulyativ_cevrildi": None, "temp_f": None, "temp_cevrildi": False,
                           "sifir": [], "sifir_setir": 0, "menfi_setir": 0, "mvt": None, "median": None, "dovr_gun": period_days(ts)}
    kwh = pd.Series(kwh, dtype=float).copy()
    temp = pd.Series(temp, dtype=float).copy()
    if s.get("kumulyativ"):
        kwh, info = cumulative_to_interval(ts, kwh)
        rep["kumulyativ_cevrildi"] = info
    else:
        rep["kumulyativ"] = cumulative_suspect(ts, kwh)
    if s.get("temp") == "f":
        temp = f_to_c(temp)
        rep["temp_cevrildi"] = True
    elif s.get("temp") is None:
        rep["temp_f"] = temp_f_reason(temp_col, ts, temp)
    if rep["kumulyativ"] is None:  # kumulyativ göstəricidə sıfır/mənfi/median mənasızdır
        labels, periods = zero_neg(ts, kwh)
        if labels:
            kwh.loc[labels] = np.nan
        rep["sifir"] = periods
        rep["sifir_setir"] = sum(p["setir"] for p in periods if p["nov"] == "sıfır")
        rep["menfi_setir"] = sum(p["setir"] for p in periods if p["nov"] == "mənfi")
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


def msg_temp_f(reason: str) -> str:
    return f"Temperatur °F ola bilər: {reason} — °C kimi oxunsa isitmə/soyutma modeli və bütün tapıntılar səhv olar"


def msg_sifir(periods: list[dict[str, Any]]) -> str:
    z = [p for p in periods if p["nov"] == "sıfır"]
    m = [p for p in periods if p["nov"] == "mənfi"]
    parts = []
    if z:
        parts.append(f"{len(z)} dövr ≥ {ZERO_RUN_H} saat ardıcıl dəqiq 0 ({sum(p['setir'] for p in z)} sətir)")
    if m:
        parts.append(f"{sum(p['setir'] for p in m)} mənfi dəyər")
    return ("Sərfiyyatda " + " və ".join(parts) + " — boşluq kimi götürüldü (NaN, təhlilə daxil deyil, tapıntı ola bilməz); "
            "dövrlər «Dataset keyfiyyəti»ndə")


def msg_period(days: int) -> list[str]:
    out = []
    if days < PERIOD_MIN_DAYS:
        out.append(f"Dövr {days} gündür (< {PERIOD_MIN_DAYS}) — il natamamdır: hesabatda kVt·s, AZN və qənaət dövr üzrədir "
                   f"(«dövr üzrə ({days} gün)»), 365 günə çevrilmir")
    if days < PERIOD_TOO_SHORT:
        out.append(f"Dövr {days} gündür (< {PERIOD_TOO_SHORT}) — baza modeli üçün data azdır, nəticə etibarsızdır")
    return out


def dovr_ifadesi(days: int | None) -> str | None:
    """Natamam ildə «illik» əvəzinə; tam ildə None."""
    return f"dövr üzrə ({days} gün)" if days is not None and days < PERIOD_MIN_DAYS else None


def illik_evez(text: str, days: int | None) -> str:
    """«illik sərfiyyatın / illik istehlakın» → «dövr üzrə (N gün) sərfiyyatın» (natamam ildə; rəqəmə toxunmur)."""
    d = dovr_ifadesi(days)
    if not d or not isinstance(text, str):
        return text
    return re.sub(r"[İi]llik (sərfiyyatın|istehlakın)", lambda m: f"{d} {m.group(1)}", text)
