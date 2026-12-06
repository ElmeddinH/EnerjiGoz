"""End-to-end run: data -> baseline -> daily detection -> diagnosis -> alerts -> savings backtest."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import baseline, data, detect, diagnose, savings

ALERT_COLUMNS = ['building', 'seg', 'start', 'alarm', 'end', 'days', 'code', 'title', 'code_initial', 'diagnosis_day',
                 'severity', 'excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp', 'zone', 'trend',
                 'day_excess_kwh', 'day_excess_pct', 'message']


@dataclass
class Result:
    df: pd.DataFrame
    bl: baseline.Baseline
    daily: pd.DataFrame
    alerts: pd.DataFrame
    weekend: dict
    per_episode: pd.DataFrame
    summary: pd.DataFrame


def fmt(x: float) -> str:
    """1234567 -> '1 234 567' (Azerbaijani thousands separator)."""
    return f'{x:,.0f}'.replace(',', ' ')


def alert_text(r, as_of=None) -> str:
    """Operator message. `as_of`: show what was known that day (initial diagnosis before the trend confirmed it)."""
    if as_of is not None and as_of < r.diagnosis_day and r.code_initial != r.code:
        r = r.copy(); r['code'] = r['code_initial']
    c = diagnose.CATALOG[r.code]
    return (f"⚠️ {r.building} — {c['title']}\n"
            f"Tarix: {r.alarm:%d.%m.%Y} ({'iş saatları' if r.seg == 'WH' else 'iş vaxtından kənar'}); "
            f"bu gün +{fmt(r.day_excess_kwh)} kVt·saat (+{r.day_excess_pct:.0f}%), ≈{fmt(r.day_excess_kwh * savings.TARIFF_AZN_PER_KWH)} AZN\n"
            f"Səbəb: {c['cause']}\n"
            f"Nə etməli: {c['action']}\n"
            f"Məsul: {c['owner']}\n"
            f"Gələcəkdə qarşısını almaq: {c['guard']}\n"
            f"Eskalasiya: tədbirdən {diagnose.ESCALATE_DAYS} gün sonra israf davam edərsə, xəbərdarlıq avtomatik növbəti məsula (servis) ötürülür."
            + (f"\nℹ️ İlk gün diaqnoz: «{diagnose.CATALOG[r.code_initial]['title']}»; {r.diagnosis_day:%d.%m}-də trendə görə yeniləndi."
               if r.code_initial != r.code else ''))


def run(path_or_df, building: str = 'A binası') -> Result:
    df = data.load(path_or_df) if isinstance(path_or_df, str) else path_or_df
    bl = baseline.fit(df)
    daily = detect.daily_table(df, bl)
    eps = detect.run_detector(daily)
    hourly = df.copy(); hourly['res'] = hourly.kwh - bl.predict(hourly)
    info, rows = {}, []
    for ep in eps:
        f = diagnose.features(ep, daily, hourly, bl)
        code = diagnose.classify(ep, f)
        # what the live system could say on the alarm evening (only days up to the alarm are known),
        # and the first day on which the final diagnosis becomes available
        k0 = ep.days.index(ep.alarm_day) + 1
        code0, updated = None, ep.alarm_day
        for k in range(k0, len(ep.days) + 1):
            part = detect.Episode(ep.seg, ep.start, ep.alarm_day, ep.days[k - 1], ep.days[:k])
            c = diagnose.classify(part, diagnose.features(part, daily, hourly, bl))
            code0 = code0 or c
            if c == code:
                updated = ep.days[k - 1]
                break
        info[id(ep)] = dict(code=code, code_initial=code0, diagnosis_day=updated)
        a = daily[(daily.seg == ep.seg) & (daily.date == ep.alarm_day)].iloc[0]
        rows.append(dict(building=building, seg=ep.seg, start=ep.start, alarm=ep.alarm_day, end=ep.end,
                         days=len(ep.days), code=code, title=diagnose.CATALOG[code]['title'],
                         code_initial=code0, diagnosis_day=updated,
                         severity=diagnose.severity(f['excess_kwh']), excess_kwh=f['excess_kwh'],
                         excess_azn=f['excess_kwh'] * savings.TARIFF_AZN_PER_KWH, mean_excess_kw=f['mean_excess_kw'],
                         temp=f['temp'], zone=f['zone'], trend=f['trend'],
                         day_excess_kwh=float(a.excess), day_excess_pct=float(a.excess / a.base * 100)))
    alerts = pd.DataFrame(rows, columns=[c for c in ALERT_COLUMNS if c != 'message'])
    alerts['message'] = alerts.apply(alert_text, axis=1) if len(alerts) else pd.Series(dtype=str)
    wk = detect.weekend_regime_gap(df, bl)
    per_ep, summ = savings.backtest(eps, daily, info, wk['daily_kwh'])
    return Result(df, bl, daily, alerts, wk, per_ep, summ)
