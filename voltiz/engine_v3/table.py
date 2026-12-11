"""Findings table in the official hackathon format (task section 4): at most 25 rows, one row per waste finding.

Columns: №, Başlanğıc tarixi, Son tarix, Günün hissəsi, Artıq istehlak kVt·saat, Ehtimal olunan səbəb, Sübut (qısa).

Rows:
  * every finding of the schedule audit (audit.py: early start / late stop of HVAC, weekend block, holiday starts,
    base-load steps); their kWh is taken out of the episode residuals, so no kWh is counted twice;
  * every detected episode that is not a minor signal ("məlumat") and is not explained by the audit;
  * the recurring non-working-day waste (r.weekend) when its gap is above 0.5 kW, over the whole data period
    (only when the audit did not measure the weekend waste itself).
More than 25 rows: audit findings first, then the episodes with the strongest evidence (row z = summed excess /
its standard error), so a small but certain fault is not pushed out by a large uncertain one. A row that lies inside an
already listed row of the same part of the day counts with half its z: the jury scores duplicate rows as one finding.
Part of the day ("Günün hissəsi") uses only the official values:
  gecə 23:00–04:59, səhər tezdən 05:00–07:59, iş saatları 08:00–17:59, axşam 18:00–22:59, bütün gün, qeyri-iş günü.
  Working-hour episodes are "iş saatları". For off-hours episodes the hourly excess over the episode days decides:
  mostly non-working days -> "qeyri-iş günü"; excess present in >= 18 of 24 hours -> "bütün gün"; otherwise the
  official time bucket that holds most of the positive excess.
One fault that the detector splits into several episodes (e.g. separated only by a weekend) is shown as one row:
rows of the same segment and part that are at most MERGE_GAP_DAYS apart are merged and their kWh summed. A
working-hour episode whose excess continues at night is merged into an overlapping "bütün gün" row."""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import pipeline
from .audit import OCC_EXCESS_SHARE, occupied_hours   # same rule as pipeline._explained
from .diagnose import CATALOG, CHECKLISTS, severity

COLUMNS = ['№', 'Başlanğıc tarixi', 'Son tarix', 'Günün hissəsi', 'Artıq istehlak, kVt·saat',
           'Ehtimal olunan səbəb', 'Sübut (qısa)']
PARTS = ('gecə', 'səhər tezdən', 'iş saatları', 'axşam', 'bütün gün', 'qeyri-iş günü')
BUCKETS = {'gecə': [23, 0, 1, 2, 3, 4], 'səhər tezdən': [5, 6, 7], 'iş saatları': list(range(8, 18)),
           'axşam': list(range(18, 23))}
LABEL = {'gecə': 'Gecə (23:00–05:00)', 'səhər tezdən': 'Səhər tezdən (05:00–08:00)',
         'iş saatları': 'İş saatlarında', 'axşam': 'Axşam (18:00–23:00)', 'bütün gün': 'Gün boyu (24 saat)',
         'qeyri-iş günü': 'Qeyri-iş günlərində'}
OFF_CAUSE = {'gecə': 'gecə avadanlıq sönmür',
             'səhər tezdən': 'avadanlıq iş saatından çox əvvəl işə düşür',
             'axşam': 'avadanlıq iş saatından sonra sönmür',
             'iş saatları': 'qeyri-iş günü gündüz avadanlıq işləyir',
             'qeyri-iş günü': 'qeyri-iş günlərində bina gecə rejiminə keçmir'}
WEEKEND_MIN_KW = 0.5      # recurring non-working-day gap shown only above this
ALL_DAY_HOURS = 18        # excess carried by at least this many of 24 hours -> "bütün gün"
CARRY_SHARE = 0.3         # an hour "carries" excess when its mean excess is >= 30% of the largest hour's
NONWORK_SHARE = 0.8       # >= 80% of the positive excess on non-working days -> "qeyri-iş günü"
MERGE_GAP_DAYS = 3        # Friday -> Monday
FLAT_SHARE = 0.6          # working-hour episode whose night excess is >= 60% of its day excess is a 24 h load
MINOR_KWH = 250           # below this a merged row is still a minor signal (diagnose.severity 'məlumat')
DUP_WEIGHT = 0.5          # row-limit ranking: weight of a row overlapping an already kept row of the same part
AUDIT_SHARE = 0.5         # an off-hours episode whose excess is mostly (> 50%) an audit finding is that finding


def _f(x: float, nd: int = 1) -> str:
    """Azerbaijani number: space thousands separator, decimal comma."""
    s = f'{x:,.{nd}f}'.replace(',', ' ').replace('.', ',')
    return s


def _kw(x: float) -> str:
    return _f(x, 0) if abs(x) >= 10 else _f(x, 1)


class _Ctx:
    """Hourly residuals and the daily table, computed once."""

    def __init__(self, r):
        h = r.df[['date', 'h', 'kwh', 'temp', 'work', 'wh']].copy()
        h['pred'] = r.bl.predict(r.df)
        aud = getattr(r, 'audit', None)
        # waste that an audit row already reports and that the residual also contains is taken out, so no kWh is
        # counted twice (schedule and weekend waste is part of the baseline: the residual is on top of it)
        h['aud'] = aud.overlap.reindex(h.index).fillna(0.0).values if aud is not None else 0.0
        h['res0'] = h.kwh - h.pred
        h['res'] = h.res0 - h.aud
        if aud is not None and aud.findings:
            # days with an event (people on a non-working day) are legitimate load, not waste
            from .audit import _event_days
            ev = _event_days(r.df)
            h.loc[h.date.isin(ev) & ~h.work, 'res'] = 0.0
        self.audited = aud is not None and bool(aud.findings)
        h['seg'] = np.where(h.work & h.wh, 'WH', 'OFF')
        self.h = h
        self.occupied = occupied_hours(r.df)
        self.daily = r.daily

    def hours(self, days, seg: str | None, part: str) -> pd.DataFrame:
        s = self.h[self.h.date.isin(days)]
        if part == 'bütün gün':
            return s
        if part == 'qeyri-iş günü':
            return s[~s.work]
        if seg is not None:
            s = s[s.seg == seg]
        if part in BUCKETS and seg == 'OFF':
            s = s[s.h.isin(BUCKETS[part])]
        return s

    def off_part(self, days) -> str:
        s = self.h[self.h.date.isin(days)]
        off = s[s.seg == 'OFF']
        pos = off.res.clip(lower=0)
        if pos.sum() > 0 and pos[~off.work].sum() >= NONWORK_SHARE * pos.sum():
            return 'qeyri-iş günü'
        prof = s.groupby('h').res.mean()
        mx = float(prof.max()) if len(prof) else 0.0
        if mx > 0 and int((prof >= CARRY_SHARE * mx).sum()) >= ALL_DAY_HOURS:
            return 'bütün gün'
        by_h = off.groupby('h').res.sum().clip(lower=0)
        tot = {p: float(by_h.reindex(hrs).fillna(0).sum()) for p, hrs in BUCKETS.items()}
        return max(tot, key=tot.get) if max(tot.values()) > 0 else 'gecə'

    def adjacent(self, end, start) -> bool:
        """Two episodes are one fault when at most MERGE_GAP_DAYS apart or only non-working days lie between them."""
        if (start - end).days <= MERGE_GAP_DAYS:
            return True
        between = self.h[(self.h.date > end) & (self.h.date < start)]
        return bool(len(between)) and not between.work.any()

    def carried_kwh(self, days, col: str = 'res') -> float:
        """Off-hours row: excess in the hours that carry the fault (mean excess >= CARRY_SHARE of the largest
        hour's), so noise and model bias in the other off-hours do not dilute a 3-hour fault."""
        s = self.h[self.h.date.isin(days) & (self.h.seg == 'OFF')]
        prof = s.groupby('h')[col].mean()
        if not len(prof) or prof.max() <= 0:
            return float(s[col].sum())
        hrs = prof.index[prof >= CARRY_SHARE * prof.max()]
        return float(s[s.h.isin(hrs)][col].sum())

    def occupied_share(self, days) -> float:
        """Share of an off-hours episode's positive working-day excess that falls in occupied off-hours."""
        s = self.h[self.h.date.isin(days) & (self.h.seg == 'OFF') & self.h.work]
        pos = s.groupby('h').res.sum().clip(lower=0)
        return float(pos[pos.index.isin(self.occupied)].sum() / pos.sum()) if pos.sum() > 0 else 0.0

    def strength(self, days, seg: str | None) -> float:
        """Evidence of a whole row: summed daily excess / its standard error (segment None = both segments)."""
        d = self.daily[self.daily.date.isin(days)]
        if seg is not None:
            d = d[d.seg == seg]
        v = float(d['var'].sum()) if 'var' in d else 0.0
        return float(d.excess.sum() / np.sqrt(v)) if v > 0 else 0.0

    def audit_kwh(self, days, seg: str) -> float:
        s = self.h[self.h.date.isin(days) & (self.h.seg == seg)]
        return float(s.aud.sum())

    def flat_ratio(self, days) -> float:
        """Working-hour episode: mean night/off-hour excess relative to the working-hour excess (diagnose.flat24)."""
        s = self.h[self.h.date.isin(days)]
        wh, off = s[s.seg == 'WH'].res.mean(), s[s.seg == 'OFF'].res.mean()
        return float(off / wh) if wh > 0 else 0.0

    def evidence(self, days, seg: str | None, part: str) -> str:
        s = self.hours(days, seg, part)
        kw = float(s.res.mean()) if len(s) else 0.0
        pct = float(s.res.sum() / s.pred.sum() * 100) if len(s) and s.pred.sum() > 0 else float('nan')
        d = self.daily[self.daily.date.isin(days)]
        if seg is not None and part != 'bütün gün':
            d = d[d.seg == seg]
        if part == 'qeyri-iş günü':
            d = d[~d.work.astype(bool)]
        txt = f'{LABEL[part]} orta {"+" if kw >= 0 else ""}{_kw(kw)} kVt'
        if np.isfinite(pct):
            txt += f' (normadan {"+" if pct >= 0 else ""}{pct:.0f}%)'
        n = len(set(pd.to_datetime(list(days))))
        txt += f', {n} gün'
        if len(d):
            z0, z1 = int(round(d.z.min())), int(round(d.z.max()))
            txt += f', gündəlik z {z0}' + (f'–{z1}' if z1 != z0 else '')
        if len(s):
            txt += f', orta {_f(float(s.temp.mean()))} °C'
        return txt + '; eyni temperaturda normal günlərlə müqayisə'


def _cause(row: dict) -> str:
    if row['part'] == 'bütün gün':
        return CHECKLISTS['baseload']['title'] + ': avadanlıq sönmür və ya elektrik sızması — mühəndis yoxlaması'
    title = CATALOG[row['code']]['title']
    if row['seg'] == 'OFF' and row['part'] in OFF_CAUSE:
        return f'{title}: {OFF_CAUSE[row["part"]]}'
    if row['code'] == 'HEATER' and row.get('alert') is not None:
        ev = pipeline.evidence_text(row['alert']).strip()
        if ev:
            ev = ev.removeprefix('Müşahidə: ')
            return f'{title}. {ev[:1].upper()}{ev[1:]}'
    return title


def _rows(r, ctx: _Ctx) -> list[dict]:
    rows = []
    for _, a in r.alerts.iterrows():
        days = [pd.Timestamp(d) for d in next((ep.days for ep in (r.episodes or [])
                                               if ep.seg == a.seg and ep.start == a.start), [])]
        if not days:   # episodes not kept on the result: use the daily table between start and end
            d = r.daily[(r.daily.seg == a.seg) & r.daily.date.between(a.start, a.end) & (r.daily.z >= 1.5)]
            days = list(d.date)
        part = 'iş saatları' if a.seg == 'WH' else ctx.off_part(days)
        rows.append(dict(seg=a.seg, part=part, start=pd.Timestamp(a.start), end=pd.Timestamp(a.end),
                         kwh=float(a.excess_kwh), code=a.code, days=days, major=a.severity != 'məlumat',
                         alert=a, members=1))
    return rows


def _merge(rows: list[dict], ctx: _Ctx) -> list[dict]:
    # 1) one fault split into several episodes (same segment and part, only a weekend/short gap between them)
    out: list[dict] = []
    for row in sorted(rows, key=lambda x: (x['seg'], x['part'], x['start'])):
        prev = out[-1] if out else None
        if prev and prev['seg'] == row['seg'] and prev['part'] == row['part'] and ctx.adjacent(prev['end'], row['start']):
            big = row if row['kwh'] > prev['kwh'] else prev
            prev.update(end=max(prev['end'], row['end']), kwh=prev['kwh'] + row['kwh'], code=big['code'],
                        alert=big['alert'], days=sorted(set(prev['days']) | set(row['days'])),
                        major=prev['major'] or row['major'], members=prev['members'] + row['members'])
        else:
            out.append(dict(row))
    # 2) a 24-hour load: the working-hour episode of the same days belongs to the "bütün gün" row
    for full in [x for x in out if x['part'] == 'bütün gün']:
        for wh in [x for x in out if x['seg'] == 'WH' and x['start'] <= full['end'] and full['start'] <= x['end']]:
            if ctx.flat_ratio(wh['days']) >= FLAT_SHARE:
                full.update(start=min(full['start'], wh['start']), end=max(full['end'], wh['end']),
                            kwh=full['kwh'] + wh['kwh'], days=sorted(set(full['days']) | set(wh['days'])),
                            major=full['major'] or wh['major'], members=full['members'] + wh['members'])
                out.remove(wh)
    return [x for x in out if x['major'] or (x['members'] > 1 and severity(x['kwh']) != 'məlumat')]


def _hh(hours) -> str:
    return f'{min(hours):02d}:00–{(max(hours) + 1) % 24:02d}:00'


def _dm(d) -> str:
    return f'{pd.Timestamp(d):%d.%m}'


AUDIT_CAUSE = {
    'morning': 'HVAC (ventilyasiya, isitmə/soyutma) iş günü insanlar gəlməmiş işə düşür: BMS iş cədvəli çox tez başlayır',
    'evening': 'HVAC iş günü bitdikdən sonra da işləyir: BMS iş cədvəli insanlar getdikdən sonra bitir',
    'weekend': 'Şənbə və bazar günləri HVAC/işıqlandırma cədvəli iş saatlarında işə düşür, binada isə adam yoxdur',
    'holiday': 'Bayram günü BMS iş günü kimi səhər işə düşüb: bayram təqvimi BMS-ə yazılmayıb',
    'base': {'bütün gün': 'Gecə-gündüz sönməyən əlavə yük (nasos, kompressor, qızdırıcı və ya unudulmuş avadanlıq): '
                          'baza yükü pillə ilə artıb, sonra əvvəlki səviyyəyə qayıdıb',
             'gecə': 'Gecə sönməyən əlavə yük (işıqlandırma və ya avadanlıq): gecə baza yükü pillə ilə artıb, '
                     'sonra əvvəlki səviyyəyə qayıdıb'},
}


def audit_row(f) -> dict:
    """Table row for a schedule-audit finding (audit.Finding): cause and short evidence with the numbers."""
    i = f.info
    if f.kind in ('morning', 'evening'):
        hrs = f.hours
        sh = '/'.join(f'{i["share_h"][h] * 100:.0f}' for h in hrs)
        occ = ', '.join(f'{h:02d}:00-da ≈{i["occ"][h]:.0f}' for h in hrs)
        ex = '/'.join(f'+{_kw(i["ex_kw"][h])}' for h in hrs)
        if i['how'] == 'proof':
            pr = ' və '.join(f'{_dm(a)}–{_dm(b)}' for a, b, _ in i['proof'])
            rf = '/'.join(f'{max(i["ref_h"][h], 0) * 100:.0f}' for h in hrs)
            ref = f'{pr} həftələrində eyni saatlarda cəmi {rf}% idi, iş saatları normal keçib'
        else:
            ref = 'yük binadakı insan sayına uyğun olmalı idi'
        ev = (f'{_hh(hrs)} yük gündüz yükünün {sh}%-i ({occ} nəfər, gündüz ≈{i["occ_core"]:.0f}); {ref}; '
              f'artıq {ex} kVt, {i["n"]} iş günü')
        cause = AUDIT_CAUSE[f.kind]
    elif f.kind == 'weekend':
        h0, h1 = i['hours']
        ev = (f'Şənbə/bazar {h0:02d}:00–{h1:02d}:00 yük gecədən +{_f(i["wk_lift"])} kVt, iş gününə düşən bayramlarda '
              f'(eyni boş bina) {"+" if i["hol_lift"] >= 0 else ""}{_f(i["hol_lift"])} kVt: fərq +{_f(i["gap_kw"])} kVt, '
              f'{i["months"]} ayın {i["months_pos"]}-də; {i["n_wk"]} gün (adamlı tədbir günləri çıxılıb)')
        cause = AUDIT_CAUSE['weekend']
    elif f.kind == 'holiday':
        ev = (f'{_hh(f.hours)} yük gecə səviyyəsindən +{_kw(i["kw"])} kVt (gecə {_kw(i["night"])} kVt), binada ən çox '
              f'{i["occ"]:.0f} nəfər; başqa bayramlarda bu saatlarda yük gecə səviyyəsində qalır')
        cause = AUDIT_CAUSE['holiday']
    else:
        extra = (f'qeyri-iş günlərində gündüz də eyni artıq var' if f.part == 'bütün gün' and np.isfinite(i['lift_drop'])
                 and i['lift_drop'] < 0.5 * i['kw'] else
                 f'iş saatlarında da +{_kw(i["day_kw"])} kVt' if f.part == 'bütün gün' else 'gündüz artıq yoxdur')
        ev = (f'00:00–05:00 yük temperatura görə normadan +{_f(i["kw"])} kVt (normal gecə ≈{i["night_kw"]:.0f} kVt), '
              f'{len(f.days)} gün, əvvəl və sonra normal; {extra}; orta {_f(i["temp"])} °C')
        cause = AUDIT_CAUSE['base'][f.part]
    return {'start': f.start, 'end': f.end, 'part': f.part, 'kwh': int(round(f.kwh)), 'cause': cause,
            'evidence': ev, 'audit': True, 'kind': f.kind, 'days': list(f.days),
            'hours': list(range(*i['hours'])) if f.kind == 'weekend' else list(f.hours)}


def findings_table(r, max_rows: int = 25) -> pd.DataFrame:
    """The official findings table for result `r` (pipeline.run), at most `max_rows` rows (largest kWh kept),
    sorted by start date."""
    out = _final_rows(r, max_rows)
    t = pd.DataFrame({
        COLUMNS[0]: range(1, len(out) + 1),
        COLUMNS[1]: [x['start'].strftime('%Y-%m-%d') for x in out],
        COLUMNS[2]: [x['end'].strftime('%Y-%m-%d') for x in out],
        COLUMNS[3]: [x['part'] for x in out],
        COLUMNS[4]: [x['kwh'] for x in out],
        COLUMNS[5]: [x['cause'] for x in out],
        COLUMNS[6]: [x['evidence'] for x in out],
    }, columns=COLUMNS)
    return t


# --- rows for other apps (VoltIz dashboard): the same rows as findings_table, with code, hours and confidence ----------
# VoltIz fault codes (voltiz/forensics.py FAULT_CATALOG) for our catalog codes and audit kinds
VOLTIZ_CODE = {'HEATER': 'HEATER', 'SIMUL_HC': 'SIMUL_HC', 'CHILLER_DEGRADE': 'CHILLER_DEGRADE',
               'COOL_SETPOINT': 'COOL_SETPOINT', 'OVERHEAT': 'OVERHEAT', 'UNKNOWN': 'UNEXPLAINED'}
VOLTIZ_PART_CODE = {'gecə': 'NIGHT_SCHED', 'səhər tezdən': 'EARLY_START', 'axşam': 'NIGHT_SCHED',
                    'iş saatları': 'WEEKEND', 'qeyri-iş günü': 'WEEKEND', 'bütün gün': 'CONSTANT'}
VOLTIZ_AUDIT_CODE = {'morning': 'EARLY_START', 'evening': 'NIGHT_SCHED', 'weekend': 'WEEKEND', 'holiday': 'WEEKEND'}


def _voltiz_code(x: dict) -> str:
    if x['audit']:
        if x['kind'] == 'base':
            return 'CONSTANT' if x['part'] == 'bütün gün' else 'NIGHT_SCHED'
        return VOLTIZ_AUDIT_CODE[x['kind']]
    if x['part'] in ('qeyri-iş günü', 'bütün gün'):
        return VOLTIZ_PART_CODE[x['part']]
    if x.get('seg') == 'OFF':
        return VOLTIZ_PART_CODE[x['part']]
    return VOLTIZ_CODE.get(x.get('code'), 'UNEXPLAINED')


def voltiz_rows(r, max_rows: int = 25) -> list[dict]:
    """findings_table as a list of dicts in the VoltIz engine row format (voltiz/engine.py eg_rows): code, start, end,
    alarm, part, hours, wd_in, nw_in, kwh, mean_kw, cause, evidence, confidence. Same rows, order, dates, part and kWh
    as findings_table — only the extra fields are added, nothing is recomputed."""
    res = []
    for x in _final_rows(r, max_rows):
        part = x['part']
        if x.get('hours'):
            hours = sorted(int(h) for h in x['hours'])
        elif part in BUCKETS:
            hours = list(BUCKETS[part])
        else:
            hours = list(range(24))
        nonwork_day = part == 'qeyri-iş günü' or (x.get('seg') == 'OFF' and part == 'iş saatları')
        wd_in = part == 'bütün gün' or not nonwork_day      # working days in the row
        nw_in = part == 'bütün gün' or nonwork_day          # non-working days in the row
        n_days = max(len(x.get('days') or []), 1)
        z = x.get('z', float('inf'))
        conf = 'yüksək' if x['audit'] or z >= 4 else 'orta' if z >= 2.5 else 'aşağı'
        alarm = x.get('alarm')
        res.append({'code': _voltiz_code(x), 'start': pd.Timestamp(x['start']), 'end': pd.Timestamp(x['end']),
                    'alarm': pd.Timestamp(alarm) if alarm is not None else pd.Timestamp(x['start']),
                    'part': part, 'hours': hours, 'wd_in': bool(wd_in), 'nw_in': bool(nw_in),
                    'kwh': float(x['kwh']), 'mean_kw': float(x['kwh']) / (n_days * len(hours)),
                    'cause': x['cause'], 'evidence': x['evidence'], 'confidence': conf})
    return res


def _final_rows(r, max_rows: int = 25) -> list[dict]:
    """The rows of findings_table (dicts with start, end, part, kwh, cause, evidence and engine details)."""
    ctx = _Ctx(r)
    rows = _merge(_rows(r, ctx), ctx)
    aud = getattr(r, 'audit', None)
    out = []
    for x in rows:
        seg = None if x['part'] == 'bütün gün' else x['seg']
        if x['seg'] == 'WH':
            kwh = x['kwh'] - ctx.audit_kwh(x['days'], 'WH')
        elif x['part'] == 'bütün gün':
            kwh = x['kwh'] - ctx.audit_kwh(x['days'], 'WH') - ctx.audit_kwh(x['days'], 'OFF')
        else:
            kwh = ctx.carried_kwh(x['days'])
            if ctx.audited and kwh < AUDIT_SHARE * ctx.carried_kwh(x['days'], 'res0'):
                # (pipeline already left out off-hours episodes explained by the audit; this catches merged rows)
                continue      # mostly a base-load step / holiday start that has its own audit row
            if x['part'] != 'qeyri-iş günü' and ctx.occupied_share(x['days']) >= OCC_EXCESS_SHARE:
                continue      # (pipeline already left these out; this catches merged rows) people in the building
        if kwh < MINOR_KWH:
            continue          # too small
        out.append({'start': x['start'], 'end': x['end'], 'part': x['part'], 'kwh': int(round(kwh)),
                    'cause': _cause(x), 'evidence': ctx.evidence(x['days'], seg, x['part']), 'audit': False,
                    'z': ctx.strength(x['days'], seg), 'code': x['code'], 'seg': x['seg'], 'days': list(x['days']),
                    'alarm': getattr(x.get('alert'), 'alarm', None)})
    if aud is not None:
        out += [audit_row(f) for f in aud.findings]
    w = r.weekend or {}
    has_wk = aud is not None and any(f.kind == 'weekend' for f in aud.findings)
    if not has_wk and w.get('days') and w.get('gap_kw', 0) > WEEKEND_MIN_KW:
        out.append({'start': pd.Timestamp(r.df.date.min()), 'end': pd.Timestamp(r.df.date.max()),
                    'part': 'qeyri-iş günü', 'kwh': int(round(w['excess_kwh_year'])),
                    'cause': f'{CATALOG["OFFHOURS_RUN"]["title"]}: {OFF_CAUSE["qeyri-iş günü"]} (hər həftə təkrarlanır)',
                    'evidence': (f'Qeyri-iş günlərində gecə (00:00–05:00) orta {_f(w["nw_night_kw"])} kVt, iş günü '
                                 f'gecəsində {_f(w["wd_night_kw"])} kVt; eyni temperatur və insan sayında modelə görə '
                                 f'fərq +{_f(w["gap_kw"])} kVt, {w["months"]} ayın {w["months_positive"]}-də müsbət, '
                                 f'{w["days"]} qeyri-iş günü'), 'audit': False, 'z': float('inf'), 'kind': 'weekend',
                    'hours': list(range(24))})
    if len(out) > max_rows:
        out = _limit(out, max_rows)
    out.sort(key=lambda x: (x['start'], x['end']))
    return out


def _limit(out: list[dict], max_rows: int) -> list[dict]:
    """Keep `max_rows` rows: schedule-audit findings first (each one is proven by the building's own clean weeks),
    then greedily the episode with the strongest evidence; a row overlapping a kept row of the same part of the day
    counts with DUP_WEIGHT of its z (likely the same fault). kWh only breaks ties."""
    keep = sorted([x for x in out if x['audit']], key=lambda x: -x['kwh'])[:max_rows]
    rest = [x for x in out if not x['audit']]

    def score(x):
        dup = any(k['part'] == x['part'] and k['start'] <= x['end'] and x['start'] <= k['end'] for k in keep)
        return x.get('z', 0.0) * (DUP_WEIGHT if dup else 1.0), x['kwh']

    while len(keep) < max_rows and rest:
        best = max(rest, key=score)
        keep.append(best)
        rest.remove(best)
    return keep


def export(r, path: str, max_rows: int = 25) -> pd.DataFrame:
    """Write the findings table to .xlsx (openpyxl) or .csv (UTF-8 with BOM, opens correctly in Excel)."""
    t = findings_table(r, max_rows)
    ext = os.path.splitext(str(path))[1].lower()
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    if ext == '.csv':
        t.to_csv(path, index=False, encoding='utf-8-sig')
    elif ext == '.xlsx':
        with pd.ExcelWriter(path, engine='openpyxl') as xw:
            t.to_excel(xw, index=False, sheet_name='Tapıntılar')
            ws = xw.sheets['Tapıntılar']
            from openpyxl.styles import Alignment, Font
            for col, width in zip('ABCDEFG', (5, 14, 12, 15, 14, 60, 90)):
                ws.column_dimensions[col].width = width
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.alignment = Alignment(wrap_text=True, vertical='top')
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical='top')
            ws.freeze_panes = 'A2'
    else:
        raise ValueError('Cədvəl yalnız .xlsx və ya .csv faylına yazıla bilər')
    return t
