"""Hakaton rəqəmlərinin kilidi: mühərrik dəyişməyib (təqdimat, cədvəl və Excel bu rəqəmlərə əsaslanır)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from enerjigoz import pipeline  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), '..', 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')


class HackathonReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(DATA)

    def test_savings_scenarios(self):
        s = self.r.summary.set_index('scenario').total_kwh.round(1).to_dict()
        self.assertEqual(s, {'konservativ': 43446.3, 'baza': 76584.0, 'yüksək': 83127.2})

    def test_alerts(self):
        a = self.r.alerts
        self.assertEqual(len(a), 14)
        big = a[a.severity != 'məlumat']
        self.assertEqual(len(big), 7)
        self.assertEqual([round(x) for x in big.excess_kwh], [5537, 590, 13001, 22519, 4918, 18602, 9763])
        self.assertEqual(list(big.code), ['HEATER', 'HEATER', 'SIMUL_HC', 'CHILLER_DEGRADE',
                                          'COOL_SETPOINT', 'COOL_SETPOINT', 'OVERHEAT'])

    def test_year_waste_and_weekend(self):
        d = self.r.daily
        self.assertEqual(round(d.excess.clip(lower=0)[d.z > 2].sum()), 78652)
        self.assertEqual(round(self.r.weekend['excess_kwh_year']), 19241)
        self.assertEqual(round(self.r.weekend['gap_kw'], 1), 6.4)


if __name__ == '__main__':
    unittest.main()
