"""demo-11: EnerjiGöz v3 mühərriki (voltiz/engine_v3) — münsif v3 dataseti rəsmi cədvəli gozlenilen_v3.csv ilə 7 sütunda eynidir;
A/B binaları köhnə mühərriklə qalır; VOLTIZ_ENGINE=enerjigoz v3-ü söndürür (geri qaytarma)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import engine, forensics, ingest  # noqa: E402
from voltiz.baseline import fit_baseline_cached  # noqa: E402

V3 = ROOT / "enerjigoz_v3" / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx"
EXP = ROOT / "tests" / "fixtures_v3" / "gozlenilen_v3.csv"


@unittest.skipUnless(V3.exists(), "v3 dataseti yoxdur")
class TestEngineV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bds = ingest.load_building_dataset(V3, building_name="Münsif binası", area_m2=27900.0, floors=12, rooms_per_floor=55)
        cls.model, _ = fit_baseline_cached(cls.bds.df, ROOT / "data" / "model_cache")
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "", "VOLTIZ_V3": "1"}):
            cls.bundle = forensics.run_forensics(cls.bds, cls.model)

    def test_v3_secilir_yalniz_munsif_ucun(self):
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "", "VOLTIZ_V3": "1"}):
            self.assertTrue(engine.use_v3(self.bds))
            a = ingest.BuildingDataset(df=self.bds.df, source_filename="Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
            self.assertFalse(engine.use_v3(a))
            self.assertFalse(engine.use_v3(self.bds, "enerjigoz"))
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "enerjigoz"}):
            self.assertFalse(engine.use_v3(self.bds))  # geri qaytarma
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "", "VOLTIZ_V3": "0"}):
            self.assertFalse(engine.use_v3(self.bds))

    def test_resmi_cedvel_gozlenilen_ile_eynidir(self):
        self.assertEqual(self.bundle.engine, "enerjigoz3")
        df = self.bundle.official_dataframe()
        exp = pd.read_csv(EXP, encoding="utf-8-sig")
        self.assertEqual(len(df), 25)
        self.assertEqual(int(df.iloc[:, 4].sum()), 183298)
        self.assertEqual(df.astype(str).values.tolist(), exp.astype(str).values.tolist())

    def test_qenaet_ssenarileri(self):
        s = {x["scenario"]: x for x in self.bundle.engine_summary}
        self.assertEqual(round(s["baza"]["total_kwh"]), 146833)
        self.assertEqual(round(s["baza"]["azn"]), 18354)
        self.assertEqual(round(s["konservativ"]["azn"]), 10075)


if __name__ == "__main__":
    unittest.main()
