"""T31b: səssiz yanlışları səsli et — dəyər yoxlamaları (ön yoxlama, ingest və kanonik CSV eyni funksiyanı çağırır).

Aşkarlama mühərrikinə və baza modelinə toxunmur: yalnız mühərrikə gedən sərfiyyat/temperatur seriyasını yoxlayır və
istifadəçi açıq flag verəndə çevirir. Hər şübhə XƏTA-dır (təhvil dayanır) və «Nə etməli»-də hazır əmr göstərilir —
tarix formatı (T22) nümunəsi ilə. Flag-lar mühit dəyişəni ilə ötürülür ki, ön yoxlama, kanonik CSV və ingest eyni
qaydanı görsün (TESLIM.bat → dataset_yoxla.py + teslim.py, cli.py):

  --vahid kvts|mvts|vts        sərfiyyatın vahidi (ad nə desə də); mvts → ×1000, vts → ×0.001       VOLTIZ_VAHID
  --kumulyativ                 sütun kumulyativ sayğac göstəricisidir → ardıcıl fərq                VOLTIZ_KUMULYATIV
  --temperatur-vahidi f|c      f → bütün sütun (x − 32) × 5/9; c → °F avtomatik çevrilmir           VOLTIZ_TEMPERATUR_VAHIDI
  --boslugu-qebul-et           ≥ 21 günlük boşluqla davam et (XƏBƏRDARLIQ olaraq qalır)            VOLTIZ_BOSLUGU_QEBUL_ET
  --sayqac-xetasi-yox          sayğac xətası düzəlişlərini söndür: sıçrayış, əmsal, donmuş sayğac   VOLTIZ_SAYQAC_XETASI_YOX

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
ENV_SAYQAC = "VOLTIZ_SAYQAC_XETASI_YOX"

VAHIDLER = ("kvts", "mvts", "vts")
VAHID_KEY = {"kvts": "kVt", "mvts": "MVt", "vts": "Vt"}  # ingest.KWH_UNIT_FACTOR açarları
TEMP_VAHIDLER = ("f", "c")

MVT_MEDIAN_MAX = 1.0       # saatlıq median < 1 kVt·s → vahid MVt·s ola bilər
CUM_NONNEG = 0.98          # addımların ≥ 98%-i ≥ 0 …
CUM_RATIO = 100.0          # … və max > 100 × median(fərq) → kumulyativ sayğac
F_MEAN = 35.0              # ≥ 90 gün data və orta > 35 → bütün sütun °F (avtomatik çevrilir)
F_MEAN_DAYS = 90
F_JUMP = 15.0              # dövrün (ay / 7 gün / gün) medianı qonşudan > 15 °C yüksək …
F_FIT = 0.25               # … və (m − 32) × 5/9 qonşuya sıçrayışın ¼-indən yaxın …
F_AMP = 1.4                # … və saatlıq dəyişmə (median |Δ|) qonşudakının ≥ 1.4 qatı (°F-də 1.8×) → yalnız həmin dövr °F
FROZEN_H = 12              # donmuş sayğac: ≥ 12 saat ardıcıl EYNİ dəyər (fərq = 0, dəyər ≠ 0) → NaN
ZERO_RUN_H = 3             # ≥ 3 saat ardıcıl dəqiq 0 → boşluq
SPIKE_X = 5.0              # sıçrayış: dəyər eyni həftə-saatın möhkəm maksimumunun (q90) > 5 qatı …
SPIKE_MAX_H = 3            # … 1–3 saat ardıcıl, qonşu saatlar normal (≤ 2 × q90) → xətti interpolasiya
SPIKE_NEIGH = 2.0
COEF_KS = (2.0, 0.5, 10.0)  # əmsal xətası: nisbət (eyni həftə-saat, ±1–3 həftə medianına) ~2 / 0.5 / 10 …
COEF_MIN_H = 12            # … ≥ 12 saat ardıcıl, gecə (00–05) daxil …
COEF_TOL = 0.05            # … blokun median nisbəti k-dan ≤ 5% …
COEF_CV = 0.05             # … möhkəm CV(nisbət) < max(5%, 1.25 × datanın öz 12 saatlıq təbii CV-si) — küylü datada da …
COEF_CV_REL = 1.25
COEF_MULT = 0.8            # … və vurma modeli (x = k·ref) toplama modelindən (x = ref + c) yaxşı → x ÷ k
PERIOD_MIN_DAYS = 330      # < 330 gün → natamam il
PERIOD_TOO_SHORT = 60      # < 60 gün → baza modeli üçün data azdır
GAP_ERR_DAYS = 21          # ≥ 21 gün boşluq → XƏTA (flag ilə XƏBƏRDARLIQ)

# cli.py dayanır (exit 2), server və TESLIM ön yoxlaması bunları XƏTA kimi göstərir
BLOCKING = frozenset({"KWH_UNIT_SUSPECT", "CUMULATIVE_SUSPECT", "DATA_GAP_LONG"})  # °F bloklamır — avtomatik çevrilir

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
            "bosluq": os.environ.get(ENV_BOSLUQ) == "1", "sayqac_yox": os.environ.get(ENV_SAYQAC) == "1"}


OFF = {"vahid": None, "kumulyativ": False, "temp": None, "bosluq": False, "sayqac_yox": False}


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
    ap.add_argument("--sayqac-xetasi-yox", action="store_true",
                    help="Sayğac xətası düzəlişlərini söndür (sıçrayış → interpolasiya, əmsal xətası → ÷k, donmuş sayğac → boşluq)")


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
    if getattr(a, "sayqac_xetasi_yox", False):
        os.environ[ENV_SAYQAC] = "1"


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
    if s["sayqac_yox"]:
        out.append("--sayqac-xetasi-yox")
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
    """Bütün sütun °F: sütun adında °F/(F)/fahrenheit, və ya (≥ 90 gün və orta > 35)."""
    if _F_NAME.search(_norm(col)):
        return f"sütun adı «{str(col).strip()}» Fahrenheit göstərir"
    t = pd.to_numeric(pd.Series(np.asarray(temp, dtype=float)), errors="coerce")
    if t.notna().sum() == 0:
        return None
    days = period_days(pd.Series(pd.to_datetime(pd.Series(ts).to_numpy()))[t.notna().to_numpy()])
    mean = float(t.mean())
    if days >= F_MEAN_DAYS and mean > F_MEAN:
        return f"{days} gündə orta {mean:.1f}° > {F_MEAN:g}"
    return None


def f_to_c(temp: Any) -> pd.Series:
    return (pd.Series(temp, dtype=float) - 32.0) * 5.0 / 9.0


def _f_fits(m: float, ref: float | None) -> bool:
    """m qonşu ref-dən > F_JUMP yüksəkdir və °C-yə çevriləndə ref-ə sıçrayışın F_FIT payından yaxındır."""
    if ref is None or not np.isfinite(m) or not np.isfinite(ref):
        return False
    jump = m - ref
    return jump > F_JUMP and abs((m - 32.0) * 5.0 / 9.0 - ref) < F_FIT * jump


def temp_f_periods(ts: Any, temp: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    """Ayrı-ayrı dövrlərdə °F: ay-ay, sonra 7 günlük pəncərələr (qonşu = ən yaxın bayraqsız pəncərə, hər iki tərəf), sonra
    kənar günlər bir-bir (genişlət/kəs). Qaytarır: (çevriləcək index etiketləri, dövrlər [{baslangic, son, saat, median_f,
    median_c, qonsu}])."""
    t, x, lab = _ordered(ts, temp)
    if len(x) < 24 * 7:
        return [], []
    day = t.dt.normalize()
    dmed = x.groupby(day.to_numpy()).median()
    step = step_of(t)
    dx = x.diff().abs().where(t.diff() <= step * 1.5)  # saatlıq dəyişmə (boşluqdan sonrakı fərq sayılmır)
    days = pd.DatetimeIndex(dmed.index)
    flag = pd.Series(False, index=days)
    for key in (days.to_period("M"), (days - days[0]).days // 7):
        kmap = pd.Series(np.asarray(key), index=days)
        hkey = kmap.reindex(day.to_numpy()).to_numpy()
        amp = dx.groupby(hkey).median()
        wins = [(g.index, float(g.median()), float(amp.get(k, np.nan))) for k, g in dmed.groupby(np.asarray(key)) if len(g) >= 3]
        changed = True
        while changed:
            changed = False
            for i, (idx, m, a) in enumerate(wins):
                if flag[idx].all():
                    continue
                left = next((w for w in reversed(wins[:i]) if not flag[w[0]].any()), None)
                right = next((w for w in wins[i + 1:] if not flag[w[0]].any()), None)
                if any(w is not None and _f_fits(m, w[1]) and a >= F_AMP * w[2] for w in (left, right)):
                    flag[idx] = True
                    changed = True
    if not flag.any():
        return [], []

    def ref_of(d: pd.Timestamp) -> float | None:
        near = dmed[(~flag) & (abs(days - d) <= pd.Timedelta(days=10))]
        return float(near.median()) if len(near) else None

    for _ in range(40):  # kənar günlər: qonşu bayraqsız gün °F-ə uyğundursa əlavə et, bayraqlı kənar gün uyğun deyilsə çıxar
        changed = False
        f = flag.to_numpy()
        edge_out = [i for i in range(len(days)) if not f[i] and ((i > 0 and f[i - 1]) or (i + 1 < len(days) and f[i + 1]))]
        edge_in = [i for i in range(len(days)) if f[i] and ((i > 0 and not f[i - 1]) or (i + 1 < len(days) and not f[i + 1]))]
        for i in edge_out:
            if _f_fits(float(dmed.iloc[i]), ref_of(days[i])):
                flag.iloc[i] = True
                changed = True
        for i in edge_in:
            r = ref_of(days[i])
            if r is not None and not _f_fits(float(dmed.iloc[i]), r):
                flag.iloc[i] = False
                changed = True
        if not changed:
            break
    hit = flag.reindex(day.to_numpy()).fillna(False).to_numpy(dtype=bool)
    labels = lab[hit].tolist()
    periods: list[dict[str, Any]] = []
    fd = flag[flag].index
    if len(fd):
        blocks = np.split(np.arange(len(fd)), np.where(np.diff(fd) != pd.Timedelta(days=1))[0] + 1)
        for bl in blocks:
            d0, d1 = fd[bl[0]], fd[bl[-1]]
            sel = (day >= d0) & (day <= d1)
            mf = float(x[sel].median())
            q = dmed[(~flag) & (((days < d0) & (days >= d0 - pd.Timedelta(days=14))) | ((days > d1) & (days <= d1 + pd.Timedelta(days=14))))]
            periods.append({"baslangic": t[sel].min(), "son": t[sel].max(), "saat": int(sel.sum()), "median_f": mf,
                            "median_c": (mf - 32.0) * 5.0 / 9.0, "qonsu": float(q.median()) if len(q) else None})
    return labels, periods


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


# ------------------------------------------------------------------------------------------------ 5b/5c) sayğac xətaları
def _runs(mask: np.ndarray, t: pd.Series, step: pd.Timedelta) -> list[tuple[int, int]]:
    """mask-ın ardıcıl True blokları (boşluq — addım > nominal — bloku qırır): [(i, j)] daxil."""
    out, i, n = [], 0, len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and mask[j + 1] and (t[j + 1] - t[j]) <= step * 1.5:
            j += 1
        out.append((i, j))
        i = j + 1
    return out


def frozen_runs(ts: Any, kwh: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    """Donmuş sayğac: ≥ 12 saat ardıcıl EYNİ dəyər (fərq = 0, dəyər ≠ 0) → NaN. Sıfır bloklar (zero_neg) burada sayılmır;
    boşluq (addım > nominal) ardıcıllığı qırır. Qaytarır: (NaN ediləcək index etiketləri, dövrlər)."""
    t, x, lab = _ordered(ts, kwh)
    if len(x) < FROZEN_H:
        return [], []
    step = step_of(t)
    same = np.r_[False, (x.diff().to_numpy()[1:] == 0) & ((t.diff().to_numpy()[1:] <= (step * 1.5).to_timedelta64()))]
    labels: list[Any] = []
    periods: list[dict[str, Any]] = []
    n, i = len(x), 0
    while i < n:
        j = i
        while j + 1 < n and same[j + 1]:
            j += 1
        hours = (t[j] - t[i] + step) / pd.Timedelta(hours=1)
        if j > i and hours >= FROZEN_H and float(x.iloc[i]) != 0.0:
            labels += lab[i:j + 1].tolist()
            periods.append({"nov": "donmuş", "emsal": None, "baslangic": t[i], "son": t[j], "saat": round(float(hours), 2),
                            "deyer": float(x.iloc[i])})
        i = j + 1
    return labels, periods


def meter_errors(ts: Any, kwh: Any) -> tuple[pd.Series, list[dict[str, Any]]]:
    """Analizdən əvvəl sayğac xətaları (real israfa toxunmadan):
    c) əmsal: ≥ 12 saat ardıcıl (gecə daxil) nisbət ~2 / 0.5 / 10, blok medianı k-dan ≤ 5%, möhkəm CV < 5%, vurma modeli
       toplamadan ≥ 2× yaxşı → x ÷ k (gündüz +X israfı: gecə normal, nisbət sabit deyil → qalır);
    b) sıçrayış: 1–3 saat dəyər > 5 × eyni həftə-saatın q90-ı, qonşu saatlar normal → xətti interpolasiya.
    Yalnız saatlıq datada. Qaytarır: (düzəldilmiş kwh — eyni index, dövrlər [{nov, baslangic, son, saat, emsal}])."""
    kwh = pd.Series(kwh, dtype=float)
    t, x, lab = _ordered(ts, kwh)
    periods: list[dict[str, Any]] = []
    if len(x) < 24 * 28 or step_of(t) != pd.Timedelta(hours=1):
        return kwh, periods
    step = pd.Timedelta(hours=1)
    xs = pd.Series(x.to_numpy(), index=pd.DatetimeIndex(t))
    y = x.copy()
    # c) əmsal
    refs = pd.concat([xs.shift(k, freq="h").reindex(xs.index) for k in (168, -168, 336, -336, 504, -504)], axis=1)
    ref = pd.Series(refs.median(axis=1).to_numpy())
    r = (x / ref).where(ref > 0)
    rs = r.rolling(5, center=True, min_periods=3).median()
    roll_med = r.rolling(12).median()
    nat = float((1.4826 * (r - roll_med).abs().rolling(12).median() / roll_med).median())  # təbii 12 saatlıq CV
    cv_max = max(COEF_CV, COEF_CV_REL * nat) if np.isfinite(nat) else COEF_CV
    hour = t.dt.hour.to_numpy()
    rv = r.to_numpy()

    def near_k(v: float, k: float) -> bool:  # log-məsafə: k-ya 1-dən yaxındır
        return bool(np.isfinite(v) and v > 0 and abs(np.log(v / k)) < abs(np.log(v)))

    for k in COEF_KS:
        cand = ((rs / k - 1).abs() < 0.15).fillna(False).to_numpy()
        for i, j in _runs(cand, t, step):
            while i <= j and not near_k(rv[i], k):  # kənarlar: k-ya 1-dən yaxın saatlar qalır
                i += 1
            while j >= i and not near_k(rv[j], k):
                j -= 1
            if j - i + 1 < COEF_MIN_H or not ((hour[i:j + 1] <= 5).any()):
                continue
            rr, xx, ff = r[i:j + 1], x[i:j + 1], ref[i:j + 1]
            med = float(rr.median())
            cv = float(1.4826 * (rr - med).abs().median() / med)
            sse_mult = float(((xx - k * ff) ** 2).sum())
            sse_add = float(((xx - ff - (xx - ff).mean()) ** 2).sum())
            if abs(med / k - 1) <= COEF_TOL and cv < cv_max and sse_mult < COEF_MULT * sse_add:
                while i > 0 and near_k(rv[i - 1], k) and (t[i] - t[i - 1]) <= step * 1.5:
                    i -= 1
                while j + 1 < len(rv) and near_k(rv[j + 1], k) and (t[j + 1] - t[j]) <= step * 1.5:
                    j += 1
                y.iloc[i:j + 1] = x.iloc[i:j + 1] / k
                periods.append({"nov": "əmsal", "emsal": k, "baslangic": t[i], "son": t[j], "saat": j - i + 1})
    # b) sıçrayış
    how = (t.dt.day_of_week * 24 + t.dt.hour).to_numpy()
    q90 = y.groupby(how).quantile(0.9)
    qq = q90.reindex(how).to_numpy()
    big = (y.to_numpy() > SPIKE_X * qq) & (qq > 0)
    for i, j in _runs(big, t, step):
        if j - i + 1 > SPIKE_MAX_H or i == 0 or j == len(y) - 1:
            continue
        if (t[j + 1] - t[j]) > step * 1.5 or (t[i] - t[i - 1]) > step * 1.5:
            continue
        if y.iloc[i - 1] > SPIKE_NEIGH * qq[i - 1] or y.iloc[j + 1] > SPIKE_NEIGH * qq[j + 1]:
            continue
        a, b = float(y.iloc[i - 1]), float(y.iloc[j + 1])
        n = j - i + 2
        y.iloc[i:j + 1] = [a + (b - a) * (m / n) for m in range(1, n)]
        periods.append({"nov": "sıçrayış", "emsal": None, "baslangic": t[i], "son": t[j], "saat": j - i + 1,
                        "deyer": float(x.iloc[i:j + 1].max())})
    if not periods:
        return kwh, periods
    out = kwh.copy()
    out.loc[lab.to_numpy()] = y.to_numpy()
    periods.sort(key=lambda p: p["baslangic"])
    return out, periods


# ------------------------------------------------------------------------------------------------ hamısı bir yerdə
def transform(ts: Any, kwh: pd.Series, temp: pd.Series, temp_col: str, s: dict[str, Any]) -> tuple[pd.Series, pd.Series, dict[str, Any]]:
    """Ön yoxlama, kanonik CSV və ingest üçün eyni ardıcıllıq. kwh — vahidi artıq kVt·s-ə çevrilmiş (adla və ya --vahid ilə).
    Qaytarır: (kwh, temp, hesabat) — çevrilmiş seriyalar (eyni index) və şübhələr/çevirmələr."""
    rep: dict[str, Any] = {"kumulyativ": None, "kumulyativ_cevrildi": None, "temp_f": None, "temp_cevrildi": False,
                           "sifir": [], "sayqac": [], "sifir_setir": 0, "menfi_setir": 0, "mvt": None, "median": None, "dovr_gun": period_days(ts)}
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
    elif s.get("temp") is None:  # avtomatik: bütün sütun və ya yalnız °F dövrləri çevrilir + XƏBƏRDARLIQ
        why = temp_f_reason(temp_col, ts, temp)
        if why:
            temp = f_to_c(temp)
            rep["temp_f"] = {"butun": True, "sebeb": why, "dovrler": []}
            rep["temp_cevrildi"] = True
        else:
            labels, periods = temp_f_periods(ts, temp)
            if labels:
                temp.loc[labels] = f_to_c(temp.loc[labels]).to_numpy()
                rep["temp_f"] = {"butun": False, "sebeb": None, "dovrler": periods}
                rep["temp_cevrildi"] = True
    if rep["kumulyativ"] is None:  # kumulyativ göstəricidə sıfır/mənfi/median mənasızdır
        labels, periods = zero_neg(ts, kwh)
        if labels:
            kwh.loc[labels] = np.nan
        rep["sifir"] = periods
        if not s.get("sayqac_yox"):  # --sayqac-xetasi-yox: donmuş sayğac, sıçrayış, əmsal xətası söndürülür
            fl, fper = frozen_runs(ts, kwh)
            if fl:
                kwh.loc[fl] = np.nan
            kwh, per = meter_errors(ts, kwh)
            rep["sayqac"] = sorted(fper + per, key=lambda p: p["baslangic"])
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


def msg_temp_f(info: dict[str, Any]) -> str:
    if info["butun"]:
        return f"Temperatur °F-dir ({info['sebeb']}) — bütün sütun °C-yə çevrildi: (x − 32) × 5/9"
    parts = [f"{p['baslangic']:%d.%m.%Y} – {p['son']:%d.%m.%Y} ({p['saat']} saat; median {p['median_f']:.0f}° → {p['median_c']:.0f} °C"
             + (f", qonşu günlər {p['qonsu']:.0f} °C" if p["qonsu"] is not None else "") + ")" for p in info["dovrler"]]
    return ("Temperatur bəzi dövrlərdə °F-dir — dövrün medianı qonşulardan > 15 °C yüksək idi, (x − 32) × 5/9 onu qonşulara "
            "uyğunlaşdırır; yalnız bu dövrlər çevrildi: " + "; ".join(parts))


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


def msg_sayqac(periods: list[dict[str, Any]]) -> str:
    sp = [p for p in periods if p["nov"] == "sıçrayış"]
    em = [p for p in periods if p["nov"] == "əmsal"]
    fr = [p for p in periods if p["nov"] == "donmuş"]
    parts = []
    if sp:
        parts.append(f"{len(sp)} qısa sıçrayış, cəmi {sum(p['saat'] for p in sp)} saat (1–{SPIKE_MAX_H} saat, eyni həftə-saatın möhkəm "
                     f"maksimumunun > {SPIKE_X:g} qatı, qonşu saatlar normal) — xətti interpolasiya ilə əvəzləndi")
    if em:
        parts.append(f"{len(em)} əmsal xətası, cəmi {sum(p['saat'] for p in em)} saat (≥ {COEF_MIN_H} saat sabit nisbət "
                     + ", ".join(sorted({f'×{p["emsal"]:g}' for p in em})) + ") — əmsala bölündü")
    if fr:
        parts.append(f"{len(fr)} donmuş sayğac, cəmi {sum(p['saat'] for p in fr):g} saat (≥ {FROZEN_H} saat ardıcıl eyni dəyər, fərq = 0) — "
                     "boşluq kimi götürüldü (NaN, israfa və baza modelinə daxil deyil)")
    return ("Sayğac xətası: " + "; ".join(parts) + " (tapıntı ola bilməz); dövrlər «Dataset keyfiyyəti»ndə; "
            "söndürmək: --sayqac-xetasi-yox")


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
