"""Baza modelinin proses hovuzu (P3 addım 1): paralel və ardıcıl nəticə bit-bit eynidir; xəta → ardıcıl rejim."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, ingest  # noqa: E402

DATA_A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
DATA_B = ROOT / "data" / "demo_B_binasi.csv"


def _bits(model: baseline.BaselineModel) -> dict:
    """Modelin bit-bit izi: əmsallar, Th/Tc, sigma (float.hex), xaric günlər, yoxlama metrikləri."""
    out = {}
    for key, r in sorted(model.regimes.items()):
        out[key] = {
            "beta": r.beta.tobytes(),
            "coefficients": {k: float(v).hex() for k, v in r.coefficients.items()},
            "th": float(r.th).hex(), "tc": float(r.tc).hex(),
            "sigma": float(r.sigma_kwh).hex(), "hours": list(r.hours),
        }
    out["excluded"] = {k: sorted(str(d) for d in v) for k, v in sorted(model.excluded_days.items())}
    out["clean"] = sorted(str(d) for d in model.clean_days)
    out["validation"] = repr(model.validation)
    return out


@unittest.skipIf(baseline.pool_workers() < 2, "bu maşında proses hovuzu üçün CPU azdır")
class TestBaselineParallel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df_a = ingest.load_building_dataset(DATA_A, building_name="A", area_m2=18600.0).df
        df_b = ingest.load_building_dataset(DATA_B, building_name="B", area_m2=12400.0).df
        cls.df_b = df_b[df_b["date"] < df_b["date"].min() + np.timedelta64(90, "D")].reset_index(drop=True)

    def setUp(self) -> None:
        self._env = os.environ.pop("VOLTIZ_SERIAL", None)

    def tearDown(self) -> None:
        if self._env is not None:
            os.environ["VOLTIZ_SERIAL"] = self._env

    _serial: dict = {}

    def _serial_bits(self, name: str, df) -> dict:
        if name not in self._serial:
            self._serial[name] = _bits(baseline.fit_baseline(df, parallel=False))
        return self._serial[name]

    def _assert_same(self, name: str, df) -> None:
        before = baseline.POOL_STATS["points"]
        par = baseline.fit_baseline(df, parallel=True)
        self.assertGreater(baseline.POOL_STATS["points"], before, "proses hovuzu işlənmədi")
        self.assertIsNone(baseline._POOL_DISABLED)
        self.assertEqual(_bits(par), self._serial_bits(name, df))

    def test_01_a_full_year_bit_identical(self) -> None:
        self._assert_same("A", self.df_a)

    def test_02_b_bit_identical(self) -> None:
        # B: 90 gün; hazırda bütün saatlar NW rejimindədir (VEZIYYET P12) → 27 sütunlu böyük matris
        self._assert_same("B", self.df_b)

    def test_03_pool_workers_isolated(self) -> None:
        baseline._get_pool()
        st = baseline.POOL_STATS
        self.assertEqual(st["workers"], min(8, (os.cpu_count() or 1) - 2))
        self.assertGreater(st["worker_pids"], 0)
        self.assertIsNotNone(st["startup_s"])

    def test_04_serial_env_disables_pool(self) -> None:
        os.environ["VOLTIZ_SERIAL"] = "1"
        try:
            before = baseline.POOL_STATS["points"]
            baseline.fit_baseline(self.df_b)
            self.assertEqual(baseline.POOL_STATS["points"], before)
        finally:
            del os.environ["VOLTIZ_SERIAL"]

    def test_05_timeout_falls_back_to_serial(self) -> None:
        ser = self._serial_bits("B", self.df_b)
        old_timeout = baseline._POOL_TIMEOUT_S
        baseline._POOL_TIMEOUT_S = 1e-6
        try:
            with self.assertLogs("voltiz", level="WARNING") as logs:
                par = baseline.fit_baseline(self.df_b, parallel=True)
            self.assertTrue(any("ardıcıl" in m for m in logs.output))
            self.assertIsNotNone(baseline._POOL_DISABLED)
            self.assertEqual(_bits(par), ser)
        finally:
            baseline._POOL_TIMEOUT_S = old_timeout
            baseline._POOL_DISABLED = None  # növbəti testlər üçün hovuz yenidən açıla bilsin


if __name__ == "__main__":
    unittest.main()
