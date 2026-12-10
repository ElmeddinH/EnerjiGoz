"""M3: «otaq başına N Vt (M otaq)» sübutda yalnız otaq sayı verilibsə (şərti 12×55 = 660 ilə yox). Rəqəmlər dəyişmir."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, engine, ingest  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"


class TestOtaq(unittest.TestCase):
    def test_regex_yalniz_otaq_ifadesi(self) -> None:
        s = "9 gün, 08–17 saatlarında orta +59.5 kVt; orta temperatur 5 °C; otaq başına 90 Vt (660 otaq)"
        self.assertEqual(engine._ROOM_RE.sub("", s), "9 gün, 08–17 saatlarında orta +59.5 kVt; orta temperatur 5 °C")
        self.assertEqual(engine._ROOM_RE.sub("", "otaq sayı yoxdur"), "otaq sayı yoxdur")

    def test_a_otaq_verilmeyib_subutda_yoxdur(self) -> None:
        bds = ingest.load_building_dataset(A)
        self.assertFalse(bds.rooms_given)
        self.assertTrue(ingest.load_building_dataset(A, floors=8, rooms_per_floor=40).rooms_given)
        b = engine.run_forensics_eg(bds, baseline.fit_baseline_cached(bds.df, ROOT / "data" / "model_cache")[0])
        self.assertEqual(len(b.findings), 7)
        self.assertAlmostEqual(sum(f.waste_kwh for f in b.findings), 93964.4, delta=1.0)
        for f in b.findings:
            self.assertNotIn("otaq başına", f.evidence_text)
        self.assertNotIn("otaq başına", " ".join(b.official_dataframe()["Sübut (qısa)"]))


if __name__ == "__main__":
    unittest.main()
