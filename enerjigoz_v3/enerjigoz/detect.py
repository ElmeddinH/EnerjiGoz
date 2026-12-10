"""Day-by-day (causal) waste detection on top of the baseline.

Every evening the building's day is summarised per regime (working hours / other hours / non-working day):
excess kWh = actual - baseline, z = excess / (sigma * sqrt(hours)).
An ALARM is raised when a day is clearly abnormal (z >= Z1) or two days in a row are (z >= Z2).
An episode stays open while the excess persists and closes after CLOSE_DAYS normal days of that regime.
Only information available up to that evening is used, so the same code runs live."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .baseline import Baseline, regime_of

Z1, Z2, Z_KEEP, CLOSE_DAYS = 4.0, 2.5, 1.5, 2


def daily_table(df: pd.DataFrame, bl: Baseline) -> pd.DataFrame:
    """One row per (date, segment). Segments: WH working hours; OFF = all other hours of the same date
    (working-day nights or the whole non-working day)."""
    d = df.copy()
    d['reg'] = regime_of(d)
    d['pred'] = bl.predict(d)
    d['res'] = d.kwh - d.pred
    d['seg'] = np.where(d.reg == 'WH', 'WH', 'OFF')
    sig = {r: m.sigma for r, m in bl.models.items()}
    d['var'] = d.reg.map(sig) ** 2
    g = d.groupby(['date', 'seg'])
    t = g.agg(kwh=('kwh', 'sum'), base=('pred', 'sum'), excess=('res', 'sum'), var=('var', 'sum'),
              temp=('temp', 'mean'), hours=('h', 'size'), work=('work', 'first')).reset_index()
    t['z'] = t.excess / np.sqrt(t['var'])
    # hourly excess profile for diagnosis
    prof = d.pivot_table(index=['date', 'seg'], columns='h', values='res', aggfunc='sum')
    t = t.merge(prof.add_prefix('r').reset_index(), on=['date', 'seg'], how='left')
    return t.sort_values(['seg', 'date']).reset_index(drop=True)


@dataclass
class Episode:
    seg: str
    start: pd.Timestamp
    alarm_day: pd.Timestamp
    end: pd.Timestamp | None = None
    days: list = field(default_factory=list)

    @property
    def open(self):
        return self.end is None


def run_detector(daily: pd.DataFrame) -> list[Episode]:
    """Causal scan over each segment's day sequence."""
    episodes: list[Episode] = []
    for seg, t in daily.groupby('seg'):
        t = t.sort_values('date').reset_index(drop=True)
        cur: Episode | None = None
        quiet = 0
        for i, row in t.iterrows():
            z = row.z
            prev_z = t.z.iloc[i - 1] if i > 0 else 0
            if cur is None:
                if z >= Z1 or (z >= Z2 and prev_z >= Z2):
                    start = t.date.iloc[i - 1] if (z < Z1 and prev_z >= Z2) else row.date
                    cur = Episode(seg, start, row.date)
                    if start != row.date:
                        cur.days.append(t.date.iloc[i - 1])
                    cur.days.append(row.date)
                    quiet = 0
            else:
                if z >= Z_KEEP:
                    cur.days.append(row.date); quiet = 0
                else:
                    quiet += 1
                    if quiet >= CLOSE_DAYS:
                        cur.end = cur.days[-1]; episodes.append(cur); cur = None
        if cur is not None:
            cur.end = cur.days[-1]; episodes.append(cur)
    return sorted(episodes, key=lambda e: (e.start, e.seg))


NIGHT_HOURS = [0, 1, 2, 3, 4, 5, 6, 7, 20, 21, 22, 23]


def weekend_regime_gap(df: pd.DataFrame, bl: Baseline) -> dict:
    """Recurring check: does the building on a non-working day use more than on a working-day night
    with the same handful of people and the same weather?

    Compared only over night hours (the hours both regimes share, so no model is extrapolated to hot
    middays), as the difference of the two *normal* models: non-working-day model minus working-day
    night model. Using model predictions (not raw meter data) keeps one-off episodes out of the
    recurring figure, so they are not counted twice. Per day: mean night-hour gap x 24 h."""
    empty = {'gap_kw': 0.0, 'excess_kwh_year': 0.0, 'days': 0, 'months_positive': 0, 'months': 0,
             'by_month_kw': {}, 'nw_night_kw': float('nan'), 'wd_night_kw': float('nan'),
             'daily_kwh': pd.Series(dtype=float)}
    if 'NW' not in bl.models or 'WO' not in bl.models:
        return empty
    nwn = df[~df.work & df.h.isin(NIGHT_HOURS)]
    if nwn.empty:
        return empty
    wo = bl.models['WO']
    wo_like = nwn.copy(); wo_like['work'] = True       # same hours/weather/people, working-day night model
    gap = bl.models['NW'].predict(nwn) - wo.predict(wo_like)
    per_day = pd.Series(gap, index=nwn.date.values).groupby(level=0).mean() * 24
    by_m = pd.Series(gap, index=nwn.date.dt.month.values).groupby(level=0).mean()
    raw_m = (nwn[nwn.h <= 4].groupby(nwn.date.dt.month).kwh.mean()
             - df[df.work & (df.h <= 4)].groupby(df.date.dt.month).kwh.mean()).dropna()
    return {'gap_kw': float(gap.mean()), 'excess_kwh_year': float(per_day.sum()), 'days': int(per_day.size),
            'months_positive': int((raw_m > 0).sum()), 'months': int(raw_m.size),
            'by_month_kw': by_m.round(2).to_dict(),
            'nw_night_kw': float(nwn[nwn.h <= 4].kwh.mean()),
            'wd_night_kw': float(df[df.work & (df.h <= 4)].kwh.mean()),
            'daily_kwh': per_day}


DRIFT_WINDOW = 28       # days in the rolling mean of working-day night residuals
DRIFT_PERSIST = 14      # consecutive days above the threshold before the alarm
DRIFT_MIN_SHARE = 0.05  # ignore increases below 5% of the night load


def baseload_drift(df: pd.DataFrame, bl: Baseline, episodes: list) -> dict:
    """Slow growth of the night base load on working days (00-04, almost nobody in the building).

    A leak to earth, equipment left permanently connected, motor anti-condensation heaters or a new always-on
    device add a few kW around the clock and grow slowly, so the daily detector does not fire. Here the 28-day
    mean of the model residual at night is compared with its own past median (only earlier data is used);
    days of already detected off-hours episodes are left out so the same waste is not reported twice."""
    off = {d for ep in episodes if ep.seg == 'OFF' for d in ep.days}
    n = df[df.work & df.h.between(0, 4) & ~df.date.isin(off)].copy()
    empty = dict(detected=False, start=None, increase_kw=0.0, night_kw=0.0, threshold_kw=0.0, extra_kwh_year=0.0)
    if n.date.nunique() < 2 * DRIFT_WINDOW:
        return empty
    n['res'] = n.kwh - bl.predict(n)
    d = n.groupby('date').agg(res=('res', 'mean'), base=('kwh', 'mean'))
    roll = d.res.rolling(DRIFT_WINDOW, min_periods=20).mean()
    ref = d.res.expanding(min_periods=DRIFT_WINDOW).median().shift(DRIFT_WINDOW)
    inc = roll - ref
    thr = max(4 * d.res.std() / np.sqrt(DRIFT_WINDOW), DRIFT_MIN_SHARE * d.base.mean())
    over = (inc > thr).astype(int)
    run = over.groupby((over != over.shift()).cumsum()).cumsum() * over
    hit = run[run >= DRIFT_PERSIST]
    out = empty | dict(night_kw=float(d.base.mean()), threshold_kw=float(thr))
    if len(hit):
        kw = float(inc.loc[hit.index[0]:].max())
        out |= dict(detected=True, start=hit.index[0] - pd.Timedelta(days=DRIFT_PERSIST - 1), increase_kw=kw,
                    extra_kwh_year=kw * 8760)
    return out
