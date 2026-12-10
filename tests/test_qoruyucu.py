"""T32: ağlabatanlıq qoruyucuları (voltiz/forensics.py, build_bundle-da bir qat — UI = rəsmi cədvəl = Excel).
Q1 data problemi: (a) pəncərədə baza ≤ 0 saatlar ≥ 10%; (b) sətrin artığı > ümumi sərfiyyatın 15%-i;
(c) hər hansı təqvim həftəsində artıq > həftənin bazasının 100%-i → tapıntı deyil, Dataset keyfiyyəti + run_log.
Hədlər sabitdir. A-da heç biri işə düşmür."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest, precheck, teslim  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
ALL = list(range(24))
WORK = list(range(8, 19))


def _item(code: str, start: str, end: str, part: str, hours: list[int], kwh: float, wd: bool = True, nw: bool = True) -> dict:
    return {"code": code, "start": pd.Timestamp(start), "end": pd.Timestamp(end), "alarm": pd.Timestamp(start), "part": part,
            "hours": hours, "wd_in": wd, "nw_in": nw, "kwh": kwh, "mean_kw": 5.0, "cause": "", "evidence": "sınaq", "confidence": "yüksək"}


def _hourly(days: int = 70, base: float = 50.0) -> pd.DataFrame:
    ts = pd.date_range("2025-03-03", periods=days * 24, freq="h")  # B.e.
    h = pd.DataFrame({"ts": ts, "date": ts.normalize(), "h": ts.hour, "work": ts.day_of_week < 5})
    h["base"] = base
    h["kwh"] = base + 2.0
    h["res"] = h["kwh"] - h["base"]
    return h


class TestDataProblem(unittest.TestCase):
    def test_normal_setir_qalir(self) -> None:
        h = _hourly()  # ümumi 70×24×52 ≈ 87 360 kVt·s, həftə bazası 8 400
        it = _item("NIGHT_AC", "2025-03-10", "2025-03-23", "gecə", [0, 1, 2, 3], 500.0)
        self.assertEqual(forensics.data_problem_reasons(it, h), [])

    def test_a_baza_sifir(self) -> None:
        h = _hourly()
        h.loc[(h["date"] >= "2025-03-10") & (h["date"] <= "2025-03-11"), "base"] = -1.0  # 2 gün / 14 gün = 14% ≥ 10%
        it = _item("CONSTANT", "2025-03-10", "2025-03-23", "bütün gün", ALL, 500.0)
        why = forensics.data_problem_reasons(it, h)
        self.assertEqual(len(why), 1)
        self.assertIn("baza ≤ 0", why[0])
        # 1 gün / 14 gün = 7% < 10% → qalır
        h2 = _hourly()
        h2.loc[h2["date"] == "2025-03-10", "base"] = 0.0
        self.assertEqual(forensics.data_problem_reasons(it, h2), [])

    def test_b_umumi_15_faiz(self) -> None:
        h = _hourly()
        total = float(h["kwh"].sum())
        big = _item("CONSTANT", "2025-03-03", "2025-05-11", "bütün gün", ALL, 0.16 * total)
        why = forensics.data_problem_reasons(big, h)
        self.assertTrue(any("ümumi sərfiyyatın" in w for w in why))
        ok = _item("CONSTANT", "2025-03-03", "2025-05-11", "bütün gün", ALL, 0.14 * total)
        self.assertFalse(any("ümumi sərfiyyatın" in w for w in forensics.data_problem_reasons(ok, h)))

    def test_c_heftelik_100_faiz(self) -> None:
        h = _hourly()  # həftənin bazası 7×24×50 = 8 400
        spike = _item("SPIKE", "2025-03-12", "2025-03-12", "bütün gün", ALL, 9000.0)
        why = forensics.data_problem_reasons(spike, h)
        self.assertTrue(any("həftəsində" in w for w in why), why)
        self.assertFalse(any("həftəsində" in w for w in forensics.data_problem_reasons({**spike, "kwh": 8000.0}, h)))

    def test_apply_cixarir_ve_yazir(self) -> None:
        h = _hourly()
        good = _item("NIGHT_AC", "2025-03-10", "2025-03-23", "gecə", [0, 1, 2, 3], 500.0)
        bad = _item("SPIKE", "2025-03-12", "2025-03-12", "bütün gün", ALL, 9000.0)
        removed: list = []
        out = forensics._apply_data_problem([good, bad], h, removed)
        self.assertEqual([x["code"] for x in out], ["NIGHT_AC"])
        self.assertEqual([(r["kind"], r["kwh"]) for r in removed], [("data_problemi", 9000.0)])

    def test_dataset_keyfiyyeti_ve_run_log(self) -> None:
        rem = [{"kind": "data_problemi", "code": "SPIKE", "start": pd.Timestamp("2025-03-12"), "end": pd.Timestamp("2025-03-12"),
                "part": "bütün gün", "kwh": 9000.0, "reasons": ["10.03.2025 həftəsində artıq 9 000 kVt·s > həftənin bazası 8 400 kVt·s (hədd 100%)"]}]
        bundle = type("B", (), {"quality_removed": rem})()
        res = [{"spec": {"ad": "X binası"}, "bundle": bundle}]
        rows = teslim.qoruyucu_rows(res)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:3], ["X binası", "Data problemi", precheck.WARN])
        self.assertIn(forensics.DATA_PROBLEM_LABEL, rows[0][3])
        self.assertIn("9 000", rows[0][3])
        w = teslim.qoruyucu_xeberdarliq(res)
        self.assertEqual(len(w), 1)
        self.assertIn("tapıntılardan çıxarıldı", w[0])


class TestQoruyucuA(unittest.TestCase):
    """Real A: heç bir qoruyucu işə düşmür (7 tapıntı dəyişmir)."""

    def test_a_toxunulmur(self) -> None:
        bds = ingest.load_building_dataset(A)
        model = baseline.fit_baseline_cached(bds.df, ROOT / "data" / "model_cache")[0]
        b = forensics.run_forensics(bds, model)
        self.assertEqual(b.quality_removed, [])
        self.assertEqual(len(b.findings), 7)
        self.assertTrue(np.isclose(sum(f.waste_kwh for f in b.findings), 93964.4, atol=1.0))


if __name__ == "__main__":
    unittest.main()
