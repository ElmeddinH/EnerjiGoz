"""T27: fraqment — böyük tapıntının SAATLARI içində qalan kiçik sətir ayrıca sətir olmur (forensics._merge_fragments).
Şərt: S-in saatlarının ≥ 80%-i B-nin saatlarıdır (dedup-dan əvvəlki maska, tarix pəncərəsi yox) VƏ kVt·s(S) < 10% × kVt·s(B).
S-in kVt·s-i B-yə əlavə olunur (Σ dəyişmir), B-nin qeydində «əlaqəli: …», № yenidən ardıcıl. A 7 sətir dəyişmir.
T32 Q2: birləşmə yalnız eyni səbəb (kod) + eyni gün tipi + üst-üstə düşən saat zolağı ilə; fərqli səbəb → ayrı sətir."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
ALL = list(range(24))
WORK = list(range(8, 19))


def _item(code: str, start: str, end: str, part: str, hours: list[int], kwh: float, wd: bool = True, nw: bool = True) -> dict:
    return {"code": code, "start": pd.Timestamp(start), "end": pd.Timestamp(end), "alarm": pd.Timestamp(start), "part": part,
            "hours": hours, "wd_in": wd, "nw_in": nw, "kwh": kwh, "mean_kw": 5.0, "cause": "", "evidence": "sınaq", "confidence": "yüksək"}


def _hourly(days: int = 60) -> pd.DataFrame:
    ts = pd.date_range("2025-03-01", periods=days * 24, freq="h")
    return pd.DataFrame({"ts": ts, "date": ts.normalize(), "h": ts.hour, "work": ts.day_of_week < 5, "res": 2.0, "kwh": 50.0})


class TestFraqmentUnit(unittest.TestCase):
    def test_icinde_ve_kicik_birlesir(self) -> None:
        h = _hourly()
        big = _item("CYCLING", "2025-03-03", "2025-03-30", "bütün gün", ALL, 3720.0)
        small = _item("CYCLING", "2025-03-10", "2025-03-20", "iş saatları", WORK, 62.0)
        out = forensics._merge_fragments([big, small], h)
        self.assertEqual([x["code"] for x in out], ["CYCLING"])
        self.assertAlmostEqual(out[0]["kwh"], 3782.0)  # Σ dəyişmir
        rel = out[0]["related"][0]
        self.assertEqual((rel["code"], rel["merged_kwh"], rel["cover_pct"]), ("CYCLING", 62.0, 100.0))
        rec = type("R", (), {"related": out[0]["related"]})()
        self.assertIn("əlaqəli: ", forensics.overlap_note(rec))
        self.assertIn("62 kVt·s", forensics.overlap_note(rec))

    def test_nisbet_10_faiz_ve_ortuk_80_faiz(self) -> None:
        h = _hourly()
        big = _item("CYCLING", "2025-03-03", "2025-03-30", "bütün gün", ALL, 1000.0)
        # kVt·s 10%-dən az deyil → qalır
        self.assertEqual(len(forensics._merge_fragments([big, _item("CYCLING", "2025-03-10", "2025-03-20", "iş saatları", WORK, 100.0)], h)), 2)
        # örtük < 80%: 11 gündən 5-i B-dən kənarda
        out = forensics._merge_fragments([big, _item("CYCLING", "2025-03-26", "2025-04-05", "iş saatları", WORK, 20.0)], h)
        self.assertEqual(len(out), 2)
        self.assertEqual(sum(x["kwh"] for x in out), 1020.0)

    def test_gun_tipi_maskasi_tarix_penceresi_deyil(self) -> None:
        """A №1 WEEKEND il boyudur, amma yalnız qeyri-iş günləri — iş saatı tapıntısını udmur."""
        h = _hourly()
        wk = _item("WEEKEND", "2025-03-01", "2025-04-29", "qeyri-iş günü", ALL, 20000.0, wd=False, nw=True)
        small = _item("OVERHEAT", "2025-03-10", "2025-03-20", "iş saatları", WORK, 50.0, nw=False)
        self.assertEqual(len(forensics._merge_fragments([wk, small], h)), 2)


class TestFraqmentQ2(unittest.TestCase):
    """T32 Q2: fərqli səbəb, fərqli gün tipi və ya kəsişməyən saat zolağı → birləşmir, kVt·s itmir."""

    def test_ferqli_sebeb_ayri_setir(self) -> None:
        h = _hourly()
        big = _item("CYCLING", "2025-03-03", "2025-03-30", "bütün gün", ALL, 3720.0)
        small = _item("COOL_SETPOINT", "2025-03-10", "2025-03-20", "iş saatları", WORK, 62.0)
        out = forensics._merge_fragments([big, small], h)
        self.assertEqual(sorted(x["code"] for x in out), ["COOL_SETPOINT", "CYCLING"])
        self.assertAlmostEqual(sum(x["kwh"] for x in out), 3782.0)  # kVt·s itmir

    def test_ferqli_gun_tipi_ayri_setir(self) -> None:
        h = _hourly()
        big = _item("CYCLING", "2025-03-03", "2025-03-30", "bütün gün", ALL, 3720.0)
        small = _item("CYCLING", "2025-03-10", "2025-03-20", "iş saatları", WORK, 62.0, nw=False)
        self.assertEqual(len(forensics._merge_fragments([big, small], h)), 2)

    def test_saat_zolagi_kesismir(self) -> None:
        a = _item("NIGHT_AC", "2025-03-03", "2025-03-30", "gecə", [0, 1, 2, 3], 3720.0)
        b = _item("NIGHT_AC", "2025-03-10", "2025-03-20", "axşam", [19, 20, 21], 62.0)
        self.assertFalse(forensics.frag_compatible(b, a))
        self.assertTrue(forensics.frag_compatible(_item("NIGHT_AC", "2025-03-10", "2025-03-12", "gecə", [2, 3], 5.0), a))


class TestFraqmentA(unittest.TestCase):
    """Real A: build_bundle fraqmenti birləşdirir, № ardıcıl, rəsmi cədvəl (UI ilə eyni bundle) Σ-ni saxlayır."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.bds = ingest.load_building_dataset(A)
        cls.model = baseline.fit_baseline_cached(cls.bds.df, ROOT / "data" / "model_cache")[0]
        cls.hourly, cls.aux = forensics.prepare_hourly(cls.bds, cls.model)

    def test_bundle(self) -> None:
        items = [_item("CYCLING", "2025-08-11", "2025-08-28", "bütün gün", ALL, 3720.0),
                 _item("CYCLING", "2025-08-11", "2025-08-28", "iş saatları", WORK, 62.0),
                 _item("OVERHEAT", "2025-11-12", "2025-11-28", "iş saatları", WORK, 800.0, nw=False)]
        before = sum(x["kwh"] for x in forensics._dedup_overlap_hours([dict(x) for x in items], self.hourly))
        b = forensics.build_bundle(items, self.hourly, self.aux, self.bds)
        self.assertEqual([f.code for f in b.findings], ["CYCLING", "OVERHEAT"])
        self.assertEqual([f.no for f in b.findings], [1, 2])
        self.assertAlmostEqual(sum(f.waste_kwh for f in b.findings), before, places=0)
        self.assertIn("əlaqəli: ", b.findings[0].evidence_text)
        off = b.official_dataframe()
        self.assertEqual(len(off), 2)
        self.assertIn("əlaqəli: ", off["Sübut (qısa)"].iloc[0])


if __name__ == "__main__":
    unittest.main()
