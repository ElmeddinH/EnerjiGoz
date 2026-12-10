"""Tapıntılar cədvəli (rəsmi format): sütunlar, günün hissəsi, kVt·saat, birləşdirmə, fayla yazma."""
import os
import sys
import tempfile
import unittest

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from enerjigoz import data, pipeline, table  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
OFFICIAL = ['№', 'Başlanğıc tarixi', 'Son tarix', 'Günün hissəsi', 'Artıq istehlak, kVt·saat',
            'Ehtimal olunan səbəb', 'Sübut (qısa)']


@unittest.skipUnless(os.path.exists(SAMPLE), 'hakaton datası yoxdur')
class SampleTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(SAMPLE)
        cls.t = table.findings_table(cls.r)

    def test_official_columns_and_values(self):
        t = self.t
        self.assertEqual(list(t.columns), OFFICIAL)
        self.assertEqual(list(t['№']), list(range(1, len(t) + 1)))
        self.assertTrue(t['Günün hissəsi'].isin(table.PARTS).all())
        self.assertTrue(t['Sübut (qısa)'].str.contains(r'\d').all())
        self.assertTrue((t['Ehtimal olunan səbəb'].str.len() > 5).all())
        self.assertTrue(t['Başlanğıc tarixi'].str.fullmatch(r'\d{4}-\d{2}-\d{2}').all())
        self.assertTrue((t['Başlanğıc tarixi'] <= t['Son tarix']).all())
        self.assertEqual(list(t['Başlanğıc tarixi']), sorted(t['Başlanğıc tarixi']))

    def test_seven_episodes_plus_weekend_with_engine_kwh(self):
        t = self.t
        self.assertEqual(len(t), 8)
        wh = t[t['Günün hissəsi'] == 'iş saatları']
        self.assertEqual(len(wh), 7)
        big = self.r.alerts[self.r.alerts.severity != 'məlumat']
        self.assertEqual(sorted(wh['Artıq istehlak, kVt·saat']), sorted(round(x) for x in big.excess_kwh))
        wk = t[t['Günün hissəsi'] == 'qeyri-iş günü']
        self.assertEqual(len(wk), 1)
        self.assertEqual(int(wk['Artıq istehlak, kVt·saat'].iloc[0]), 19241)
        self.assertEqual((wk['Başlanğıc tarixi'].iloc[0], wk['Son tarix'].iloc[0]), ('2025-01-01', '2025-12-31'))
        self.assertIn('46,3', wk['Sübut (qısa)'].iloc[0])
        heater = t[t['Ehtimal olunan səbəb'].str.startswith('Fərdi elektrik qızdırıcıları')]
        self.assertTrue(heater['Ehtimal olunan səbəb'].str.contains('səhər').all())

    def test_max_rows_keeps_largest(self):
        t = table.findings_table(self.r, max_rows=3)
        self.assertEqual(len(t), 3)
        self.assertEqual(sorted(t['Artıq istehlak, kVt·saat']), [18602, 19241, 22519])

    def test_export_csv_and_xlsx(self):
        d = tempfile.mkdtemp()
        for name in ('t.csv', 't.xlsx'):
            p = os.path.join(d, name)
            table.export(self.r, p)
            back = pd.read_csv(p, encoding='utf-8-sig') if name.endswith('.csv') else pd.read_excel(p)
            self.assertEqual(list(back.columns), OFFICIAL)
            self.assertEqual(list(back['Artıq istehlak, kVt·saat']), list(self.t['Artıq istehlak, kVt·saat']))
        with open(os.path.join(d, 't.csv'), 'rb') as f:
            self.assertTrue(f.read(3) == b'\xef\xbb\xbf')
        with self.assertRaises(ValueError):
            table.export(self.r, os.path.join(d, 't.txt'))


@unittest.skipUnless(os.path.exists(SAMPLE), 'hakaton datası yoxdur')
class InjectedOffHoursFaults(unittest.TestCase):
    """Faults outside working hours must get the right official part of the day and about the right kWh."""

    @classmethod
    def setUpClass(cls):
        df = data.load(SAMPLE)
        cls.truth = []
        for name, a, b, mask, kw in (
                ('səhər tezdən', '2025-03-01', '2025-03-31', df.work & df.h.between(5, 7), 60),
                ('axşam', '2025-10-01', '2025-10-31', df.h.between(18, 22), 50),
                ('bütün gün', '2025-12-08', '2025-12-21', df.h >= 0, 30)):
            m = mask & df.date.between(a, b)
            df.loc[m, 'kwh'] += kw
            days = df[m].date
            cls.truth.append((name, days.min(), days.max(), kw * int(m.sum())))
        cls.r = pipeline.run(df, 'Test')
        cls.t = table.findings_table(cls.r)

    def test_parts_kwh_and_periods(self):
        t = self.t.copy()
        t['s'], t['e'] = pd.to_datetime(t['Başlanğıc tarixi']), pd.to_datetime(t['Son tarix'])
        for part, a, b, kwh in self.truth:
            hit = t[(t.s <= b) & (t.e >= a) & (t['Günün hissəsi'] != 'iş saatları') & ((t.e - t.s).dt.days < 300)]
            self.assertEqual(len(hit), 1, f'{part}: {hit.to_dict("records")}')
            h = hit.iloc[0]
            self.assertEqual(h['Günün hissəsi'], part)
            self.assertAlmostEqual(h['Artıq istehlak, kVt·saat'] / kwh, 1.0, delta=0.3, msg=part)
            self.assertLessEqual((h.e - h.s).days + 1, 2 * ((b - a).days + 1), part)
        # the working-hour half of the 24 h load is not a second row
        dec = t[(t.s <= pd.Timestamp('2025-12-21')) & (t.e >= pd.Timestamp('2025-12-08')) & ((t.e - t.s).dt.days < 300)]
        self.assertEqual(list(dec['Günün hissəsi']), ['bütün gün'])

    def test_sample_rows_unchanged_besides_faults(self):
        self.assertEqual(int((self.t['Günün hissəsi'] == 'iş saatları').sum()), 7)


if __name__ == '__main__':
    unittest.main()
