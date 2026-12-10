"""Baza modelin dəqiqlik hesabatı: öyrədilən günlər, bütün günlər, ay-ay çarpaz yoxlama (leave-one-month-out)."""
import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from enerjigoz import pipeline, validate  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')


@unittest.skipUnless(os.path.exists(SAMPLE), 'hakaton datası yoxdur')
class AccuracyReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(SAMPLE)
        cls.rep = validate.accuracy_report(cls.r)

    def test_keys_and_finite_numbers(self):
        for reg in ('WH', 'WO', 'NW'):
            self.assertIn(reg, self.rep)
            for view in ('train', 'all', 'lomo'):
                m = self.rep[reg][view]
                for k in ('cvrmse_pct', 'nmbe_pct'):
                    self.assertTrue(math.isfinite(m[k]), f'{reg} {view} {k}')
                self.assertGreater(m['hours'], 0)
        self.assertEqual(self.rep['months'], 12)
        self.assertIsInstance(self.rep['text'], str)
        self.assertIn('CV(RMSE)', self.rep['text'])

    def test_train_view_equals_engine_metrics(self):
        for reg in ('WH', 'WO', 'NW'):
            self.assertAlmostEqual(self.rep[reg]['train']['cvrmse_pct'], self.r.bl.metrics[reg]['cvrmse_pct'], places=6)
            self.assertAlmostEqual(self.rep[reg]['train']['nmbe_pct'], self.r.bl.metrics[reg]['nmbe_pct'], places=6)
            self.assertEqual(self.rep[reg]['train']['hours'], self.r.bl.metrics[reg]['hours'])

    def test_lomo_and_all_days_ranges(self):
        wh = self.rep['WH']
        self.assertTrue(5 <= wh['lomo']['cvrmse_pct'] <= 15, wh['lomo'])
        self.assertLessEqual(abs(wh['lomo']['nmbe_pct']), 10)
        # waste days make the all-day error larger than on the training days
        self.assertGreater(wh['all']['cvrmse_pct'], wh['train']['cvrmse_pct'])
        self.assertGreaterEqual(wh['lomo']['cvrmse_pct'], wh['train']['cvrmse_pct'] - 0.5)


if __name__ == '__main__':
    unittest.main()
