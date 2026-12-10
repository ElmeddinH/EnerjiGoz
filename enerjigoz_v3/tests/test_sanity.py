"""Giriş məlumatının yoxlanması: kumulyativ sayğac, °F/K temperatur, mənfi istehlak, qısa data, qeyri-real israf."""
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from enerjigoz import data, pipeline  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
OTHER = [os.path.join(ROOT, 'data', 'demo_B_binasi.csv'),
         os.path.join(ROOT, '..', 'deliverables', 'test_data', 'Building59_2019_saatliq.csv'),
         os.path.join(ROOT, '..', 'deliverables', 'test_data', 'Building59_2020_saatliq.csv')]
SANITY_WORDS = ('kumulyativ', 'Farengeyt', 'kelvin', 'mənfi idi', 'qeyri-real', '60 gündən', 'yarısından')


def _csv(frame: pd.DataFrame, name: str) -> str:
    p = os.path.join(tempfile.gettempdir(), name)
    out = pd.DataFrame({'date': frame.ts.dt.strftime('%Y-%m-%d'), 'hour': frame.ts.dt.strftime('%H:00'),
                        'kwh': frame.kwh.values, 'temp': frame.temp.values, 'occ': frame.occ.values,
                        'daytype': np.where(frame.work, 'İş günü', 'Qeyri-iş günü')})
    out.to_csv(p, index=False, encoding='utf-8')
    return p


def _has(notes, word) -> bool:
    return any(word in n for n in notes)


@unittest.skipUnless(os.path.exists(SAMPLE), 'hakaton datası yoxdur')
class InputSanity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        full = data.load(SAMPLE)
        cls.q = full[full.date < '2025-04-01'].reset_index(drop=True)        # 90 days, Jan-Mar
        cls.ref = data.load(_csv(cls.q, 'eg_ref.csv'))
        cls.full = full

    def test_reference_slice_has_no_sanity_notes(self):
        self.assertEqual(len(self.ref), 90 * 24)
        self.assertFalse(self.ref.attrs['short'])
        for w in SANITY_WORDS:
            self.assertFalse(_has(self.ref.attrs['notes'], w), w)

    def test_cumulative_meter_is_differenced(self):
        x = self.q.copy()
        x['kwh'] = 100000 + x.kwh.cumsum()
        d = data.load(_csv(x, 'eg_cum.csv'))
        self.assertIn(data.CUMULATIVE_NOTE, d.attrs['notes'])
        m = self.ref.merge(d[['ts', 'kwh']], on='ts', suffixes=('', '_c'))
        self.assertGreaterEqual(len(m), 89 * 24)                 # only the first (now incomplete) day is lost
        self.assertTrue(np.allclose(m.kwh, m.kwh_c, atol=1e-6))

    def test_fahrenheit_and_kelvin_converted(self):
        # a whole year in °F (median ≈ 59 °F); a winter-only °F file (median < 45 °F) cannot be told from °C
        for name, f, word in (('eg_f.csv', lambda t: t * 1.8 + 32, 'Farengeyt'),
                              ('eg_k.csv', lambda t: t + 273.15, 'kelvin')):
            x = self.full.copy()
            x['temp'] = f(x.temp)
            d = data.load(_csv(x, name))
            self.assertTrue(_has(d.attrs['notes'], word), word)
            self.assertTrue(np.allclose(d.temp.values, self.full.temp.values, atol=1e-6), word)

    def test_impossible_temperature_raises(self):
        x = self.q.copy()
        x['temp'] = x.temp * 10 + 100
        with self.assertRaises(ValueError) as e:
            data.load(_csv(x, 'eg_badtemp.csv'))
        self.assertIn('Temperatur', str(e.exception))

    def test_rare_temperature_spikes_blanked(self):
        x = self.q.copy()
        x.loc[[100, 1000, 2000], 'temp'] = 999.0
        d = data.load(_csv(x, 'eg_spike.csv'))
        self.assertTrue(_has(d.attrs['notes'], 'qeyri-real'))
        self.assertLess(d.temp.max(), 40)
        self.assertEqual(len(d), len(self.ref))

    def test_negative_kwh_become_missing(self):
        x = self.q.copy()
        x.loc[[50, 500, 900, 1500, 2100], 'kwh'] = -5.0
        d = data.load(_csv(x, 'eg_neg.csv'))
        self.assertTrue(_has(d.attrs['notes'], 'mənfi idi'))
        self.assertGreaterEqual(d.kwh.min(), 0)
        self.assertEqual(len(d), len(self.ref) - 5)

    def test_short_data_flagged_by_loader_and_pipeline(self):
        x = self.q[self.q.date < '2025-02-10']                     # 40 days
        d = data.load(_csv(x, 'eg_short.csv'))
        self.assertTrue(d.attrs['short'])
        self.assertIn(data.SHORT_NOTE, d.attrs['notes'])
        raw = x.reset_index(drop=True).copy()
        raw.attrs = {}
        r = pipeline.run(raw, 'Qısa')                               # a table passed directly, not via data.load
        self.assertTrue(r.df.attrs['short'])
        self.assertIn(data.SHORT_NOTE, r.df.attrs['notes'])
        self.assertEqual(len(r.summary), 3)                         # numbers are still computed, UI hides them

    def test_implausible_waste_share_noted(self):
        x = self.ref.copy()
        bad = x.date.dt.day % 3 == 0                               # every third day 10x too large (wrong unit)
        x.loc[bad, 'kwh'] *= 10
        r = pipeline.run(x, 'Səhv')
        self.assertIn(pipeline.WASTE_SHARE_NOTE, r.df.attrs['notes'])
        r0 = pipeline.run(self.ref.copy(), 'Normal')
        self.assertNotIn(pipeline.WASTE_SHARE_NOTE, r0.df.attrs['notes'])

    def test_other_real_files_unaffected(self):
        for p in OTHER:
            if not os.path.exists(p):
                continue
            d = data.load(p)
            self.assertFalse(d.attrs['short'], p)
            for w in SANITY_WORDS:
                self.assertFalse(_has(d.attrs['notes'], w), f'{p}: {w}')


if __name__ == '__main__':
    unittest.main()
