#!/usr/bin/env python3
"""Kor test (T9-2) — EnerjiGöz `tests/bench.py` (main, 07.12) metodikasının Voltİz uyğunlaşdırması.

EnerjiGöz ilə eyni: seed-lər (--seed 1 → 1000..1069), 0–5 anomaliya/ssenari, 8 tip (münsif tiplərinə 2× çəki),
inyeksiya kodu və rəsmi qiymətləndirmə qaydaları (sətir dövrü həqiqi dövrlə kəsişir, ≤2× uzun, günün hissəsi düz;
eyni anomaliyanı bölən sətirlər toplanır; kVt·saat ±30%; heç bir həqiqi anomaliya ilə kəsişməyən sətir — yanlış).

Fərq (yalnız mühərrik): "təmiz" bina Voltİz baza modelindən qurulur — `predict_clean_reference` (qeyri-iş
günləri normal setback, EnerjiGöz-dəki "həftəsonu fərqini çıxar" ilə eyni məna) + normal günlərin real
qalıqları (gün vektorları, 7 günlük bloklarla ±30 gün sürüşmə — EnerjiGöz kodu ilə eyni). Təhlil:
ingest.BuildingDataset → baseline.fit_baseline (keşsiz) → forensics.run_forensics.

Əlavə (T9):
  * zəif nasazlıqlar: amplituda 0.5×, 1×, 2× normal küy std (həmin saatların saatlıq qalıq std-si) —
    "izahsız artım" (iş saatları) və "gecə kondisioneri" (gecə), 7–20 gün; tapma % hər səviyyə üçün ayrıca;
  * səbəb təsnifatı: yerləşdirilən tip ↔ tapılan kod (CLASS_OK); Voltİz-də uyğun kodu olmayan tiplər ayrıca.

    .venv\\Scripts\\python scripts/kor_test.py                 # 70 + 12 anomaliyasız + zəif (3 × 20)
    .venv\\Scripts\\python scripts/kor_test.py --n 10 --zero 0 --weak 0   # tez yoxlama
    (T11) əlavə: --engine enerjigoz — EnerjiGöz mühərriki (Voltİz-in içində)
Nəticə: exports/kor_test/*.csv və ekranda cədvəl; --engine enerjigoz tam qaçışda data/kor_test.json (T12 kartı üçün).

T11 (--engine enerjigoz): təmiz bina main-dəki tests/bench.py ilə EYNİ üsulla qurulur — EnerjiGöz baza modeli
(`voltiz/engine_eg`), qeyri-iş günü proqnozundan `detect.weekend_regime_gap` çıxılır; ssenarilər (seed, inyeksiya) eynidir.
Təhlil `engine.eg_rows` — `forensics.run_forensics`-in EnerjiGöz rejimində verdiyi tapıntılarla eyni sətirlər
(Voltİz baza modeli yalnız qrafik/M&V üçündür, qiymətləndirməyə təsir etmir; vaxta qənaət üçün burada qurulmur).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from voltiz import baseline, forensics, ingest  # noqa: E402

ENGINE = "voltiz"  # main() --engine ilə təyin edir

SAMPLE = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
OUT = ROOT / "exports" / "kor_test"
ENERJIGOZ = {"recall_pct": 94.0, "kwh30_pct": 90.0, "fp_per_scenario": 0.10, "fp_zero": 0.42, "scenarios": 70, "anomalies": 194,
             "source": "main: outputs/bench_summary.csv (07.12.2026)"}

KINDS = ["gecə_kondisioner", "periodik_boyler", "izahsız_artım", "freon_sızması", "sıçrayış",
         "həftəsonu_rejimi", "axşam_işıq", "qızdırıcılar"]
JUDGE_KINDS = ["gecə_kondisioner", "periodik_boyler", "izahsız_artım", "freon_sızması"]
# Səbəb təsnifatı: yerləşdirilən tip → düzgün sayılan Voltİz kodları. None — Voltİz-də bu səbəb üçün kod yoxdur.
CLASS_OK: dict[str, set[str] | None] = {
    "gecə_kondisioner": {"NIGHT_AC", "NIGHT_SCHED"},
    "periodik_boyler": {"CYCLING"},
    "freon_sızması": {"CHILLER_DEGRADE"},
    "həftəsonu_rejimi": {"WEEKEND"},
    "qızdırıcılar": {"HEATER"},
    "izahsız_artım": None,
    "sıçrayış": None,
    "axşam_işıq": None,
}
# T11: EnerjiGöz mühərrikinin əlavə kodları (Voltİz-də bu tiplər üçün kod yox idi). Ciddi uyğunluq: yalnız birbaşa kod.
CLASS_OK_EG: dict[str, set[str] | None] = dict(CLASS_OK, **{
    "izahsız_artım": {"UNEXPLAINED"},
    "sıçrayış": {"SPIKE"},
    "axşam_işıq": {"NIGHT_SCHED"},
})
WEAK_KINDS = {"izahsız_artım": ("iş saatları", list(range(8, 18)), True), "gecə_kondisioner": ("gecə", [23, 0, 1, 2, 3, 4], False)}
WEAK_LEVELS = (0.5, 1.0, 2.0)

_BASE: pd.DataFrame | None = None


# ----------------------------------------------------------------------------------------------- təmiz bina
def _clean_base() -> pd.DataFrame:
    global _BASE
    if _BASE is None and ENGINE == "enerjigoz":
        # main tests/bench.py clean_building() ilə eyni
        from voltiz.engine_eg import baseline as eb, detect as ed
        df = ingest.load_building_dataset(SAMPLE).df.copy()
        bl = eb.fit(df)
        df["reg"] = eb.regime_of(df)
        df["pred"] = bl.predict(df)
        gap = ed.weekend_regime_gap(df, bl)["gap_kw"]
        df.loc[df["reg"] == "NW", "pred"] -= gap
        df["res"] = df["kwh"] - bl.predict(df)
        normal = np.zeros(len(df), bool)
        for r, ex in bl.excluded.items():
            normal |= ((df["reg"] == r) & ~df["date"].isin(ex)).to_numpy()
        df["normal"] = normal
        _BASE = df
    if _BASE is None:
        df = ingest.load_building_dataset(SAMPLE).df.copy()
        model = baseline.fit_baseline(df)
        df["reg"] = baseline.assign_regime(df)
        df["pred"] = model.predict_clean_reference(df)
        df["res"] = df["kwh"] - model.predict(df)
        normal = np.zeros(len(df), bool)
        for r, ex in model.excluded_days.items():
            normal |= ((df["reg"] == r) & ~df["date"].isin(ex)).to_numpy()
        df["normal"] = normal
        _BASE = df
    return _BASE


def clean_building(seed: int) -> pd.DataFrame:
    """EnerjiGöz clean_building ilə eyni bootstrap (gün vektorları, seqment W/NW, 7 günlük blok ±30 gün)."""
    base = _clean_base()
    rng = np.random.default_rng(seed)
    df = base.copy()
    df["seg"] = np.where(df["reg"] == "NW", "NW", "W")
    pools: dict[str, list] = {}
    for (d, s), g in df.groupby(["date", "seg"]):
        if g["normal"].all():
            pools.setdefault(s, []).append((d, g["res"].values, g["h"].values))
    out = df["pred"].values.copy()
    idx_by = df.groupby(["date", "seg"]).indices
    by_date = {s: {p[0]: p for p in pools[s]} for s in pools}
    offsets: dict[int, int] = {}
    for (d, s), ix in sorted(idx_by.items()):
        wk = (d - df["date"].min()).days // 7
        if wk not in offsets:
            offsets[wk] = int(rng.integers(-30, 31))
        cand = by_date[s].get(d + pd.Timedelta(days=offsets[wk]))
        if cand is None or len(cand[1]) != len(ix):
            pool = [p for p in pools[s] if abs((p[0] - d).days) <= 30 and len(p[1]) == len(ix)] or \
                   [p for p in pools[s] if len(p[1]) == len(ix)]
            cand = pool[rng.integers(len(pool))]
        out[ix] += cand[1]
    df["kwh"] = np.maximum(out, 1.0)
    df["noise"] = df["kwh"] - df["pred"]
    return df[["ts", "date", "h", "kwh", "temp", "occ", "work", "noise"]].copy()


# ----------------------------------------------------------------------------------------------- inyeksiya (EnerjiGöz ilə eyni)
def _pick_window(rng, df, length_days, month_range=None, taken=()):
    dates = pd.Series(sorted(df["date"].unique()))
    for _ in range(200):
        cand = dates[dates.dt.month.between(*month_range)] if month_range else dates
        s = cand.iloc[rng.integers(0, max(1, len(cand) - length_days))]
        e = s + pd.Timedelta(days=int(length_days) - 1)
        if all(e < a - pd.Timedelta(days=7) or s > b + pd.Timedelta(days=7) for a, b in taken):
            return s, e
    return None


class _NoWindow(Exception):
    pass


def _win(w):
    if w is None:
        raise _NoWindow
    return w


def inject(df, kind, rng, taken, cool_k, tc):
    try:
        return _inject(df, kind, rng, taken, cool_k, tc)
    except _NoWindow:
        return None


def _inject(df, kind, rng, taken, cool_k, tc):
    d = df
    wd = d["work"].values
    h = d["h"].values
    if kind == "gecə_kondisioner":
        L = rng.integers(7, 36)
        w = _win(_pick_window(rng, d, L, (5, 9), taken))
        hours = [22, 23, 0, 1, 2, 3, 4, 5] if rng.random() < 0.5 else [19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6]
        kw = rng.uniform(8, 25)
        alldays = rng.random() < 0.5
        m = d["date"].between(*w).values & np.isin(h, hours) & ((~np.isin(h, range(8, 18))) if alldays else wd)
        add = np.where(m, kw, 0.0)
        part = "gecə"
    elif kind == "periodik_boyler":
        L = rng.integers(7, 31)
        w = _win(_pick_window(rng, d, L, None, taken))
        k = int(rng.choice([1, 2, 3]))
        kw = rng.uniform(6, 12) if k == 1 else rng.uniform(15, 30)
        m = d["date"].between(*w).values & (h % k == 0)
        add = np.where(m, kw, 0.0)
        part = "bütün gün"
    elif kind == "izahsız_artım":
        L = rng.integers(5, 26)
        w = _win(_pick_window(rng, d, L, None, taken))
        kw = rng.uniform(30, 90)
        m = d["date"].between(*w).values & wd & np.isin(h, range(8, 18))
        add = np.where(m, kw, 0.0)
        part = "iş saatları"
    elif kind == "freon_sızması":
        L = rng.integers(15, 41)
        w = _win(_pick_window(rng, d, L, (6, 9), taken))
        frac = rng.uniform(0.25, 0.6)
        m = d["date"].between(*w).values & wd & np.isin(h, range(8, 18))
        prog = ((d["date"] - w[0]).dt.days / max(1, L - 1)).clip(0, 1).values
        cool = cool_k * np.maximum(0, d["temp"].values - tc)
        add = np.where(m, frac * prog * cool, 0.0)
        part = "iş saatları"
    elif kind == "sıçrayış":
        w = _win(_pick_window(rng, d, 1, None, taken))
        if rng.random() < 0.5:
            h0 = int(rng.integers(8, 15)); kw = rng.uniform(120, 250); part = "iş saatları"
            m = d["date"].eq(w[0]).values & wd & np.isin(h, range(h0, h0 + int(rng.integers(2, 4))))
            if not m.any():
                return None
        else:
            h0 = int(rng.integers(0, 3)); kw = rng.uniform(40, 80)
            m = d["date"].eq(w[0]).values & np.isin(h, range(h0, h0 + int(rng.integers(2, 4))))
            part = "gecə" if wd[m].all() else "qeyri-iş günü"
        add = np.where(m, kw, 0.0)
    elif kind == "həftəsonu_rejimi":
        if rng.random() < 0.5:
            w = (d["date"].min(), d["date"].max())
        else:
            w = _win(_pick_window(rng, d, int(rng.integers(60, 180)), None, taken))
        kw = rng.uniform(4, 10)
        m = d["date"].between(*w).values & ~wd
        add = np.where(m, kw, 0.0)
        part = "qeyri-iş günü"
    elif kind == "axşam_işıq":
        L = rng.integers(7, 30)
        w = _win(_pick_window(rng, d, L, None, taken))
        kw = rng.uniform(10, 25)
        m = d["date"].between(*w).values & wd & np.isin(h, range(18, 23))
        add = np.where(m, kw, 0.0)
        part = "axşam"
    elif kind == "qızdırıcılar":
        L = rng.integers(5, 21)
        w = _win(_pick_window(rng, d, L, (1, 2), taken) or _pick_window(rng, d, L, (11, 12), taken))
        kw = rng.uniform(35, 80)
        shape = np.where(np.isin(h, [8, 9]), 1.4, 1.0)
        m = d["date"].between(*w).values & wd & np.isin(h, range(8, 18))
        add = np.where(m, kw * shape, 0.0)
        part = "iş saatları"
    else:
        raise ValueError(kind)
    if w is None or add.sum() <= 0:
        return None
    d["kwh"] = d["kwh"].values + add
    if not (kind == "həftəsonu_rejimi" and w[0] == d["date"].min() and w[1] == d["date"].max()):
        taken.append(w)
    return dict(kind=kind, start=w[0], end=w[1], part=part, kwh=float(add.sum()))


def make_scenario(seed: int, n_anom: int | None = None):
    rng = np.random.default_rng(seed)
    df = clean_building(seed)
    n = int(rng.integers(0, 6)) if n_anom is None else n_anom
    p = np.array([2.0 if k in JUDGE_KINDS else 1.0 for k in KINDS]); p /= p.sum()
    taken, truth = [], []
    cool_k, tc = 26.4, 22.5
    tries = 0
    while len(truth) < n and tries < 30:
        tries += 1
        k = rng.choice(KINDS, p=p)
        if k == "həftəsonu_rejimi" and any(t["kind"] == k for t in truth):
            continue
        t = inject(df, k, rng, taken, cool_k, tc)
        if t:
            truth.append(t)
    return df, pd.DataFrame(truth, columns=["kind", "start", "end", "part", "kwh"])


def make_weak_scenario(seed: int, level: float, n_anom: int = 2):
    """Zəif nasazlıq: sabit əlavə = level × (həmin saatlarda normal küyün saatlıq std-si), 7–20 gün."""
    rng = np.random.default_rng(seed)
    df = clean_building(seed)
    taken, truth = [], []
    kinds = list(WEAK_KINDS)
    for i in range(n_anom):
        kind = kinds[i % len(kinds)]
        part, hours, workdays_only = WEAK_KINDS[kind]
        hm = np.isin(df["h"].values, hours) & (df["work"].values if workdays_only else True)
        sigma = float(df["noise"].values[hm].std())
        w = _pick_window(rng, df, int(rng.integers(7, 21)), None, taken)
        if w is None:
            continue
        m = df["date"].between(*w).values & hm
        add = np.where(m, level * sigma, 0.0)
        df["kwh"] = df["kwh"].values + add
        taken.append(w)
        truth.append(dict(kind=kind, start=w[0], end=w[1], part=part, kwh=float(add.sum()), sigma=round(sigma, 2)))
    return df, pd.DataFrame(truth, columns=["kind", "start", "end", "part", "kwh", "sigma"])


# ----------------------------------------------------------------------------------------------- təhlil + qiymətləndirmə
def analyze(df: pd.DataFrame) -> pd.DataFrame:
    bds = ingest.BuildingDataset(df=df[["ts", "date", "h", "kwh", "temp", "occ", "work"]].reset_index(drop=True))
    if ENGINE == "enerjigoz":
        from voltiz import engine
        rows = engine.eg_rows(bds)
        return pd.DataFrame([dict(start=r["start"], end=r["end"], part=r["part"], kwh=r["kwh"], code=r["code"]) for r in rows],
                            columns=["start", "end", "part", "kwh", "code"])
    model = baseline.fit_baseline(bds.df)
    bundle = forensics.run_forensics(bds, model)
    return pd.DataFrame([dict(start=f.start, end=f.end, part=f.part, kwh=f.waste_kwh, code=f.code) for f in bundle.findings],
                        columns=["start", "end", "part", "kwh", "code"])


def score(rows: pd.DataFrame, truth: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """EnerjiGöz score() ilə eyni rəsmi qaydalar + səbəb təsnifatı."""
    res, used = [], set()
    for t in truth.itertuples():
        tlen = (t.end - t.start).days + 1
        hits = []
        for i, r in enumerate(rows.itertuples()):
            rlen = (r.end - r.start).days + 1
            if r.start <= t.end and t.start <= r.end and rlen <= 2 * tlen and r.part == t.part:
                hits.append(i)
        overlap_any = [i for i, r in enumerate(rows.itertuples()) if r.start <= t.end and t.start <= r.end]
        used.update(hits)
        found = sum(rows.iloc[i].kwh for i in hits)
        codes = sorted({rows.iloc[i].code for i in hits})
        ok = (CLASS_OK_EG if ENGINE == "enerjigoz" else CLASS_OK).get(t.kind)
        res.append(dict(kind=t.kind, part=t.part, code=",".join(codes), start=t.start.date(), end=t.end.date(), true_kwh=round(t.kwh),
                        found=bool(hits), kwh=round(found), kwh_ok=bool(hits) and abs(found / t.kwh - 1) <= 0.30,
                        class_ok=(bool(set(codes) & ok) if (hits and ok is not None) else None),
                        near_miss=(not hits) and bool(overlap_any),
                        why=("" if hits else ("; ".join(f"{rows.iloc[i].code} {rows.iloc[i].part} {rows.iloc[i].start:%d.%m}-{rows.iloc[i].end:%d.%m}"
                                                       for i in overlap_any) or "tapılmadı"))))
    fp = 0
    for i, r in enumerate(rows.itertuples()):
        if i in used:
            continue
        if not any(r.start <= t.end and t.start <= r.end for t in truth.itertuples()):
            fp += 1
    return pd.DataFrame(res), fp


def run_set(tasks, label: str) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    t_all = time.perf_counter()
    rows_all, meta = [], []
    for i, (seed, maker) in enumerate(tasks, start=1):
        t0 = time.perf_counter()
        df, truth = maker(seed)
        rows = analyze(df)
        sc, fp = score(rows, truth)
        sc["seed"] = seed
        rows_all.append(sc)
        meta.append(dict(seed=seed, n_true=len(truth), n_rows=len(rows), fp=fp, secs=round(time.perf_counter() - t0, 1)))
        print(f"  [{label} {i}/{len(tasks)}] seed {seed}: həqiqi {len(truth)}, sətir {len(rows)}, tapıldı {int(sc['found'].sum()) if len(sc) else 0}, "
              f"yanlış {fp} · {meta[-1]['secs']} san", flush=True)
    rows = pd.concat([r for r in rows_all if len(r)], ignore_index=True) if any(len(r) for r in rows_all) else pd.DataFrame()
    return rows, pd.DataFrame(meta), time.perf_counter() - t_all


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=70)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--zero", type=int, default=12, help="anomaliyasız ssenarilər (EnerjiGöz: --zero 12)")
    ap.add_argument("--weak", type=int, default=20, help="hər zəiflik səviyyəsi üçün ssenari sayı")
    ap.add_argument("--engine", choices=["voltiz", "enerjigoz"], default="voltiz", help="T11: aşkarlama mühərriki")
    a = ap.parse_args()
    global ENGINE, OUT
    ENGINE = a.engine
    os.environ["VOLTIZ_ENGINE"] = a.engine
    os.environ["VOLTIZ_MODEL_CACHE"] = "0"  # keşsiz — hər ssenari sıfırdan
    if ENGINE != "voltiz":
        OUT = OUT / ENGINE
    logging.disable(logging.WARNING)
    OUT.mkdir(parents=True, exist_ok=True)
    _clean_base()

    main_tasks = [(a.seed * 1000 + i, lambda s: make_scenario(s, None)) for i in range(a.n)]
    rows, meta, secs_main = run_set(main_tasks, "əsas")
    zero_tasks = [(a.seed * 1000 + i, lambda s: make_scenario(s, 0)) for i in range(a.zero)]
    _zr, zmeta, secs_zero = run_set(zero_tasks, "anomaliyasız") if zero_tasks else (pd.DataFrame(), pd.DataFrame(columns=["fp"]), 0.0)
    weak = {}
    for lv in WEAK_LEVELS if a.weak else ():
        wt = [(5000 + int(lv * 100) * 10 + i, (lambda lv_: (lambda s: make_weak_scenario(s, lv_)))(lv)) for i in range(a.weak)]
        wr, wm, _ = run_set(wt, f"zəif {lv}×")
        weak[lv] = wr
        wr.to_csv(OUT / f"weak_{lv}.csv", index=False, encoding="utf-8-sig")

    rows.to_csv(OUT / "rows.csv", index=False, encoding="utf-8-sig")
    meta.to_csv(OUT / "scenarios.csv", index=False, encoding="utf-8-sig")
    cls = rows[rows["found"] & rows["class_ok"].notna()]
    no_code = rows[rows["found"] & rows["class_ok"].isna()]
    summ = dict(
        scenarios=len(meta), anomalies=int(meta["n_true"].sum()),
        recall_pct=round(rows["found"].mean() * 100, 1), kwh30_pct=round(rows["kwh_ok"].mean() * 100, 1),
        fp_per_scenario=round(meta["fp"].mean(), 2),
        fp_zero=round(zmeta["fp"].mean(), 2) if len(zmeta) else None, zero_scenarios=len(zmeta),
        class_pct=round(cls["class_ok"].astype(bool).mean() * 100, 1) if len(cls) else None, class_n=len(cls),
        found_without_code=len(no_code),
        weak_recall_pct={str(lv): round(w["found"].mean() * 100, 1) for lv, w in weak.items() if len(w)},
        weak_n={str(lv): len(w) for lv, w in weak.items()},
        secs_70=round(secs_main, 1), secs_zero=round(secs_zero, 1),
        enerjigoz=ENERJIGOZ, date=time.strftime("%Y-%m-%d %H:%M"), engine=ENGINE,
    )
    summ["weak_levels"] = [str(lv) for lv in WEAK_LEVELS] if a.weak else []
    (OUT / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    if ENGINE == "enerjigoz" and a.n == 70 and a.seed == 1 and a.zero == 12 and a.weak == 20:
        (ROOT / "data" / "kor_test.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    g = rows.groupby("kind").agg(say=("found", "size"), tapildi=("found", "mean"), kwh_30=("kwh_ok", "mean"))
    g[["tapildi", "kwh_30"]] = (g[["tapildi", "kwh_30"]] * 100).round(0)
    print(g.to_string())
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    miss = rows[~rows["found"]]
    if len(miss):
        print("Tapılmayanlar:")
        print(miss[["seed", "kind", "part", "start", "end", "true_kwh", "why"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
