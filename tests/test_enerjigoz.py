"""Run:  python -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from enerjigoz import pipeline  # noqa: E402
from synth import make_building  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')


def _overlap(a0, a1, b0, b1):
    return a0 <= b1 and b0 <= a1


class SyntheticBuilding(unittest.TestCase):
    """A different building (other size, balance points, holidays) with known injected waste."""

    @classmethod
    def setUpClass(cls):
        df, cls.truth = make_building()
        cls.tmp = os.path.join(tempfile.gettempdir(), 'eg_synth.csv')
        df.to_csv(cls.tmp, index=False)
        cls.r = pipeline.run(cls.tmp, 'Sintetik bina')

    def test_every_injected_episode_found_with_correct_kwh(self):
        al = self.r.alerts
        for _, t in self.truth.iterrows():
            hit = al[[_overlap(a.start, a.end, t.start, t.end) for a in al.itertuples()]]
            self.assertFalse(hit.empty, f'{t["name"]} tapılmadı')
            seg = 'OFF' if t['name'] == 'offhours' else 'WH'
            hit = hit[hit.seg == seg]
            found = hit.excess_kwh.sum()
            if seg == 'OFF':   # off-hours: compare on the daily table over the true window
                d = self.r.daily
                found = d[(d.seg == 'OFF') & d.date.between(t.start, t.end)].excess.sum()
            self.assertAlmostEqual(found / t.kwh, 1.0, delta=0.30, msg=f'{t["name"]}: {found:.0f} vs {t.kwh:.0f}')
            # detected period no longer than 2x the true one
            if seg == 'WH':
                span = (hit.end.max() - hit.start.min()).days + 1
                self.assertLessEqual(span, 2 * ((t.end - t.start).days + 1))

    def test_cause_classification(self):
        al = self.r.alerts.set_index('start')
        heat = al[(al.index >= '2025-02-01') & (al.index <= '2025-02-14') & (al.seg == 'WH')]
        simul = al[(al.index >= '2025-04-01') & (al.index <= '2025-04-25') & (al.seg == 'WH')]
        self.assertIn(heat.code.iloc[0], {'HEATER', 'OVERHEAT'})
        self.assertEqual(simul.code.iloc[0], 'SIMUL_HC')

    def test_no_big_false_alarms(self):
        big = self.r.alerts[self.r.alerts.severity.isin(['kritik', 'yüksək'])]
        for a in big.itertuples():
            self.assertTrue(any(_overlap(a.start, a.end, t.start, t.end) for t in self.truth.itertuples()),
                            f'yanlış həyəcan: {a.start:%d.%m}–{a.end:%d.%m}')

    def test_baseline_meets_ashrae_g14(self):
        for k, m in self.r.bl.metrics.items():
            if k == 'all':
                continue
            self.assertLessEqual(m['cvrmse_pct'], 30)
            self.assertLessEqual(abs(m['nmbe_pct']), 10)


class Robustness(unittest.TestCase):
    """Uploads that a demo can throw at the app must not crash it."""

    def _run(self, df, name):
        p = os.path.join(tempfile.gettempdir(), name)
        df.to_csv(p, index=False)
        return pipeline.run(p, 'Test')

    def test_clean_building_without_waste(self):
        df, _ = make_building(seed=11, inject_waste=False)
        r = self._run(df, 'eg_clean.csv')
        self.assertTrue((r.alerts.severity.isin(['məlumat', 'orta'])).all() if len(r.alerts) else True)
        self.assertIn('message', r.alerts.columns)
        self.assertEqual(len(r.summary), 3)

    def test_day_first_dates_and_short_hours(self):
        df, truth = make_building(seed=5)
        df['date'] = pd.to_datetime(df['date']).dt.strftime('%d.%m.%Y')
        df['hour'] = df['hour'].str.lstrip('0').replace('', '0').str.replace(r'^:', '0:', regex=True)
        r = self._run(df, 'eg_dayfirst.csv')
        self.assertEqual(len(r.df), 8760)
        self.assertEqual(r.df.date.min(), pd.Timestamp('2025-01-01'))
        self.assertFalse(r.alerts[r.alerts.seg == 'WH'].empty)

    def test_building_without_non_working_days(self):
        df, _ = make_building(seed=3)
        df['daytype'] = 'İş günü'
        r = self._run(df, 'eg_allwork.csv')
        self.assertEqual(r.weekend['days'], 0)
        self.assertGreaterEqual(r.summary.total_kwh.min(), 0)


@unittest.skipUnless(os.path.exists(SAMPLE), 'hakaton datası yoxdur')
class HackathonData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(SAMPLE)

    def test_known_working_hour_episodes(self):
        expected = [('2025-01-21', '2025-01-31'), ('2025-04-07', '2025-05-06'), ('2025-06-23', '2025-07-16'),
                    ('2025-08-12', '2025-08-20'), ('2025-08-25', '2025-09-26'), ('2025-11-12', '2025-11-28')]
        wh = self.r.alerts[self.r.alerts.seg == 'WH']
        for a, b in expected:
            a, b = pd.Timestamp(a), pd.Timestamp(b)
            self.assertTrue(any(_overlap(x.start, x.end, a, b) for x in wh.itertuples()), f'{a:%d.%m}–{b:%d.%m}')

    def test_savings_scenarios_ordered(self):
        s = self.r.summary.set_index('scenario').total_kwh
        self.assertLess(s['konservativ'], s['baza'])
        self.assertLessEqual(s['baza'], s['yüksək'])
        self.assertGreater(s['baza'], 50000)

    def test_weekend_gap_positive_every_month(self):
        w = self.r.weekend
        self.assertEqual(w['months_positive'], w['months'])
        self.assertGreater(w['gap_kw'], 3)

    def test_past_only_baseline_gives_same_excess(self):
        """Causality check: a baseline trained only on data before the episode measures the same excess."""
        from enerjigoz import baseline
        df = self.r.df
        a, b = '2025-08-25', '2025-09-26'
        bl_past = baseline.fit(df[df.date < a])
        s = df.date.between(a, b) & df.work & df.h.between(8, 17)
        past = (df.kwh - bl_past.predict(df))[s].sum()
        full = (df.kwh - self.r.bl.predict(df))[s].sum()
        self.assertAlmostEqual(past / full, 1.0, delta=0.05)


if __name__ == '__main__':
    unittest.main()
