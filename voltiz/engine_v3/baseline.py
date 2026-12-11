"""Self-cleaning physical baseline ("normal" consumption) of a building.

Three regimes, each a change-point regression on outdoor temperature:
  WH  working day, working hours (df.wh; 08-17 by default):  a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
  WO  working day, other hours:            a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
  NW  non-working day, all hours:          a_h + b*occ + c*max(0,Th-T) + e*max(0,T-Tc)
Robust Tukey-bisquare IRLS plus iterative exclusion of abnormal days, so waste episodes
do not leak into "normal". No manual labels are needed."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

WORK_HOURS = list(range(8, 18))
BROKEN_SHARE = 0.6     # a regime that loses >60% of its days as 'abnormal' (or whose model collapses) is refitted
MAX_EXCLUDE = 0.5      # ...with at most half of its days excluded: the building itself changed during the period


def is_work_hour(df: pd.DataFrame) -> np.ndarray:
    """Working-hour flag: the loader's `wh` column (read from the file), else the default 08-17."""
    return df.wh.values.astype(bool) if 'wh' in df.columns else np.isin(df.h.values, WORK_HOURS)


def work_hours(df: pd.DataFrame) -> list[int]:
    return sorted(int(h) for h in np.unique(df.h.values[is_work_hour(df)])) if len(df) else list(WORK_HOURS)


def regime_of(df: pd.DataFrame) -> np.ndarray:
    return np.where(~df.work.values, 'NW', np.where(is_work_hour(df), 'WH', 'WO'))


def _design(sub: pd.DataFrame, hours, th, tc):
    cols = [(sub.h.values == h).astype(float) for h in hours]
    cols += [sub.occ.values.astype(float), np.maximum(0, th - sub.temp.values), np.maximum(0, sub.temp.values - tc)]
    return np.column_stack(cols)


def _bisquare(X, y, w0=None, it=40, c=4.685):
    w = np.ones(len(y)) if w0 is None else w0.copy()
    base = np.ones(len(y)) if w0 is None else w0
    if not (base > 0).any():                  # every day excluded: nothing to fit (caller then refits with a cap)
        return np.zeros(X.shape[1]), float('nan')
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
    if not keep.any():                        # every day excluded: keep the first valid change points (refit follows)
        return best or next((np.inf, th, tc) for th in grid_h for tc in grid_c if tc > th)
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


def fit(df: pd.DataFrame, n_iter: int = 6, z_cut: float = 3.0, pad: int = 1) -> Baseline:
    """Fit the regime models (see _fit). Normally the exclusion is unlimited. If it breaks down, i.e. a regime
    loses more than BROKEN_SHARE of its days or its model is biased by >20% on its own normal days (the load
    shifted during the year), the fit is repeated with exclusion capped at MAX_EXCLUDE and `capped` lists those
    regimes, so callers can warn that the baseline is less reliable."""
    bl = _fit(df, n_iter, z_cut, pad, cap=None)
    reg = regime_of(df)
    bad = []
    for r, ex in bl.excluded.items():
        n = pd.Series(df.date.values[reg == r]).nunique()
        m = bl.metrics.get(r, {})
        nmbe = m.get('nmbe_pct', 0.0)
        if n and (len(ex) > BROKEN_SHARE * n or not np.isfinite(nmbe) or abs(nmbe) > 20):
            bad.append(r)
    if bad:
        bl = _fit(df, n_iter, z_cut, pad, cap=MAX_EXCLUDE)
        bl.capped = sorted(bad)
    return bl


def _fit(df: pd.DataFrame, n_iter: int, z_cut: float, pad: int, cap: float | None) -> Baseline:
    """Fit the three regime models, iteratively excluding abnormal days (|daily z| > z_cut, plus `pad`
    neighbouring days of the same regime) so that waste episodes do not contaminate the baseline.
    Exclusion is per regime: a day with abnormal working hours still trains the night model."""
    df = df.copy()
    df['reg'] = regime_of(df)
    grids = {'WH': (np.arange(6, 18, 0.5), np.arange(12, 27, 0.5)),
             'WO': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0)),
             'NW': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0))}
    excluded = {r: set() for r in grids}
    bl = Baseline()
    for _ in range(n_iter):
        changed = False
        for r in ('WH', 'WO', 'NW'):
            sub = df[df.reg == r]
            if len(sub) < 50:
                continue
            keep = ~sub.date.isin(excluded[r]).values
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
            # guard: when the building's load shifts during the year (new tenant, lockdown, retrofit) almost every
            # day looks abnormal and the exclusion spirals until nothing is left. Keep only the most abnormal half.
            if cap is not None and len(flag) > int(cap * len(rdays)):
                top = z.abs().sort_values(ascending=False).index[:int(cap * len(rdays))]
                flag = set(pd.Timestamp(d) for d in top)
            if flag != excluded[r]:
                excluded[r] = flag; changed = True
        if not changed:
            break
    df['pred'] = bl.predict(df)
    df['res'] = df.kwh - df.pred
    all_ex = set().union(*excluded.values())
    bl.normal_days = set(pd.Timestamp(d) for d in df.date.unique()) - all_ex
    bl.excluded = excluded
    bl.capped = []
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
