"""Reading building data into one standard table, whatever shape the file comes in.

Output columns: ts, date, h, kwh, temp, occ, work (bool, working day), wh (bool, working hour: from the file's
'İş / qeyri-iş saatı' column when present, else 08:00-18:00). `df.attrs['notes']` lists every assumption the reader had
to make (shown to the user, never silent).

Accepted input (.xlsx / .csv):
  * the hackathon file (title rows above the header, Azerbaijani headers), or any file whose column names can be
    recognised in Azerbaijani / English / short form (date, hour|h, kwh, temp, occ, daytype|work, timestamp);
  * header row anywhere in the first 40 rows; any sheet of a workbook;
  * CSV with , ; tab or | separators, UTF-8 / Windows-1254 / Windows-1251 encodings;
  * numbers with decimal comma ("47,81"), thousands separators, non-breaking spaces;
  * dates YYYY-MM-DD, DD.MM.YYYY, Excel dates; hours "08:00", "8", "08:00-08:59", Excel times; or one timestamp column;
  * sub-hourly readings (15/30 min) are summed to hours; hour-ending 1..24 labelling is shifted to 0..23;
  * no day-type column: Monday-Friday are working days, and weekdays with almost nobody in the building
    (turnstile count) are treated as holidays;
  * missing occupancy column: the model runs without it; missing values are bridged, incomplete days dropped."""
from __future__ import annotations

import csv
import datetime as _dt
import io
import re

import numpy as np
import pandas as pd

_TR = str.maketrans({'ə': 'e', 'Ə': 'e', 'ı': 'i', 'İ': 'i', 'I': 'i', 'ö': 'o', 'Ö': 'o', 'ü': 'u', 'Ü': 'u',
                     'ş': 's', 'Ş': 's', 'ç': 'c', 'Ç': 'c', 'ğ': 'g', 'Ğ': 'g', '_': ' '})
MIN_DAYS = 14          # fewer complete days than this: no meaningful baseline
FULL_DAY_HOURS = 22    # a day with fewer hourly readings is incomplete and is dropped
EXPECTED = ('Tarix (YYYY-MM-DD və ya DD.MM.YYYY), Saat (08:00), Elektrik enerjisi sərfiyyatı (kVt·saat), '
            'Xarici temperatur (°C); istəyə bağlı: işçi sayı, iş/qeyri-iş günü')


def _norm(x) -> str:
    return re.sub(r'\s+', ' ', str(x).strip().translate(_TR).lower())


def _canon(header) -> str | None:
    """Map a column header to date / ts / hour / kwh / temp / occ / daytype / hourtype / note."""
    n = _norm(header)
    if not n or n.startswith('unnamed'):
        return None
    if ('saat' in n or 'hour' in n) and ('qeyri' in n or 'non' in n or 'working' in n or n.startswith('is /')):
        return 'hourtype'
    if 'qeyri' in n or n.replace(' ', '') in ('daytype', 'workday', 'work', 'working', 'isgunu', 'weekday') or 'day type' in n:
        return 'daytype'
    if any(k in n for k in ('kvt', 'kwh', 'elektrik', 'enerji', 'energy', 'istehlak', 'serfiyyat', 'consumption',
                            'electric', 'usage', 'load', 'power')):
        return 'kwh'
    if any(k in n for k in ('temp', 'hava', 'weather')):
        return 'temp'
    if any(k in n for k in ('isci', 'istifadeci', 'insan', 'nefer', 'sayi', 'occ', 'people', 'person', 'turniket',
                            'turnstile', 'headcount')):
        return 'occ'
    if n in ('timestamp', 'datetime', 'date time', 'vaxt', 'zaman', 'time', 'ts') or ('tarix' in n and ('saat' in n or 'vaxt' in n)):
        return 'ts'
    if 'tarix' in n or n in ('date', 'day', 'gun'):
        return 'date'
    if n in ('saat', 'hour', 'h', 'hr', 'hours') or n.startswith('saat'):
        return 'hour'
    if 'qeyd' in n or n in ('note', 'notes', 'comment'):
        return 'note'
    return None


# ---------------------------------------------------------------- reading raw tables
def _read_text(path: str) -> str:
    with open(path, "rb") as fh:
        blob = fh.read()
    for enc in ('utf-8-sig', 'cp1254', 'cp1251', 'latin-1'):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError('Faylın kodlaşdırması oxunmadı')


def _csv_table(path: str) -> pd.DataFrame:
    text = _read_text(path)
    lines = [ln for ln in text.splitlines()[:60] if ln.strip()]
    best, best_med = ',', -1.0
    for d in (';', '\t', '|', ','):                       # ties go to the earlier (rarer) delimiter
        med = float(np.median([ln.count(d) for ln in lines])) if lines else 0
        if med > best_med:
            best, best_med = d, med
    rows = list(csv.reader(io.StringIO(text), delimiter=best))
    width = max((len(r) for r in rows), default=0)
    return pd.DataFrame([r + [''] * (width - len(r)) for r in rows], dtype=object)


def _tables(path: str) -> list[pd.DataFrame]:
    if str(path).lower().endswith('.csv'):
        return [_csv_table(path)]
    sheets = pd.read_excel(path, header=None, sheet_name=None, dtype=object)
    return list(sheets.values())


def _find_header(raw: pd.DataFrame) -> tuple[int, dict]:
    """First row (within 40) that names a date/time, energy and temperature column -> (row, {col index: name})."""
    for i in range(min(40, len(raw))):
        m: dict[int, str] = {}
        for j, v in enumerate(raw.iloc[i]):
            c = _canon(v) if isinstance(v, str) else None
            if c and c not in m.values():
                m[j] = c
        have = set(m.values())
        if 'kwh' in have and 'temp' in have and ('date' in have or 'ts' in have):
            return i, m
    raise ValueError('Başlıq sətri tapılmadı. Faylda bu sütunlar olmalıdır: ' + EXPECTED)


# ---------------------------------------------------------------- parsers
def _num(s: pd.Series) -> pd.Series:
    """Numbers from Excel floats or text: '1 234,5', '47,81', '1,234.5', '−3' ..."""
    def one(x):
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return np.nan
        if isinstance(x, (int, float, np.number)) and not isinstance(x, bool):
            return float(x)
        t = str(x).strip().replace(' ', '').replace(' ', '').replace('−', '-')
        return t if t else np.nan
    v = s.map(one)
    txt = v.map(lambda x: isinstance(x, str))
    if txt.any():
        t = v[txt].astype(str)
        both = t.str.contains(',') & t.str.contains(r'\.')
        only_comma = t.str.contains(',') & ~t.str.contains(r'\.')
        thousands = only_comma & t.str.fullmatch(r'-?\d{1,3}(,\d{3})+')
        if thousands.any() and not (only_comma & ~thousands).any():
            t = t.where(~thousands, t.str.replace(',', '', regex=False))     # a column of 1,234 style integers
        else:
            last_comma = t.str.rfind(',') > t.str.rfind('.')
            t = t.where(~(both & ~last_comma), t.str.replace(',', '', regex=False))       # 1,234.5
            t = t.where(~(both & last_comma), t.str.replace('.', '', regex=False))        # 1.234,5
            t = t.str.replace(',', '.', regex=False)
        v = v.astype(object)
        v[txt] = t
    return pd.to_numeric(v, errors='coerce')


def _datetimes(s: pd.Series) -> pd.Series:
    def one(x):
        if isinstance(x, (_dt.datetime, pd.Timestamp, np.datetime64)):
            return pd.Timestamp(x)
        if isinstance(x, (int, float, np.number)) and not isinstance(x, bool) and 20000 < float(x) < 80000:
            return pd.Timestamp('1899-12-30') + pd.to_timedelta(float(x), unit='D')    # Excel serial date
        return str(x).strip() if x is not None and not (isinstance(x, float) and np.isnan(x)) else None
    v = s.map(one)
    txt = v.map(lambda x: isinstance(x, str))
    out = pd.Series(pd.NaT, index=s.index, dtype='datetime64[ns]')
    if (~txt).any():
        out[~txt] = pd.to_datetime(v[~txt].dropna(), errors='coerce')
    if txt.any():
        t = v[txt]
        dayfirst = t.str.match(r'^\d{1,2}[./-]\d{1,2}[./-]\d{4}').mean() > 0.5
        out[txt] = pd.to_datetime(t, dayfirst=bool(dayfirst), format='mixed', errors='coerce')
    return out


def _hours(s: pd.Series) -> pd.Series:
    nums = pd.to_numeric(s, errors='coerce')
    if nums.notna().mean() > 0.9 and nums.max() <= 1.0 and (nums.dropna() % 1 != 0).any():
        return (nums * 24).round()                                           # Excel time as a day fraction

    def one(x):
        if isinstance(x, _dt.time):
            return x.hour
        if isinstance(x, (_dt.timedelta, pd.Timedelta)):
            return int(x.total_seconds() // 3600)
        if isinstance(x, (_dt.datetime, pd.Timestamp)):
            return x.hour
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return np.nan
        if isinstance(x, (int, float, np.number)):
            return int(x)
        t = str(x).strip()
        if ':' in t:
            m = re.search(r'(\d{1,2})\s*$', t.split(':')[0])
        else:
            m = re.match(r'(\d{1,2})', t)
        return int(m.group(1)) if m else np.nan
    return s.map(one).astype(float)


def _work_label(v) -> float:
    """True/False for a day-type cell, NaN when it cannot be told."""
    if isinstance(v, (bool, np.bool_)):
        return float(v)
    if isinstance(v, (int, float, np.number)) and not (isinstance(v, float) and np.isnan(v)):
        return float(v != 0)
    n = _norm(v)
    if not n or n == 'nan':
        return np.nan
    if any(k in n for k in ('qeyri', 'non', 'weekend', 'holiday', 'bayram', 'istirahet', 'off', 'tetil')) \
            or n in ('0', 'false', 'no', 'xeyr', 'n', 'h'):
        return 0.0
    if n in ('1', 'true', 'yes', 'beli', 'y', 'w') or any(k in n for k in ('is gunu', 'work', 'weekday', 'isci gunu')):
        return 1.0
    return np.nan


def _hour_label(v) -> float:
    """'İş saatı' -> 1, 'Qeyri-iş saatı' -> 0; anything else (e.g. 'Qeyri-iş günü') -> NaN."""
    if isinstance(v, (int, float, np.number)) and not (isinstance(v, float) and np.isnan(v)):
        return float(v != 0)
    n = _norm(v)
    if not n or n == 'nan' or 'gun' in n or 'day' in n:
        return np.nan
    if any(k in n for k in ('qeyri', 'non', 'off')) or n in ('0', 'false', 'no', 'xeyr'):
        return 0.0
    if n in ('1', 'true', 'yes', 'beli') or 'is saat' in n or 'work' in n:
        return 1.0
    return np.nan


DEFAULT_WORK_HOURS = list(range(8, 18))


def _work_hours(h: pd.Series, lab: pd.Series) -> tuple[list[int], str]:
    """Working hours from an 'İş / qeyri-iş saatı' column: hours marked as working on most rows."""
    d = pd.DataFrame({'h': h.values, 'lab': lab.values}).dropna()
    if len(d) < 24 * 5:
        return DEFAULT_WORK_HOURS, ''
    share = d.groupby('h').lab.mean()
    hours = sorted(int(x) for x in share.index[share >= 0.5])
    if not 3 <= len(hours) <= 16:
        return DEFAULT_WORK_HOURS, ('İş saatı sütunu ağlabatan deyil (' + str(len(hours)) + ' iş saatı): '
                                    '08:00–18:00 qəbul edildi')
    if hours == DEFAULT_WORK_HOURS:
        return hours, ''
    return hours, f'İş saatları fayldakı sütundan götürüldü: {hours[0]:02d}:00–{hours[-1] + 1:02d}:00'


def _derive_work(date: pd.Series, h: pd.Series, occ: pd.Series | None) -> tuple[pd.Series, str]:
    """No day-type column: Mon-Fri work; weekdays with almost nobody in the building are holidays."""
    d = pd.DataFrame({'date': date.values, 'h': h.values})
    d['wd'] = d.date.dt.day_of_week < 5
    note = 'Gün növü sütunu yoxdur: bazar ertəsi–cümə iş günü qəbul edildi'
    if occ is not None and occ.notna().any() and float(occ.max()) > 0:
        d['occ'] = occ.values
        day = d[d.h.between(8, 17)].groupby('date').occ.mean()
        wd_days = day[day.index.day_of_week < 5]
        if len(wd_days) >= 10:
            typical = float(wd_days.median())
            low = set(wd_days.index[wd_days < 0.3 * typical])
            if low:
                d['wd'] &= ~d.date.isin(low)
                note += f'; işçi sayına görə {len(low)} həftəiçi gün bayram sayıldı'
    return d['wd'], note


# ---------------------------------------------------------------- sanity checks
SHORT_DAYS = 60            # fewer days: the model may be unreliable, yearly savings are not computed
SHORT_NOTE = 'Məlumat 60 gündən azdır: model etibarsız ola bilər, illik qənaət hesablanmır'
CUMULATIVE_NOTE = 'Sayğac göstəricisi yığılmış (kumulyativ) formada idi; saatlıq istehlaka çevrildi.'
TEMP_MAX, TEMP_MIN, TEMP_MEDIAN_MAX = 60.0, -60.0, 45.0


def _is_cumulative(stamp: pd.Series, kwh: pd.Series) -> bool:
    """A meter register instead of consumption: it (almost) never goes down and its range is many hours' worth."""
    v = kwh.dropna()
    if len(v) < 48:
        return False
    d = v.diff().dropna()
    pos = d[d > 0]
    return bool((d >= 0).mean() > 0.95 and len(pos) and (v.max() - v.min()) > 50 * float(pos.median()))


def _sanity(out: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Value checks before cleaning (rows sorted by time):
      * cumulative meter register -> differences (a gap in time or a meter reset gives an empty hour);
      * temperature: rare impossible spikes -> empty; whole column in °F or kelvin -> °C; otherwise impossible ->
        ValueError;
      * negative consumption -> empty (the existing gap handling then applies)."""
    notes: list[str] = []
    out = out.copy()
    if _is_cumulative(out.stamp, out.kwh):
        step = out.stamp.diff()
        usual = step[step > pd.Timedelta(0)].median()
        cons = out.kwh.diff()
        cons[(step != usual) | out.kwh.isna()] = np.nan
        out['kwh'] = cons
        notes.append(CUMULATIVE_NOTE)
    t = out.temp.dropna()
    if len(t):
        odd = (t > TEMP_MAX) | (t < TEMP_MIN)
        if 0 < odd.mean() < 0.01 and t[~odd].median() <= TEMP_MEDIAN_MAX:
            out.loc[odd[odd].index, 'temp'] = np.nan
            notes.append(f'{int(odd.sum())} saatda temperatur qeyri-real idi (60 °C-dən yuxarı və ya -60 °C-dən aşağı): '
                         'boş sayıldı və qonşu saatlarla dolduruldu')
        elif t.median() > TEMP_MEDIAN_MAX or t.max() > TEMP_MAX:
            if t.min() > 200 and t.max() < 340:
                out['temp'] = out.temp - 273.15
                notes.append('Temperatur kelvinlə (K) verilmişdi: dərəcə Selsiyə (°C) çevrildi')
            elif t.min() >= -40 and t.max() <= 130:
                out['temp'] = (out.temp - 32) / 1.8
                notes.append('Temperatur Farengeytlə (°F) verilmişdi: dərəcə Selsiyə (°C) çevrildi')
        t = out.temp.dropna()
        if t.median() > TEMP_MEDIAN_MAX or t.max() > TEMP_MAX or t.min() < TEMP_MIN:
            raise ValueError(f'Temperatur sütunu ağlabatan deyil (orta {t.median():.0f}, ən yüksək {t.max():.0f}, '
                             f'ən aşağı {t.min():.0f}). Xarici hava temperaturu dərəcə Selsi (°C) ilə olmalıdır; '
                             'sütunların yerini və vahidini yoxlayın')
    neg = out.kwh < 0
    if neg.any():
        out.loc[neg, 'kwh'] = np.nan
        notes.append(f'{int(neg.sum())} saatda istehlak mənfi idi (sayğac xətası və ya sıfırlanma): '
                     'həmin saatlar boş sayıldı')
    return out, notes


# ---------------------------------------------------------------- main
def _extract(raw: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    hi, cmap = _find_header(raw)
    body = raw.iloc[hi + 1:].reset_index(drop=True)
    df = pd.DataFrame({name: body[j] for j, name in cmap.items()})
    df = df[~df.apply(lambda r: all((x is None) or (isinstance(x, float) and np.isnan(x)) or str(x).strip() == '' for x in r), axis=1)]
    return df.reset_index(drop=True), raw.iloc[hi, [j for j, n in cmap.items() if n == 'kwh'][0]]


def load(path: str) -> pd.DataFrame:
    """Load an hourly building file and return the standard table, sorted by time (see module docstring)."""
    errors, df, kwh_header = [], None, ''
    for raw in _tables(path):
        try:
            df, kwh_header = _extract(raw)
            break
        except ValueError as e:
            errors.append(str(e))
    if df is None:
        raise ValueError(errors[0] if errors else 'Faylda cədvəl tapılmadı')
    notes: list[str] = []

    # --- time axis
    if 'ts' in df.columns:
        stamp = _datetimes(df['ts'])
    elif 'hour' in df.columns:
        stamp = _datetimes(df['date']).dt.normalize()
        hh = _hours(df['hour'])
        if hh.max() == 24 and hh.min() >= 1:
            hh = hh - 1
            notes.append('Saatlar 1–24 kimi verilib (saatın sonu): 0–23-ə çevrildi')
        stamp = stamp + pd.to_timedelta(hh, unit='h')
    else:
        stamp = _datetimes(df['date'])
        if (stamp.dropna().dt.hour == 0).all() and (stamp.dropna().dt.minute == 0).all():
            raise ValueError('Saat sütunu tapılmadı: faylda saatlıq vaxt olmalıdır (Saat və ya tam vaxt damğası)')
    if stamp.notna().mean() < 0.5:
        raise ValueError('Tarix sütunu oxunmadı: format YYYY-MM-DD və ya DD.MM.YYYY olmalıdır')
    if df.get('hour') is not None and 'ts' not in df.columns and (hh.dropna() > 24).any():
        raise ValueError('Saat sütununda 0–23 aralığından kənar qiymət var')

    out = pd.DataFrame({'stamp': stamp, 'kwh': _num(df['kwh']), 'temp': _num(df['temp'])})
    out['occ'] = _num(df['occ']) if 'occ' in df.columns else np.nan
    if 'daytype' in df.columns:
        wl = df['daytype'].map(_work_label)
        out['work_raw'] = wl
    else:
        out['work_raw'] = np.nan
    out['hour_raw'] = df['hourtype'].map(_hour_label) if 'hourtype' in df.columns else np.nan
    out = out.dropna(subset=['stamp']).sort_values('stamp', kind='stable').reset_index(drop=True)

    # --- sanity checks on the values themselves (see _sanity): meter reading -> consumption, °F -> °C, negatives
    out, sanity_notes = _sanity(out)
    notes += sanity_notes

    # --- sub-hourly readings -> hours; exact duplicates dropped
    out['hour_start'] = out.stamp.dt.floor('h')
    if out.duplicated('hour_start').any():
        per_hour = out.groupby('hour_start').stamp.nunique()
        if (per_hour > 1).any():
            n = int(per_hour.max())
            power = ('kw' in _norm(kwh_header) or 'kvt' in _norm(kwh_header)) and not any(k in _norm(kwh_header) for k in ('kwh', 'saat', 'kw/h'))
            agg = {'kwh': 'mean' if power else 'sum', 'temp': 'mean', 'occ': 'mean', 'work_raw': 'first', 'hour_raw': 'first'}
            out = out.groupby('hour_start', as_index=False).agg(agg)
            notes.append(f'Saatdan qısa intervallı data ({n} oxunuş/saat) saatlığa yığıldı '
                         f'({"orta güc" if power else "cəm enerji"})')
        else:
            out = out.drop_duplicates('hour_start', keep='first')
            notes.append('Təkrarlanan saat sətirləri silindi')
    out = out.rename(columns={'hour_start': 'ts'}).sort_values('ts').reset_index(drop=True)
    out['date'] = out.ts.dt.normalize()
    out['h'] = out.ts.dt.hour.astype('int64')

    # --- cleaning: missing / impossible values, incomplete days
    n0 = len(out)
    bad = out.kwh.isna() | (out.kwh < 0)
    out['temp'] = out.temp.interpolate(limit=12, limit_area='inside')
    bad |= out.temp.isna()
    out = out[~bad].reset_index(drop=True)
    if n0 - len(out):
        notes.append(f'{n0 - len(out)} saatlıq sətir boş/mənfi/oxunmayan qiymətə görə atıldı')
    if out.occ.notna().any():
        out['occ'] = out.occ.ffill(limit=6).bfill(limit=6).fillna(out.occ.median()).fillna(0)
    else:
        out['occ'] = 0.0
        notes.append('İşçi sayı sütunu yoxdur: baza model onsuz qurulur (dəqiqlik bir qədər aşağı ola bilər)')
    cnt = out.groupby('date').ts.transform('count')
    full = cnt >= FULL_DAY_HOURS
    if full.mean() >= 0.5 and (~full).any():
        notes.append(f'{int(out[~full].date.nunique())} natamam gün (<{FULL_DAY_HOURS} saat) analizdən çıxarıldı')
        out = out[full].reset_index(drop=True)
    if out.date.nunique() < MIN_DAYS:
        raise ValueError(f'Kifayət qədər data yoxdur: ən azı {MIN_DAYS} tam gün lazımdır, faylda {out.date.nunique()} var')

    # --- working day
    if 'daytype' in df.columns and out.work_raw.notna().mean() > 0.9:
        wd, _ = _derive_work(out.date, out.h, None)
        out['work'] = out.work_raw.where(out.work_raw.notna(), wd.astype(float)).astype(bool)
        if out.work_raw.isna().any():
            notes.append('Gün növü bəzi sətirlərdə oxunmadı: həftə günü ilə tamamlandı')
    else:
        wd, note = _derive_work(out.date, out.h, out.occ if out.occ.max() > 0 else None)
        out['work'] = wd.values
        notes.append(note)
    out = out.drop(columns='work_raw')
    # --- working hours: from the file's hour-type column when it has one, else 08:00-18:00
    work_hours, note = _work_hours(out.h, out.hour_raw)
    if note:
        notes.append(note)
    out['wh'] = out.h.isin(work_hours)
    wdays = out[out.work].date.nunique()
    if wdays < 5:
        raise ValueError(f'Faylda kifayət qədər iş günü yoxdur (tapılan: {wdays}). Gün növü sütununu yoxlayın '
                         f'("İş günü" / "Qeyri-iş günü") və ya onu silin: onda bazar ertəsi–cümə iş günü sayılacaq')
    if (~out.work).sum() == 0:
        notes.append('Heç bir gün qeyri-iş günü kimi işarələnməyib: həftə sonu və bayramlar iş günü sayılır, '
                     'bu, nəticələri pozur. Gün növü sütununu yoxlayın')
    out = out[['ts', 'date', 'h', 'kwh', 'temp', 'occ', 'work', 'wh']]
    short = bool(out.date.nunique() < SHORT_DAYS)
    if short:
        notes.append(SHORT_NOTE)
    out.attrs['notes'] = notes
    out.attrs['short'] = short      # UI: hide yearly savings when True
    return out
