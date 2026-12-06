"""Məşq alətləri: gizli cavablı yeni datasetlər və rəsmi qaydalarla qiymətləndirmə.

11 dekabrdakı kimi: komanda cavabı bilmədən datanı işlədir, sonra cədvəli cavab açarı ilə yoxlayır.

İstifadə:
    python scripts/mesq.py yarat --n 2                    # mesq/dataset_1.xlsx, mesq/dataset_2.xlsx (+ gizli cavablar)
    python run.py mesq/dataset_1.xlsx --out mesq/netice_1  # komanda öz axını ilə işləyir
    python scripts/mesq.py qiymetlendir 1                  # mesq/netice_1/Tapintilar_cedveli.csv ↔ mesq/cavablar/cavab_1.csv

Cavab açarları mesq/cavablar/ qovluğundadır — məşqi aparan (Nüsrət) onu qiymətləndirmədən əvvəl açmamalıdır.
Anomaliya tipləri: münsiflərin 4 tipi + digərləri + "az adam" və "sabit yük"; sayı 0–5 (münsiflər: 3-dən az da ola bilər).
Qiymətləndirmə texniki tapşırığın qaydası ilədir: dövr kəsişir, ≤2× uzun, günün hissəsi düzdür; kVt·saat ±30% → bonus;
eyni tapıntını bölən sətirlər birləşir."""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.stdout.reconfigure(encoding='utf-8')

import bench  # noqa: E402

DIR = os.path.join(ROOT, 'mesq')
KINDS = bench.KINDS + bench.EXTRA_KINDS


def write_official(df: pd.DataFrame, path: str, title: str = 'MƏŞQ DATASETİ') -> None:
    """Təşkilatçının Excel formatı: başlıq sətirləri, cədvəl 10-cu sətirdən, Azərbaycan dilində sütunlar."""
    d = pd.DataFrame({'Tarix': df.date.dt.strftime('%Y-%m-%d'), 'Saat': df.h.map(lambda x: f'{x:02d}:00'),
                      'Elektrik enerjisi sərfiyyatı (kVt·saat)': df.kwh.round(2),
                      'İş / qeyri-iş günü': np.where(df.work, 'İş günü', 'Qeyri-iş günü'),
                      'İş / qeyri-iş saatı': np.where(~df.work, 'Qeyri-iş günü', np.where(df.h.between(8, 17), 'İş saatı', 'Qeyri-iş saatı')),
                      'Xarici temperatur (°C)': df.temp.round(1),
                      'İşçi / istifadəçi sayı (mövcuddursa)': df.occ.round(0).astype(int),
                      'Qeyd (mövcuddursa)': np.nan})
    meta = pd.DataFrame([[f'HAKATON ÜÇÜN ENERJİ İSTEHLAKI DATASETİ — {title}', None],
                         ['Obyektin sahəsi (m²):', 18600], ['Məlumat intervalı:', '1 saatlıq']])
    with pd.ExcelWriter(path) as xw:
        meta.to_excel(xw, header=False, index=False, startrow=0)
        d.to_excel(xw, index=False, startrow=9)


def make(seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    df = bench.clean_building(seed)
    n = int(rng.choice([0, 1, 2, 3, 3, 4, 4, 5]))
    p = np.array([2.0 if k in bench.JUDGE_KINDS else 1.0 for k in KINDS]); p /= p.sum()
    taken, truth, tries = [], [], 0
    while len(truth) < n and tries < 40:
        tries += 1
        k = rng.choice(KINDS, p=p)
        if k == 'həftəsonu_rejimi' and any(t['kind'] == k for t in truth):
            continue
        t = bench.inject(df, k, rng, taken, 26.4, 22.5)
        if t:
            truth.append(t)
    return df, pd.DataFrame(truth, columns=['kind', 'start', 'end', 'part', 'kwh'])


def cmd_create(a):
    os.makedirs(os.path.join(DIR, 'cavablar'), exist_ok=True)
    bench.clean_building(0)
    base = a.seed if a.seed is not None else int(np.random.default_rng().integers(10_000, 99_999))
    for i in range(1, a.n + 1):
        df, truth = make(base + i)
        write_official(df, os.path.join(DIR, f'dataset_{i}.xlsx'), f'MƏŞQ {i}')
        truth.to_csv(os.path.join(DIR, 'cavablar', f'cavab_{i}.csv'), index=False, encoding='utf-8-sig')
        print(f'mesq/dataset_{i}.xlsx hazırdır (cavab açarı: mesq/cavablar/cavab_{i}.csv — açmayın)')
    print(f'Toxum: {base} (eyni datasetləri yenidən qurmaq üçün: --seed {base})')


def _read_rows(path: str) -> pd.DataFrame:
    r = pd.read_csv(path) if path.lower().endswith('.csv') else pd.read_excel(path, sheet_name=0)
    return pd.DataFrame({'start': pd.to_datetime(r['Başlanğıc tarixi']), 'end': pd.to_datetime(r['Son tarix']),
                         'part': r['Günün hissəsi'].astype(str).str.strip(), 'kwh': pd.to_numeric(r['Artıq istehlak, kVt·saat']),
                         'code': ''})


def cmd_score(a):
    truth = pd.read_csv(os.path.join(DIR, 'cavablar', f'cavab_{a.i}.csv'), parse_dates=['start', 'end'])
    path = a.table or os.path.join(DIR, f'netice_{a.i}', 'Tapintilar_cedveli.csv')
    rows = _read_rows(path)
    print(f'Məşq {a.i}: həqiqi anomaliya {len(truth)}, cədvəldə sətir {len(rows)}')
    if truth.empty:
        print('Bu datasetdə anomaliya YOX idi. Düzgün cavab: "anomaliya yoxdur" hökmü.' +
              (' ✅' if rows.empty else f' Cədvəldə {len(rows)} artıq sətir var ❌'))
        return
    sc, fp = bench.score(rows, truth)
    pd.set_option('display.width', 220); pd.set_option('display.max_colwidth', 80)
    show = sc[['kind', 'part', 'start', 'end', 'true_kwh', 'found', 'kwh', 'kwh_ok', 'why']].copy()
    show.columns = ['tip', 'günün hissəsi', 'başlanğıc', 'son', 'həqiqi kVt·saat', 'tapıldı', 'cədvəldə kVt·saat', '±30%', 'qeyd']
    print(show.to_string(index=False))
    print(f"\nTapıldı: {int(sc.found.sum())}/{len(sc)} · həcm ±30%: {int(sc.kwh_ok.sum())}/{len(sc)} · "
          f"heç bir anomaliyaya uyğun gəlməyən sətir: {fp}")


def main():
    ap = argparse.ArgumentParser(description='EnerjiGöz məşq alətləri')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('yarat', help='gizli cavablı datasetlər')
    c.add_argument('--n', type=int, default=2)
    c.add_argument('--seed', type=int)
    c.set_defaults(f=cmd_create)
    s = sub.add_parser('qiymetlendir', help='cədvəli cavab açarı ilə yoxla')
    s.add_argument('i', type=int, help='məşq nömrəsi')
    s.add_argument('--table', help='Tapintilar_cedveli.csv/.xlsx yolu (standart: mesq/netice_<i>/)')
    s.set_defaults(f=cmd_score)
    a = ap.parse_args()
    a.f(a)


if __name__ == '__main__':
    main()
