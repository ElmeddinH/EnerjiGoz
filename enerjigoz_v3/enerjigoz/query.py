"""Facts for the AI assistant: small, JSON-serialisable answers computed from a pipeline Result.

This module is the ONLY source of numbers the assistant may quote. Every figure is computed with the same
formulas as the interface (app.py), so the assistant and the screens never disagree:
  year / month / day waste   = daily.excess clipped at 0, only on (date, segment) rows with z > 2
  episode excess             = alerts.excess_kwh (sum of the episode's daily excess)
  savings                    = r.summary (backtest scenarios), per episode r.per_episode
Dates go out as 'YYYY-MM-DD'; kWh and AZN are rounded to 1 decimal. Bad input never raises: the function
returns {'error': '<plain Azerbaijani message>'}."""
from __future__ import annotations

import datetime as _dt
import functools
import math
import re

import numpy as np
import pandas as pd

from . import baseline, diagnose, pipeline, savings

MINOR = 'məlumat'                    # severity of small signals (hidden by default in the interface)
SEG_NAME = {'WH': 'iş saatları', 'OFF': 'iş vaxtından kənar'}
WEEKDAYS = ['Bazar ertəsi', 'Çərşənbə axşamı', 'Çərşənbə', 'Cümə axşamı', 'Cümə', 'Şənbə', 'Bazar']
MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'İyun', 'İyul', 'Avqust', 'Sentyabr', 'Oktyabr', 'Noyabr', 'Dekabr']
_MONTH_KEYS = ['yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avqust', 'sentyabr', 'oktyabr', 'noyabr', 'dekabr']
SCENARIO_NAMES = {'konservativ': 'ehtiyatlı hesab', 'baza': 'əsas hesab', 'yüksək': 'qoruyucularla birgə'}

ERR_INTERNAL = 'Sorğunu emal etmək mümkün olmadı. Zəhmət olmasa, sualı başqa cür verin.'
ERR_DATE = ('Tarix tanınmadı: «{}». Tarixi bu formalardan birində yazın: 2025-01-16, 16.01.2025 və ya 16.01.')


class _BadInput(Exception):
    """Raised inside this module for invalid user input; turned into {'error': msg} by @_api."""


# ---------------------------------------------------------------- helpers
def _clean(x):
    """Recursively convert to plain JSON types (numpy/pandas scalars, timestamps, NaN -> None)."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [_clean(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if not math.isfinite(float(x)) else float(x)
    if isinstance(x, (pd.Timestamp, _dt.datetime, _dt.date)):
        return None if pd.isna(x) else f'{pd.Timestamp(x):%Y-%m-%d}'
    if x is None or isinstance(x, str):
        return x
    try:
        if pd.isna(x):
            return None
    except (TypeError, ValueError):
        pass
    return str(x)


def _api(f):
    """Never raise: bad input -> {'error': msg}; anything unexpected -> generic error. Output is JSON-clean."""
    @functools.wraps(f)
    def wrapper(*a, **kw):
        try:
            return _clean(f(*a, **kw))
        except _BadInput as e:
            return {'error': str(e)}
        except Exception:                       # noqa: BLE001 — the assistant must always get an answer
            return {'error': ERR_INTERNAL}
    return wrapper


def _r1(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, 1) if math.isfinite(x) else None


def _r(x, n):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, n) if math.isfinite(x) else None


def _dmy(d) -> str:
    return f'{pd.Timestamp(d):%d.%m.%Y}'


def _period(r):
    d = r.df.date
    return pd.Timestamp(d.min()).normalize(), pd.Timestamp(d.max()).normalize()


def _data_year(r) -> int:
    """Year assumed for dates written without a year (the year with most data)."""
    y = r.df.date.dt.year
    return int(y.mode().iloc[0]) if len(y) else _dt.date.today().year


def _norm_text(s: str) -> str:
    s = s.replace('İ', 'i').replace('I', 'ı').lower().replace('̇', '')
    return re.sub(r'\s+', ' ', s).strip()


def _month_from_word(w: str) -> int | None:
    w = _norm_text(w)
    for i, k in enumerate(_MONTH_KEYS):
        if w.startswith(k):
            return i + 1
    return None


def _parse_date(value, r) -> pd.Timestamp:
    """'YYYY-MM-DD', 'DD.MM.YYYY', 'DD.MM' (data year), 'DD/MM/YYYY', '16 yanvar [2025]', date objects."""
    if isinstance(value, (pd.Timestamp, _dt.datetime, _dt.date)):
        return pd.Timestamp(value).normalize()
    if value is None or (isinstance(value, str) and not value.strip()):
        raise _BadInput('Tarix göstərilməyib. Tarixi bu formalardan birində yazın: 2025-01-16, 16.01.2025 və ya 16.01.')
    if not isinstance(value, str):
        raise _BadInput(ERR_DATE.format(value))
    s = _norm_text(value)
    s = re.sub(r'(?<=\d)-?(?:ci|cı|cu|cü)\b', '', s)                    # '16-cı yanvar'
    s = re.sub(r'(?<=\d{4})\s*il\w*$', '', s).strip()                     # '2025 il', '2025-ci ildə'
    y = m = d = None
    if mt := re.fullmatch(r'(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:[t ].*)?', s):
        y, m, d = (int(g) for g in mt.groups())
    elif mt := re.fullmatch(r'(\d{1,2})[-./](\d{1,2})(?:[-./](\d{2}|\d{4}))?\.?', s):
        d, m = int(mt.group(1)), int(mt.group(2))
        y = int(mt.group(3)) if mt.group(3) else _data_year(r)
        if y < 100:
            y += 2000
    elif mt := re.fullmatch(r'(\d{1,2})\s*([^\d\s]+)(?:\s*(\d{4}))?', s):
        d, m = int(mt.group(1)), _month_from_word(mt.group(2))
        y = int(mt.group(3)) if mt.group(3) else _data_year(r)
    if m is None or d is None:
        raise _BadInput(ERR_DATE.format(value))
    try:
        return pd.Timestamp(year=y, month=m, day=d)
    except (ValueError, OverflowError):
        raise _BadInput(f'Belə tarix yoxdur: «{value}».') from None


def _check_in_period(r, d: pd.Timestamp):
    p0, p1 = _period(r)
    if d < p0 or d > p1:
        raise _BadInput(f'{_dmy(d)} tarixi üçün məlumat yoxdur. Məlumat {_dmy(p0)} – {_dmy(p1)} dövrünü əhatə edir.')


def _to_bool(v) -> bool:
    if isinstance(v, str):
        return _norm_text(v) in ('true', '1', 'yes', 'bəli', 'hə', 'he', 'beli')
    return bool(v) if v is not None else False


def _ep_id(a) -> str:
    return f'{pd.Timestamp(a.start):%Y-%m-%d}-{a.seg}'


def _alerts(r) -> pd.DataFrame:
    a = r.alerts.copy()
    for c in ('start', 'alarm', 'end', 'diagnosis_day'):
        if c in a.columns:
            a[c] = pd.to_datetime(a[c])
    return a.sort_values(['start', 'seg']).reset_index(drop=True)


def _ep_row(a) -> dict:
    """Public fields of one alert row (an episode)."""
    c = diagnose.CATALOG.get(a.code, diagnose.CATALOG['UNKNOWN'])
    return {
        'id': _ep_id(a), 'start': a.start, 'end': a.end, 'alarm': a.alarm, 'days': int(a.days),
        'part': SEG_NAME.get(a.seg, a.seg), 'severity': a.severity,
        'excess_kwh': _r1(a.excess_kwh), 'excess_azn': _r1(a.excess_azn), 'temp': _r1(a.temp),
        'cause_code': a.code, 'cause_title': c['title'], 'cause': c['cause'], 'action': c['action'],
        'owner': c['owner'], 'guard': c['guard'],
        'evidence': pipeline.evidence_text(a).strip(),
        'needs_inspection': isinstance(a.get('inspection'), dict),
    }


def _month_arg(r, month) -> tuple[int, int]:
    """int 1-12 (data year), 'YYYY-MM', 'MM.YYYY', '4', 'aprel [2025]' -> (year, month)."""
    if isinstance(month, bool):
        raise _BadInput('Ay tanınmadı. Ayı 1–12 rəqəmi, «2025-04» və ya «aprel» kimi yazın.')
    y, m = _data_year(r), None
    if isinstance(month, (int, np.integer)) or (isinstance(month, (float, np.floating)) and float(month).is_integer()):
        m = int(month)
    elif isinstance(month, str) and month.strip():
        s = _norm_text(month)
        if mt := re.fullmatch(r'(\d{4})[-./](\d{1,2})', s):
            y, m = int(mt.group(1)), int(mt.group(2))
        elif mt := re.fullmatch(r'(\d{1,2})[-./](\d{4})', s):
            m, y = int(mt.group(1)), int(mt.group(2))
        elif re.fullmatch(r'\d{1,2}', s):
            m = int(s)
        elif mt := re.fullmatch(r'([^\d\s]+)(?:\s*ay[ıi]?\w*)?(?:\s*(\d{4}))?', s):
            m = _month_from_word(mt.group(1))
            if mt.group(2):
                y = int(mt.group(2))
        elif mt := re.fullmatch(r'(\d{4})\s*([^\d\s]+)', s):
            y, m = int(mt.group(1)), _month_from_word(mt.group(2))
        else:                                   # a full date ('2025-04-15', '15.04.2025'): take its month
            try:
                d = _parse_date(month, r)
                y, m = d.year, d.month
            except _BadInput:
                pass
    if m is None or not 1 <= m <= 12:
        raise _BadInput(f'Ay tanınmadı: «{month}». Ayı 1–12 rəqəmi, «2025-04» və ya «aprel» kimi yazın.')
    return y, m


AUDIT_NAMES = {'morning': 'HVAC səhər insanlardan tez işə düşür', 'evening': 'HVAC axşam insanlar gedəndən sonra işləyir',
               'weekend': 'həftə sonu iş saatlarında HVAC/işıqlandırma bloku', 'holiday': 'bayram günü BMS səhər işə düşüb',
               'base': 'baza yükü pillə ilə artıb (sönməyən avadanlıq)'}


def _audit_facts(r) -> dict:
    """Schedule-audit findings (audit.py): waste repeated every day, which the episode detector does not flag."""
    a = getattr(r, 'audit', None)
    if a is None or not a.findings:
        return {'total_kwh': 0.0, 'total_azn': 0.0, 'findings': []}
    return {'total_kwh': _r1(a.total_kwh), 'total_azn': _r1(a.total_kwh * savings.TARIFF_AZN_PER_KWH),
            'findings': [{'kind': f.kind, 'name': AUDIT_NAMES.get(f.kind, f.kind), 'part_of_day': f.part,
                          'start': f'{f.start:%Y-%m-%d}', 'end': f'{f.end:%Y-%m-%d}', 'days': len(f.days),
                          'kwh': _r1(f.kwh)} for f in a.findings]}


# ---------------------------------------------------------------- public functions
@_api
def summary(r, building: str = 'A binası') -> dict:
    """Whole-period overview: consumption, waste, alerts, recurring weekend gap, savings scenarios."""
    d = r.daily
    p0, p1 = _period(r)
    waste = float(d.excess.clip(lower=0)[d.z > 2].sum())
    a = r.alerts
    major = int((a.severity != MINOR).sum())
    w = r.weekend
    simple = w.get('nw_night_kw', float('nan')) - w.get('wd_night_kw', float('nan'))
    s = r.summary.set_index('scenario')
    bload = r.baseload or {}
    return {
        'building': building or 'A binası',
        'period_start': p0, 'period_end': p1, 'days': int(r.df.date.nunique()),
        'total_kwh': _r1(r.df.kwh.sum()), 'normal_kwh': _r1(d.base.sum()),
        'year_waste_kwh': _r1(waste), 'year_waste_azn': _r1(waste * savings.TARIFF_AZN_PER_KWH),
        'alerts_total': int(len(a)), 'alerts_major': major, 'alerts_minor': int(len(a)) - major,
        'weekend': {'gap_kw': _r1(w.get('gap_kw')), 'simple_gap_kw': _r1(simple),
                    'nw_night_kw': _r1(w.get('nw_night_kw')), 'wd_night_kw': _r1(w.get('wd_night_kw')),
                    'excess_kwh_year': _r1(w.get('excess_kwh_year')), 'excess_azn_year':
                        _r1((w.get('excess_kwh_year') or 0.0) * savings.TARIFF_AZN_PER_KWH),
                    'months_positive': int(w.get('months_positive', 0)), 'months': int(w.get('months', 0))},
        'savings': {k: {'kwh': _r1(v.total_kwh), 'azn': _r1(v.azn), 't_co2': _r1(v.t_co2)} for k, v in s.iterrows()},
        'schedule_audit': _audit_facts(r),
        'baseload_drift': {'detected': bool(bload.get('detected', False)), 'start': bload.get('start'),
                           'increase_kw': _r1(bload.get('increase_kw')), 'night_kw': _r1(bload.get('night_kw'))},
        'notes': list(r.df.attrs.get('notes', [])),
        'tariff_azn_per_kwh': savings.TARIFF_AZN_PER_KWH, 'co2_kg_per_kwh': savings.CO2_KG_PER_KWH,
    }


@_api
def episodes(r, start=None, end=None, include_minor=False) -> list[dict]:
    """Episodes overlapping [start, end] (either bound may be None), sorted by start."""
    s = _parse_date(start, r) if start not in (None, '') else None
    e = _parse_date(end, r) if end not in (None, '') else None
    if s is not None and e is not None and s > e:
        s, e = e, s
    a = _alerts(r)
    if not _to_bool(include_minor):
        a = a[a.severity != MINOR]
    if s is not None:
        a = a[a.end >= s]
    if e is not None:
        a = a[a.start <= e]
    return [_ep_row(x) for _, x in a.iterrows()]


def _find_episode(r, episode_id):
    a = _alerts(r)
    if a.empty:
        raise _BadInput('Bu məlumatda heç bir israf epizodu aşkarlanmayıb.')
    ids = [_ep_id(x) for _, x in a.iterrows()]
    known = ', '.join(i for i, sev in zip(ids, a.severity) if sev != MINOR) or ', '.join(ids)
    not_found = _BadInput(f'«{episode_id}» epizodu tapılmadı. Əsas epizodlar: {known}.')
    if episode_id is None or (isinstance(episode_id, str) and not episode_id.strip()):
        raise not_found
    raw = str(episode_id).strip()
    if raw in ids:
        return a.iloc[ids.index(raw)]
    seg = None
    if mt := re.fullmatch(r'(.*?)[\s_-]*(wh|off)', raw, flags=re.IGNORECASE):
        raw, seg = mt.group(1), mt.group(2).upper()
    try:
        d = _parse_date(raw, r)
    except _BadInput:
        raise not_found from None
    cand = a if seg is None else a[a.seg == seg]
    hit = cand[cand.start == d]
    if hit.empty:
        hit = cand[(cand.start <= d) & (cand.end >= d)]
    if hit.empty:
        raise not_found
    hit = hit.assign(_minor=hit.severity == MINOR).sort_values(['_minor', 'start'])   # major first
    return hit.iloc[0]


@_api
def episode(r, episode_id) -> dict:
    """One episode by id 'YYYY-MM-DD-WH' (also a start date or any date inside it): full details + operator message."""
    a = _find_episode(r, episode_id)
    out = _ep_row(a)
    out['message'] = pipeline.alert_text(a)
    out['diagnosis_updated'] = ''
    if a.code_initial != a.code and a.code_initial in diagnose.CATALOG:
        out['diagnosis_updated'] = (f"İlk gün diaqnoz «{diagnose.CATALOG[a.code_initial]['title']}» idi; "
                                    f"{_dmy(a.diagnosis_day)} tarixində trendə görə «{out['cause_title']}» kimi yeniləndi.")
    out['alarm_day_excess_kwh'] = _r1(a.day_excess_kwh)
    out['alarm_day_excess_pct'] = _r(a.day_excess_pct, 0)
    insp = a.get('inspection')
    if isinstance(insp, dict):
        out['inspection'] = {'area': insp.get('title'), 'why': insp.get('why'), 'items': list(insp.get('items', []))}
    pe = r.per_episode
    m = pe[(pe.seg == a.seg) & (pd.to_datetime(pe.start) == a.start)]
    if len(m):
        row = m.iloc[0]
        out['avoided_kwh'] = {k: _r1(row[f'avoided_{k}']) for k in savings.SCENARIOS if f'avoided_{k}' in row}
    return out


@_api
def day(r, date) -> dict:
    """One calendar day: actual vs normal consumption, both parts of the day, episodes, top excess hours."""
    d = _parse_date(date, r)
    _check_in_period(r, d)
    t = r.daily[r.daily.date == d]
    h = r.df[r.df.date == d]
    if t.empty or h.empty:
        raise _BadInput(f'{_dmy(d)} tarixi üçün sayğac məlumatı yoxdur.')
    actual, normal, excess = float(t.kwh.sum()), float(t.base.sum()), float(t.excess.sum())
    waste = float(t.excess.clip(lower=0)[t.z > 2].sum())
    segs = {row.seg: {'name': SEG_NAME.get(row.seg, row.seg), 'actual_kwh': _r1(row.kwh), 'normal_kwh': _r1(row.base),
                      'excess_kwh': _r1(row.excess), 'z': _r(row.z, 1)} for _, row in t.iterrows()}
    res = pd.Series(h.kwh.values - r.bl.predict(h), index=h.h.values)
    top = res[res > 0].sort_values(ascending=False).head(3)
    a = _alerts(r)
    a = a[(a.start <= d) & (a.end >= d)]
    # was this very day one of the episode's abnormal days (or just inside its date span, e.g. a weekend)?
    ab = {(e.seg, pd.Timestamp(e.start)): {pd.Timestamp(x) for x in e.days} for e in (r.episodes or [])}
    return {
        'date': d, 'weekday': WEEKDAYS[d.weekday()], 'working_day': bool(h.work.iloc[0]),
        'temp_mean': _r1(h.temp.mean()), 'people_max': _r(h.occ.max(), 0),
        'actual_kwh': _r1(actual), 'normal_kwh': _r1(normal), 'excess_kwh': _r1(excess),
        'excess_pct': _r1(excess / normal * 100) if normal > 0 else None,
        'waste_kwh': _r1(waste),
        'segments': segs,
        'episode_ids': [_ep_id(x) for _, x in a.iterrows()],
        'episodes': [{'id': _ep_id(x), 'severity': x.severity, 'cause_title': x.title,
                      'abnormal_this_day': d in ab.get((x.seg, x.start), set())} for _, x in a.iterrows()],
        'top_hours': [{'hour': int(k), 'excess_kwh': _r1(v)} for k, v in top.items()],
    }


@_api
def month(r, month) -> dict:
    """One month: actual vs normal, waste (z > 2 rule, same as the yearly figure), episodes, weekend gap."""
    y, m = _month_arg(r, month)
    t = r.daily[(r.daily.date.dt.year == y) & (r.daily.date.dt.month == m)]
    h = r.df[(r.df.date.dt.year == y) & (r.df.date.dt.month == m)]
    if t.empty or h.empty:
        p0, p1 = _period(r)
        raise _BadInput(f'{MONTHS[m - 1]} {y} üçün məlumat yoxdur. Məlumat {_dmy(p0)} – {_dmy(p1)} dövrünü əhatə edir.')
    m0 = pd.Timestamp(year=y, month=m, day=1)
    m1 = m0 + pd.offsets.MonthEnd(0)
    a = _alerts(r)
    a = a[(a.start <= m1) & (a.end >= m0)]
    major, minor = a[a.severity != MINOR], a[a.severity == MINOR]
    waste = float(t.excess.clip(lower=0)[t.z > 2].sum())
    gap = (r.weekend.get('by_month_kw') or {}).get(m) if y == _data_year(r) else None
    return {
        'month': f'{y:04d}-{m:02d}', 'month_name': f'{MONTHS[m - 1]} {y}', 'days': int(h.date.nunique()),
        'actual_kwh': _r1(t.kwh.sum()), 'normal_kwh': _r1(t.base.sum()),
        'waste_kwh': _r1(waste), 'waste_azn': _r1(waste * savings.TARIFF_AZN_PER_KWH),
        'temp_mean': _r1(h.temp.mean()),
        'episodes': [{'id': _ep_id(x), 'cause_title': x.title, 'severity': x.severity, 'start': x.start, 'end': x.end,
                      'excess_kwh': _r1(x.excess_kwh)} for _, x in major.iterrows()],
        'minor_episode_ids': [_ep_id(x) for _, x in minor.iterrows()],
        'weekend_gap_kw': _r1(gap),
    }


@_api
def top_episodes(r, n=3) -> list[dict]:
    """The n largest episodes by excess kWh (major only)."""
    try:
        n = int(float(n)) if n not in (None, '') else 3
    except (TypeError, ValueError):
        raise _BadInput(f'Say tanınmadı: «{n}». 1 ilə 20 arasında rəqəm yazın.') from None
    n = min(max(n, 1), 20)
    a = _alerts(r)
    a = a[a.severity != MINOR].sort_values('excess_kwh', ascending=False).head(n)
    return [_ep_row(x) for _, x in a.iterrows()]


@_api
def savings_info(r) -> dict:
    """Backtest: what EnerjiGöz would have saved, per scenario and per episode (base scenario)."""
    s = r.summary.set_index('scenario')
    pe = r.per_episode.copy()
    big = pe[pe.waste_kwh >= 250]
    rest = pe[pe.waste_kwh < 250]
    return {
        'scenarios': {k: {'name': SCENARIO_NAMES.get(k, k), 'kwh': _r1(v.total_kwh), 'azn': _r1(v.azn),
                          't_co2': _r1(v.t_co2), 'episodes_kwh': _r1(v.episodes_kwh), 'weekend_kwh': _r1(v.weekend_kwh),
                          'schedule_kwh': _r1(v.get('schedule_kwh', 0.0))}
                      for k, v in s.iterrows()},
        'per_episode_baza': [{'id': f'{pd.Timestamp(x.start):%Y-%m-%d}-{x.seg}', 'cause_title': x.title,
                              'waste_kwh': _r1(x.waste_kwh), 'avoided_kwh': _r1(x.avoided_baza),
                              'diagnosis_known': x.known} for _, x in big.iterrows()],
        'small_episodes_avoided_kwh_baza': _r1(rest.avoided_baza.sum()),
        'tariff_azn_per_kwh': savings.TARIFF_AZN_PER_KWH, 'co2_kg_per_kwh': savings.CO2_KG_PER_KWH,
        'assumptions': (
            f'Sual: EnerjiGöz ilin əvvəlindən işləsəydi, nə qədər israfın qarşısı alınardı? Hər epizodda tədbir '
            f'xəbərdarlıq günündən sonra səbəbə uyğun reaksiya müddəti keçəndə tətbiq olunur, ondan sonrakı israf '
            f'qarşısı alınmış sayılır. Tarif {str(savings.TARIFF_AZN_PER_KWH).replace(".", ",")} AZN/kVt·saat '
            f'(Tarif Şurası, 29.12.2024, №19, qeyri-məişət «digər»); CO₂ '
            f'{str(savings.CO2_KG_PER_KWH).replace(".", ",")} kq/kVt·saat (Ember, Azərbaycan şəbəkəsi). '
            'Ssenarilər: konservativ — reaksiya 2 dəfə gec, effekt 70%, həftə sonu israfının 50%-i; baza — kataloqdakı '
            'reaksiya müddətləri, həftə sonu 90%; yüksək — üstəlik qoruyucular (mövsüm interloku, setpoint kilidi, '
            'təqvim sinxronizasiyası) səbəbin özünün qarşısını alır, həftə sonu 100%.'),
    }


@_api
def model_info(r) -> dict:
    """Baseline model per regime: accuracy (ASHRAE Guideline 14) and physical coefficients."""
    wh = baseline.work_hours(r.df)
    names = {'WH': f'İş günü, {wh[0]:02d}:00–{wh[-1] + 1:02d}:00' if wh else 'İş günü, iş saatları',
             'WO': 'İş günü, digər saatlar', 'NW': 'Qeyri-iş günü'}
    reg = baseline.regime_of(r.df)
    capped = set(getattr(r.bl, 'capped', []) or [])
    out = {}
    for k, mdl in r.bl.models.items():
        met = r.bl.metrics.get(k, {})
        c = mdl.coef
        cv, nm = met.get('cvrmse_pct', float('nan')), met.get('nmbe_pct', float('nan'))
        out[k] = {'name': names.get(k, k), 'cvrmse_pct': _r(cv, 1), 'nmbe_pct': _r(nm, 2),
                  'ashrae_ok': bool(cv <= 30 and abs(nm) <= 10),
                  'Th': _r(c['Th'], 1), 'Tc': _r(c['Tc'], 1), 'heat': _r(c['heat'], 2), 'cool': _r(c['cool'], 2),
                  'occ': _r(c['occ'], 3), 'excluded': len(r.bl.excluded.get(k, ())),
                  'days': int(r.df[reg == k].date.nunique()), 'capped': k in capped}
    return out


@_api
def causes() -> list[dict]:
    """Waste-cause catalogue (without UNKNOWN)."""
    return [{'code': k, 'title': v['title'], 'cause': v['cause'], 'action': v['action'], 'owner': v['owner'],
             'guard': v['guard'], 'lag_days': v['lag_days']} for k, v in diagnose.CATALOG.items() if k != 'UNKNOWN']


# ---------------------------------------------------------------- Gemini function declarations
_DATE_HINT = "Date as 'YYYY-MM-DD' (preferred), 'DD.MM.YYYY' or 'DD.MM' (data year is assumed)."
TOOLS = [
    {'name': 'get_summary',
     'description': ('Overview of the whole data period for the building (ümumi vəziyyət, illik israf, xəbərdarlıqlar, '
                     'həftə sonu israfı, qənaət). Returns total and normal kWh, year waste kWh/AZN, number of alerts '
                     '(major/minor), recurring weekend gap (gap_kw = model gap, simple_gap_kw = raw night difference), '
                     'savings scenarios, tariff and CO2 factor.')},
    {'name': 'list_episodes',
     'description': ('List waste episodes (israf epizodları) overlapping a date range, sorted by start. Each has id, '
                     'start, end, alarm day, days (abnormal days), part of day, severity (kritik/yüksək/orta; '
                     '"məlumat" = minor), excess_kwh, excess_azn, temp, probable cause, action, owner, guard. '
                     'Omit both dates for the whole period.'),
     'parameters': {'type': 'object', 'properties': {
         'start': {'type': 'string', 'description': 'Range start. ' + _DATE_HINT},
         'end': {'type': 'string', 'description': 'Range end. ' + _DATE_HINT},
         'include_minor': {'type': 'boolean', 'description': 'Also include minor signals (severity "məlumat"). Default false.'}}}},
    {'name': 'get_episode',
     'description': ('Full details of one episode (bir epizodun ətraflı izahı) incl. the operator message, evidence, '
                     'diagnosis update, engineer checklist and avoided kWh per scenario. Id format '
                     "'YYYY-MM-DD-WH' or 'YYYY-MM-DD-OFF' (start date + part); a date inside the episode also works."),
     'parameters': {'type': 'object', 'properties': {
         'episode_id': {'type': 'string', 'description': "Episode id, e.g. '2025-01-16-WH', or a date."}},
         'required': ['episode_id']}},
    {'name': 'get_day',
     'description': ('One calendar day (bir gün): weekday, working day or not, mean temperature, actual vs normal kWh, '
                     'excess kWh and %, waste_kwh (counted waste, z > 2 rule), working hours vs other hours, episodes '
                     'whose date span covers the day (abnormal_this_day = the excess was visible on this very day) and '
                     'the 3 hours with the largest excess.'),
     'parameters': {'type': 'object', 'properties': {
         'date': {'type': 'string', 'description': _DATE_HINT}}, 'required': ['date']}},
    {'name': 'get_month',
     'description': ('One month (bir ay): actual vs normal kWh, waste kWh/AZN (same rule as the yearly figure), mean '
                     'temperature, major episodes, minor episode ids and the weekend night gap in kW.'),
     'parameters': {'type': 'object', 'properties': {
         'month': {'type': 'string', 'description': "Month number 1-12, 'YYYY-MM' or Azerbaijani month name (e.g. 'aprel')."}},
         'required': ['month']}},
    {'name': 'get_top_episodes',
     'description': 'The largest waste episodes by excess kWh, major only (ən böyük israf epizodları).',
     'parameters': {'type': 'object', 'properties': {
         'n': {'type': 'integer', 'description': 'How many episodes (1-20). Default 3.'}}}},
    {'name': 'get_savings',
     'description': ('Savings backtest (qənaət): kWh, AZN and t CO2 per scenario (konservativ/baza/yüksək), avoided kWh '
                     'per episode in the base scenario, and the assumptions in Azerbaijani.')},
    {'name': 'get_model_info',
     'description': ('Baseline ("normal" consumption) model per regime (model necə işləyir, nə qədər dəqiqdir): '
                     'CV(RMSE) and NMBE with the ASHRAE Guideline 14 check (<=30% / +-10%), heating/cooling balance '
                     'points Th/Tc in °C, kW per °C, kW per person, number of days excluded as abnormal.')},
    {'name': 'list_causes',
     'description': ('Catalogue of waste causes the system recognises (israf səbəbləri kataloqu): title, cause, action, '
                     'owner, prevention guard, response time in working days.')},
]


def _args(args) -> dict:
    return dict(args) if isinstance(args, dict) else {}


_DISPATCH = {
    'get_summary': lambda r, a, b: summary(r, b),
    'list_episodes': lambda r, a, b: _wrap_list(episodes(r, a.get('start'), a.get('end'), a.get('include_minor', False)), 'episodes'),
    'get_episode': lambda r, a, b: episode(r, a.get('episode_id', a.get('id'))),
    'get_day': lambda r, a, b: day(r, a.get('date')),
    'get_month': lambda r, a, b: month(r, a.get('month')),
    'get_top_episodes': lambda r, a, b: _wrap_list(top_episodes(r, a.get('n', 3)), 'episodes'),
    'get_savings': lambda r, a, b: savings_info(r),
    'get_model_info': lambda r, a, b: model_info(r),
    'list_causes': lambda r, a, b: _wrap_list(causes(), 'causes'),
}


def _wrap_list(x, key: str) -> dict:
    """Gemini functionResponse.response must be an object: wrap lists, pass error dicts through."""
    if isinstance(x, dict):
        return x
    return {'count': len(x), key: x}


def call(r, name: str, args: dict | None = None, building: str = 'A binası') -> dict:
    """Run tool `name` with `args` (from a Gemini functionCall). Always returns a JSON-serialisable dict."""
    f = _DISPATCH.get(name)
    if f is None:
        return {'error': f'«{name}» adlı alət yoxdur. Mövcud alətlər: {", ".join(_DISPATCH)}.'}
    try:
        return _clean(f(r, _args(args), building or 'A binası'))
    except Exception:                           # noqa: BLE001
        return {'error': ERR_INTERNAL}
