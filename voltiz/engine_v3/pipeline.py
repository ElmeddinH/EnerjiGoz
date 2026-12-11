"""End-to-end run: data -> baseline -> daily detection -> diagnosis -> alerts -> savings backtest."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import audit, baseline, data, detect, diagnose, savings

ALERT_COLUMNS = ['building', 'seg', 'start', 'alarm', 'end', 'days', 'code', 'title', 'code_initial', 'diagnosis_day',
                 'severity', 'excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp', 'zone', 'trend',
                 'day_excess_kwh', 'day_excess_pct', 'peak_hour', 'peak_ratio', 'morning_peak', 'inspection', 'message']


@dataclass
class Result:
    df: pd.DataFrame
    bl: baseline.Baseline
    daily: pd.DataFrame
    alerts: pd.DataFrame
    weekend: dict
    per_episode: pd.DataFrame
    summary: pd.DataFrame
    episodes: list | None = None   # detector episodes (used by the baseload-drift check)
    baseload: dict | None = None    # slow growth of the night base load (detect.baseload_drift)
    audit: audit.Audit | None = None  # waste repeated every day: schedules, weekend block, base-load steps
    explained: pd.DataFrame | None = None   # off-hours episodes left out: audit finding, event days or people present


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
            f"bu gün +{fmt(r.day_excess_kwh)} kVt·saat{f' (+{r.day_excess_pct:.0f}%)' if pd.notna(r.day_excess_pct) else ''}, ≈{fmt(r.day_excess_kwh * savings.TARIFF_AZN_PER_KWH)} AZN\n"
            f"Səbəb: {c['cause']}\n"
            + evidence_text(r) +
            f"Nə etməli: {c['action']}\n"
            f"Məsul: {c['owner']}\n"
            f"Gələcəkdə qarşısını almaq: {c['guard']}\n"
            f"Eskalasiya: tədbirdən {diagnose.ESCALATE_DAYS} gün sonra israf davam edərsə, xəbərdarlıq avtomatik növbəti məsula (servis) ötürülür."
            + (f"\nℹ️ İlk gün diaqnoz: «{diagnose.CATALOG[r.code_initial]['title']}»; {r.diagnosis_day:%d.%m}-də trendə görə yeniləndi."
               if r.code_initial != r.code else '')
            + inspection_text(r.get('inspection')))


def evidence_text(r) -> str:
    """What the hourly profile actually shows, for causes that claim a time-of-day pattern."""
    if r.code != 'HEATER' or r.get('peak_hour', -1) < 0:
        return ''
    if r.get('morning_peak'):
        ratio = str(round(float(r.peak_ratio), 1)).replace('.', ',')
        return (f"Müşahidə: artıq yük səhər {int(r.peak_hour):02d}:00-da ən yüksəkdir (günün digər saatlarından "
                f"{ratio} dəfə çox) — gəlib üşüyən işçilər qızdırıcı qoşur.\n")
    return (f"Müşahidə: səhər piki yoxdur (ən yüksək artıq {int(r.peak_hour):02d}:00-da) — qızdırıcı ehtimalı zəifdir, "
            f"yerində yoxlayın.\n")


def inspection_text(insp) -> str:
    """Engineer checklist appended to an alert whose cause the meter cannot name."""
    if not isinstance(insp, dict):
        return ''
    steps = '\n'.join(f'  {i}. {x}' for i, x in enumerate(insp['items'], 1))
    return (f"\n🔧 MÜHƏNDİS YOXLAMASI TƏLƏB OLUNUR ({insp['why']}).\n"
            f"Ehtimal olunan sahə: {insp['title']}\n{steps}\n"
            f"Yoxlamadan sonra nəticəni qeyd edin: səbəb tapıldı / tapılmadı.")


def baseload_text(b: dict, building: str) -> str:
    """Message for a slow rise of the night base load."""
    c = diagnose.CHECKLISTS['baseload']
    steps = '\n'.join(f'  {i}. {x}' for i, x in enumerate(c['items'], 1))
    return (f"⚠️ {building} — gecə baza yükü yavaş-yavaş artır\n"
            f"{b['start']:%d.%m.%Y} tarixindən iş günü gecələri (00–05) yük öz keçmişindən ən azı +{str(round(b['increase_kw'], 1)).replace('.', ',')} kVt yüksəkdir "
            f"(gecə yükü ≈{b['night_kw']:.0f} kVt). Bu davam edərsə: ≈{fmt(b['extra_kwh_year'])} kVt·saat/il, "
            f"≈{fmt(b['extra_kwh_year'] * savings.TARIFF_AZN_PER_KWH)} AZN.\n"
            f"🔧 MÜHƏNDİS YOXLAMASI TƏLƏB OLUNUR: {c['title']}\n{steps}")


WASTE_SHARE_MAX = 0.5      # detected waste above this share of all consumption: the data is probably wrong
WASTE_SHARE_NOTE = ('Aşkarlanan israf istehlakın yarısından çoxdur — ehtimal ki, məlumatda səhv var '
                    '(vahid, sütun və ya tarix)')


def _plausibility(df: pd.DataFrame, daily: pd.DataFrame) -> None:
    """Notes only (numbers are never changed): short data (also for a table passed in directly, not via
    data.load) and an implausibly large detected waste. `df.attrs['short']` tells the UI to hide yearly savings."""
    notes = list(df.attrs.get('notes', []))
    if 'short' not in df.attrs:
        df.attrs['short'] = bool(df.date.nunique() < data.SHORT_DAYS)
        if df.attrs['short'] and data.SHORT_NOTE not in notes:
            notes.append(data.SHORT_NOTE)
    waste = float(daily.excess.clip(lower=0)[daily.z > 2].sum())
    total = float(df.kwh.sum())
    if total > 0 and waste > WASTE_SHARE_MAX * total and WASTE_SHARE_NOTE not in notes:
        notes.append(WASTE_SHARE_NOTE)
    df.attrs['notes'] = notes


def run(path_or_df, building: str = 'A binası') -> Result:
    df = data.load(path_or_df) if isinstance(path_or_df, str) else path_or_df
    bl = baseline.fit(df)
    if bl.capped:
        names = {'WH': 'iş saatları', 'WO': 'iş günü digər saatlar', 'NW': 'qeyri-iş günləri'}
        df.attrs['notes'] = list(df.attrs.get('notes', [])) + [
            'Binanın istehlakı il ərzində kəskin dəyişib (' + ', '.join(names[r] for r in bl.capped) + '): '
            'məs. iş rejimi, bina istifadəsi və ya avadanlıq dəyişib. "Normal" günləri ayırmaq çətindir, baza modelin '
            'etibarlılığı aşağıdır. Xəbərdarlıqları ehtiyatla qiymətləndirin və modeli dəyişiklikdən sonrakı data ilə öyrədin.']
    daily = detect.daily_table(df, bl)
    _plausibility(df, daily)
    eps = detect.run_detector(daily)
    hourly = df.copy(); hourly['res'] = hourly.kwh - bl.predict(hourly)
    info, rows = {}, []
    for ep in eps:
        f = diagnose.features(ep, daily, hourly, bl)
        code = diagnose.classify(ep, f)
        insp = diagnose.inspection(ep, f, code)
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
                         day_excess_kwh=float(a.excess), day_excess_pct=float(a.excess / a.base * 100) if a.base > 0 else float('nan'),
                         peak_hour=f.get('peak_hour', -1), peak_ratio=f.get('peak_ratio', float('nan')),
                         morning_peak=f.get('morning_peak', False),
                         inspection=insp))
    day_res = hourly[hourly.work & baseline.is_work_hour(hourly)].groupby('date').res.mean()
    aud = audit.run(df, day_res)
    # an off-hours episode that the schedule audit already explains (its excess is mostly the audit's excess) or
    # that consists only of event days (people in the building on a non-working day) is not a separate fault:
    # it is left out of the alerts and of the savings, so no kWh is reported or counted twice
    why = _explained(eps, hourly, aud, rows)
    keep = [i for i, ep in enumerate(eps) if id(ep) not in why]
    explained = pd.DataFrame([dict(r, explained_by=why[id(ep)]) for ep, r in zip(eps, rows) if id(ep) in why])
    eps = [eps[i] for i in keep]
    rows = [rows[i] for i in keep]
    alerts = pd.DataFrame(rows, columns=[c for c in ALERT_COLUMNS if c != 'message'])
    alerts['message'] = alerts.apply(alert_text, axis=1) if len(alerts) else pd.Series(dtype=str)
    wk = detect.weekend_regime_gap(df, bl)
    if any(f.kind == 'weekend' for f in aud.findings):
        wk = dict(wk, daily_kwh=pd.Series(dtype=float))   # the audit measures the weekend waste directly
    per_ep, summ = savings.backtest(eps, daily, info, wk['daily_kwh'], aud)
    return Result(df, bl, daily, alerts, wk, per_ep, summ, eps, detect.baseload_drift(df, bl, eps), aud, explained)


EXPLAINED_SHARE = 0.5      # an off-hours episode is the audit's finding when less than half of its excess remains


def _explained(eps: list, hourly: pd.DataFrame, aud, rows: list) -> dict:
    """id(episode) -> 'audit' | 'event' | 'occupied' for off-hours episodes that are not a separate fault."""
    out = {}
    ev = audit._event_days(hourly)
    occ_h = audit.occupied_hours(hourly)
    off = hourly[~(hourly.work & baseline.is_work_hour(hourly))]
    # only audit kinds that the baseline does not already contain (audit.IN_BASELINE) can explain an episode
    exc = aud.overlap.reindex(off.index).fillna(0.0) if aud is not None else pd.Series(0.0, index=off.index)
    for ep, r in zip(eps, rows):
        if ep.seg != 'OFF':
            continue
        days = set(pd.Timestamp(d) for d in ep.days)
        if days and all(d in ev for d in days):
            out[id(ep)] = 'event'
            continue
        sel = off.date.isin(days) & ~(off.date.isin(ev) & ~off.work)
        if aud is not None and aud.findings:
            raw = float(off.res[sel].clip(lower=0).sum())
            left = float((off.res[sel] - exc[sel]).clip(lower=0).sum())
            if raw > 0 and left < EXPLAINED_SHARE * raw:
                out[id(ep)] = 'audit'
                continue
        # working-day excess (beyond the audit's base-load step) mostly in off-hours with people still in the
        # building (18:00-19:00); same rule as the findings table
        ws = sel & off.work
        pos = (off.res[ws] - exc[ws]).groupby(off.h[ws]).sum().clip(lower=0)
        if pos.sum() > 0 and pos[pos.index.isin(occ_h)].sum() >= audit.OCC_EXCESS_SHARE * pos.sum():
            out[id(ep)] = 'occupied'
    return out
