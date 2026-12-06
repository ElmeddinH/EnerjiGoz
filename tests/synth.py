"""Synthetic building generator with KNOWN injected waste — ground truth for testing."""
import numpy as np
import pandas as pd


def make_building(seed=7, size=0.6, th=11.0, tc=21.0, holidays=('2025-03-20', '2025-03-21', '2025-05-09'), inject_waste=True):
    rng = np.random.default_rng(seed)
    ts = pd.date_range('2025-01-01', '2025-12-31 23:00', freq='h')
    df = pd.DataFrame({'ts': ts})
    df['date'] = df.ts.dt.normalize(); df['h'] = df.ts.dt.hour
    doy = df.ts.dt.day_of_year.values
    df['temp'] = 15 - 12 * np.cos(2 * np.pi * (doy - 12) / 365) + 4 * np.sin(2 * np.pi * (df.h.values - 9) / 24)
    df['work'] = (df.ts.dt.day_of_week < 5) & ~df.date.isin(pd.to_datetime(list(holidays)))
    wh = df.work & df.h.between(8, 17)
    occ = np.where(wh, rng.normal(800, 40, len(df)), rng.integers(2, 7, len(df)))
    df['occ'] = np.maximum(occ, 0).round()
    base = np.where(wh, 90 + 0.12 * df.occ + 14 * np.maximum(0, th - df.temp) + 20 * np.maximum(0, df.temp - tc),
                    25 + 1.5 * np.maximum(0, 5 - df.temp) + 2 * np.maximum(0, df.temp - 26))
    noise = np.where(wh, rng.normal(0, 0.08, len(df)), rng.normal(0, 0.08, len(df)))
    df['kwh'] = base * size * (1 + noise)
    truth = []

    def inject(a, b, kw, mask_fn, name):
        m = df.date.between(a, b) & mask_fn(df)
        df.loc[m, 'kwh'] += kw
        truth.append(dict(name=name, start=pd.Timestamp(a), end=pd.Timestamp(b), kwh=kw * m.sum()))

    is_wh = lambda d: d.work & d.h.between(8, 17)
    if inject_waste:
        inject('2025-02-03', '2025-02-14', 35, is_wh, 'heater')
        inject('2025-04-07', '2025-04-25', 30, is_wh, 'simul')   # dead-band: 11 °C < T < 21 °C
        inject('2025-10-06', '2025-10-24', 3.5, lambda d: ~is_wh(d), 'offhours')
    df['daytype'] = np.where(df.work, 'İş günü', 'Qeyri-iş günü')
    df['hour'] = df.h.map(lambda h: f'{h:02d}:00')
    return df[['date', 'hour', 'kwh', 'daytype', 'temp', 'occ']], pd.DataFrame(truth)
