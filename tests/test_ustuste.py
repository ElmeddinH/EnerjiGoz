"""T21 BUG-2: üst-üstə düşən saatlar bir dəfə sayılır (cəmləmə qatı, mühərrik dəyişmir). Qırmızı komanda D9: 24/7 dövri yük
«bütün gün» + eyni pəncərədə «iş saatları» həddən artıq isitmə → +26% ikiqat sayma; D14: NIGHT_AC «axşam»/«gecə» 22:00-da."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest, mv_esco, twin  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
ALL = list(range(24))
WORK = list(range(8, 19))


def _item(code: str, start: str, end: str, part: str, hours: list[int], kwh: float, wd: bool = True, nw: bool = True) -> dict:
    return {"code": code, "start": pd.Timestamp(start), "end": pd.Timestamp(end), "alarm": pd.Timestamp(start), "part": part,
            "hours": hours, "wd_in": wd, "nw_in": nw, "kwh": kwh, "mean_kw": 5.0, "cause": "", "evidence": "sınaq", "confidence": "yüksək"}


def _hourly(days: int = 30, res: float = 2.0) -> pd.DataFrame:
    ts = pd.date_range("2025-03-01", periods=days * 24, freq="h")
    return pd.DataFrame({"ts": ts, "date": ts.normalize(), "h": ts.hour, "work": ts.day_of_week < 5, "res": res, "kwh": 50.0})


class TestDedupUnit(unittest.TestCase):
    def test_tam_icinde_elaqeli_olur(self) -> None:
        h = _hourly()
        out = forensics._dedup_overlap_hours([_item("CYCLING", "2025-03-03", "2025-03-19", "bütün gün", ALL, 3156.0),
                                              _item("OVERHEAT", "2025-03-03", "2025-03-19", "iş saatları", WORK, 1621.0)], h)
        self.assertEqual([x["code"] for x in out], ["CYCLING"])
        self.assertEqual(out[0]["kwh"], 3156.0)
        rel = out[0]["related"][0]
        self.assertEqual((rel["code"], rel["absorbed_hours"]), ("OVERHEAT", 17 * len(WORK)))
        self.assertIn("bir dəfə sayıldı", forensics.overlap_note(type("F", (), {"related": out[0]["related"]})()))

    def test_qismen_kesisme_kicikden_cixilir(self) -> None:
        h = _hourly()
        h.loc[h["h"] == 22, "res"] = 20.0  # 22:00-da artıq böyükdür
        night = _item("NIGHT_AC", "2025-03-03", "2025-03-21", "gecə", [0, 1, 2, 3, 4, 5, 22, 23], 1678.0, nw=False)
        eve = _item("NIGHT_AC", "2025-03-03", "2025-03-21", "axşam", [18, 19, 20, 21, 22], 240.0, nw=False)
        out = forensics._dedup_overlap_hours([eve, night], h)
        e, n = out
        self.assertEqual(n["kwh"], 1678.0)
        ov = [r for r in e["related"] if r.get("overlap_hours")][0]
        n_days = int(((h["date"] >= "2025-03-03") & (h["date"] <= "2025-03-21") & h["work"] & (h["h"] == 22)).sum())
        self.assertEqual(ov["overlap_hours"], n_days)
        share22 = 20.0 / (20.0 + 4 * 2.0)  # 22:00-un axşam sətrindəki payı
        self.assertAlmostEqual(ov["overlap_kwh"], round(240.0 * share22, 1), places=1)
        self.assertAlmostEqual(e["kwh"] + ov["overlap_kwh"], 240.0, places=0)
        # saatlar ayrılır: twin paylanması və mv_esco maskası eyni (finding_hours), 22:00 axşamda yoxdur
        recs = [type("F", (), {"start": x["start"], "end": x["end"], "hours_list": x["hours"], "wd_in": x["wd_in"], "nw_in": x["nw_in"],
                               "related": x.get("related", []), "waste_kwh": x["kwh"]})() for x in out]
        m0, m1 = (forensics.finding_hours(h, r) for r in recs)
        self.assertFalse((m0 & m1).any())
        self.assertFalse(m0[(h["h"] == 22).to_numpy()].any())
        s0 = twin.finding_waste_series(h, recs[0])
        self.assertAlmostEqual(float(s0.sum()), e["kwh"], places=6)
        self.assertEqual(float(s0[(h["h"] == 22).to_numpy()].sum()), 0.0)
        self.assertIn("üst-üstə düşən", forensics.overlap_note(recs[0]))

    def test_kesisme_yoxdursa_deyismir(self) -> None:
        h = _hourly()
        items = [_item("WEEKEND", "2025-03-01", "2025-03-30", "qeyri-iş günü", ALL, 900.0, wd=False),
                 _item("HEATER", "2025-03-03", "2025-03-14", "iş saatları", WORK, 500.0, nw=False)]
        out = forensics._dedup_overlap_hours([dict(x) for x in items], h)
        self.assertEqual(out, items)


class TestOlculenTavan(unittest.TestCase):
    """T24 BUG-2b: ortaq saatda cəm ölçülən artıqla məhdudlaşır — kiçiyin payı tam atılmır."""

    def test_invariant_tesadufi(self) -> None:
        rng = np.random.default_rng(24)
        pb, ps, m = rng.uniform(0, 20, 5000), rng.uniform(0, 20, 5000), rng.uniform(0, 40, 5000)
        y = forensics.overlap_total(pb, ps, m)
        self.assertTrue((pb <= y + 1e-12).all() and (y <= pb + ps + 1e-12).all())
        self.assertTrue(((y > pb + 1e-12) <= (m > pb)).all())  # yekun > p_big yalnız M > p_big olanda
        self.assertTrue((y[m <= pb] == pb[m <= pb]).all())

    def _d9(self, res_work: float, big_kwh: float = 3000.0) -> tuple[list[dict], pd.DataFrame]:
        h = _hourly(res=0.0)
        per = (h["date"] >= "2025-03-03") & (h["date"] <= "2025-03-23")
        h.loc[per & (h["h"] % 2 == 0), "res"] = 15.0           # 24/7 cüt saatlarda +15 kVt
        h.loc[per & h["h"].isin(WORK) & h["work"], "res"] += res_work  # iş saatlarında əlavə ölçülən artıq
        return [_item("CYCLING", "2025-03-03", "2025-03-23", "bütün gün", ALL, big_kwh),
                _item("OVERHEAT", "2025-03-03", "2025-03-23", "iş saatları", WORK, 1600.0, nw=False)], h

    def test_m_kicik_s(self) -> None:
        """M < S: ortaq saatlarda ölçülən artıq böyüyün payından az — kiçiyin cəmi 0 → əlaqəli səbəb (T21 kimi)."""
        items, h = self._d9(0.0, big_kwh=4000.0)  # p_big = 4000/252 ≈ 15.9 > M = 15
        out = forensics._dedup_overlap_hours(items, h)
        self.assertEqual([x["code"] for x in out], ["CYCLING"])
        self.assertEqual(out[0]["kwh"], 4000.0)
        self.assertTrue(out[0]["related"][0]["absorbed_hours"])

    def test_m_boyuk_s(self) -> None:
        """M > S: iş saatlarında ölçülən artıq CYCLING payından çoxdur → OVERHEAT qalığı saxlayır, cəm ≤ ölçülən artıq."""
        items, h = self._d9(6.0)
        meas = forensics.measured_excess(h)
        out = forensics._dedup_overlap_hours([dict(x) for x in items], h)
        self.assertEqual([x["code"] for x in out], ["CYCLING", "OVERHEAT"])
        big, small = out
        self.assertEqual(big["kwh"], 3000.0)                    # böyük dəyişmir
        self.assertGreater(small["kwh"], 0.0)
        self.assertLess(small["kwh"], 1600.0)                  # p_small-dan çox deyil
        mb = forensics.hour_mask(h, big["start"], big["end"], ALL, True, True)
        pb = 3000.0 * np.where(mb, meas, 0) / meas[mb].sum()
        ms = forensics.hour_mask(h, small["start"], small["end"], WORK, True, False)
        ps = 1600.0 * np.where(ms, meas, 0) / meas[ms].sum()
        exp = float((forensics.overlap_total(pb, ps, meas) - pb)[ms].sum())
        self.assertAlmostEqual(small["kwh"], exp, places=6)
        self.assertLessEqual(big["kwh"] + small["kwh"], float(np.maximum(pb, meas)[mb | ms].sum()) + 1e-6)
        rel = [r for r in small["related"] if r.get("overlap_hours")][0]
        self.assertAlmostEqual(rel["kept_kwh"] + rel["overlap_kwh"], 1600.0, places=0)
        self.assertIn("qaldı", forensics.overlap_note(type("F", (), {"related": small["related"]})()))
        # maska: kiçiyin saxladığı saatlar onun maskasındadır, heç nə saxlamadığı saatlar yox
        rec = type("F", (), {"start": small["start"], "end": small["end"], "hours_list": WORK, "wd_in": True, "nw_in": False,
                             "related": small["related"], "waste_kwh": small["kwh"]})()
        fm = forensics.finding_hours(h, rec)
        kept_h = ms & (forensics.overlap_total(pb, ps, meas) > pb + 1e-9)
        self.assertTrue(fm[kept_h].all())
        self.assertFalse(fm[ms & ~kept_h].any())
        self.assertAlmostEqual(float(twin.finding_waste_series(h, rec).sum()), small["kwh"], places=6)


class TestBundleA(unittest.TestCase):
    """Real A saatlıq sırası üzərində build_bundle: D9 forması → bir tapıntı, rəsmi cədvəl, M&V (UI) eyni kVt·s-dən."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.bds = ingest.load_building_dataset(A)
        cls.model = baseline.fit_baseline_cached(cls.bds.df, ROOT / "data" / "model_cache")[0]
        cls.hourly, cls.aux = forensics.prepare_hourly(cls.bds, cls.model)

    def test_d9_formasi(self) -> None:
        items = [_item("CYCLING", "2025-03-03", "2025-03-19", "bütün gün", ALL, 3156.0),
                 _item("OVERHEAT", "2025-03-03", "2025-03-19", "iş saatları", WORK, 1621.0)]
        b = forensics.build_bundle(items, self.hourly, self.aux, self.bds)
        self.assertEqual(len(b.findings), 1)
        off = b.official_dataframe()
        self.assertEqual(int(off["Artıq istehlak, kVt·saat"].sum()), 3160)
        self.assertIn("bir dəfə sayıldı", off["Sübut (qısa)"].iloc[0])
        mv = mv_esco.compute_mv_and_passport(self.bds, self.model, b, interventions={})
        self.assertAlmostEqual(sum(e["waste_kwh"] for e in mv["episode_breakdown"]), 3156.0, places=0)

    def test_qismen_ve_mv_maskasi(self) -> None:
        items = [_item("NIGHT_AC", "2025-07-14", "2025-08-01", "axşam", [18, 19, 20, 21, 22], 240.0, nw=False),
                 _item("NIGHT_AC", "2025-07-14", "2025-08-01", "gecə", [0, 1, 2, 3, 4, 5, 22, 23], 1678.0, nw=False)]
        b = forensics.build_bundle(items, self.hourly, self.aux, self.bds)
        self.assertEqual(len(b.findings), 2)
        eve = b.findings[0]
        self.assertLess(eve.waste_kwh, 240.0)
        self.assertIn("üst-üstə düşən", eve.evidence_text)
        ms = [forensics.finding_hours(self.hourly, f) for f in b.findings]
        self.assertFalse((ms[0] & ms[1]).any())
        self.assertAlmostEqual(sum(float(twin.finding_waste_series(self.hourly, f).sum()) for f in b.findings),
                               sum(f.waste_kwh for f in b.findings), places=3)
        mv = mv_esco.compute_mv_and_passport(self.bds, self.model, b, interventions={})
        for e in mv["episode_breakdown"]:
            self.assertLessEqual(e["avoided_base_kwh"], e["waste_kwh"] + 1e-6)


if __name__ == "__main__":
    unittest.main()
