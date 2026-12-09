# Mənbə: ElmeddinH/EnerjiGoz, branch main, commit fe414f6, enerjigoz/detect.py — dəyişdirilmədən kopyalanıb (T11, Variant C).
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
WEEKEND_MIN_KW = 2.5            # same threshold as the official findings table (findings.WEEKEND_KW_MIN)
WEEKEND_MIN_MONTH_SHARE = 0.75  # gap positive in >= 75% of months


def weekend_regime_gap(df: pd.DataFrame, bl: Baseline) -> dict:
    """Recurring check: does the building on a non-working day use more than on a working-day night
    with the same handful of people and the same weather?

    Compared only over night hours (the hours both regimes share, so no model is extrapolated to hot
    middays), as the difference of the two *normal* models: non-working-day model minus working-day
    night model. Using model predictions (not raw meter data) keeps one-off episodes out of the
    recurring figure, so they are not counted twice. Per day: mean night-hour gap x 24 h."""
    empty = {'gap_kw': 0.0, 'excess_kwh_year': 0.0, 'days': 0, 'significant': False, 'months_positive': 0, 'months': 0,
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
    months_pos, months = int((raw_m > 0).sum()), int(raw_m.size)
    # recurring waste only if the gap is material and persistent; otherwise it is model noise and must not be
    # credited as savings (a clean building gave −0.4 kW, 0/12 months positive, yet +1.3 MWh "savings")
    significant = bool(gap.mean() >= WEEKEND_MIN_KW and months and months_pos >= WEEKEND_MIN_MONTH_SHARE * months)
    if not significant:
        per_day = per_day * 0.0
    return {'gap_kw': float(gap.mean()), 'excess_kwh_year': float(per_day.sum()), 'days': int(per_day.size),
            'significant': significant, 'months_positive': months_pos, 'months': months,
            'by_month_kw': by_m.round(2).to_dict(),
            'nw_night_kw': float(nwn[nwn.h <= 4].kwh.mean()),
            'wd_night_kw': float(df[df.work & (df.h <= 4)].kwh.mean()),
            'daily_kwh': per_day}
