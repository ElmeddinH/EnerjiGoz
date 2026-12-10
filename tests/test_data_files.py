"""T17 + F3-mini: komanda data faylları (G1–G6) — sxem, 15 tövsiyə kodu, 10 sensor kodu, diapazonlar, norma paneli, qaz bonusu."""
from __future__ import annotations

import csv
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from voltiz import forensics, komanda

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


class TestDataFiles(unittest.TestCase):
    def test_01_norms_schema_and_ranges(self) -> None:
        st = komanda.read_norms(DATA)
        self.assertEqual(st["status"], "oxundu")
        self.assertEqual(st["rejected"], 0, st["warnings"])
        raw = list(csv.DictReader((DATA / komanda.NORM_FILE).read_text(encoding="utf-8-sig").splitlines()))
        self.assertEqual(len(st["items"]), len(raw))
        for it in st["items"]:
            self.assertIn(it["sistem_key"], komanda.SYSTEM_KEYS)
            self.assertTrue(it["menbe"])
            v = it["norma_deyeri"]
            if v is None:  # boş norma → "norma tapılmadı", 0 yox
                continue
            if it["gosterici"] == "illik_kvts_m2":
                self.assertTrue(1 <= v <= 300, it)
            elif it["gosterici"] == "orta_vt_m2":
                self.assertTrue(0.5 <= v <= 30, it)
        empty = [it for it in st["items"] if it["norma_deyeri"] is None]
        self.assertTrue(empty)
        self.assertTrue(all(it["norma_deyeri"] != 0 for it in st["items"]))

    def test_02_katalog_15_codes(self) -> None:
        st = komanda.read_katalog(DATA)
        self.assertEqual(st["status"], "oxundu")
        self.assertEqual(set(st["items"]), set(forensics.FAULT_CATALOG))
        self.assertEqual(len(st["items"]), len(forensics.FAULT_CATALOG))  # T35: 16 (CHRONIC_SCHED)
        for code, e in st["items"].items():
            for k in ("kime", "ne_vaxt", "nece_yoxlanir", "menbe"):
                self.assertTrue(e[k], f"{code}.{k}")
            self.assertGreaterEqual(len(e["ne_etmeli"]), 1, code)

    def test_03_sensors_10_codes(self) -> None:
        st = komanda.read_sensors(DATA)
        self.assertEqual(st["status"], "oxundu")
        self.assertEqual(st["rejected"], 0, st["warnings"])
        codes = {s["israf_kodu"] for s in st["items"]}
        self.assertEqual(len(codes), 10)
        self.assertTrue(codes <= set(forensics.FAULT_CATALOG))
        for s in st["items"]:
            p = s["texmini_qiymet_azn"]
            self.assertTrue(p is None or 1 <= p <= 5000, s)
        # boş qiymət → "mövcud BMS nöqtəsi"; ən çox 2 sətir
        txt = {c: komanda.sensors_for(c, st["items"]) for c in codes}
        self.assertTrue(all(1 <= len(v) <= komanda.SENSORS_PER_CARD for v in txt.values()))
        flat = [x for v in txt.values() for x in v]
        self.assertTrue(any(x["price_text"] == komanda.SENSOR_NO_PRICE for x in flat))
        self.assertTrue(any("AMB 09.12.2026" in x["price_text"] and x["price_text"].startswith("≈") for x in flat))

    def test_04_ferziyye_ranges(self) -> None:
        st = komanda.read_ferziyye(DATA)
        self.assertEqual(st["status"], "oxundu")
        self.assertTrue(st["menbe"])
        self.assertEqual(set(st["values"]), set(komanda.FERZIYYE_KEYS))
        for k, v in st["values"].items():
            self.assertLess(v["min"], 0, k)
            self.assertGreater(v["max"], 0, k)
            self.assertTrue(-5 <= v["min"] and v["max"] <= 5, k)

    def test_05_qaz_params(self) -> None:
        st = komanda.read_qaz(DATA)
        self.assertEqual(st["status"], "oxundu", st["warnings"])
        v = st["values"]
        self.assertTrue(0.1 <= v["qaz_tarifi_azn_m3"] <= 1.0)
        self.assertTrue(0.6 <= v["eta"] <= 1.0)
        self.assertTrue(8.5 <= v["qaz_kvts_per_m3"] <= 11.0)
        self.assertTrue(1.5 <= v["co2_kq_per_m3"] <= 2.5)
        for k in ("tarif", "seb", "kvts"):
            self.assertTrue(v["menbe"][k])

    def test_06_f3_heater_gas(self) -> None:
        """X = 1000 kVt·s, tarif 0.125 → alt ≈ 89.2, üst 125.0 AZN; qazanxana istiliyi ≈ 0.036, 3.5× baha."""
        g = komanda.heater_gas(1000.0, forensics.TARIFF_COMMERCIAL, komanda.read_qaz(DATA))
        self.assertAlmostEqual(g["net_low_azn"], 89.2, delta=0.05)
        self.assertEqual(g["net_high_azn"], 125.0)
        self.assertAlmostEqual(g["gas_heat_azn_kwh"], 0.285 / (0.83 * 9.6), places=4)
        self.assertEqual(g["ratio"], 3.5)
        self.assertIn("0.036", g["text"])
        self.assertIn("η=0.83", g["text"])
        self.assertIn("ferziyye", g["prov"]["net_low_azn"])

    def test_07_qaz_only_heater_and_flag(self) -> None:
        f_heat = mock.Mock(no=2, code="HEATER", waste_kwh=1000.0, owner="", checklist=[], lag_days=1, guardrail="")
        f_pump = mock.Mock(no=3, code="OVERHEAT", waste_kwh=1000.0, owner="", checklist=[], lag_days=1, guardrail="")
        mv = {"tariff_azn": 0.125, "episode_breakdown": []}
        with mock.patch.dict(os.environ, {"VOLTIZ_QAZ": "1"}):
            cards = komanda.recommendation_cards([f_heat, f_pump], mv, DATA)["cards"]
        self.assertIsNotNone(cards[0]["qaz"])
        self.assertIsNone(cards[1]["qaz"])  # isitmə nasosları / digər kodlar qaza çevrilmir
        self.assertTrue(cards[0]["sensors"])
        with mock.patch.dict(os.environ, {"VOLTIZ_QAZ": "0"}):
            cards = komanda.recommendation_cards([f_heat], mv, DATA)["cards"]
        self.assertIsNone(cards[0]["qaz"])

    def test_08_norm_panel(self) -> None:
        twin_data = {"building_meta": {"area_m2": 18600.0},
                     "equipment_table": [{"system_key": "chiller_vrf", "annual_kwh": 390847.0}, {"system_key": "ahu_vav", "annual_kwh": 261898.0},
                                         {"system_key": "boiler_pumps", "annual_kwh": 171432.0}, {"system_key": "heaters_plugs", "annual_kwh": 149672.0},
                                         {"system_key": "lighting_it", "annual_kwh": 124366.0}, {"system_key": "server_ac", "annual_kwh": 101699.0}]}
        np_ = komanda.norm_panel(komanda.read_norms(DATA), twin_data)
        g = {x["key"]: x for x in np_["groups"]}
        self.assertEqual(g["chiller_vrf"]["sim_value"], 21.0)
        self.assertEqual([n["value"] for n in g["chiller_vrf"]["norms"]], [14.0, 31.0])
        self.assertEqual(g["ahu_vav"]["sim_value"], 23.3)
        self.assertEqual(g["ahu_vav"]["systems"], ["ahu_vav", "boiler_pumps"])
        self.assertEqual([n["value"] for n in g["ahu_vav"]["norms"]], [30.0, 60.0])
        self.assertEqual(np_["title"], "İllik həcm normadan yaxşıdır — israf vaxtdadır (gecə/həftəsonu)")
        # orta_vt_m2 yalnız mətn: qrupda yoxdur, illiyə çevrilmir
        self.assertTrue(np_["text_only"])
        self.assertTrue(all("sim_value" not in t for t in np_["text_only"]))
        self.assertIn("boiler_pumps", {t["sistem_key"] for t in np_["not_found"]})


if __name__ == "__main__":
    unittest.main()


class TestCo2Factor(unittest.TestCase):
    """P18: CO₂ əmsalı 0.384 kq/kVt·s (UNFCCC IFI v3.2, CM), bir yerdə (voltiz/config.py), köhnə 0.632 heç yerdə qalmayıb."""

    def test_01_value_and_source(self) -> None:
        from voltiz import config, mv_esco

        self.assertEqual(config.CO2_KG_PER_KWH, 0.384)
        self.assertIs(forensics.CO2_KG_PER_KWH, config.CO2_KG_PER_KWH)
        self.assertIs(mv_esco.CO2_KG_PER_KWH, config.CO2_KG_PER_KWH)
        self.assertIn("IFI Default Grid Factors v3.2", config.CO2_SOURCE)
        self.assertIn("0.4066", config.CO2_SOURCE)
        src = (ROOT / "voltiz" / "config.py").read_text(encoding="utf-8")
        self.assertIn("Combined Margin (Energy Efficiency)", src)

    def test_02_no_old_factor_left(self) -> None:
        files = [*(ROOT / "voltiz").glob("*.py"), ROOT / "server.py", ROOT / "cli.py",
                 ROOT / "static" / "app.js", ROOT / "static" / "index.html", ROOT / "README.md"]
        for p in files:
            if p.exists():
                self.assertNotRegex(p.read_text(encoding="utf-8"), r"0[.,]632\b", str(p))

    def test_03_golden_mv_uses_new_factor(self) -> None:
        for ws in ("a_binasi_2025", "b_binasi_demo"):
            mv = json.loads((ROOT / "tests" / "golden" / f"{ws}__mv.json").read_text(encoding="utf-8"))
            for s in mv["scenarios"]:
                self.assertAlmostEqual(s["co2_tonnes"], round(s["kwh"] * 0.384 / 1000.0, 2), places=2, msg=(ws, s["kwh"]))


class TestKatalogBuildingIndependent(unittest.TestCase):
    """P19: katalog.json mətnləri binadan asılı deyil — A-nın alt-sayğac payları, mərtəbə/otaq/işçi/sahə sayları yoxdur."""

    BAD = [r"32[.,]6\s*%", r"21[.,]8\s*%", r"14[.,]3\s*%", r"12[.,]5\s*%", r"10[.,]4\s*%", r"8[.,]5\s*%",
           r"\(\s*\d{1,2}[.,]\d\s*%\s*(yük|pay)\s*\)", r"12 mərtəbə", r"12-ci mərtəbə", r"660", r"1\s?600 işçi", r"18\s?600 m²"]

    def test_01_no_building_specific_phrases(self) -> None:
        txt = (ROOT / "data" / "tovsiye" / "katalog.json").read_text(encoding="utf-8")
        for pat in self.BAD:
            self.assertNotRegex(txt, pat)
        # mənbə, hədd və °C rəqəmləri qalır
        for keep in ("ASHRAE", "°C", "LBNL-3713E", "IPMVP"):
            self.assertIn(keep, txt)
        self.assertEqual(len(json.loads(txt)), len(forensics.FAULT_CATALOG))  # T35: 16

    def test_02_b_card_has_no_a_numbers(self) -> None:
        import server

        ctx = server._get_analyzed_workspace("b_binasi_demo")
        cards = komanda.recommendation_cards(ctx["bundle"].findings, {"tariff_azn": 0.125}, ROOT / "data")["cards"]
        self.assertTrue(cards)
        self.assertTrue(all(c["source"]["kime"] == "komanda faylı" for c in cards))
        for c in cards:
            blob = json.dumps({k: c[k] for k in ("kime", "ne_etmeli", "ne_vaxt", "nece_yoxlanir", "menbe")}, ensure_ascii=False)
            self.assertNotIn("660", blob, c["code"])
            self.assertNotIn("12 mərtəbə", blob, c["code"])
