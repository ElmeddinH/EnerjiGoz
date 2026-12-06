"""Reading building data into one standard table.

Output columns: ts, date, h, kwh, temp, occ, work (bool).
Accepts the hackathon .xlsx (metadata rows above the header) or a .csv/.xlsx whose columns are either the
hackathon's Azerbaijani headers or the short names:
    date (YYYY-MM-DD or DD.MM.YYYY), hour ("08:00", "8:00" or 8) or h, kwh, temp, occ (optional),
    daytype ("İş günü" / "Qeyri-iş günü") or work (True/False, 1/0)."""
from __future__ import annotations

import pandas as pd

AZ_COLUMNS = {
    'Tarix': 'date', 'Saat': 'hour',
    'Elektrik enerjisi sərfiyyatı (kVt·saat)': 'kwh',
    'İş / qeyri-iş günü': 'daytype', 'İş / qeyri-iş saatı': 'hourtype',
    'Xarici temperatur (°C)': 'temp',
    'İşçi / istifadəçi sayı (mövcuddursa)': 'occ',
    'Qeyd (mövcuddursa)': 'note',
}
WORKDAY_LABEL = 'İş günü'


def _find_header(raw: pd.DataFrame) -> int:
    for i, v in enumerate(raw.iloc[:, 0].astype(str).str.strip()):
        if v in ('Tarix', 'date'):
            return i
    raise ValueError("Başlıq sətri ('Tarix' və ya 'date') tapılmadı")


def _parse_dates(s: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.normalize()
    txt = s.astype(str).str.strip().str.slice(0, 10)
    dayfirst = txt.str.match(r'^\d{1,2}[./-]\d{1,2}[./-]\d{4}$').mean() > 0.5
    return pd.to_datetime(txt, dayfirst=dayfirst, format='mixed').dt.normalize()


def _parse_hours(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return s.astype(int)
    txt = s.astype(str).str.strip()
    # "08:00", "8:00", "08:00:00", or a full timestamp "2025-01-01 08:00"
    txt = txt.str.split(' ').str[-1]
    return txt.str.split(':').str[0].astype(int)


def _parse_work(df: pd.DataFrame) -> pd.Series:
    if 'work' in df.columns:
        w = df['work']
        if w.dtype == bool:
            return w
        return w.astype(str).str.strip().str.lower().isin(['true', '1', 'yes', 'bəli', WORKDAY_LABEL.lower()])
    return df['daytype'].astype(str).str.strip().eq(WORKDAY_LABEL)


def load(path: str) -> pd.DataFrame:
    """Load an hourly building file and return the standard table, sorted by time."""
    if str(path).lower().endswith('.csv'):
        df = pd.read_csv(path)
        if 'Tarix' not in df.columns and 'date' not in df.columns:
            raw = pd.read_csv(path, header=None)
            df = pd.read_csv(path, header=_find_header(raw))
    else:
        raw = pd.read_excel(path, header=None)
        df = pd.read_excel(path, header=_find_header(raw))
    df = df.rename(columns={k: v for k, v in AZ_COLUMNS.items() if k in df.columns})
    if 'hour' not in df.columns and 'h' in df.columns:
        df['hour'] = df['h']
    missing = {'date', 'hour', 'kwh', 'temp'} - set(df.columns)
    if 'work' not in df.columns and 'daytype' not in df.columns:
        missing.add('daytype/work')
    if missing:
        raise ValueError(f'Çatışmayan sütunlar: {sorted(missing)}')
    out = pd.DataFrame({
        'date': _parse_dates(df['date']),
        'h': _parse_hours(df['hour']),
        'kwh': pd.to_numeric(df['kwh'], errors='coerce'),
        'temp': pd.to_numeric(df['temp'], errors='coerce'),
        'occ': pd.to_numeric(df['occ'], errors='coerce').fillna(0) if 'occ' in df.columns else 0.0,
        'work': _parse_work(df).values,
    })
    out['ts'] = out['date'] + pd.to_timedelta(out['h'], unit='h')
    out = out.dropna(subset=['kwh', 'temp']).sort_values('ts').reset_index(drop=True)
    if out.empty:
        raise ValueError('Faylda istifadə oluna bilən sətir yoxdur')
    return out
