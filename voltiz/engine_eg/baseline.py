# Mənbə: ElmeddinH/EnerjiGoz, branch main, commit fe414f6, enerjigoz/baseline.py — dəyişdirilmədən kopyalanıb (T11, Variant C).
"""Self-cleaning physical baseline ("normal" consumption) of a building.

Three regimes, each a change-point regression on outdoor temperature:
  WH  working day, working hours (08-17):  a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
  WO  working day, other hours:            a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
  NW  non-working day, all hours:          a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
Robust Tukey-bisquare IRLS plus iterative exclusion of abnormal days, so waste episodes
do not leak into "normal". No manual labels are needed."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

WORK_HOURS = list(range(8, 18))
# Occupancy leverage guard. On working days the people count barely moves (2025: every day within 95–105% of the
# median), so the per-person coefficient is identified only inside that narrow band. Hours with far fewer people
# (e.g. "few people, but consumption does not fall") are high-leverage points: left in training they bend the
# occupancy slope towards themselves and the waste disappears into "normal". They are kept out of training and
# predicted by extrapolation instead.
OCC_LOW_RATIO = 0.7      # an hour is atypical if occ < 0.7 x the regime/hour median
OCC_MIN_MEDIAN = 50      # ...only where the median is large enough for a ratio to mean something (not nights)


def atypical_occupancy(sub: pd.DataFrame) -> np.ndarray:
    med = sub.groupby('h').occ.transform('median').values
    return (med >= OCC_MIN_MEDIAN) & (sub.occ.values < OCC_LOW_RATIO * med)


def regime_of(df: pd.DataFrame) -> np.ndarray:
    return np.where(~df.work.values, 'NW', np.where(np.isin(df.h.values, WORK_HOURS), 'WH', 'WO'))


def _design(sub: pd.DataFrame, hours, th, tc):
    cols = [(sub.h.values == h).astype(float) for h in hours]
    cols += [sub.occ.values.astype(float), np.maximum(0, th - sub.temp.values), np.maximum(0, sub.temp.values - tc)]
    return np.column_stack(cols)


def _bisquare(X, y, w0=None, it=40, c=4.685):
    w = np.ones(len(y)) if w0 is None else w0.copy()
    base = np.ones(len(y)) if w0 is None else w0
    for _ in range(it):
        W = np.sqrt(w)
        beta, *_ = np.linalg.lstsq(X * W[:, None], y * W, rcond=None)
        r = y - X @ beta
        s = np.median(np.abs(r[base > 0])) / 0.6745 + 1e-9
        u = r / (c * s)
        w = base * np.where(np.abs(u) < 1, (1 - u ** 2) ** 2, 0.0)
    return beta, s


@dataclass
class RegimeModel:
    hours: list
    th: float
    tc: float
    beta: np.ndarray
    sigma: float          # hourly robust noise scale, kWh

    def predict(self, sub: pd.DataFrame) -> np.ndarray:
        hrs = np.array(self.hours)
        X = _design(sub, self.hours, self.th, self.tc)
        # hours never seen in training (should not happen) fall back to mean intercept
        unseen = ~np.isin(sub.h.values, hrs)
        p = X @ self.beta
        if unseen.any():
            p[unseen] += self.beta[:len(self.hours)].mean()
        return p

    @property
    def coef(self) -> dict:
        n = len(self.hours)
        return {'occ': self.beta[n], 'heat': self.beta[n + 1], 'cool': self.beta[n + 2], 'Th': self.th, 'Tc': self.tc}


@dataclass
class Baseline:
    models: dict = field(default_factory=dict)
    normal_days: set = field(default_factory=set)
    metrics: dict = field(default_factory=dict)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        reg = regime_of(df)
        out = np.full(len(df), np.nan)
        for r, m in self.models.items():
            sel = reg == r
            if sel.any():
                out[sel] = m.predict(df[sel])
        return out


def _search(sub, hours, y, keep, grid_h, grid_c, best=None):
    for th in grid_h:
        for tc in grid_c:
            if tc <= th:
                continue
            X = _design(sub, hours, th, tc)
            beta, s = _bisquare(X, y, keep.astype(float), it=10)
            r = (y - X @ beta)[keep]
            sc = np.mean(np.minimum(r ** 2, (4 * s) ** 2))   # truncated loss
            if best is None or sc < best[0]:
                best = (sc, th, tc)
    return best


def _fit_regime(sub: pd.DataFrame, keep: np.ndarray, grid_h, grid_c) -> RegimeModel:
    hours = sorted(sub.h.unique())
    y = sub.kwh.values
    # coarse 2 °C grid, then 0.5 °C refinement around the best point
    best = _search(sub, hours, y, keep, grid_h[::4] if len(grid_h) > 8 else grid_h, grid_c[::4] if len(grid_c) > 8 else grid_c)
    _, th0, tc0 = best
    step = 0.5
    best = _search(sub, hours, y, keep, np.arange(th0 - 2, th0 + 2 + 1e-9, step), np.arange(tc0 - 2, tc0 + 2 + 1e-9, step), best)
    _, th, tc = best
    X = _design(sub, hours, th, tc)
    beta, s = _bisquare(X, y, keep.astype(float))
    return RegimeModel(hours, float(th), float(tc), beta, float(s))


def fit(df: pd.DataFrame, n_iter: int = 6, z_cut: float = 3.0, pad: int = 1, force_exclude: dict | None = None) -> Baseline:
    """Fit the three regime models, iteratively excluding abnormal days (|daily z| > z_cut, plus `pad`
    neighbouring days of the same regime) so that waste episodes do not contaminate the baseline.
    Exclusion is per regime: a day with abnormal working hours still trains the night model."""
    df = df.copy()
    df['reg'] = regime_of(df)
    grids = {'WH': (np.arange(6, 18, 0.5), np.arange(12, 27, 0.5)),
             'WO': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0)),
             'NW': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0))}
    excluded = {r: set() for r in grids}
    force = {r: set(pd.Timestamp(d) for d in (force_exclude or {}).get(r, ())) for r in grids}
    bl = Baseline()
    for _ in range(n_iter):
        changed = False
        for r in ('WH', 'WO', 'NW'):
            sub = df[df.reg == r]
            if len(sub) < 50:
                continue
            atyp = atypical_occupancy(sub)
            keep = ~sub.date.isin(excluded[r] | force[r]).values & ~atyp
            if keep.sum() < 0.3 * len(keep):          # never let forced exclusions starve a regime
                keep = ~sub.date.isin(excluded[r]).values & ~atyp
            m = _fit_regime(sub, keep, *grids[r])
            bl.models[r] = m
            res = sub.kwh.values - m.predict(sub)
            g = pd.Series(res, index=sub.date.values).groupby(level=0)
            z = g.sum() / (m.sigma * np.sqrt(g.size()))
            rdays = list(z.index)
            flag = set()
            for i, d in enumerate(rdays):
                if abs(z.iloc[i]) > z_cut:
                    for j in range(max(0, i - pad), min(len(rdays), i + pad + 1)):
                        flag.add(pd.Timestamp(rdays[j]))
            flag |= force[r]
            if flag != excluded[r]:
                excluded[r] = flag; changed = True
        if not changed:
            break
    df['pred'] = bl.predict(df)
    df['res'] = df.kwh - df.pred
    all_ex = set().union(*excluded.values())
    bl.normal_days = set(pd.Timestamp(d) for d in df.date.unique()) - all_ex
    bl.excluded = excluded
    # validation metrics on normal days (ASHRAE Guideline 14)
    nm = np.zeros(len(df), bool)
    for r in excluded:
        nm |= ((df.reg == r) & ~df.date.isin(excluded[r])).values
    nm = pd.Series(nm, index=df.index)
    for r in bl.models:
        s = nm & (df.reg == r)
        res = df.res[s]; y = df.kwh[s]
        bl.metrics[r] = {'cvrmse_pct': float(np.sqrt((res ** 2).mean()) / y.mean() * 100),
                         'nmbe_pct': float(res.mean() / y.mean() * 100), 'hours': int(s.sum())}
    res = df.res[nm]; y = df.kwh[nm]
    bl.metrics['all'] = {'cvrmse_pct': float(np.sqrt((res ** 2).mean()) / y.mean() * 100),
                         'nmbe_pct': float(res.mean() / y.mean() * 100), 'hours': int(nm.sum()),
                         'normal_days': len(bl.normal_days), 'excluded_days': len(all_ex)}
    return bl
