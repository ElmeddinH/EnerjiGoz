"""Cədvəl yoxlaması (audit.py): hər gün təkrarlanan israf — HVAC-ın tez başlaması / gec bitməsi, həftə sonu bloku,
bayramda BMS-in işə düşməsi, baza yükünün pilləli artımı. Sintetik binada yerləşdirilmiş israf + hakatonun v3 datası."""
import os
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from enerjigoz import audit, pipeline, savings, table  # noqa: E402

V3 = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx')
V2 = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')


def building(seed=1, morning=True, evening=True, weekend=True, holiday=True, step=True):
    """One year of a synthetic office: night 70 kW, HVAC 08-18 (+ temperature), people 08-18.
    Waste put in: HVAC from 06:00 (except two proof weeks), HVAC until 20:00 (except two proof weeks),
    a +12 kW 08-18 block on Saturdays and Sundays, a holiday start 06-10, +10 kW around the clock for 20 days."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range('2025-01-01', '2025-12-31 23:00', freq='h')
    df = pd.DataFrame({'ts': idx})
    df['date'] = df.ts.dt.normalize()
    df['h'] = df.ts.dt.hour
    doy = df.ts.dt.day_of_year.values
    df['temp'] = 15 - 11 * np.cos(2 * np.pi * (doy - 15) / 365) + 4 * np.sin(2 * np.pi * (df.h - 9) / 24) \
        + rng.normal(0, 1.5, len(df))
    hol = pd.to_datetime(['2025-01-01', '2025-01-02', '2025-03-20', '2025-03-21', '2025-05-09', '2025-05-28',
                          '2025-06-16', '2025-11-10', '2025-12-31'])
    dow = df.ts.dt.day_of_week
    df['work'] = (dow < 5) & ~df.date.isin(hol)
    wh = df.h.between(8, 17)
    df['wh'] = wh
    occ = np.where(df.work & wh, 1500, 5) + np.where(df.work & (df.h == 7), 60, 0) + np.where(df.work & (df.h == 18), 600, 0)
    df['occ'] = occ + rng.integers(0, 5, len(df))
    hvac = 250 + 12 * np.maximum(0, 12 - df.temp) + 18 * np.maximum(0, df.temp - 22)
    kwh = 70 + 0.5 * np.maximum(0, 10 - df.temp) + np.where(df.work & wh, hvac + 0.08 * df.occ, 0.0)
    kwh = kwh + np.where(df.work & (df.h == 18), 0.3 * hvac, 0.0)       # people leaving: part of HVAC still needed
    d = df.date
    if morning:
        proof = d.between('2025-09-08', '2025-09-19')
        kwh += np.where(df.work & df.h.isin([6, 7]) & ~proof, 0.4 * hvac, 0.0)
    if evening:
        proof = d.between('2025-02-03', '2025-02-14')
        kwh += np.where(df.work & (df.h == 18) & ~proof, 0.25 * hvac, 0.0)
        kwh += np.where(df.work & (df.h == 19) & ~proof, 0.35 * hvac, 0.0)
    if weekend:
        kwh += np.where((dow >= 5) & wh, 12.0, 0.0)
    if holiday:
        kwh += np.where((d == '2025-05-28') & df.h.between(6, 9), 40.0, 0.0)
    if step:
        kwh += np.where(d.between('2025-10-06', '2025-10-25'), 10.0, 0.0)
    df['kwh'] = kwh + rng.normal(0, 3, len(df))
    df.attrs['notes'] = []
    return df[['ts', 'date', 'h', 'kwh', 'temp', 'occ', 'work', 'wh']]


class Synthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = building()
        cls.a = audit.run(cls.df)
        cls.by = {}
        for f in cls.a.findings:
            cls.by.setdefault(f.kind, []).append(f)

    def _truth(self, mask):
        return float(mask.sum())

    def test_morning_split_at_proof_window_and_kwh(self):
        m = self.by['morning']
        self.assertEqual(len(m), 2)
        self.assertTrue(all(f.part == 'səhər tezdən' and f.hours == [6, 7] for f in m))
        self.assertLessEqual(m[0].end, pd.Timestamp('2025-09-08'))
        self.assertGreaterEqual(m[1].start, pd.Timestamp('2025-09-19'))
        df = self.df
        hvac = 250 + 12 * np.maximum(0, 12 - df.temp) + 18 * np.maximum(0, df.temp - 22)
        put = (0.4 * hvac)[df.work & df.h.isin([6, 7]) & ~df.date.between('2025-09-08', '2025-09-19')].sum()
        got = sum(f.kwh for f in m)
        self.assertLess(abs(got / put - 1), 0.10, (got, put))

    def test_evening_hours_and_kwh(self):
        e = self.by['evening']
        self.assertEqual(len(e), 2)
        self.assertTrue(all(f.part == 'axşam' and f.hours == [18, 19] for f in e))
        df = self.df
        hvac = 250 + 12 * np.maximum(0, 12 - df.temp) + 18 * np.maximum(0, df.temp - 22)
        np_ = ~df.date.between('2025-02-03', '2025-02-14')
        put = (0.25 * hvac)[df.work & (df.h == 18) & np_].sum() + (0.35 * hvac)[df.work & (df.h == 19) & np_].sum()
        got = sum(f.kwh for f in e)
        self.assertLess(abs(got / put - 1), 0.12, (got, put))

    def test_weekend_block(self):
        w = self.by['weekend']
        self.assertEqual(len(w), 1)
        self.assertEqual(w[0].part, 'qeyri-iş günü')
        self.assertAlmostEqual(w[0].info['gap_kw'], 12.0, delta=2.0)
        self.assertLess(abs(w[0].kwh / (12 * 10 * len(w[0].days)) - 1), 0.2)

    def test_holiday_start(self):
        h = self.by.get('holiday', [])
        self.assertEqual([f.start for f in h], [pd.Timestamp('2025-05-28')])
        self.assertEqual(h[0].hours, [6, 7, 8, 9])
        self.assertAlmostEqual(h[0].kwh, 160, delta=30)

    def test_base_step_around_the_clock(self):
        b = self.by['base']
        self.assertEqual(len(b), 1)
        f = b[0]
        self.assertLessEqual(abs((f.start - pd.Timestamp('2025-10-06')).days), 2)
        self.assertLessEqual(abs((f.end - pd.Timestamp('2025-10-25')).days), 2)
        self.assertEqual(f.part, 'bütün gün')
        self.assertLess(abs(f.kwh / (10 * 24 * 20) - 1), 0.25, f.kwh)

    def test_clean_building_has_no_findings(self):
        a = audit.run(building(seed=2, morning=False, evening=False, weekend=False, holiday=False, step=False))
        self.assertEqual([(f.kind, f.start.date()) for f in a.findings], [])
        self.assertEqual(float(a.excess.sum()), 0.0)

    def test_excess_series_matches_findings(self):
        # hourly series = sum of findings (no overlaps in this building)
        self.assertAlmostEqual(float(self.a.excess.sum()), self.a.total_kwh, delta=0.01 * self.a.total_kwh)
        self.assertTrue((self.a.excess >= 0).all())

    def test_savings_credit_after_detection(self):
        full = self.a.total_kwh
        av = savings.audit_avoided(self.a, 1.0, False)
        self.assertLess(av, full)
        self.assertGreater(av, 0.9 * full)
        self.assertAlmostEqual(savings.audit_avoided(self.a, 0.5, False), av / 2, delta=1)


@unittest.skipUnless(os.path.exists(V3), 'v3 datası yoxdur')
class HackathonV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(V3)
        cls.t = table.findings_table(cls.r)

    def _rows(self, part, cause_word):
        t = self.t
        return t[(t['Günün hissəsi'] == part) & t['Ehtimal olunan səbəb'].str.contains(cause_word)]

    def test_table_format(self):
        t = self.t
        self.assertLessEqual(len(t), 25)
        self.assertTrue(t['Günün hissəsi'].isin(table.PARTS).all())
        self.assertTrue(t['Sübut (qısa)'].str.contains(r'\d').all())
        self.assertTrue((t['Artıq istehlak, kVt·saat'] > 0).all())
        self.assertEqual(list(t['Başlanğıc tarixi']), sorted(t['Başlanğıc tarixi']))

    def test_morning_rows(self):
        m = self._rows('səhər tezdən', 'HVAC')
        self.assertEqual(list(zip(m['Başlanğıc tarixi'], m['Son tarix'])),
                         [('2025-01-06', '2025-03-11'), ('2025-03-17', '2025-09-04'), ('2025-09-22', '2025-12-30')])
        self.assertTrue(m['Sübut (qısa)'].str.contains('05.09–19.09').all())
        self.assertGreater(m['Artıq istehlak, kVt·saat'].sum(), 50000)

    def test_evening_rows(self):
        e = self._rows('axşam', 'HVAC')
        self.assertEqual(list(zip(e['Başlanğıc tarixi'], e['Son tarix'])),
                         [('2025-01-06', '2025-01-31'), ('2025-02-13', '2025-07-11'), ('2025-07-28', '2025-12-30')])
        self.assertTrue(e['Sübut (qısa)'].str.contains('03.02–12.02 və 14.07–25.07').all())

    def test_weekend_and_holidays(self):
        w = self._rows('qeyri-iş günü', 'Şənbə')
        self.assertEqual(len(w), 1)
        self.assertGreater(w['Artıq istehlak, kVt·saat'].iloc[0], 8000)
        h = self._rows('qeyri-iş günü', 'Bayram')
        self.assertEqual(list(h['Başlanğıc tarixi']), ['2025-03-10', '2025-05-28', '2025-06-26', '2025-11-11'])

    def test_base_steps(self):
        b = self._rows('bütün gün', 'sönməyən')
        self.assertEqual(list(zip(b['Başlanğıc tarixi'], b['Son tarix'])),
                         [('2025-06-24', '2025-07-10'), ('2025-09-14', '2025-09-20'),
                          ('2025-11-11', '2025-11-21'), ('2025-12-14', '2025-12-31')])

    def test_no_event_day_is_reported_as_waste(self):
        # Saturdays with 160-680 people (events) are legitimate load
        t = self.t
        for d in ('2025-04-12', '2025-09-27', '2025-11-29'):
            one = t[(t['Başlanğıc tarixi'] == d) & (t['Son tarix'] == d)]
            self.assertTrue(one.empty, d)

    def test_no_kwh_counted_twice_in_savings(self):
        s = self.r.summary.set_index('scenario')
        self.assertEqual(float(s.loc['baza', 'weekend_kwh']), 0.0)     # the audit measures the weekend instead
        self.assertGreater(float(s.loc['baza', 'schedule_kwh']), 0.8 * 0.9 * self.r.audit.total_kwh)
        self.assertLess(float(s.loc['baza', 'total_kwh']), 0.15 * float(self.r.df.kwh.sum()))


@unittest.skipUnless(os.path.exists(V2), 'v2 datası yoxdur')
class HackathonV2NoFalseAudit(unittest.TestCase):
    def test_v2_has_no_schedule_findings(self):
        from enerjigoz import data
        self.assertEqual(audit.run(data.load(V2)).findings, [])


if __name__ == '__main__':
    unittest.main()
