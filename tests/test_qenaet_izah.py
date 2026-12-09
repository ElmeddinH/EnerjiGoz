"""Qənaət / izah / xülasə vərəqləri: kənar hallar (0 tapıntı, qənaət 0, NaN/None, naməlum tip, AZ hərfləri) + A 2025 datası."""
from __future__ import annotations

import dataclasses
import io
import math
import sys
import unittest
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import izah, qenaet_vereqi as qv, xulase_vereqi as xv  # noqa: E402
from voltiz.config import CO2_KG_PER_KWH  # noqa: E402
from voltiz.forensics import TARIFF_COMMERCIAL  # noqa: E402

BAD = ("nan", "none", "#div/0", "#value", "inf")


def _t(no=1, code="WEEKEND", kwh=1000.0, **kw):
    d = {"no": no, "code": code, "start": "2025-03-01", "end": "2025-03-10", "part": "qeyri-iş günü",
         "waste_kwh": kwh, "waste_azn": None if kwh is None else kwh * TARIFF_COMMERCIAL, "confidence": "yüksək"}
    d.update(kw)
    return d


def _cells(wb):
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                yield ws.title, c


def _roundtrip(wb):
    buf = io.BytesIO()
    wb.save(buf)
    return openpyxl.load_workbook(io.BytesIO(buf.getvalue()))


def _assert_clean(tc, wb):
    for title, c in _cells(wb):
        v = c.value
        if v is None:
            continue
        tc.assertFalse(isinstance(v, float) and not math.isfinite(v), f"{title}!{c.coordinate} sonlu deyil")
        tc.assertFalse(any(b in str(v).lower() for b in BAD), f"{title}!{c.coordinate} = {v!r}")


def _build(tapintilar, metod="interval", **kw):
    wb = openpyxl.Workbook()
    wb.active.title = "Tapıntılar"
    xv.xulase_vereqi_yaz(wb, tapintilar, kw.pop("meta", {"obyekt": "İnzibati bina", "illik_kwh": 1_200_000}))
    qv.qenaet_vereqi_yaz(wb, tapintilar, metod, **kw)
    return _roundtrip(wb)


class TestIzah(unittest.TestCase):
    def test_all_known_codes(self) -> None:
        for code in izah.SABLON:
            s = izah.izah_cumlesi(_t(code=code, kwh=1234.4))
            self.assertIn("ehtimal olunan səbəb", s)
            self.assertIn("1 234", s)
            self.assertIn("01.03.2025–10.03.2025", s)

    def test_unknown_and_broken_never_empty(self) -> None:
        for t in (_t(code="YENI_TIP"), _t(code=""), {}, {"code": None, "waste_kwh": float("nan")},
                  {"code": "WEEKEND", "waste_kwh": None, "start": None, "end": "xxx"}, None):
            s = izah.izah_cumlesi(t)
            self.assertTrue(isinstance(s, str) and s.strip())
            self.assertNotRegex(s.lower(), r"\b(nan|inf)\b")
            self.assertNotIn("None", s)
        self.assertIn("ehtimal olunan səbəb", izah.izah_cumlesi(_t(code="YENI_TIP")))

    def test_dataclass_input(self) -> None:
        @dataclasses.dataclass
        class F:
            no: int = 2
            code: str = "HEATER"
            start: str = "2025-01-05"
            end: str = "2025-01-05"
            part: str = "gecə"
            waste_kwh: float = 500.0
            waste_azn: float = 62.5

        s = izah.izah_cumlesi(F())
        self.assertIn("№2", s)
        self.assertIn("05.01.2025 (gecə)", s)
        self.assertIn("62", s)


class TestVereqler(unittest.TestCase):
    def test_zero_findings(self) -> None:
        for metod in qv.METODLAR:
            wb = _build([], metod)
            q = wb["Qənaət"]
            self.assertEqual([c.value for c in q[1]], qv.HEADERS)
            self.assertEqual(q["A2"].value, "Anomaliya aşkarlanmadı")
            self.assertEqual(wb["Xülasə"]["A9"].value, "Anomaliya aşkarlanmadı")
            self.assertEqual(wb["Xülasə"]["B3"].value, 0)
            self.assertEqual(len(wb["Xülasə"]._charts), 0)
            _assert_clean(self, wb)
        _assert_clean(self, _build(None))

    def test_zero_savings_payback_dash(self) -> None:
        t = _t(kwh=800.0, avoided_cons_kwh=0.0, avoided_base_kwh=0.0)
        wb = _build([t])
        q = wb["Qənaət"]
        self.assertEqual(q.cell(2, 13).value, "—")
        self.assertEqual(q.cell(3, 13).value, "—")  # CƏM
        self.assertEqual(q.cell(3, 2).value, "CƏM")
        self.assertEqual(q.cell(2, 5).value, 0)
        _assert_clean(self, wb)

    def test_interval_scenarios_and_arithmetic(self) -> None:
        ts = [_t(1, "WEEKEND", 1000.0, avoided_cons_kwh=400.0, avoided_base_kwh=800.0),
              _t(2, "HEATER", 500.0, avoided_cons_kwh=100.0, avoided_base_kwh=300.0)]
        h = qv.qenaet_hesabla(ts, "interval")
        self.assertEqual(h["cem"]["kwh"], (500.0, 800.0, 1100.0))
        r = h["rows"][0]
        self.assertEqual(r["kwh"], (400.0, 600.0, 800.0))
        self.assertAlmostEqual(r["azn"][1], 600.0 * TARIFF_COMMERCIAL)
        self.assertAlmostEqual(r["co2"], 600.0 * CO2_KG_PER_KWH / 1000.0)
        # sensor xərci data/norma/sensorlar.csv-dən (WEEKEND: 291.66 + 202.42), geri ödəmə = xərc ÷ aylıq qənaət
        self.assertAlmostEqual(r["sensor_azn"], 291.66 + 202.42, places=2)
        self.assertAlmostEqual(r["payback"], r["sensor_azn"] / (r["azn"][1] / 12.0))
        self.assertTrue(all(not x["ssenari_yox"] for x in h["rows"]))

    def test_mv_data_and_eg_savings_mapping(self) -> None:
        ts = [_t(1, "WEEKEND", 1000.0), _t(2, "HEATER", 500.0, start="2025-01-05")]
        mv = {"episode_breakdown": [{"no": 1, "avoided_cons_kwh": 200.0, "avoided_base_kwh": 600.0},
                                    {"no": 2, "avoided_cons_kwh": None, "avoided_base_kwh": float("nan")}]}
        h = qv.qenaet_hesabla(ts, "interval", mv_data=mv)
        self.assertEqual(h["rows"][0]["kwh"], (200.0, 400.0, 600.0))
        self.assertTrue(h["rows"][1]["ssenari_yox"])  # NaN/None → ehtiyat ±30%
        eg = [{"start": "2025-03-01", "code": "WEEKEND", "avoided_konservativ": 300.0, "avoided_baza": 900.0}]
        h2 = qv.qenaet_hesabla(ts, "enerjigoz", eg_savings=eg)
        self.assertEqual(h2["rows"][0]["kwh"], (300.0, 600.0, 900.0))
        self.assertTrue(h2["rows"][1]["ssenari_yox"])

    def test_no_scenario_is_dash_and_excluded_from_total(self) -> None:
        ts = [_t(1, "WEEKEND", 1000.0, avoided_cons_kwh=400.0, avoided_base_kwh=800.0), _t(2, "HEATER", 5000.0)]
        h = qv.qenaet_hesabla(ts, "interval")
        r = h["rows"][1]
        self.assertTrue(r["ssenari_yox"])
        self.assertEqual((r["kwh"], r["azn"], r["co2"], r["payback"]), ((None,) * 3, (None,) * 3, None, None))
        self.assertEqual(r["emin"], "ssenari yoxdur — qənaətə daxil edilməyib")
        self.assertEqual(h["cem"]["kwh"], (400.0, 600.0, 800.0))  # waste_kwh=5000 qənaət kimi işlənmir
        self.assertEqual(h["cem"]["ssenarili"], 1)
        wb = _build(ts)
        q = wb["Qənaət"]
        self.assertEqual([q.cell(3, c).value for c in (4, 5, 6, 7, 8, 9, 10, 13)], ["—"] * 8)
        self.assertEqual(q.cell(3, 14).value, "ssenari yoxdur — qənaətə daxil edilməyib")
        self.assertEqual(q.cell(4, 5).value, 600)  # CƏM
        _assert_clean(self, wb)

    def test_all_without_scenario(self) -> None:
        h = qv.qenaet_hesabla([_t(kwh=1000.0), _t(2, "HEATER", 10.0)], "interval")
        self.assertEqual(h["cem"]["kwh"], (0, 0, 0))
        self.assertIsNone(h["cem"]["payback"])
        _assert_clean(self, _build([_t(kwh=1000.0)]))

    def test_footnote(self) -> None:
        q = _build([_t()])["Qənaət"]
        txt = [c.value for row in q.iter_rows() for c in row if c.value and str(c.value).startswith("Geri ödəmə yalnız")]
        self.assertEqual(txt, ["Geri ödəmə yalnız monitorinq sensorlarının xərcinə görədir; təmir/avadanlıq xərci daxil deyil. "
                               "Aşağı/yuxarı = M&V konservativ/baza ssenarisi, mərkəz = orta. "
                               "Tarif 12.5 qəpik/kVt·s, CO2 0.384 kq/kVt·s."])

    def test_nan_none_unknown_type_and_az_letters(self) -> None:
        ts = [_t(1, "WEEKEND", float("nan")), _t(2, "YENI_TIP", None, confidence=None, waste_azn=None),
              {"no": None, "code": None}, _t(3, "NIGHT_AC", -50.0), _t(4, "SPIKE", float("inf"))]
        for metod in qv.METODLAR:
            wb = _build(ts, metod)
            _assert_clean(self, wb)
            self.assertEqual(wb.sheetnames[-1], "Qənaət")
            self.assertIn("Xülasə", wb.sheetnames)
            self.assertIn("Naməlum tip (YENI_TIP)", [c.value for c in wb["Qənaət"]["B"]])

    def test_unknown_method_raises(self) -> None:
        with self.assertRaises(ValueError):
            qv.qenaet_hesabla([_t()], "bilinmir")

    def test_overwrite_existing_sheets(self) -> None:
        wb = openpyxl.Workbook()
        for _ in range(2):
            qv.qenaet_vereqi_yaz(wb, [_t()])
            xv.xulase_vereqi_yaz(wb, [_t()])
        self.assertEqual(sorted(wb.sheetnames), sorted(["Sheet", "Qənaət", "Xülasə"]))

    def test_xulase_kpi_pareto_chart(self) -> None:
        ts = [_t(i, c, k) for i, (c, k) in enumerate([("WEEKEND", 5000.0), ("HEATER", 3000.0), ("NIGHT_AC", 1500.0),
                                                      ("SPIKE", 500.0)], 1)]
        wb = _build(ts, meta={"obyekt": "A binası", "illik_kwh": 100_000.0})
        x = wb["Xülasə"]
        self.assertEqual(x["B3"].value, 4)
        self.assertEqual(x["B4"].value, 10000)
        self.assertEqual(x["B5"].value, 10.0)
        self.assertAlmostEqual(x["B6"].value, 10000 * TARIFF_COMMERCIAL, places=1)
        self.assertAlmostEqual(x["B7"].value, 10000 * CO2_KG_PER_KWH / 1000.0, places=1)
        self.assertEqual([x.cell(r, 2).value for r in (11, 12, 13)], [5000, 3000, 1500])
        self.assertEqual(x["D13"].value, 95.0)
        self.assertEqual(len(x._charts), 1)
        self.assertEqual(x["A1"].value, "Xülasə — A binası")

    def test_xulase_missing_meta(self) -> None:
        wb = _build([_t()], meta={})
        self.assertEqual(wb["Xülasə"]["B5"].value, "—")
        _assert_clean(self, wb)


class TestA2025(unittest.TestCase):
    """A 2025 datası: real tapıntılar (≈1 dəq; keş qovluğu yoxdursa daha uzun) → 2 metod, təmiz xanalar."""

    @classmethod
    def setUpClass(cls) -> None:
        from voltiz import baseline, forensics, ingest, mv_esco

        bds = ingest.load_building_dataset(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
        model, _ = baseline.fit_baseline_cached(bds.df, ROOT / "data" / "model_cache")
        bundle = forensics.run_forensics(bds, model)
        cls.ts = [dataclasses.asdict(f) for f in bundle.findings]
        cls.mv = mv_esco.compute_mv_and_passport(bds, model, bundle)
        cls.annual = float(bundle.hourly["kwh"].sum())
        cls.eg = qv.eg_qenaet_hesabla(bds)

    def test_interval_matches_mv_scenarios(self) -> None:
        h = qv.qenaet_hesabla(self.ts, "interval", mv_data=self.mv)
        sc = {s["key"]: s["kwh"] for s in self.mv["scenarios"]}
        self.assertAlmostEqual(h["cem"]["kwh"][0], sc["konservativ"], delta=1.0)
        self.assertAlmostEqual(h["cem"]["kwh"][2], sc["baza"], delta=1.0)
        self.assertEqual(len(h["rows"]), 7)

    def test_enerjigoz_matches_main(self) -> None:
        h = qv.qenaet_hesabla(self.ts, "enerjigoz", eg_savings=self.eg)
        self.assertAlmostEqual(h["cem"]["kwh"][0], 49273, delta=50)
        self.assertAlmostEqual(h["cem"]["kwh"][2], 79905, delta=50)
        self.assertFalse(any(r["ssenari_yox"] for r in h["rows"]))

    def test_workbooks_clean(self) -> None:
        for metod in qv.METODLAR:
            wb = _build(self.ts, metod, mv_data=self.mv, eg_savings=self.eg,
                        meta={"obyekt": "A binası", "illik_kwh": self.annual})
            _assert_clean(self, wb)
            self.assertEqual(wb["Qənaət"].max_row, 7 + 1 + 1 + 2)  # başlıq + 7 + CƏM + boş + qeyd
        for t in self.ts:
            self.assertTrue(izah.izah_cumlesi(t))


if __name__ == "__main__":
    unittest.main()
