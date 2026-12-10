"""T35: xronik cədvəl israfı detektoru (forensics.chronic_schedule_items / add_chronic_findings)."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voltiz import forensics  # noqa: E402


def _hourly(extra_kw: float = 0.0, extra_hours=(6, 7), occ_zero: bool = False, seed: int = 7) -> pd.DataFrame:
    """Sintetik il: gecə bazası 30 kVt, yük = baza + 0.4·insan + küy; iş günləri B.e.–C.; istəyə görə hər iş günü
    `extra_hours` saatlarında +extra_kw (xronik cədvəl israfı)."""
    rng = np.random.default_rng(seed)
    ts = pd.date_range("2025-01-01", "2025-12-31 23:00", freq="h")
    h = ts.hour.to_numpy()
    work = ts.day_of_week.to_numpy() < 5
    shape = np.zeros(24)
    shape[8:18] = 1.0
    shape[7], shape[18] = 0.3, 0.3
    occ = np.where(work, np.round(200 * shape[h] * rng.uniform(0.85, 0.95, len(ts))), 0) + rng.integers(2, 5, len(ts))
    if occ_zero:
        occ = np.zeros(len(ts), int)
    kwh = 30.0 + 0.4 * occ + rng.normal(0, 1.0, len(ts))
    inj = work & np.isin(h, list(extra_hours))
    kwh = kwh + np.where(inj, extra_kw, 0.0)
    df = pd.DataFrame({"ts": ts, "date": ts.normalize(), "h": h, "kwh": kwh, "occ": occ, "work": work})
    df["res"] = np.where(inj, extra_kw, 0.0)  # baza modelinin qalığı (measured_excess üçün)
    return df


class XronikTest(unittest.TestCase):
    def test_tapilir_bir_setir(self):
        df = _hourly(extra_kw=40.0)
        items = forensics.chronic_schedule_items(df)
        self.assertEqual(len(items), 1, items)
        it = items[0]
        self.assertEqual(it["code"], "CHRONIC_SCHED")
        self.assertEqual(it["part"], "səhər tezdən")
        self.assertEqual(it["hours"], [6, 7])
        self.assertTrue(it["wd_in"])
        self.assertFalse(it["nw_in"])
        n_wd = int(df[df["work"] & (df["h"] == 6)]["date"].nunique())
        self.assertAlmostEqual(it["kwh"], 40.0 * 2 * n_wd, delta=0.1 * 40.0 * 2 * n_wd)
        self.assertIn("06:00-da orta", it["evidence"])
        self.assertIn("iş günlərinin", it["evidence"])

    def test_axsam_ayri_setir(self):
        df = _hourly(extra_kw=40.0, extra_hours=(6, 19, 20))
        items = forensics.chronic_schedule_items(df)
        self.assertEqual([(i["part"], i["hours"]) for i in items], [("səhər tezdən", [6]), ("axşam", [19, 20])])

    def test_temiz_bina_bos(self):
        self.assertEqual(forensics.chronic_schedule_items(_hourly(extra_kw=0.0)), [])

    def test_kicik_artiq_bos(self):
        # +5 kVt < 30% gözlənilən (≈ 30 kVt) → xronik deyil
        self.assertEqual(forensics.chronic_schedule_items(_hourly(extra_kw=5.0)), [])

    def test_insan_sayi_yoxdur_bos(self):
        self.assertEqual(forensics.chronic_schedule_items(_hourly(extra_kw=40.0, occ_zero=True)), [])

    def test_ikiqat_sayilmir(self):
        df = _hourly(extra_kw=40.0)
        full = forensics.chronic_schedule_items(df)[0]["kwh"]
        ep = SimpleNamespace(start=pd.Timestamp("2025-03-03"), end=pd.Timestamp("2025-03-28"), hours_list=[6, 7],
                             wd_in=True, nw_in=False, waste_kwh=1500.0)
        net = forensics.chronic_schedule_items(df, [ep])[0]
        self.assertAlmostEqual(net["kwh"], full - 1500.0, delta=1.0)
        self.assertIn("çıxılıb", net["evidence"])

    def test_bundle_deyismir_xronik_yoxdursa(self):
        df = _hourly(extra_kw=0.0)
        b = forensics.ForensicsBundle(verdict="v", has_anomalies=False, findings=[], hourly=df, cooling_drift=[],
                                      offhour_acf=[], night_cusum=[], weekend_stats={})
        self.assertIs(forensics.add_chronic_findings(b, None), b)
        self.assertEqual(b.verdict, "v")

    def test_kataloqda_ve_xeritelerde(self):
        from voltiz import izah, teslim
        self.assertIn("CHRONIC_SCHED", forensics.FAULT_CATALOG)
        self.assertIn("CHRONIC_SCHED", teslim.CODE_LABEL)
        self.assertIn("CHRONIC_SCHED", teslim.FORMA)
        self.assertIn("CHRONIC_SCHED", izah.SABLON)


if __name__ == "__main__":
    unittest.main()
