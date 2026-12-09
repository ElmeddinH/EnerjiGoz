"""T23: təsnifat imza qaydası (voltiz/forensics.py) — spesifik səbəb imza tələb edir, imza yoxdursa UNEXPLAINED.
Qayda bir yerdədir (build_bundle): UI, rəsmi cədvəl və Excel eyni tipi oxuyur. Aşkarlama, pəncərə, kVt·s dəyişmir; A və B tipləri eynidir."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest, teslim  # noqa: E402

A_CODES = ["WEEKEND", "HEATER", "SIMUL_HC", "CHILLER_DEGRADE", "COOL_SETPOINT", "COOL_SETPOINT", "OVERHEAT"]
B_CODES = ["HEATER", "SIMUL_HC", "NIGHT_SCHED"]


def _hourly(res: np.ndarray, temp: np.ndarray) -> pd.DataFrame:
    ts = pd.date_range("2025-10-01", periods=len(res), freq="h")
    return pd.DataFrame({"ts": ts, "date": ts.normalize(), "h": ts.hour, "work": ts.day_of_week < 5, "res": res, "temp": temp})


def _item(code: str = "SIMUL_HC", kwh: float = 4000.0) -> dict:
    return {"code": code, "start": pd.Timestamp("2025-10-02"), "end": pd.Timestamp("2025-10-20"), "hours": list(range(8, 18)),
            "wd_in": True, "nw_in": False, "kwh": kwh, "mean_kw": 40.0, "part": "iş saatları", "alarm": pd.Timestamp("2025-10-02"),
            "cause": "x", "evidence": "sübut", "confidence": "yüksək"}


class TestImzaQaydasi(unittest.TestCase):
    def setUp(self) -> None:
        rng = np.random.default_rng(7)
        n = 24 * 25
        self.temp = 16 + 4 * np.sin(np.arange(n) / 24 * 2 * np.pi / 7) + rng.normal(0, 1.0, n)
        self.box = 48.0 + rng.normal(0, 0.5, n)

    def test_qutu_unexplained(self) -> None:
        out = forensics._apply_signature_rules([_item()], _hourly(self.box, self.temp))[0]
        self.assertEqual(out["code"], "UNEXPLAINED")
        self.assertEqual(out["confidence"], "orta")
        self.assertEqual(out["cause"], forensics.UNEXPLAINED_CAUSE)
        self.assertIn("isitmə+soyutma imzası yoxdur (r=", out["evidence"])
        for k in ("start", "end", "hours", "kwh", "mean_kw", "part", "wd_in", "nw_in"):  # aşkarlama/kVt·s eyni
            self.assertEqual(out[k], _item()[k], k)

    def test_hava_ile_deyisen_simul_hc_qalir(self) -> None:
        h = _hourly(10 + 6 * (self.temp - 12), self.temp)  # artıq temperaturla dəyişir → imza var
        self.assertEqual(forensics._apply_signature_rules([_item()], h)[0]["code"], "SIMUL_HC")
        days = np.repeat(np.random.default_rng(1).uniform(10, 90, 25), 24)  # gündən-günə CV böyük
        self.assertEqual(forensics._apply_signature_rules([_item()], _hourly(days, self.temp))[0]["code"], "SIMUL_HC")

    def test_hedler_ve_az_gun(self) -> None:
        self.assertEqual((forensics.SIG_TEMP_R, forensics.SIG_CV_DAY, forensics.SIG_CV_HOUR), (0.20, 0.06, 0.06))
        h = _hourly(self.box, self.temp)
        short = {**_item(), "end": pd.Timestamp("2025-10-04")}  # 3 iş günü < SIG_MIN_DAYS
        self.assertEqual(forensics._apply_signature_rules([short], h)[0]["code"], "SIMUL_HC")

    def test_basqa_tipler_toxunulmur(self) -> None:
        h = _hourly(self.box, self.temp)
        for code in ("CONSTANT", "CYCLING", "COOL_SETPOINT", "HEATER", "NIGHT_AC"):
            self.assertEqual(forensics._apply_signature_rules([_item(code)], h)[0]["code"], code)

    def test_signature_note_izah(self) -> None:
        f = type("F", (), {"evidence_text": "a; tip imza qaydası: isitmə+soyutma imzası yoxdur (r=0.07, CV=0.03/0.03, hədd x) — y; "
                                            "üst-üstə düşən 3 saat"})()
        self.assertEqual(forensics.signature_note(f), "isitmə+soyutma imzası yoxdur (r=0.07, CV=0.03/0.03, hədd x) — y")
        self.assertEqual(forensics.signature_note(type("F", (), {"evidence_text": "a; b"})()), "")


class TestABTipleriDeyismir(unittest.TestCase):
    """A və B: imza qaydası tip dəyişmir (A №3 CV 0.40/0.26, B №2 gün CV 0.11 — hədd 0.06-dan uzaq)."""

    def _codes(self, path: Path) -> list[str]:
        bds = ingest.load_building_dataset(path)
        model, _ = baseline.fit_baseline_cached(bds.df, teslim.MODEL_CACHE_DIR)
        b = forensics.run_forensics(bds, model)
        self.assertFalse(any(forensics.signature_note(f) for f in b.findings))
        return [f.code for f in b.findings]

    def test_A(self) -> None:
        self.assertEqual(self._codes(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"), A_CODES)

    def test_B(self) -> None:
        self.assertEqual(self._codes(ROOT / "data" / "demo_B_binasi.csv"), B_CODES)


if __name__ == "__main__":
    unittest.main()
