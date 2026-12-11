"""Bridge for the VoltIz dashboard: run the EnerjiGöz engine on VoltIz's hourly table and return the findings in the
VoltIz engine row format (voltiz/engine.py eg_rows): code, start, end, alarm, part, hours, wd_in, nw_in, kwh,
mean_kw, cause, evidence, confidence.

    from enerjigoz import voltiz_bridge
    rows, result = voltiz_bridge.rows(bds.df)              # VoltIz BuildingDataset.df
    rows, result = voltiz_bridge.rows('path/to/file.xlsx')  # or the original uploaded file

The rows are exactly the official findings table (table.findings_table): same rows, dates, part of the day, kWh and
cause. `result` is the full pipeline.Result (savings scenarios: result.summary, model metrics: result.bl.metrics)."""
from __future__ import annotations

import pandas as pd

from . import pipeline, table

WORK_HOURS = range(8, 18)     # iş saatları 08:00–17:59 (the official part of the day)
NEEDED = ('ts', 'date', 'h', 'kwh', 'temp', 'occ', 'work')


def hourly_from_voltiz(df: pd.DataFrame) -> pd.DataFrame:
    """VoltIz hourly table (ts, date, h, kwh, temp, occ, work) -> the EnerjiGöz standard table (+ wh)."""
    missing = [c for c in NEEDED if c not in df.columns]
    if missing:
        raise ValueError(f'VoltIz cədvəlində sütun yoxdur: {", ".join(missing)}')
    out = df[list(NEEDED)].copy()
    out['ts'] = pd.to_datetime(out.ts)
    out['date'] = pd.to_datetime(out.date).dt.normalize()
    out['h'] = out.h.astype('int64')
    out['kwh'] = pd.to_numeric(out.kwh, errors='coerce')
    out['temp'] = pd.to_numeric(out.temp, errors='coerce').interpolate(limit=12, limit_area='inside')
    out['occ'] = pd.to_numeric(out.occ, errors='coerce').fillna(0.0)
    out['work'] = out.work.astype(bool)
    out['wh'] = out.h.isin(list(WORK_HOURS))
    out = out.dropna(subset=['kwh', 'temp']).sort_values('ts').reset_index(drop=True)
    return out


def rows(data, building: str = 'A binası', max_rows: int = 25) -> tuple[list[dict], pipeline.Result]:
    """Findings rows (VoltIz format) and the pipeline result for a VoltIz table or a data file path."""
    src = data if isinstance(data, str) else hourly_from_voltiz(data)
    r = pipeline.run(src, building)
    return table.voltiz_rows(r, max_rows), r
