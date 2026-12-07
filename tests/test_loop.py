"""Qapalı dövrə: operator cavabı → tədbir tarixi → qənaət aktı; yanlış həyəcan → susdurma.   python -m unittest tests.test_loop -v"""
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import loop, mv  # noqa: E402


def _prep(stop_day: int, rate: float = 100.0, n: int = 60, start: int = 10, end: int | None = None):
    """Gündəlik artıq: start-dan stop_day-a qədər `rate`, qalanı ±5 küy. end: datadakı tapıntının sonu."""
    days = pd.date_range('2025-03-01', periods=n, freq='D')
    rng = np.random.default_rng(0)
    x = rng.normal(0, 5, n)
    x[start:stop_day] += rate
    d = pd.Series(x, index=days)
    e = days[(end if end is not None else stop_day) - 1]
    return dict(no=1, start=days[start], end=e, part='gecə', code='NIGHT_AC', cause='Gecə kondisioner: test',
                waste_kwh=float(d[start:stop_day].sum()), daily=d, sigma=5.0, pre_rate=rate, data_end=days[-1]), days


class Act(unittest.TestCase):
    def test_intervention_after_waste_stops_confirms(self):
        p, days = _prep(stop_day=25)
        a = mv.act_from(p, as_of=days[40], intervention=days[24])
        self.assertEqual(a['status'], 'təsdiqləndi')
        self.assertGreater(a['avoided_kwh'], 1000)
        self.assertIn('Tədbir:', mv.act_text(a, 'A'))

    def test_intervention_but_waste_continues_is_not_confirmed(self):
        # operator "düzəldildi" dedi (gün 15), amma israf gün 25-ə qədər davam edir → akt təsdiqlənmir
        p, days = _prep(stop_day=25)
        a = mv.act_from(p, as_of=days[24], intervention=days[15])
        self.assertEqual(a['status'], 'təsdiqlənmədi')
        self.assertIn('TƏDBİR İŞLƏMƏDİ', loop.failed_text(a, 'A'))

    def test_waits_until_enough_days_after_intervention(self):
        p, days = _prep(stop_day=25)
        self.assertEqual(mv.act_from(p, as_of=days[26], intervention=days[24])['status'], 'gözlənilir')

    def test_no_intervention_keeps_old_behaviour(self):
        p, days = _prep(stop_day=25)
        a0 = mv.act_from(p)
        self.assertEqual(a0['status'], 'təsdiqləndi')
        self.assertIsNone(a0['intervention'])


class State(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.alerts = pd.DataFrame({
            'alarm': pd.to_datetime(['2025-06-10', '2025-06-18', '2025-07-20']),
            'start': pd.to_datetime(['2025-06-09', '2025-06-17', '2025-07-19']),
            'end': pd.to_datetime(['2025-06-14', '2025-06-20', '2025-07-25']),
            'seg': ['WO', 'WO', 'WO'], 'code': ['NIGHT_AC'] * 3, 'code_initial': ['NIGHT_AC'] * 3})
        self.table = pd.DataFrame({'start': pd.to_datetime(['2025-06-09', '2025-07-19']),
                                   'end': pd.to_datetime(['2025-06-14', '2025-07-25']), 'part': ['gecə', 'gecə']})

    def test_found_maps_alert_to_official_row(self):
        loop.record(self.d, '20250610-WO', loop.FOUND, 'Nüsrət', '2025-06-12', 'telegram')
        iv = loop.interventions(loop.load(self.d), self.table, self.alerts)
        self.assertEqual(list(iv), [0])
        self.assertEqual(iv[0]['day'], pd.Timestamp('2025-06-12'))

    def test_escalation_button_refers_to_base_alert(self):
        loop.record(self.d, 'E20250610-WO', loop.FOUND, 'X', '2025-06-13')
        self.assertEqual(loop.verdict(loop.load(self.d), '20250610-WO'), loop.FOUND)

    def test_false_alarm_suppresses_similar_for_14_days(self):
        loop.record(self.d, '20250610-WO', loop.FALSE, 'İlkin', '2025-06-11')
        acts = loop.load(self.d)
        a2, a3 = self.alerts.iloc[1], self.alerts.iloc[2]
        self.assertIsNotNone(loop.suppressed(acts, self.alerts, a2))     # 7 gün sonra — susdurulur
        self.assertIsNone(loop.suppressed(acts, self.alerts, a3))        # 39 gün sonra — yox

    def test_stats_and_sent_marks(self):
        loop.record(self.d, '20250610-WO', loop.FOUND, 'A', '2025-06-12')
        loop.record(self.d, '20250618-WO', loop.FALSE, 'B', '2025-06-19')
        loop.mark_sent(self.d, '20250610-WO', 'akt0')
        acts = loop.load(self.d)
        self.assertEqual(loop.stats(acts)['precision'], 0.5)
        self.assertIn('akt0', acts['20250610-WO']['sent'])
        # sonrakı cavab əvvəlkini əvəz edir, göndərmə qeydləri qalır
        loop.record(self.d, '20250610-WO', loop.NOTFOUND, 'A', '2025-06-13')
        e = loop.load(self.d)['20250610-WO']
        self.assertEqual(e['verdict'], loop.NOTFOUND)
        self.assertEqual(len(e['history']), 1)
        self.assertIn('akt0', e['sent'])


if __name__ == '__main__':
    unittest.main()
