"""Kor test qurğusu (blind benchmark).

1. 2025 datasından "təmiz" bina qurulur: baza modelin proqnozu + normal günlərdən götürülmüş real qalıqlar
   (eyni rejim, ±30 gün, bütöv gün vektorları — saatlar arası asılılıq qorunur). Həftəsonu fərqi çıxarılır.
2. Hər ssenaridə 0–5 anomaliya təsadüfi vurulur (münsiflərin 4 tipi + digərləri). Həqiqi cədvəl saxlanılır.
3. EnerjiGöz tapıntılar cədvəli rəsmi qaydalarla qiymətləndirilir:
   sətir dövrü həqiqi dövrlə kəsişməli, ondan ≤2 dəfə uzun olmalı, günün hissəsi düz olmalı;
   eyni tapıntını bölən sətirlər birləşir, həcmləri toplanır; kVt·saat ±30% → bonus.

İstifadə:
    python tests/bench.py                 # 40 ssenari
    python tests/bench.py --n 60 --seed 3 --jobs 2
    python tests/bench.py --zero 10       # yalnız anomaliyasız ssenarilər (yanlış həyəcan testi)
Nəticə: outputs/bench_rows.csv, outputs/bench_summary.csv və ekranda tip üzrə cədvəl.
"""
from __future__ import annotations

import argparse
import os
import pickle
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding='utf-8')

from enerjigoz import baseline, data, detect, findings  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
CACHE = os.path.join(ROOT, 'outputs', 'bench_cache')

PART_HOURS = {'gecə': [23, 0, 1, 2, 3, 4], 'səhər tezdən': [5, 6, 7], 'iş saatları': list(range(8, 18)),
              'axşam': [18, 19, 20, 21, 22]}


# ----------------------------------------------------------------------------------------------- clean base
def clean_building(seed: int = 0) -> pd.DataFrame:
    """Anomaliyasız A binası: model proqnozu + bootstrap edilmiş normal-gün qalıqları."""
    path = os.path.join(CACHE, 'clean_base.pkl')
    if os.path.exists(path):
        base = pd.read_pickle(path)
    else:
        os.makedirs(CACHE, exist_ok=True)
        df = data.load(SAMPLE)
        bl = baseline.fit(df)
        df['reg'] = baseline.regime_of(df)
        df['pred'] = bl.predict(df)
        gap = detect.weekend_regime_gap(df, bl)['gap_kw']
        df.loc[df.reg == 'NW', 'pred'] -= gap          # həftəsonu fərqini çıxar
        df['res'] = df.kwh - bl.predict(df)
        normal = np.zeros(len(df), bool)
        for r, ex in bl.excluded.items():
            normal |= ((df.reg == r) & ~df.date.isin(ex)).values
        df['normal'] = normal
        base = df
        base.to_pickle(path)
    rng = np.random.default_rng(seed)
    df = base.copy()
    # day-level residual bootstrap per regime-segment
    seg = np.where(df.reg == 'NW', 'NW', 'W')
    df['seg'] = seg
    days = df.groupby(['date', 'seg'])
    pools = {}
    for (d, s), g in days:
        if g.normal.all():
            pools.setdefault(s, []).append((d, g.res.values, g.h.values))
    out = df.pred.values.copy()
    idx_by = df.groupby(['date', 'seg']).indices
    by_date = {s: {p[0]: p for p in pools[s]} for s in pools}
    # 7 günlük bloklarla eyni sürüşmə: günlər arası asılılıq (hava xətası) qorunur
    offsets = {}
    for (d, s), ix in sorted(idx_by.items()):
        wk = (d - df.date.min()).days // 7
        if wk not in offsets:
            offsets[wk] = int(rng.integers(-30, 31))
        cand = by_date[s].get(d + pd.Timedelta(days=offsets[wk]))
        if cand is None or len(cand[1]) != len(ix):
            pool = [p for p in pools[s] if abs((p[0] - d).days) <= 30 and len(p[1]) == len(ix)] or \
                   [p for p in pools[s] if len(p[1]) == len(ix)]
            cand = pool[rng.integers(len(pool))]
        out[ix] += cand[1]
    df['kwh'] = np.maximum(out, 1.0)
    return df[['ts', 'date', 'h', 'kwh', 'temp', 'occ', 'work']].copy()


# ----------------------------------------------------------------------------------------------- injections
def _pick_window(rng, df, length_days, month_range=None, taken=()):
    dates = pd.Series(sorted(df.date.unique()))
    for _ in range(200):
        if month_range:
            cand = dates[dates.dt.month.between(*month_range)]
        else:
            cand = dates
        s = cand.iloc[rng.integers(0, max(1, len(cand) - length_days))]
        e = s + pd.Timedelta(days=int(length_days) - 1)
        if all(e < a - pd.Timedelta(days=7) or s > b + pd.Timedelta(days=7) for a, b in taken):
            return s, e
    return None


def inject(df: pd.DataFrame, kind: str, rng, taken, cool_k: float, tc: float):
    """Bir anomaliya vur; həqiqi sətir qaytar (start, end, part, kwh, kind)."""
    try:
        return _inject(df, kind, rng, taken, cool_k, tc)
    except _NoWindow:
        return None


class _NoWindow(Exception):
    pass


def _win(w):
    if w is None:
        raise _NoWindow
    return w


def _inject(df, kind, rng, taken, cool_k, tc):
    d = df
    wd = d.work.values
    h = d.h.values
    if kind == 'gecə_kondisioner':
        L = rng.integers(7, 36)
        w = _win(_pick_window(rng, d, L, (5, 9), taken))
        hours = [22, 23, 0, 1, 2, 3, 4, 5] if rng.random() < 0.5 else [19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6]
        kw = rng.uniform(8, 25)
        alldays = rng.random() < 0.5
        m = d.date.between(*w).values & np.isin(h, hours) & ((~np.isin(h, range(8, 18))) if alldays else wd)
        add = np.where(m, kw, 0.0)
        part = 'gecə'
    elif kind == 'periodik_boyler':
        L = rng.integers(7, 31)
        w = _win(_pick_window(rng, d, L, None, taken))
        k = int(rng.choice([1, 2, 3]))
        kw = rng.uniform(6, 12) if k == 1 else rng.uniform(15, 30)
        m = d.date.between(*w).values & (h % k == 0)
        add = np.where(m, kw, 0.0)
        part = 'bütün gün'
    elif kind == 'izahsız_artım':
        L = rng.integers(5, 26)
        w = _win(_pick_window(rng, d, L, None, taken))
        kw = rng.uniform(30, 90)
        m = d.date.between(*w).values & wd & np.isin(h, range(8, 18))
        add = np.where(m, kw, 0.0)
        part = 'iş saatları'
    elif kind == 'freon_sızması':
        L = rng.integers(15, 41)
        w = _win(_pick_window(rng, d, L, (6, 9), taken))
        frac = rng.uniform(0.25, 0.6)
        m = d.date.between(*w).values & wd & np.isin(h, range(8, 18))
        prog = ((d.date - w[0]).dt.days / max(1, L - 1)).clip(0, 1).values
        cool = cool_k * np.maximum(0, d.temp.values - tc)
        add = np.where(m, frac * prog * cool, 0.0)
        part = 'iş saatları'
    elif kind == 'sıçrayış':
        w = _win(_pick_window(rng, d, 1, None, taken))
        if rng.random() < 0.5:
            h0 = int(rng.integers(8, 15)); kw = rng.uniform(120, 250); part = 'iş saatları'
            m = d.date.eq(w[0]).values & wd & np.isin(h, range(h0, h0 + int(rng.integers(2, 4))))
            if not m.any():
                return None
        else:
            h0 = int(rng.integers(0, 3)); kw = rng.uniform(40, 80)
            m = d.date.eq(w[0]).values & np.isin(h, range(h0, h0 + int(rng.integers(2, 4))))
            part = 'gecə' if wd[m].all() else 'qeyri-iş günü'
        add = np.where(m, kw, 0.0)
    elif kind == 'həftəsonu_rejimi':
        if rng.random() < 0.5:
            w = (d.date.min(), d.date.max())
        else:
            w = _win(_pick_window(rng, d, int(rng.integers(60, 180)), None, taken))
        kw = rng.uniform(4, 10)
        m = d.date.between(*w).values & ~wd
        add = np.where(m, kw, 0.0)
        part = 'qeyri-iş günü'
    elif kind == 'axşam_işıq':
        L = rng.integers(7, 30)
        w = _win(_pick_window(rng, d, L, None, taken))
        kw = rng.uniform(10, 25)
        m = d.date.between(*w).values & wd & np.isin(h, range(18, 23))
        add = np.where(m, kw, 0.0)
        part = 'axşam'
    elif kind == 'sabit_yük':
        # elektrik mühəndisinin tipi: yerə sızma, qoşulu qalan nasos/kompressor, motor dolaqlarının qızdırılması —
        # gecə-gündüz, iş və qeyri-iş günü eyni kVt, havadan və insan sayından asılı deyil
        L = rng.integers(7, 31)
        w = _win(_pick_window(rng, d, L, None, taken))
        kw = rng.uniform(3, 8)
        m = d.date.between(*w).values
        add = np.where(m, kw, 0.0)
        part = 'bütün gün'
    elif kind == 'az_adam':
        # texniki tapşırığın öz cümləsi: "binada az adam olur, amma istehlak azalmır" — iş günləri insan sayı 40–65%
        # azalır (məzuniyyət, tədbir), sayğac isə normal iş günü kimi qalır. Həqiqi artıq = insan əmsalı × itən insan
        L = rng.integers(5, 16)
        w = _win(_pick_window(rng, d, L, None, taken))
        f = rng.uniform(0.35, 0.6)
        m = d.date.between(*w).values & wd & np.isin(h, range(8, 18))
        lost = d.occ.values * (1 - f)
        d.loc[m, 'occ'] = np.round(d.occ.values[m] * f)
        exp = float(np.where(m, OCC_K * lost, 0.0).sum())
        if exp <= 0:
            return None
        taken.append(w)       # kVt·saat dəyişmir: israf insan sayının düşməsindədir
        return dict(kind=kind, start=w[0], end=w[1], part='iş saatları', kwh=exp)
    elif kind == 'qızdırıcılar':
        L = rng.integers(5, 21)
        w = _win(_pick_window(rng, d, L, (1, 2), taken) or _pick_window(rng, d, L, (11, 12), taken))
        kw = rng.uniform(35, 80)
        shape = np.where(np.isin(h, [8, 9]), 1.4, 1.0)
        m = d.date.between(*w).values & wd & np.isin(h, range(8, 18))
        add = np.where(m, kw * shape, 0.0)
        part = 'iş saatları'
    else:
        raise ValueError(kind)
    if w is None or add.sum() <= 0:
        return None
    d['kwh'] = d.kwh.values + add
    if not (kind == 'həftəsonu_rejimi' and w[0] == d.date.min() and w[1] == d.date.max()):
        taken.append(w)
    return dict(kind=kind, start=w[0], end=w[1], part=part, kwh=float(add.sum()))


KINDS = ['gecə_kondisioner', 'periodik_boyler', 'izahsız_artım', 'freon_sızması', 'sıçrayış',
         'həftəsonu_rejimi', 'axşam_işıq', 'qızdırıcılar']
JUDGE_KINDS = ['gecə_kondisioner', 'periodik_boyler', 'izahsız_artım', 'freon_sızması']
# əlavə tip (standart qarışığa daxil deyil ki, əsas kor test rəqəmləri təkrarlana bilsin): --kinds sabit_yük
EXTRA_KINDS = ['sabit_yük', 'az_adam']
OCC_K = 0.125   # kVt/nəfər, 2025 modelinin iş saatı əmsalı (az_adam tipinin həqiqi həcmi üçün)


def make_scenario(seed: int, n_anom: int | None = None, kinds: list[str] | None = None):
    rng = np.random.default_rng(seed)
    kinds = kinds or KINDS
    df = clean_building(seed)
    n = int(rng.integers(0, 6)) if n_anom is None else n_anom
    # münsif tiplərinə 2 dəfə çox çəki
    p = np.array([2.0 if k in JUDGE_KINDS else 1.0 for k in kinds]); p /= p.sum()
    taken, truth = [], []
    # cool sensitivity from the 2025 model (kWh per °C above Tc)
    cool_k, tc = 26.4, 22.5
    tries = 0
    while len(truth) < n and tries < 30:
        tries += 1
        k = rng.choice(kinds, p=p)
        if k == 'həftəsonu_rejimi' and any(t['kind'] == k for t in truth):
            continue
        t = inject(df, k, rng, taken, cool_k, tc)
        if t:
            truth.append(t)
    return df, pd.DataFrame(truth, columns=['kind', 'start', 'end', 'part', 'kwh'])


# ----------------------------------------------------------------------------------------------- scoring
def score(rows: pd.DataFrame, truth: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Rəsmi qaydalar. Qaytarır: hər həqiqi anomaliya üçün nəticə + yanlış sətirlərin sayı."""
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
        codes = ','.join(sorted({rows.iloc[i].code for i in hits})) if hits else ''
        res.append(dict(kind=t.kind, part=t.part, code=codes, start=t.start.date(), end=t.end.date(), true_kwh=round(t.kwh),
                        found=bool(hits), kwh=round(found), kwh_ok=bool(hits) and abs(found / t.kwh - 1) <= 0.30,
                        near_miss=(not hits) and bool(overlap_any),
                        why=('' if hits else ('; '.join(f"{rows.iloc[i].part} {rows.iloc[i].start:%d.%m}-{rows.iloc[i].end:%d.%m}"
                                                       for i in overlap_any) or 'tapılmadı'))))
    # sətir başqa həqiqi anomaliya ilə də kəsişmirsə yanlışdır
    fp = 0
    for i, r in enumerate(rows.itertuples()):
        if i in used:
            continue
        if not any(r.start <= t.end and t.start <= r.end for t in truth.itertuples()):
            fp += 1
    return pd.DataFrame(res), fp


def run_one(args):
    seed, n_anom, kinds = args
    t0 = time.time()
    tag = '' if not kinds else '_' + '-'.join(kinds)
    cp = os.path.join(CACHE, f'scn_{seed}_{n_anom}{tag}.pkl')
    if os.path.exists(cp):
        with open(cp, 'rb') as fh:
            df, truth, bl = pickle.load(fh)
    else:
        df, truth = make_scenario(seed, n_anom, kinds)
        bl = baseline.fit(df)
        with open(cp, 'wb') as fh:
            pickle.dump((df, truth, bl), fh)
    rows = findings.analyze(df, bl).table
    sc, fp = score(rows, truth)
    sc['seed'] = seed
    return sc, dict(seed=seed, n_true=len(truth), n_rows=len(rows), fp=fp, secs=round(time.time() - t0, 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n', type=int, default=40)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--zero', type=int, default=0, help='yalnız anomaliyasız ssenarilər')
    ap.add_argument('--kinds', default='', help='vergüllə tiplər, məs. sabit_yük (boş: standart qarışıq)')
    a = ap.parse_args()
    kinds = [k.strip() for k in a.kinds.split(',') if k.strip()] or None
    for k in kinds or []:
        if k not in KINDS + EXTRA_KINDS:
            ap.error(f'naməlum tip: {k}')
    clean_building(0)   # keşi qur
    tasks = [(a.seed * 1000 + i, 0 if a.zero else None, kinds) for i in range(a.zero or a.n)]
    t = time.time()
    with ProcessPoolExecutor(a.jobs) as ex:
        out = list(ex.map(run_one, tasks))
    rows = pd.concat([o[0] for o in out if len(o[0])], ignore_index=True) if any(len(o[0]) for o in out) else pd.DataFrame()
    if len(rows):
        rows['found'] = rows.found.astype(bool); rows['kwh_ok'] = rows.kwh_ok.astype(bool)
    meta = pd.DataFrame([o[1] for o in out])
    os.makedirs(os.path.join(ROOT, 'outputs'), exist_ok=True)
    sfx = '' if not kinds else '_' + '-'.join(kinds)     # əsas nəticə fayllarının üstünə yazılmasın
    rows.to_csv(os.path.join(ROOT, 'outputs', f'bench_rows{sfx}.csv'), index=False, encoding='utf-8-sig')
    meta.to_csv(os.path.join(ROOT, 'outputs', f'bench_scenarios{sfx}.csv'), index=False, encoding='utf-8-sig')
    print(f'{len(meta)} ssenari, {int(meta.n_true.sum())} həqiqi anomaliya, {time.time() - t:.0f} san')
    if len(rows):
        g = rows.groupby('kind').agg(say=('found', 'size'), tapıldı=('found', 'mean'), kwh_30=('kwh_ok', 'mean'))
        g[['tapıldı', 'kwh_30']] = (g[['tapıldı', 'kwh_30']] * 100).round(0)
        print(g.round(0).to_string())
        print(f"CƏMİ: tapıldı {rows.found.mean() * 100:.0f}%, kVt·saat ±30% {rows.kwh_ok.mean() * 100:.0f}%")
        miss = rows[~rows.found]
        if len(miss):
            print('Tapılmayanlar:')
            print(miss[['seed', 'kind', 'part', 'start', 'end', 'true_kwh', 'why']].to_string(index=False))
    z = meta[meta.n_true == 0]
    print(f'Yanlış sətirlər: cəmi {int(meta.fp.sum())}, ssenari başına {meta.fp.mean():.2f}; '
          f'anomaliyasız ssenarilərdə ({len(z)}) orta {z.fp.mean() if len(z) else float("nan"):.2f}')
    summ = dict(scenarios=len(meta), anomalies=int(meta.n_true.sum()),
                recall_pct=round(rows.found.mean() * 100, 1) if len(rows) else None,
                kwh30_pct=round(rows.kwh_ok.mean() * 100, 1) if len(rows) else None,
                fp_per_scenario=round(meta.fp.mean(), 2),
                fp_zero=round(z.fp.mean(), 2) if len(z) else None)
    pd.DataFrame([summ]).to_csv(os.path.join(ROOT, 'outputs', f'bench_summary{sfx}.csv'), index=False, encoding='utf-8-sig')


if __name__ == '__main__':
    main()
