"""Baza modelinin disk keşi (P3 addım 6): keşdən oxunan model hesablananla bit-bit eynidir, açar data/kod dəyişəndə dəyişir."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, ingest  # noqa: E402

DATA_B = ROOT / "data" / "demo_B_binasi.csv"


class TestModelCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        df = ingest.load_building_dataset(DATA_B, building_name="B", area_m2=12400.0).df
        cls.df = df[df["date"] < df["date"].min() + np.timedelta64(60, "D")].reset_index(drop=True)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        self._env = os.environ.pop("VOLTIZ_MODEL_CACHE", None)

    def tearDown(self) -> None:
        self._tmp.cleanup()
        if self._env is not None:
            os.environ["VOLTIZ_MODEL_CACHE"] = self._env

    def test_01_miss_then_hit_identical(self) -> None:
        m1, i1 = baseline.fit_baseline_cached(self.df, self.dir)
        self.assertEqual(i1["cache"], "miss")
        self.assertEqual(len(list(self.dir.glob("*.json"))), 1)
        m2, i2 = baseline.fit_baseline_cached(self.df, self.dir)
        self.assertEqual(i2["cache"], "hit")
        self.assertTrue(baseline._models_identical(m1, m2))
        self.assertEqual(m1.validation, m2.validation)
        self.assertEqual(m1.excluded_days, m2.excluded_days)
        self.assertEqual(m1.clean_days, m2.clean_days)
        for k in m1.regimes:
            self.assertEqual(m1.regimes[k].beta.tobytes(), m2.regimes[k].beta.tobytes())
            self.assertEqual(m1.regimes[k].coefficients, m2.regimes[k].coefficients)
        x = self.df.copy()
        self.assertEqual(m1.predict(x).tobytes(), m2.predict(x).tobytes())

    def test_02_key_depends_on_data_and_code(self) -> None:
        k0 = baseline.model_cache_key(self.df)
        self.assertEqual(k0, baseline.model_cache_key(self.df.copy()))
        changed = self.df.copy()
        changed.loc[5, "kwh"] = changed.loc[5, "kwh"] + 1e-9
        self.assertNotEqual(k0, baseline.model_cache_key(changed))
        with mock.patch.object(baseline, "_code_sha256", return_value="0" * 64):
            self.assertNotEqual(k0, baseline.model_cache_key(self.df))

    def test_03_env_off(self) -> None:
        os.environ["VOLTIZ_MODEL_CACHE"] = "0"
        try:
            _, info = baseline.fit_baseline_cached(self.df, self.dir)
        finally:
            del os.environ["VOLTIZ_MODEL_CACHE"]
        self.assertEqual(info["cache"], "off")
        self.assertEqual(list(self.dir.glob("*.json")), [])

    def test_04_corrupt_file_recomputed(self) -> None:
        key = baseline.model_cache_key(self.df)
        (self.dir / f"{key}.json").write_text("{zədəli", encoding="utf-8")
        with self.assertLogs("voltiz", level="WARNING"):
            _, info = baseline.fit_baseline_cached(self.df, self.dir)
        self.assertEqual(info["cache"], "miss")
        _, info2 = baseline.fit_baseline_cached(self.df, self.dir)
        self.assertEqual(info2["cache"], "hit")


if __name__ == "__main__":
    unittest.main()
