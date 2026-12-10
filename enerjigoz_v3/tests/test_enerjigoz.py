"""Run:  python -m unittest discover -s tests -v"""
import os
import sys
import tempfile
import unittest

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from enerjigoz import baseline, pipeline  # noqa: E402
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

    def test_no_engineer_checklist_and_no_drift_in_building_a(self):
        """Every A episode matches a fingerprint and the night base load is stable: no extra alarms."""
        self.assertEqual(int(self.r.alerts.inspection.notna().sum()), 0)
        self.assertFalse(self.r.baseload['detected'])


class EngineerInspection(unittest.TestCase):
    """Waste the catalogue cannot explain must reach an engineer with a checklist, not a wrong confident cause."""

    @classmethod
    def setUpClass(cls):
        import numpy as np
        from enerjigoz import data
        df, _ = make_building(inject_waste=False)
        p = os.path.join(tempfile.gettempdir(), 'eg_clean.csv')
        df.to_csv(p, index=False)
        cls.clean = data.load(p)
        cls.np = np

    def test_constant_24h_load_gets_checklist(self):
        x = self.clean.copy()
        x.loc[x.date.between('2025-03-03', '2025-03-21'), 'kwh'] += 12          # e.g. a leak or equipment left on
        r = pipeline.run(x, 'Sintetik')
        hit = r.alerts[r.alerts.inspection.notna()]
        self.assertFalse(hit.empty)
        self.assertEqual(hit.inspection.iloc[0]['area'], 'baseload')
        self.assertIn('MÜHƏNDİS YOXLAMASI', hit.message.iloc[0])

    def test_slow_night_load_growth_is_detected(self):
        x = self.clean.copy()
        night = x.kwh[~x.work].mean()
        x['kwh'] = x.kwh + self.np.clip((x.ts - pd.Timestamp('2025-06-01')).dt.days / 60, 0, 1) * 0.2 * night
        b = pipeline.run(x, 'Sintetik').baseload
        self.assertTrue(b['detected'])
        self.assertTrue(pd.Timestamp('2025-06-01') <= b['start'] <= pd.Timestamp('2025-09-30'))
        self.assertIn('MÜHƏNDİS YOXLAMASI', pipeline.baseload_text(b, 'Sintetik'))

    def test_clean_building_has_no_drift(self):
        self.assertFalse(pipeline.run(self.clean, 'Sintetik').baseload['detected'])


class LoadShift(unittest.TestCase):
    """A building whose load drifts strongly during the year (tenants leave, lockdown, retrofit) must not have its
    baseline cleaned away until little is left; the fit falls back to a capped exclusion and the reader is warned.
    Real case: LBNL Building 59 (2019: 94% of working days excluded, 2020: weekend model collapsed to zero)."""

    @classmethod
    def setUpClass(cls):
        from enerjigoz import data
        df, _ = make_building(inject_waste=False)
        p = os.path.join(tempfile.gettempdir(), 'eg_clean_shift.csv')
        df.to_csv(p, index=False)
        cls.clean = data.load(p)
        cls.shift = cls.clean.copy()
        x = cls.shift
        frac = (x.ts - x.ts.min()).dt.total_seconds() / (x.ts.max() - x.ts.min()).total_seconds()
        x['kwh'] = x.kwh * (1 - 0.45 * frac)                # load falls steadily by 45% over the year

    def test_clean_building_needs_no_fallback(self):
        r = pipeline.run(self.clean.copy(), 'Sintetik')
        self.assertEqual(r.bl.capped, [])
        self.assertFalse(any('kəskin dəyişib' in n for n in r.df.attrs.get('notes', [])))

    def test_drifting_building_is_capped_and_reported(self):
        x = self.shift.copy()
        before = baseline._fit(x, 6, 3.0, 1, cap=None)          # the plain fit loses most WO days
        n_wo = x[baseline.regime_of(x) == 'WO'].date.nunique()
        self.assertGreater(len(before.excluded['WO']) / n_wo, baseline.BROKEN_SHARE)
        r = pipeline.run(x, 'Sintetik')
        self.assertIn('WO', r.bl.capped)
        self.assertTrue(any('kəskin dəyişib' in n for n in r.df.attrs['notes']))
        for k in ('WH', 'WO', 'NW'):
            share = len(r.bl.excluded[k]) / r.df[baseline.regime_of(r.df) == k].date.nunique()
            self.assertLessEqual(share, baseline.MAX_EXCLUDE + 0.01, k)
            self.assertLess(abs(r.bl.metrics[k]['nmbe_pct']), 20, k)

    def test_everything_excluded_does_not_crash(self):
        import numpy as np
        x = self.clean[self.clean.work & self.clean.h.between(8, 17)].head(300)
        beta, s = baseline._bisquare(np.ones((300, 2)), x.kwh.values, np.zeros(300))
        self.assertTrue((beta == 0).all() and np.isnan(s))



class FileFormats(unittest.TestCase):
    """Judges may hand over a differently formatted file: it must load to the same table, or fail with a clear message."""

    K, T = 'Elektrik enerjisi sərfiyyatı (kVt·saat)', 'Xarici temperatur (°C)'

    @classmethod
    def setUpClass(cls):
        import numpy as np
        from enerjigoz import data
        cls.np, cls.data = np, data
        cls.dir = tempfile.mkdtemp()
        ref = data.load(SAMPLE)
        cls.q1 = ref[ref.date < '2025-04-01'].reset_index(drop=True)          # 90 days incl. weekends and holidays
        q = cls.q1
        cls.az = pd.DataFrame({
            'Tarix': q.date.dt.strftime('%d.%m.%Y'), 'Saat': q.h.map(lambda h: f'{h}:00'),
            cls.K: q.kwh.round(3), cls.T: q.temp.round(2), 'İşçi sayı': q.occ,
            'İş / qeyri-iş günü': np.where(q.work, 'İş günü', 'Qeyri-iş günü')})

    def _write(self, df, name, **kw):
        p = os.path.join(self.dir, name)
        df.to_csv(p, index=False, **kw)
        return p

    def _assert_same(self, got, work=True):
        self.assertEqual(len(got), len(self.q1))
        self.assertTrue(self.np.allclose(got.kwh, self.q1.kwh, atol=0.01))
        self.assertTrue(self.np.allclose(got.temp, self.q1.temp, atol=0.01))
        self.assertTrue((got.ts.values == self.q1.ts.values).all())
        if work:
            self.assertTrue((got.work.values == self.q1.work.values).all())

    def test_semicolon_and_decimal_comma(self):
        t = self.az.copy()
        for c in (self.K, self.T):
            t[c] = t[c].astype(str).str.replace('.', ',', regex=False)
        self._assert_same(self.data.load(self._write(t, 'a.csv', sep=';', encoding='utf-8-sig')))

    def test_windows_1251_encoding_and_ascii_headers(self):
        t = self.az.rename(columns={self.K: 'kvt saat', self.T: 'temperatur', 'İşçi sayı': 'isci sayi', 'İş / qeyri-iş günü': 'gun'})
        t['gun'] = self.np.where(self.q1.work, 'Is gunu', 'Qeyri-is gunu')
        self._assert_same(self.data.load(self._write(t, 'b.csv', sep=';', encoding='cp1251')))

    def test_missing_day_type_is_derived_and_reported(self):
        got = self.data.load(self._write(self.az.drop(columns='İş / qeyri-iş günü'), 'c.csv'))
        self._assert_same(got)                                   # weekday rule + turnstile-based holidays
        self.assertTrue(any('Gün növü' in n for n in got.attrs['notes']))

    def test_single_timestamp_and_english_names(self):
        q = self.q1
        e = pd.DataFrame({'timestamp': q.ts.dt.strftime('%Y-%m-%d %H:%M:%S'), 'energy_kwh': q.kwh, 'outdoor_temperature': q.temp,
                          'occupancy': q.occ, 'workday': q.work})
        self._assert_same(self.data.load(self._write(e, 'd.csv')))

    def test_quarter_hour_readings_are_summed(self):
        q, rows = self.q1, []
        for k in range(4):
            rows.append(pd.DataFrame({'timestamp': (q.ts + pd.Timedelta(minutes=15 * k)).dt.strftime('%d.%m.%Y %H:%M'),
                                      'energy_kwh': q.kwh / 4, 'temp': q.temp, 'occ': q.occ, 'work': q.work}))
        e = pd.concat(rows)
        e = e.iloc[self.np.argsort(pd.to_datetime(e.timestamp, dayfirst=True).values, kind='stable')]
        got = self.data.load(self._write(e, 'e.csv'))
        self._assert_same(got)
        self.assertTrue(any('yığıldı' in n for n in got.attrs['notes']))

    def test_hour_ending_labels_1_to_24(self):
        t = self.az.copy(); t['Saat'] = self.q1.h + 1
        self._assert_same(self.data.load(self._write(t, 'f.csv')))

    def test_excel_second_sheet_header_below_title(self):
        p = os.path.join(self.dir, 'g.xlsx')
        x = self.az.copy(); x['Tarix'] = self.q1.date.values; x['Saat'] = self.q1.h.values
        with pd.ExcelWriter(p) as w:
            pd.DataFrame({'a': ['Hesabat', 'Bina X']}).to_excel(w, sheet_name='Info', index=False, header=False)
            x.to_excel(w, sheet_name='Data', index=False, startrow=4)
        self._assert_same(self.data.load(p))

    def test_blank_and_text_cells_and_incomplete_days(self):
        t = self.az.copy().astype({self.K: object, self.T: object})
        t.loc[500:519, self.K] = ''; t.loc[900:904, self.T] = 'n/a'; t = t.drop(index=range(1200, 1215))
        got = self.data.load(self._write(t, 'h.csv'))
        self.assertLess(len(got), len(self.q1))
        self.assertEqual(int(got.kwh.isna().sum()), 0)
        self.assertTrue(got.groupby('date').ts.count().min() >= self.data.FULL_DAY_HOURS)
        self.assertTrue(got.attrs['notes'])

    def test_clear_errors(self):
        for df, word in ((self.az.drop(columns=self.T), 'sütun'), (self.az.iloc[:72], '14')):
            with self.assertRaises(ValueError) as cm:
                self.data.load(self._write(df, 'x.csv'))
            self.assertIn(word, str(cm.exception))

    def test_day_type_column_that_makes_no_sense(self):
        t = self.az.copy(); t['İş / qeyri-iş günü'] = 'Qeyri-iş günü'
        with self.assertRaises(ValueError) as cm:
            self.data.load(self._write(t, 'y.csv'))
        self.assertIn('iş günü', str(cm.exception))
        t['İş / qeyri-iş günü'] = 'İş günü'
        got = self.data.load(self._write(t, 'z.csv'))
        self.assertTrue(any('qeyri-iş günü kimi işarələnməyib' in n for n in got.attrs['notes']))

    def test_messy_full_year_file_gives_same_result_as_original(self):
        from enerjigoz import data
        ref = data.load(SAMPLE)
        t = pd.DataFrame({'Tarix': ref.date.dt.strftime('%d.%m.%Y'), 'Saat': ref.h.map(lambda h: f'{h}:00'),
                          self.K: ref.kwh.round(3).astype(str).str.replace('.', ',', regex=False),
                          self.T: ref.temp.round(2).astype(str).str.replace('.', ',', regex=False), 'İşçi sayı': ref.occ})
        got = pipeline.run(self._write(t, 'full.csv', sep=';', encoding='utf-8-sig'))
        want = pipeline.run(SAMPLE)
        a, b = got.summary.set_index('scenario').total_kwh, want.summary.set_index('scenario').total_kwh
        self.assertTrue(((a - b).abs() / b < 0.01).all(), (a.to_dict(), b.to_dict()))
        self.assertEqual(len(got.alerts), len(want.alerts))


class GeminiReviewFixes(unittest.TestCase):
    """Points raised in an external review: working hours come from the file, and the morning-peak claim in the
    heater message is measured, not assumed."""

    @classmethod
    def setUpClass(cls):
        from enerjigoz import data
        cls.data = data
        cls.A = pipeline.run(SAMPLE)
        cls.dir = tempfile.mkdtemp()

    def test_hackathon_hours_read_from_file_are_08_to_17(self):
        df = self.data.load(SAMPLE)
        self.assertEqual(baseline.work_hours(df), list(range(8, 18)))
        self.assertFalse(any('İş saatları' in n for n in df.attrs['notes']))

    def test_other_schedule_is_taken_from_hour_type_column(self):
        import numpy as np
        ref = self.data.load(SAMPLE)
        q = ref[ref.date < '2025-03-01']
        lab = np.where(~q.work, 'Qeyri-iş günü', np.where(q.h.between(9, 17), 'İş saatı', 'Qeyri-iş saatı'))
        t = pd.DataFrame({'Tarix': q.date.dt.strftime('%Y-%m-%d'), 'Saat': q.h.map(lambda h: f'{h:02d}:00'),
                          'Elektrik enerjisi sərfiyyatı (kVt·saat)': q.kwh, 'İş / qeyri-iş günü':
                          np.where(q.work, 'İş günü', 'Qeyri-iş günü'), 'İş / qeyri-iş saatı': lab,
                          'Xarici temperatur (°C)': q.temp, 'İşçi sayı': q.occ})
        p = os.path.join(self.dir, 'nine_to_six.csv')
        t.to_csv(p, index=False, encoding='utf-8-sig')
        df = self.data.load(p)
        self.assertEqual(baseline.work_hours(df), list(range(9, 18)))
        self.assertTrue(any('09:00–18:00' in n for n in df.attrs['notes']))
        reg = baseline.regime_of(df)
        self.assertTrue((reg[(df.work & (df.h == 8)).values] == 'WO').all())
        self.assertTrue((reg[(df.work & (df.h == 9)).values] == 'WH').all())
        # a file without the column keeps the 08-17 default
        p2 = os.path.join(self.dir, 'no_hourtype.csv')
        t.drop(columns='İş / qeyri-iş saatı').to_csv(p2, index=False, encoding='utf-8-sig')
        self.assertEqual(baseline.work_hours(self.data.load(p2)), list(range(8, 18)))

    def test_heater_message_states_measured_morning_peak(self):
        h = self.A.alerts[self.A.alerts.code == 'HEATER']
        self.assertFalse(h.empty)
        first = h.sort_values('start').iloc[0]
        self.assertTrue(first.morning_peak)
        self.assertEqual(first.peak_hour, 9)
        self.assertIn('09:00-da ən yüksəkdir', first.message)
        for m in self.A.alerts.message:
            self.assertNotIn('səhər 09:00-da pik edir', m)        # no unverified claim left in the catalogue

    def test_flat_heater_excess_says_no_morning_peak(self):
        df, _ = make_building()                                   # injected heater: same +35 kWh every working hour
        p = os.path.join(self.dir, 'flat.csv')
        df.to_csv(p, index=False)
        r = pipeline.run(p, 'Sintetik')
        h = r.alerts[r.alerts.code == 'HEATER']
        self.assertFalse(h.empty)
        self.assertFalse(bool(h.iloc[0].morning_peak))
        self.assertIn('səhər piki yoxdur', h.iloc[0].message)


if __name__ == '__main__':
    unittest.main()
