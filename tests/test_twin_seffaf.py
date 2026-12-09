"""T13: 3D şəffaflıq qatı, canlı təkrar (replay), komanda faylları və tövsiyə kartları."""
from __future__ import annotations

import dataclasses
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
import requests

import server
from voltiz import baseline, forensics, ingest, komanda, mv_esco, twin

ROOT = Path(__file__).resolve().parent.parent
DATA_V2 = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
EQUIP_V2 = ROOT / "data" / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx"
PROV_KEYS = set(twin.PROVENANCE)


def _check_prov(test: unittest.TestCase, obj: dict, keys: list[str], where: str) -> None:
    test.assertIn("prov", obj, f"{where}: prov yoxdur")
    for k in keys:
        test.assertIn(k, obj["prov"], f"{where}: '{k}' üçün mənşə yoxdur")
        tags = obj["prov"][k]
        test.assertTrue(tags, f"{where}.{k}: boş mənşə")
        test.assertTrue(set(tags) <= PROV_KEYS, f"{where}.{k}: naməlum mənşə {tags}")


class TestWasteMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bds = ingest.load_building_dataset(DATA_V2, equipment_path=EQUIP_V2, building_name="A binası",
                                               area_m2=18600.0, floors=12, rooms_per_floor=55)
        cls.model, _ = baseline.fit_baseline_cached(cls.bds.df, server.MODEL_CACHE_DIR)
        cls.bundle = forensics.run_forensics(cls.bds, cls.model)
        cls.series = twin.build_series(cls.bds, cls.model, cls.bundle)
        cls.twin = twin.simulate_equipment_and_twin(cls.bds, cls.model, cls.bundle, series=cls.series)

    def test_01_no_findings_all_zero(self) -> None:
        """Tapıntısız bina (eyni data, tapıntı siyahısı boş): bütün indekslər 0 — sabitlə uydurma yoxdur."""
        empty = dataclasses.replace(self.bundle, findings=[])
        t = twin.simulate_equipment_and_twin(self.bds, self.model, empty)
        self.assertTrue(all(v["anomaly_index"] == 0.0 for v in t["voxels"]))
        wm = t["waste_map"]
        self.assertTrue(all(n["waste_kwh"] == 0.0 and n["index_pct"] == 0.0 and not n["contributions"] for n in wm["nodes"]))
        self.assertEqual(wm["total_findings_kwh"], 0.0)
        self.assertEqual(wm["total_nodes_kwh"], 0.0)
        self.assertTrue(all(s["waste_kwh"] == 0.0 for s in wm["systems"]))

    def test_02_invariant_sum(self) -> None:
        """Node-ların (mərtəbələr + dam/zirzəmi markerləri) israf cəmi = tapıntıların israf cəmi (±0.5%)."""
        wm = self.twin["waste_map"]
        tot_f = sum(f.waste_kwh for f in self.bundle.findings)
        nodes = sum(n["waste_kwh"] for n in wm["nodes"] if n["in_sum"])
        self.assertGreater(tot_f, 0)
        self.assertLessEqual(abs(nodes - tot_f) / tot_f, 0.005)
        self.assertLessEqual(abs(wm["total_nodes_kwh"] - tot_f) / tot_f, 0.005)
        # sistem üzrə cəm köhnə equipment_table-ın aid edilən israfı ilə eynidir
        eq = {r["system_key"]: r["attributed_waste_kwh"] for r in self.twin["equipment_table"]}
        for s in wm["systems"]:
            self.assertAlmostEqual(s["waste_kwh"], eq[s["system"]], delta=0.2)
        # saatlıq sıra cəmi tapıntının kVt·s-i ilə dəqiq eynidir
        for pf in self.series["per_finding"]:
            self.assertAlmostEqual(float(pf["series"].sum()), float(pf["f"].waste_kwh), places=6)

    def test_03_same_rules_as_floor_load(self) -> None:
        """node_shares compute_floor_load ilə eyni bölgünü verir (tipik profillərdə)."""
        floors = self.twin["building_meta"]["floors"]
        fl = twin.compute_floor_load(self.twin, floors)
        for slug, prof in self.twin["typical_profiles"].items():
            alloc = {f"mertebe_{f:02d}": np.zeros(24) for f in range(1, floors + 1)}
            alloc.update({nd: np.zeros(24) for nd in twin.MARKER_NODES})
            for sys_key, ser in prof["series"].items():
                for nd, sh in twin.node_shares(sys_key, floors):
                    alloc[nd] += np.asarray(ser["kw"]) * sh
            for f in fl["profiles"][slug]["floors"]:
                np.testing.assert_allclose(alloc[f"mertebe_{f['floor']:02d}"], f["total_kw"], atol=0.01)
            for m in fl["profiles"][slug]["markers"]:
                np.testing.assert_allclose(alloc[m["id"]], m["kw"], atol=0.01)

    def test_08_hourly_reconciliation(self) -> None:
        """T13-0 P0: hər saat |Σ sim − baza modeli| ≤ 0.5%; illik pay uyğunluğu hər sistem üçün hesablanır."""
        tot = sum(self.series["sim"].values())
        base = np.maximum(self.bundle.hourly["base"].to_numpy(float), 0.0)
        ok = base > 0
        self.assertTrue(np.all(np.abs(tot[ok] - base[ok]) <= 0.005 * base[ok]))
        self.assertNotIn("calibration_r2", self.twin["building_meta"])
        sf = self.twin["building_meta"]["share_fit"]
        self.assertEqual({r["system"] for r in sf}, set(self.series["sim"]))
        self.assertAlmostEqual(sum(r["sim_share_pct"] for r in sf), 100.0, delta=0.05)
        for r in sf:
            self.assertAlmostEqual(r["diff_pp"], r["sim_share_pct"] - r["submeter_share_pct"], delta=0.02)
            _check_prov(self, r, ["submeter_share_pct", "sim_share_pct", "diff_pp"], r["system"])
        # T14-1 (P15): "Σ ≤ sayğac × 1.05" yoxlanmır (baza modelinin meylini ölçür) — meyl yalnız ölçülüb göstərilir
        for slug, prof in self.twin["typical_profiles"].items():
            mb = prof["model_bias"]
            self.assertIn("model", mb["prov"])
            self.assertEqual(len(mb["bias_pct"]), 24)
            for h in range(24):
                if mb["bias_pct"][h] is None:
                    continue
                self.assertAlmostEqual(mb["bias_pct"][h], (mb["base_kw"][h] / mb["meter_kw"][h] - 1) * 100, delta=0.05, msg=f"{slug} {h}")
                self.assertGreaterEqual(mb["n_hours"][h], mb["min_n"])  # T16-2: n < 10 → göstərilmir
        # T16-2: meyl yalnız tapıntısız saatlarda — müstəqil hesabla yoxla (yay iş günü, 14:00)
        df = self.bundle.hourly
        busy = np.zeros(len(df), dtype=bool)
        for f in self.bundle.findings:
            busy |= twin.finding_mask(df, f)
        m = (~busy) & df["work"].to_numpy() & df["date"].dt.month.isin([6, 7, 8]).to_numpy() & (df["h"] == 14).to_numpy()
        mb = self.twin["typical_profiles"]["summer_workday"]["model_bias"]
        self.assertEqual(mb["n_hours"][14], int(m.sum()))
        if m.sum() >= 10:
            exp = (df["base"][m].mean() / df["kwh"][m].mean() - 1) * 100
            self.assertAlmostEqual(mb["bias_pct"][14], exp, delta=0.02)
        # 3D profilinin saatlıq cəmi = baza ortası (bütün saatlar; saatlıq uzlaşma)
        sim_m = df["work"].to_numpy() & df["date"].dt.month.isin([6, 7, 8]).to_numpy() & (df["h"] == 14).to_numpy()
        tot = sum(s["kw"][14] for s in self.twin["typical_profiles"]["summer_workday"]["series"].values())
        self.assertAlmostEqual(tot, float(np.maximum(df["base"][sim_m], 0).mean()), delta=0.05)

    def test_09_whatif_is_prediction_only(self) -> None:
        """T13-5: what-if yalnız proqnozdur — model dəyişmir (yeni fit yox), işarələr fiziki məntiqə uyğundur."""
        before = {k: (r.th, r.tc, r.beta.copy()) for k, r in self.model.regimes.items()}
        w = twin.whatif(self.model, self.bundle.hourly, forensics.TARIFF_COMMERCIAL,
                        {"soyutma_setpoint_c": {"min": -0.5, "max": 1.5}})
        for k, r in self.model.regimes.items():
            self.assertEqual((r.th, r.tc), before[k][:2])
            np.testing.assert_array_equal(r.beta, before[k][2])
        self.assertAlmostEqual(w["base_kwh"], round(float(np.sum(self.model.predict(self.bundle.hourly))), 0), delta=1)
        rows = {(r["parametr"], r["delta_c"]): r for r in w["rows"]}
        self.assertLess(rows[("soyutma_setpoint_c", 1.0)]["delta_kwh"], 0)   # soyutma setpointi yuxarı → az enerji
        self.assertGreater(rows[("soyutma_setpoint_c", -1.0)]["delta_kwh"], 0)
        self.assertLess(rows[("isitme_setpoint_c", -1.0)]["delta_kwh"], 0)    # isitmə setpointi aşağı → az enerji
        self.assertTrue(rows[("soyutma_setpoint_c", 1.5)]["from_team_file"])  # komanda diapazonu əlavə olunur
        for r in w["rows"]:
            self.assertIn("ferziyye", r["prov"]["delta_kwh"])
            self.assertIn("model", r["prov"]["delta_kwh"])
        self.assertIn("ölçülməyib", w["note"])
        self.assertTrue(w["g14"]["regimes"])

    def test_04_provenance_everywhere(self) -> None:
        t = self.twin
        _check_prov(self, t["building_meta"], ["area_m2", "floors", "eui_kwh_m2_yr", "share_fit_max_abs_pp", "floor_area_m2"], "building_meta")
        for r in t["equipment_table"]:
            _check_prov(self, r, ["annual_kwh", "share_pct", "attributed_waste_kwh", "waste_within_group_pct"], "equipment_table")
        for p in t["typical_profiles"].values():
            _check_prov(self, p, ["kw"], "typical_profiles")
        for v in t["voxels"]:
            _check_prov(self, v, ["anomaly_index", "sim_power_w_m2", "rooms"], "voxels")
        for n in t["waste_map"]["nodes"]:
            _check_prov(self, n, ["expected_kwh", "waste_kwh", "index_pct"], n["id"])
            for c in n["contributions"]:
                _check_prov(self, c, ["finding_kwh", "system_share", "node_share", "kwh"], f"{n['id']}/№{c['no']}")
            for p in n["expected_parts"]:
                _check_prov(self, p, ["system_kwh", "node_share", "kwh"], f"{n['id']}/{p['system']}")
        for s in t["waste_map"]["systems"]:
            _check_prov(self, s, ["expected_kwh", "waste_kwh", "index_pct", "peak_expected_kw"], s["system"])
        # "ölçülüb" heç vaxt tək başına bölgü nəticəsinə yazılmır: mərtəbə/avadanlıq israfında fərziyyə həmişə var
        for n in t["waste_map"]["nodes"]:
            self.assertIn("ferziyye", n["prov"]["waste_kwh"])
            self.assertIn("ferziyye", n["prov"]["expected_kwh"])

    def test_05_replay_shape_and_rules(self) -> None:
        r = twin.replay(self.series, 12, "2025-06-23", 14)
        n = 14 * 24
        self.assertEqual(r["hours"], n)
        for k in ("t", "actual_kw", "model_kw", "excess_kw", "waste_kw", "active"):
            self.assertEqual(len(r[k]), n, k)
        self.assertEqual(len(r["floors"]), 12)
        self.assertTrue(all(len(f["kw"]) == n and len(f["waste_kw"]) == n for f in r["floors"]))
        self.assertTrue(all(len(e["kw"]) == n for e in r["equipment"]))
        self.assertTrue(all(0 <= e["i"] < n for e in r["events"]))
        self.assertIn(4, {no for a in r["active"] for no in a})  # №4 çiller bu pəncərədədir
        # T14-4: №4 23.06-da başlayır (pəncərədə), 16.07-də bitir (pəncərədən kənar) → "son gün" yox, "pəncərədə son görünmə"
        k4 = [e["kind"] for e in r["events"] if e["no"] == 4]
        self.assertEqual(k4[0], "start")
        self.assertEqual(k4[-1], "last_seen")
        self.assertNotIn("end", k4)
        for e in r["events"]:
            f = next(x for x in r["findings"] if x["no"] == e["no"])
            if e["kind"] == "start":
                self.assertTrue("2025-06-23" <= f["start"] < "2025-07-07")
            if e["kind"] == "end":
                self.assertTrue("2025-06-23" <= f["end"] < "2025-07-07")
        for k in ("actual_kw", "model_kw", "excess_kw", "waste_kw", "floors.kw", "equipment.kw", "events"):
            self.assertTrue(set(r["prov"][k]) <= PROV_KEYS)
        # pəncərədə node israfı cəmi = sistem israfı cəmi
        in_sum = sum(sum(f["waste_kw"]) for f in r["floors"]) + sum(sum(e["waste_kw"]) for e in r["equipment"] if e["in_sum"])
        self.assertAlmostEqual(in_sum, sum(r["waste_kw"]), delta=max(1.0, 0.005 * sum(r["waste_kw"])))
        with self.assertRaises(ValueError):
            twin.replay(self.series, 12, "2025-06-23", 32)
        with self.assertRaises(ValueError):
            twin.replay(self.series, 12, "bu-tarix-deyil", 3)

    def test_06_recommendation_cards(self) -> None:
        mv = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle)
        with tempfile.TemporaryDirectory() as td:
            out = komanda.recommendation_cards(self.bundle.findings, mv, Path(td))  # katalog faylı yoxdur
            self.assertEqual(out["katalog"]["status"], "gozlenilir")
            self.assertEqual([c["no"] for c in out["cards"]], [f.no for f in self.bundle.findings])
            ep = {r["no"]: r for r in mv["episode_breakdown"]}
            for c, f in zip(out["cards"], self.bundle.findings):
                self.assertEqual(c["ne_etmeli"], list(f.checklist))
                self.assertEqual(c["kime"], f.owner)
                self.assertEqual(c["source"]["ne_etmeli"], "Voltİz kataloqu")
                self.assertEqual(c["saving"]["cons_kwh"], ep[f.no]["avoided_cons_kwh"])
                self.assertEqual(c["saving"]["base_kwh"], ep[f.no]["avoided_base_kwh"])

    def test_07_katalog_team_file_wins(self) -> None:
        """T17-3: repodakı katalog komanda faylıdır (G1–G6): 15 kod, mənbəli; kartda katalog mətni Voltİz kataloqunu üstələyir."""
        st = komanda.read_katalog(ROOT / "data")
        self.assertEqual(st["status"], "oxundu")
        self.assertEqual(set(st["items"]), set(forensics.FAULT_CATALOG))
        mv = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle)
        out = komanda.recommendation_cards(self.bundle.findings, mv, ROOT / "data")
        for c in out["cards"]:
            e = st["items"][c["code"]]
            self.assertEqual(c["kime"], e["kime"])
            self.assertEqual(c["ne_etmeli"], e["ne_etmeli"])
            self.assertEqual(c["source"]["ne_etmeli"], "komanda faylı")


class TestTeamFiles(unittest.TestCase):
    def test_01_missing_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = komanda.team_files(Path(td), None, [])
            for f in out["files"].values():
                self.assertEqual(f["status"], "gozlenilir")
            self.assertEqual(out["norms"], [])
            self.assertEqual(out["sensors"], [])
            self.assertEqual(out["ferziyye"], {})

    def test_02_defective_files_warn_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "norma").mkdir()
            (d / "kalibrasiya").mkdir()
            (d / "tovsiye").mkdir()
            (d / "norma" / "cihaz_normalari.csv").write_text(
                "sistem_key;gosterici;norma_deyeri;vahid;menbe;qeyd\n"
                "chiller_vrf;illik_kvts_m2;12,5;kVt·s/m²;;mənbəsiz\n"
                "nasos;pik_kvt;10;kVt;Test mənbə;\n"
                "chiller_vrf;pik_kvt;abc;kVt;Test mənbə;\n", encoding="utf-8")
            (d / "norma" / "sensorlar.csv").write_text("israf_kodu,sensor\nWEEKEND,X\n", encoding="utf-8")
            (d / "kalibrasiya" / "ferziyye.json").write_text("{bu json deyil", encoding="utf-8")
            (d / "tovsiye" / "katalog.json").write_text('{"WEEKEND": {"ne_etmeli": "siyahı deyil"}}', encoding="utf-8")
            out = komanda.team_files(d, None, [])
            f = out["files"]
            self.assertEqual(f["cihaz_normalari"]["status"], "xeta")
            self.assertEqual(f["cihaz_normalari"]["rejected"], 3)
            self.assertTrue(any("menbe" in w for w in f["cihaz_normalari"]["warnings"]))
            self.assertEqual(f["sensorlar"]["status"], "xeta")
            self.assertTrue(any("sütun" in w for w in f["sensorlar"]["warnings"]))
            self.assertEqual(f["ferziyye"]["status"], "xeta")
            self.assertTrue(f["katalog"]["warnings"])
            self.assertEqual(out["norms"], [])

    def test_03_valid_norm_compared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "norma").mkdir()
            (d / "norma" / "cihaz_normalari.csv").write_text(
                "sistem_key,gosterici,norma_deyeri,vahid,menbe,qeyd\nchiller_vrf,illik_kvts,1000,kVt·s,Test mənbə,\n", encoding="utf-8")
            twin_data = {"building_meta": {"area_m2": 100.0}, "equipment_table": [{"system_key": "chiller_vrf", "annual_kwh": 1100.0}],
                         "waste_map": {"systems": []}}
            out = komanda.team_files(d, twin_data, [])
            self.assertEqual(out["files"]["cihaz_normalari"]["status"], "oxundu")
            n = out["norms"][0]
            self.assertEqual(n["sim_value"], 1100.0)
            self.assertEqual(n["diff_pct"], 10.0)
            self.assertEqual(n["prov"]["norma_deyeri"], ["norma"])


class TestReplayApi(unittest.TestCase):
    def test_replay_endpoint(self) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        import uvicorn

        uv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error"))
        th = threading.Thread(target=uv.run, daemon=True)
        th.start()
        try:
            for _ in range(200):
                if uv.started:
                    break
                time.sleep(0.05)
            base = f"http://127.0.0.1:{port}/api/workspaces/a_binasi_2025"
            requests.get(f"{base}/twin", timeout=600).raise_for_status()  # təhlil hazır olsun
            t0 = time.perf_counter()
            r = requests.get(f"{base}/replay", params={"start": "2025-06-23", "days": 14}, timeout=60)
            secs = time.perf_counter() - t0
            self.assertEqual(r.status_code, 200)
            self.assertLess(secs, 2.0)
            self.assertEqual(r.json()["hours"], 336)
            self.assertEqual(requests.get(f"{base}/replay", params={"start": "2025-06-23", "days": 32}, timeout=60).status_code, 400)
            self.assertEqual(requests.get(f"{base}/replay", params={"start": "x", "days": 3}, timeout=60).status_code, 400)
            tv = requests.get(f"{base}/tovsiye", timeout=60).json()
            self.assertTrue(tv["cards"])
            km = requests.get(f"{base}/komanda", timeout=60).json()
            self.assertEqual(set(km["files"]), {"cihaz_normalari", "sensorlar", "ferziyye", "katalog", "qaz"})
            wi = requests.get(f"{base}/whatif", timeout=60)
            self.assertEqual(wi.status_code, 200)
            self.assertTrue(wi.json()["rows"])
            tw = requests.get(f"{base}/twin", timeout=60).json()
            self.assertIn("waste_map", tw)
            self.assertIn("provenance", tw)
        finally:
            uv.should_exit = True
            th.join(timeout=10)


if __name__ == "__main__":
    unittest.main()
