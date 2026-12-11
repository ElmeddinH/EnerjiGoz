"""Schedule audit: waste that repeats every day, so the day-by-day detector cannot see it as "abnormal".

The detector (detect.py) compares each day with "normal" days. A ventilation schedule that starts two hours
before people arrive is wrong on almost every working day, so it is part of "normal" and is never flagged.
This module checks the building's daily rhythm against the people in it:

  schedule()        working days: hours just before / after the working hours. The load of an hour is expressed
                    as a share of the same day's working-hour load above the night level (so cold and hot days
                    are comparable). If the share is high while hardly anyone is in the building, and on some
                    weeks the building already runs those hours at night level ("proof window": the fix is
                    possible and changes nothing for the people), the difference is waste.
  weekend_block()   non-working days without people: the working-hour load above the night level on Saturdays and
                    Sundays is compared with the same quantity on weekday public holidays, when the building is
                    correctly in unoccupied mode. A scheduled block on weekends shows up as a positive gap.
  holiday_starts()  weekday public holidays without people on which the HVAC still started in the morning as on a
                    working day (BMS holiday calendar not updated).
  base_steps()      periods in which the night base load (01-04) steps up and later returns: equipment left on
                    around the clock. Optimal partition of the night residual into constant-mean segments.

Every finding carries its dates, part of the day (official values), kWh and the evidence. `excess` is the hourly
structural excess (kWh per hour), so the episode detector and the savings can work on top of it without counting
the same kWh twice. Only data up to the evening of each day is needed for schedule checks, so the audit can run
live (weekly) as well."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .baseline import _bisquare, is_work_hour

NIGHT_REF = [1, 2, 3, 4]          # hours that are "night level" on every day type
CORE = list(range(10, 17))        # core working hours: the day's full HVAC + lighting load
EVENT_SHARE = 0.02                # a non-working day with more people than 2% of the working-day peak is an event
EVENT_MIN = 30                    # ...and at least this many people
CLEAN_SHARE = 0.5                 # an hour is "off" on a day when its load share is below half its usual share
PROOF_DAYS = 3                    # consecutive "off" working days that prove the hour can be off (proof window)
SPLIT_DAYS = 3                    # a proof window of at least this many working days splits a schedule finding
MIN_SHARE = 0.15                  # hours whose usual share is below this are not running at all: nothing to check
MIN_GAIN = 0.10                   # ...and hours whose share falls by less than this in proof windows are fine
LATE_OCC = 2.0                    # a day with > 2x the usual people at that hour (late meeting) is not waste
MIN_KWH_DAY = 20                  # schedule waste below this per day is noise
WEEKEND_MIN_KW = 4.0              # weekend block below this is not reported
HOLIDAY_MIN_KW = 15.0             # holiday morning start: mean excess over the start hours at least this
STEP_MIN_KW = 6.0                 # night base-load step: at least this above the reference level
STEP_MIN_DAYS = 4
STEP_PEN = 2.0                    # change-point penalty, x sigma^2 x log(days) per segment (BIC-like)
NIGHT_MODEL = [0, 1, 2, 3, 4]     # night hours of the base-load model
OCC_HOUR_SHARE = 0.10             # an off-hour is occupied when >= 10% of the usual working-day peak is still in
                                  # the building (18:00-19:00: people leaving)
OCC_EXCESS_SHARE = 0.6            # an off-hours episode with >= 60% of its excess in occupied off-hours is load of
                                  # a building with people in it, not an unoccupied-mode fault
MINOR_KWH = 250                   # findings below this are not reported (same limit as the episode table);
                                  # a holiday start is one day, so it is reported from HOLIDAY_MIN_KW on

PART_HOURS = {'gecə': [23, 0, 1, 2, 3, 4], 'səhər tezdən': [5, 6, 7], 'iş saatları': list(range(8, 18)),
              'axşam': list(range(18, 23))}


@dataclass
class Finding:
    kind: str                     # 'morning' | 'evening' | 'weekend' | 'holiday' | 'base'
    part: str                     # official part of the day
    start: pd.Timestamp
    end: pd.Timestamp
    kwh: float
    days: list = field(default_factory=list)
    hours: list = field(default_factory=list)
    info: dict = field(default_factory=dict)
    daily: pd.Series | None = None   # kWh per day of this finding (savings backtest)


# Kinds that repeat on (almost) every working day or weekend: the episode baseline learns them as "normal", so an
# episode's excess is measured on top of them and is a separate fault. Base-load steps and holiday starts are
# temporary: the baseline does not contain them, so an episode on those days IS the audit finding.
IN_BASELINE = ('morning', 'evening', 'weekend')


@dataclass
class Audit:
    findings: list
    excess: pd.Series             # hourly structural excess, kWh, index = df.index
    notes: list = field(default_factory=list)
    by_kind: dict = field(default_factory=dict)   # kind -> hourly excess of that kind

    @property
    def overlap(self) -> pd.Series:
        """Hourly excess that the episode residuals also contain (kinds not in IN_BASELINE)."""
        out = pd.Series(0.0, index=self.excess.index)
        for k, s in self.by_kind.items():
            if k not in IN_BASELINE:
                out = out.add(s, fill_value=0.0)
        return out

    @property
    def total_kwh(self) -> float:
        return float(sum(f.kwh for f in self.findings))


def _grid(df: pd.DataFrame, col: str) -> pd.DataFrame:
    return df.pivot_table(index='date', columns='h', values=col, aggfunc='mean')


def _event_days(df: pd.DataFrame) -> set:
    peak = df[df.work].groupby('date').occ.max().median() if df.work.any() else 0
    lim = max(EVENT_MIN, EVENT_SHARE * peak)
    m = df[~df.work].groupby('date').occ.max()
    return set(m.index[m >= lim])


def occupied_hours(df: pd.DataFrame) -> set:
    """Hours of the day with at least OCC_HOUR_SHARE of the usual working-day peak occupancy (median per hour)."""
    w = df[df.work]
    occ = w.groupby('h').occ.median() if len(w) else pd.Series(dtype=float)
    return set(occ.index[occ >= OCC_HOUR_SHARE * occ.max()]) if len(occ) and occ.max() > 0 else set()


def _runs(flags: pd.Series) -> list[list]:
    """Consecutive True runs of a boolean series (index = ordered days)."""
    out, cur = [], []
    for d, f in flags.items():
        if f:
            cur.append(d)
        elif cur:
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


def schedule(df: pd.DataFrame, side: str) -> tuple[list[Finding], pd.Series]:
    """side 'morning': hours before the first working hour (05..); 'evening': hours after the last one (..22)."""
    wd = df[df.work]
    empty = ([], pd.Series(0.0, index=df.index))
    if wd.date.nunique() < 20:
        return empty
    whs = sorted(set(wd.h[is_work_hour(wd)]))
    if not whs:
        return empty
    cand = [h for h in range(5, whs[0])] if side == 'morning' else [h for h in range(whs[-1] + 1, 23)]
    if not cand:
        return empty
    K, O = _grid(wd, 'kwh'), _grid(wd, 'occ')
    night = K[NIGHT_REF].mean(axis=1)
    core = [h for h in CORE if h in K.columns]
    day = K[core].mean(axis=1) - night
    occ_day = O[core].mean(axis=1)
    ok = day > 0
    share = K[cand].sub(night, axis=0).div(day.where(ok), axis=0)
    occ_share = O[cand].div(occ_day.where(occ_day > 0), axis=0)
    med = share.median()
    live = [h for h in cand if med[h] >= MIN_SHARE]
    if not live:
        return empty
    # key hour: the running hour farthest from the working hours (fewest people, cleanest signal)
    key = live[0] if side == 'morning' else live[-1]
    off = share[key] < CLEAN_SHARE * med[key]
    proof = [r for r in _runs(off) if len(r) >= PROOF_DAYS]
    proof_days = [d for r in proof for d in r]
    if proof_days:
        ref = share.loc[proof_days].median()
        how = 'proof'
    else:
        ref = occ_share.median().clip(upper=1.0)        # no proof window: load follows the people
        how = 'occupancy'
    hours = [h for h in live if med[h] - ref[h] >= MIN_GAIN]
    if not hours:
        return empty
    usual_occ = O[hours].median()
    ex = pd.DataFrame(0.0, index=K.index, columns=hours)
    for h in hours:
        late = O[h] > LATE_OCC * max(usual_occ[h], 1.0)
        e = (share[h] - ref[h]).clip(lower=0) * day
        ex[h] = e.where(ok & ~late & ~off.reindex(K.index, fill_value=False), 0.0).fillna(0.0)
    per_day = ex.sum(axis=1)
    # split the year at proof windows of SPLIT_DAYS+ working days
    days = list(K.index)
    split = {d for r in _runs(off) if len(r) >= SPLIT_DAYS for d in r}
    segs, cur = [], []
    for d in days:
        if d in split:
            if cur:
                segs.append(cur); cur = []
        else:
            cur.append(d)
    if cur:
        segs.append(cur)
    part = 'səhər tezdən' if side == 'morning' else 'axşam'
    out = []
    for s in segs:
        v = per_day[s]
        wasted = [d for d in s if v[d] >= MIN_KWH_DAY]
        if not wasted or v.sum() < MIN_KWH_DAY * 5:
            continue
        sl = slice(wasted[0], wasted[-1])
        kw = {h: float(K.loc[wasted, h].sub(night[wasted]).mean()) for h in hours}
        out.append(Finding(side, part, pd.Timestamp(wasted[0]), pd.Timestamp(wasted[-1]), float(v[sl].sum()),
                           wasted, hours, dict(how=how, key=key, share=float(med[key]), ref=float(ref[key]),
                                               kw=kw, occ={h: float(O.loc[wasted, h].median()) for h in hours},
                                               share_h={h: float(share.loc[wasted, h].median()) for h in hours},
                                               ref_h={h: float(ref[h]) for h in hours},
                                               ref_occ={h: float(O.loc[proof_days, h].median()) if proof_days
                                                        else float('nan') for h in hours},
                                               ex_kw={h: float(ex.loc[wasted, h].mean()) for h in hours},
                                               occ_core=float(occ_day[wasted].median()),
                                               proof=[(pd.Timestamp(r[0]), pd.Timestamp(r[-1]), len(r)) for r in proof],
                                               n=len(wasted)), v[sl]))
    # hourly series
    s = pd.Series(0.0, index=df.index)
    long = ex.stack()
    long.index.names = ['date', 'h']
    key_idx = pd.MultiIndex.from_arrays([df.date, df.h])
    s[:] = long.reindex(key_idx).fillna(0.0).values
    keep_days = {d for f in out for d in f.days}
    s[~df.date.isin(keep_days)] = 0.0
    return out, s


def _nonwork_lift(df: pd.DataFrame) -> pd.DataFrame:
    """Per non-working day: mean load in the working hours minus the night level, mean working-hour temperature."""
    nw = df[~df.work]
    if nw.empty:
        return pd.DataFrame(columns=['lift', 'T', 'dow', 'night'])
    whs = sorted(set(df.h[is_work_hour(df) & df.work.values])) or list(range(8, 18))
    K, T = _grid(nw, 'kwh'), _grid(nw, 'temp')
    hrs = [h for h in whs if h in K.columns]
    nh = [h for h in [0, 1, 2, 3, 4, 5, 20, 21, 22, 23] if h in K.columns]
    night = K[nh].mean(axis=1)
    return pd.DataFrame({'lift': K[hrs].mean(axis=1) - night, 'T': T[hrs].mean(axis=1),
                         'dow': pd.DatetimeIndex(K.index).day_of_week, 'night': night, 'nh': len(hrs)})


def weekend_block(df: pd.DataFrame) -> tuple[list[Finding], pd.Series]:
    s = pd.Series(0.0, index=df.index)
    L = _nonwork_lift(df)
    if L.empty:
        return [], s
    ev = _event_days(df)
    L = L[~L.index.isin(ev)]
    hol, wk = L[L.dow < 5], L[L.dow >= 5]
    if len(hol) < 3 or len(wk) < 8:
        return [], s
    # reference: holidays (unoccupied mode done right); lift may grow with heat, fitted as a + c*max(0, T-tc)
    best = None
    for tc in np.arange(10, 30, 1.0):
        X = np.column_stack([np.ones(len(hol)), np.maximum(0, hol['T'].values - tc)])
        b, sig = _bisquare(X, hol.lift.values, it=20)
        if b[1] < 0:
            continue
        r = hol.lift.values - X @ b
        sc = float(np.mean(np.minimum(r ** 2, (4 * sig) ** 2)))
        if best is None or sc < best[0]:
            best = (sc, tc, b, sig)
    if best is None:
        b, tc, sig = np.array([float(hol.lift.median()), 0.0]), 20.0, float(hol.lift.std())
    else:
        _, tc, b, sig = best
    cf = b[0] + b[1] * np.maximum(0, wk['T'].values - tc)
    gap = wk.lift.values - cf
    g = pd.Series(gap, index=wk.index)
    n_h = int(L.nh.iloc[0])
    se = float(np.std(gap, ddof=1) / np.sqrt(len(gap))) if len(gap) > 1 else np.inf
    if g.mean() < WEEKEND_MIN_KW or g.mean() < 4 * se:
        return [], s
    kwh_day = g.clip(lower=0) * n_h
    whs = sorted(set(df.h[is_work_hour(df) & df.work.values])) or list(range(8, 18))
    sel = df.date.isin(g.index) & df.h.isin(whs)
    s[sel] = df.date[sel].map(g.clip(lower=0)).values
    months = g.groupby(pd.DatetimeIndex(g.index).month).mean()
    f = Finding('weekend', 'qeyri-iş günü', pd.Timestamp(g.index.min()), pd.Timestamp(g.index.max()),
                float(kwh_day.sum()), list(g.index), whs,
                dict(gap_kw=float(g.mean()), wk_lift=float(wk.lift.mean()), hol_lift=float(hol.lift.mean()),
                     n_wk=len(wk), n_hol=len(hol), n_events=len(ev), months_pos=int((months > 0).sum()),
                     months=int(len(months)), hours=(whs[0], whs[-1] + 1)), kwh_day)
    return [f], s


def holiday_starts(df: pd.DataFrame) -> tuple[list[Finding], pd.Series]:
    s = pd.Series(0.0, index=df.index)
    nw = df[~df.work]
    if nw.empty:
        return [], s
    ev = _event_days(df)
    K = _grid(nw, 'kwh')
    days = [d for d in K.index if pd.Timestamp(d).day_of_week < 5 and d not in ev]
    win = [h for h in range(5, 12) if h in K.columns]
    out = []
    for d in days:
        night = K.loc[d, NIGHT_REF].mean()
        sd = max(float(K.loc[d, NIGHT_REF].std()), 2.0)
        e = K.loc[d, win] - night
        on = e > max(HOLIDAY_MIN_KW / 2, 4 * sd)
        hrs = [h for h in win if on[h]]
        if len(hrs) < 2 or e[hrs].mean() < HOLIDAY_MIN_KW:
            continue
        # contiguous block around the largest hour
        top = int(e.idxmax())
        blk = [top]
        while blk[0] - 1 in hrs:
            blk.insert(0, blk[0] - 1)
        while blk[-1] + 1 in hrs:
            blk.append(blk[-1] + 1)
        if len(blk) < 2:
            continue
        kwh = float(e[blk].sum())
        sel = (df.date == d) & df.h.isin(blk)
        s[sel] = df.h[sel].map(e).values
        part = 'qeyri-iş günü'
        out.append(Finding('holiday', part, pd.Timestamp(d), pd.Timestamp(d), kwh, [pd.Timestamp(d)], blk,
                           dict(kw=float(e[blk].mean()), night=float(night),
                                occ=float(nw[nw.date == d].occ.max())), pd.Series([kwh], index=[pd.Timestamp(d)])))
    return out, s


def _segment(y: np.ndarray, min_size: int, pen: float) -> list[tuple[int, int]]:
    """Optimal partition into constant-mean segments: squared loss + `pen` per segment (O(n^2), n = days)."""
    n = len(y)
    s1 = np.concatenate([[0.0], np.cumsum(y)])
    s2 = np.concatenate([[0.0], np.cumsum(y * y)])
    F = np.full(n + 1, np.inf)
    F[0] = -pen
    last = np.zeros(n + 1, int)
    for j in range(min_size, n + 1):
        i = np.arange(0, j - min_size + 1)
        m = j - i
        c = F[i] + (s2[j] - s2[i]) - (s1[j] - s1[i]) ** 2 / m + pen
        k = int(np.argmin(c))
        F[j], last[j] = c[k], i[k]
    segs, j = [], n
    while j > 0:
        segs.append((int(last[j]), j)); j = last[j]
    return segs[::-1]


def night_model(df: pd.DataFrame) -> pd.Series:
    """Daily mean night load (00-04) minus a robust temperature model (two heating hinges + one cooling hinge
    on a slow 'felt' temperature: building mass keeps yesterday's weather)."""
    te = 0.5 * df.temp + 0.5 * df.temp.ewm(span=168).mean()
    n = df[df.h.isin(NIGHT_MODEL)]
    D = pd.DataFrame({'k': n.kwh.values, 'Te': te[n.index].values, 'date': n.date.values}).groupby('date').mean()
    best = None
    for th in np.arange(4, 16, 1.0):
        for tc in np.arange(10, 26, 1.0):
            if tc <= th:
                continue
            X = np.column_stack([np.ones(len(D)), np.maximum(0, th - D.Te), np.maximum(0, th - 4 - D.Te),
                                 np.maximum(0, D.Te - tc)])
            b, sig = _bisquare(X, D.k.values, it=15)
            r = D.k.values - X @ b
            sc = float(np.mean(np.minimum(r ** 2, (4 * sig) ** 2)))
            if best is None or sc < best[0]:
                best = (sc, r)
    return pd.Series(best[1], index=D.index)


def base_steps(df: pd.DataFrame, day_res: pd.Series | None = None) -> tuple[list[Finding], pd.Series]:
    """Periods of raised night base load. `day_res`: mean working-hour residual per working day from the episode
    baseline; when the day is raised as much as the night the load runs around the clock ('bütün gün')."""
    s = pd.Series(0.0, index=df.index)
    if df.date.nunique() < 60:
        return [], s
    r = night_model(df)
    y = r.values
    sd = float(np.std(np.diff(y)) / np.sqrt(2))
    segs = _segment(y, STEP_MIN_DAYS, STEP_PEN * sd ** 2 * np.log(len(y)))
    means = np.array([y[i:j].mean() for i, j in segs])
    ref = 0.0                     # the robust model's centre: a normal night
    thr = max(STEP_MIN_KW, 3 * sd / np.sqrt(STEP_MIN_DAYS))
    hi = [(m - ref) >= thr for m in means]
    # one fault: raised segments next to each other. Two raised periods with a lower one between stay two rows:
    # a shorter row still overlaps a longer fault, a merged row may be too long for a short one
    groups, cur = [], None
    for k, (i, j) in enumerate(segs):
        if not hi[k]:
            continue
        gap = k - cur[-1] if cur is not None else None
        if gap == 1:
            cur.extend(range(cur[-1] + 1, k + 1))
        else:
            cur = [k]; groups.append(cur)
    L = _nonwork_lift(df)
    out = []
    night_kw = float(df[df.h.isin(NIGHT_REF)].kwh.mean())
    for g in groups:
        i, j = segs[g[0]][0], segs[g[-1]][1]
        days = list(r.index[i:j])
        if not df[df.date.isin(days)].work.any():
            continue                  # a week of public holidays is its own regime, not a fault
        kw = float(y[i:j].mean() - ref)
        day_kw = float(day_res.reindex(days).dropna().mean()) if day_res is not None else float('nan')
        # around the clock? on non-working days a night-only load lowers the day-minus-night lift by ~kw;
        # a 24 h load leaves it unchanged. Compared with non-working days within 45 days outside the period.
        d0, d1 = pd.Timestamp(days[0]), pd.Timestamp(days[-1])
        ins = L[(L.index >= d0) & (L.index <= d1)]
        near = L[((L.index >= d0 - pd.Timedelta(days=45)) & (L.index < d0)) |
                 ((L.index > d1) & (L.index <= d1 + pd.Timedelta(days=45)))]
        ev = _event_days(df)
        ins, near = ins[~ins.index.isin(ev)], near[~near.index.isin(ev)]
        lift_drop = float(near.lift.median() - ins.lift.median()) if len(ins) >= 2 and len(near) >= 2 else float('nan')
        all_day = (np.isfinite(lift_drop) and lift_drop < 0.5 * kw) or (np.isfinite(day_kw) and day_kw >= 0.5 * kw)
        part = 'bütün gün' if all_day else 'gecə'
        hrs = list(range(24)) if all_day else PART_HOURS['gecə']
        kwh = kw * len(hrs) * len(days)
        sel = df.date.isin(days) & df.h.isin(hrs)
        s[sel] = kw
        out.append(Finding('base', part, d0, d1, float(kwh), days, hrs,
                           dict(kw=kw, day_kw=day_kw, lift_drop=lift_drop, night_kw=night_kw, thr=thr,
                                n_nonwork=int(len(ins)), temp=float(df[df.date.isin(days)].temp.mean()),
                                segs=[(pd.Timestamp(r.index[segs[k][0]]), pd.Timestamp(r.index[segs[k][1] - 1]),
                                       float(means[k] - ref)) for k in g]),
                           pd.Series(kw * len(hrs), index=pd.DatetimeIndex(days))))
    return out, s


def run(df: pd.DataFrame, day_res: pd.Series | None = None) -> Audit:
    finds, total, by_kind = [], pd.Series(0.0, index=df.index), {}
    for kind, fn in (('morning', lambda: schedule(df, 'morning')), ('evening', lambda: schedule(df, 'evening')),
                     ('weekend', lambda: weekend_block(df)), ('holiday', lambda: holiday_starts(df)),
                     ('base', lambda: base_steps(df, day_res))):
        f, s = fn()
        f = [x for x in f if x.kwh >= MINOR_KWH or x.kind == 'holiday']
        finds += f
        if f:
            total = total.add(s, fill_value=0.0)
            by_kind[kind] = s
    finds.sort(key=lambda f: (f.start, f.kind))
    return Audit(finds, total, by_kind=by_kind)
