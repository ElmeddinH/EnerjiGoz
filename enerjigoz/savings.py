"""Backtest: what would 2025 have cost if EnerjiGöz had been running?

Episodes (all lags are counted in abnormal days of the episode, i.e. days on which the excess is visible):
the fix for the final cause takes effect `lag` days after the alarm if the first diagnosis already leads to
the right physical fix (same FAMILY). Otherwise it is the earlier of: first action + ESCALATE_DAYS of
persisting excess -> automatic escalation to the right owner, or the day the diagnosis was updated
(chiller degradation needs ~10 days of trend). Waste after that is avoided.
Recurring weekend gap: a schedule fix, credited only from the day the system could have seen it
(after WEEKEND_DETECT_DAYS non-working days of data).

Scenarios:
  konservativ  response lags doubled, 70% of the post-action waste removed, weekend fix 50%
  baza         catalogue lags, 100% removed after action, weekend fix 90%
  yüksək       baza + prevention guards stop the guarded causes from starting at all, weekend fix 100%"""
from __future__ import annotations

import pandas as pd

from .diagnose import CATALOG, ESCALATE_DAYS, FAMILY

TARIFF_AZN_PER_KWH = 0.125    # Tariff Council Decision No.19 (29.12.2024), non-household "other", incl. VAT
CO2_KG_PER_KWH = 0.63         # Ember / Our World in Data, Azerbaijan grid 2024-2025
GUARDED = {'SIMUL_HC', 'COOL_SETPOINT', 'OVERHEAT', 'OFFHOURS_RUN'}   # causes a guard prevents outright
WEEKEND_DETECT_DAYS = 8

SCENARIOS = {
    'konservativ': dict(lag_mult=2, removal=0.7, guards=False, weekend_share=0.5),
    'baza': dict(lag_mult=1, removal=1.0, guards=False, weekend_share=0.9),
    'yüksək': dict(lag_mult=1, removal=1.0, guards=True, weekend_share=1.0),
}
EP_COLUMNS = ['seg', 'start', 'end', 'alarm', 'known', 'code', 'title', 'waste_kwh'] + [f'avoided_{s}' for s in SCENARIOS]


def backtest(episodes: list, daily: pd.DataFrame, info: dict, weekend_daily: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for ep in episodes:
        i = info[id(ep)]
        code = i['code']
        known = ep.alarm_day if i['code_initial'] == code else i['diagnosis_day']
        t = daily[(daily.seg == ep.seg) & daily.date.isin(ep.days)].sort_values('date').reset_index(drop=True)
        total = float(t.excess.clip(lower=0).sum())
        rec = dict(seg=ep.seg, start=ep.start.date(), end=ep.end.date(), alarm=ep.alarm_day.date(), known=known.date(),
                   code=code, title=CATALOG[code]['title'], waste_kwh=total)
        days = list(t.date)
        code0 = i['code_initial']
        for name, sc in SCENARIOS.items():
            if sc['guards'] and code in GUARDED:
                avoided = total
            else:
                m = sc['lag_mult']
                lag = CATALOG[code]['lag_days'] * m
                a = days.index(ep.alarm_day) if ep.alarm_day in days else len(days)
                if FAMILY[code0] == FAMILY[code]:
                    # the first action already fixes the final cause
                    k = a + 1 + lag
                else:
                    # whichever comes first: (1) first action, excess persists ESCALATE_DAYS -> auto-escalation
                    # to the right owner; (2) the updated diagnosis on `known` -> right owner directly
                    k_esc = a + 1 + CATALOG[code0]['lag_days'] * m + ESCALATE_DAYS + lag
                    k_diag = (days.index(known) + 1 + lag) if known in days else len(days)
                    k = min(k_esc, k_diag)
                avoided = float(t.iloc[k:].excess.clip(lower=0).sum()) * sc['removal']
            rec[f'avoided_{name}'] = avoided
        rows.append(rec)
    per_ep = pd.DataFrame(rows, columns=EP_COLUMNS)
    wk = weekend_daily.clip(lower=0).sort_index()
    wk_after = float(wk.iloc[WEEKEND_DETECT_DAYS:].sum()) if len(wk) > WEEKEND_DETECT_DAYS else 0.0
    summ = []
    for name, sc in SCENARIOS.items():
        ep_kwh = float(per_ep[f'avoided_{name}'].sum())
        w = wk_after * sc['weekend_share']
        kwh = ep_kwh + w
        summ.append(dict(scenario=name, episodes_kwh=ep_kwh, weekend_kwh=w, total_kwh=kwh,
                         azn=kwh * TARIFF_AZN_PER_KWH, t_co2=kwh * CO2_KG_PER_KWH / 1000))
    return per_ep, pd.DataFrame(summ)
