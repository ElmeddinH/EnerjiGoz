"""Voltİz Enterprise — Tam Avtomatlaşdırılmış Mühəndis, M&V, Təhlükəsizlik və REST API Test Paketi."""
from __future__ import annotations

import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import uvicorn

import server
from voltiz import baseline, exporter, forensics, ingest, mv_esco, storage

ROOT = Path(__file__).resolve().parent.parent
DATA_V2 = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
EQUIP_V2 = ROOT / "data" / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx"


class VoltIzEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bds = ingest.load_building_dataset(DATA_V2, equipment_path=EQUIP_V2)
        cls.model = baseline.fit_baseline(cls.bds.df)
        cls.bundle = forensics.run_forensics(cls.bds, cls.model)

    def test_01_ingestion_and_schema_variants(self) -> None:
        self.assertEqual(len(self.bds.df), 8760)
        self.assertAlmostEqual(float(self.bds.df["kwh"].sum()), 1199912.91, delta=1.0)
        self.assertAlmostEqual(sum(self.bds.equip_shares.values()), 1.0, places=4)

        # Alternativ sütun adları ilə CSV yüklənməsi
        alt = pd.DataFrame({
            "Timestamp": pd.date_range("2025-01-01", periods=120, freq="h"),
            "Electricity_kWh": np.linspace(45.0, 90.0, 120),
            "Outdoor_Temp_C": np.linspace(5.0, 14.0, 120),
            "People_Count": [0 if h < 8 or h > 17 else 240 for h in range(120)],
            "Is_Workday": ["Bəli"] * 96 + ["Xeyr"] * 24,
        })
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "alt_schema.csv"
            alt.to_csv(p, index=False)
            loaded = ingest.load_building_dataset(p)
            self.assertEqual(len(loaded.df), 120)
            self.assertEqual(int(loaded.df["work"].sum()), 96)

    def test_02_ashrae_guideline14_validation(self) -> None:
        wh_val = self.model.validation["WH"]
        ov_val = self.model.validation["overall"]
        self.assertTrue(wh_val["ashrae_pass"])
        self.assertLessEqual(wh_val["cvrmse_pct"], 15.0)
        self.assertLessEqual(abs(wh_val["nmbe_pct"]), 5.0)
        # 08.12 T1: 21 bayram iş saatlarından çıxdı → WH dispersiyası azaldı, R² 0.947→0.907;
        # CV(RMSE) 7.93→7.37%, NMBE yaxşılaşdı. G14 meyarı CV/NMBE-dir, R² deyil.
        self.assertGreaterEqual(wh_val["r2"], 0.90)
        self.assertGreaterEqual(ov_val["r2"], 0.98)
        self.assertTrue(ov_val["ashrae_pass"])

    def test_03_official_2025_findings_and_gap_split(self) -> None:
        self.assertTrue(self.bundle.has_anomalies)
        self.assertLessEqual(len(self.bundle.findings), 25)
        self.assertEqual(len(self.bundle.findings), 7)

        off_df = self.bundle.official_dataframe()
        expected_cols = [
            "№",
            "Başlanğıc tarixi",
            "Son tarix",
            "Günün hissəsi",
            "Artıq istehlak, kVt·saat",
            "Ehtimal olunan səbəb",
            "Sübut (qısa)",
        ]
        self.assertEqual(list(off_df.columns), expected_cols)

        # İyun-İyul çiller deqradasiyası və Avqust 12-20 / Avqust 25 - Sentyabr 26 ayrı soyutma epizodları olmalıdır
        periods = [(f.start.strftime("%Y-%m-%d"), f.end.strftime("%Y-%m-%d"), f.code) for f in self.bundle.findings]
        self.assertTrue(any(s == "2025-06-23" and e == "2025-07-16" and c == "CHILLER_DEGRADE" for s, e, c in periods))
        self.assertTrue(any(s == "2025-08-12" and e == "2025-08-20" and c == "COOL_SETPOINT" for s, e, c in periods))
        self.assertTrue(any(s == "2025-08-25" and e == "2025-09-26" and c == "COOL_SETPOINT" for s, e, c in periods))

        # Hər səbəbdə «fərziyyə» şəffaflıq qeydi olmalıdır
        for f in self.bundle.findings:
            self.assertIn("fərziyyə", f.cause_text.lower())

    def test_04_clean_building_null_verdict(self) -> None:
        rng = np.random.default_rng(123)
        clean_df = self.bds.df.copy()
        clean_df["kwh"] = np.maximum(
            15.0,
            self.model.predict_clean_reference(clean_df) + rng.normal(0.0, 2.8, size=len(clean_df)),
        )
        clean_bds = ingest.BuildingDataset(
            df=clean_df,
            building_name="Təmiz Bina",
            area_m2=18600.0,
            floors=12,
            rooms_per_floor=55,
            equip_shares=self.bds.equip_shares,
        )
        m_clean = baseline.fit_baseline(clean_bds.df)
        b_clean = forensics.run_forensics(clean_bds, m_clean)
        self.assertFalse(b_clean.has_anomalies)
        self.assertEqual(len(b_clean.findings), 0)
        self.assertIn("aşkarlanmadı", b_clean.verdict.lower())

    def test_05_live_stress_test_all_4_judge_scenarios(self) -> None:
        for fault in ("night_ac", "cycling_boiler", "freon_leak", "simul_hc"):
            res = mv_esco.run_live_stress_test(self.bds, self.model, fault_type=fault, seed=42)
            self.assertTrue(res["detected"], f"{fault} aşkarlanmadı: {res}")
            self.assertTrue(res["rubric"]["overlap_pass"], f"{fault} tarix kəsişməsi uğursuz: {res}")
            self.assertTrue(res["rubric"]["duration_le_2x_pass"], f"{fault} müddət <=2x uğursuz: {res}")
            self.assertTrue(res["rubric"]["day_part_pass"], f"{fault} günün hissəsi uğursuz: {res}")
            self.assertTrue(res["rubric"]["kwh_within_30pct_pass"], f"{fault} +-30% kWh uğursuz: {res}")

    def test_06_sqlite_closed_loop_updates_ipmvp_act(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = storage.OperationalStore(Path(td) / "test.db")
            st.sync_incidents("ws1", self.bundle)
            target_f = next(f for f in self.bundle.findings if f.start.strftime("%Y-%m") == "2025-04")
            st.update_incident(
                "ws1",
                finding_no=target_f.no,
                status="fixed",
                intervention_date="2025-05-06",
                actor="Sınaq Mühəndisi",
                notes="Klapan bağlandı",
                checklist_done=[0, 1],
            )
            iv_map = st.interventions_map("ws1")
            self.assertIn(target_f.no, iv_map)
            mv_res = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle, interventions=iv_map, include_gas_bonus=True)
            act = next(a for a in mv_res["acts"] if a["no"] == target_f.no)
            self.assertEqual(act["intervention_date"], "2025-05-06")
            self.assertEqual(act["status"], "təsdiqləndi")
            self.assertGreater(mv_res["scenarios"][1]["gas_bonus_azn"], 0.0)

    def test_06b_status_split_normalized_vs_verified(self) -> None:
        """T2: tədbir qeydi (tarix + icraçı) olmadan "təsdiqləndi" yoxdur; qənaət bölgüsünün cəmi = ölçülmüş ümumi azalma."""
        target_no = next(f.no for f in self.bundle.findings if f.start.strftime("%Y-%m") == "2025-04")
        cases = {
            "tədbirsiz": {},
            "icraçısız": {target_no: {"intervention_date": "2025-05-06", "actor": ""}},
            "icraçılı": {target_no: {"intervention_date": "2025-05-06", "actor": "Baş energetik"}},
        }
        for name, iv_map in cases.items():
            with self.subTest(name=name):
                mv_res = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle, interventions=iv_map)
                acts, sm = mv_res["acts"], mv_res["acts_summary"]
                act = next(a for a in acts if a["no"] == target_no)
                if name == "icraçılı":
                    self.assertEqual(act["status"], "təsdiqləndi")
                    self.assertTrue(act["with_intervention"])
                    self.assertGreater(sm["verified_savings_kwh"], 0.0)
                else:
                    self.assertNotIn("təsdiqləndi", [a["status"] for a in acts])
                    self.assertEqual(sm["verified"], 0)
                    self.assertEqual(sm["verified_savings_kwh"], 0.0)
                total = sum(a["avoided_measured_kwh"] for a in acts)
                self.assertAlmostEqual(sm["verified_savings_kwh"] + sm["normalized_kwh"], total, delta=0.1 * len(acts))
                self.assertEqual(sm["confirmed"], sm["normalized"] + sm["verified"])

    def test_06c_portfolio_projection_real_vs_assumed(self) -> None:
        """T7-3: '100 binaya tətbiq etsək' portfelin real orta israfı ilə; keş yoxdursa köhnə fərziyyə + nişan. Köhnə açar dəyişmir."""
        old = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle, interventions={})
        new = mv_esco.compute_mv_and_passport(self.bds, self.model, self.bundle, interventions={},
                                              portfolio_basis={"waste_pct": 3.0, "objects": 32})
        self.assertEqual(old["portfolio"], new["portfolio"])
        self.assertEqual(old["portfolio_real"]["source"], "fərziyyə")
        self.assertEqual(old["portfolio_real"]["saved_azn_yr"], old["portfolio"]["saved_azn_yr"])
        pr = new["portfolio_real"]
        self.assertEqual((pr["source"], pr["objects"], pr["assumed_waste_pct"]), ("portfel", 32, 3.0))
        self.assertAlmostEqual(pr["saved_mwh_yr"], old["portfolio"]["saved_mwh_yr"] * 3.0 / 6.0, delta=0.2)

    def test_07_security_and_offline_invariants(self) -> None:
        # Kodda heç bir Telegram bot tokeni və ya xarici CDN linki olmamalıdır
        import re
        token_re = re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{32,}\b")
        for path in list(ROOT.glob("*.py")) + list((ROOT / "voltiz").glob("*.py")) + list((ROOT / "static").glob("*.*")):
            if path.is_file():
                txt = path.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(token_re.search(txt), f"Gizli token tapıldı: {path}")
                if path.suffix in (".html", ".css", ".js"):
                    self.assertNotIn("https://cdn.", txt.lower())
                    self.assertNotIn("fonts.googleapis", txt.lower())

    def test_08_http_api_and_excel_exports(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

        # Real data/voltiz.db-yə (demo bazası) toxunmamaq üçün müvəqqəti baza (T2-b)
        td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        real_store = server.STORE
        server.STORE = storage.OperationalStore(Path(td.name) / "api_test.db")
        server.WORKSPACE_CACHE.clear()
        server._bootstrap_default_workspaces()
        cfg = uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error")
        uv_srv = uvicorn.Server(cfg)
        th = threading.Thread(target=uv_srv.run, daemon=True)
        th.start()

        base_url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(30):
                try:
                    r0 = requests.get(f"{base_url}/api/workspaces", timeout=2)
                    if r0.status_code == 200:
                        break
                except Exception:
                    time.sleep(0.2)

            r_idx = requests.get(f"{base_url}/", timeout=5)
            self.assertEqual(r_idx.status_code, 200)
            self.assertIn("Voltİz", r_idx.text)

            r_ws = requests.get(f"{base_url}/api/workspaces", timeout=5).json()
            ws_ids = [w["ws_id"] for w in r_ws["workspaces"]]
            self.assertIn("a_binasi_2025", ws_ids)

            for ep in ("dashboard", "forensics", "twin", "incidents", "mv"):
                resp = requests.get(f"{base_url}/api/workspaces/a_binasi_2025/{ep}", timeout=60)
                self.assertEqual(resp.status_code, 200, f"{ep} uğursuz oldu")

            r_xlsx = requests.get(f"{base_url}/api/workspaces/a_binasi_2025/export/official.xlsx", timeout=15)
            self.assertEqual(r_xlsx.status_code, 200)
            self.assertTrue(r_xlsx.content.startswith(b"PK"))
        finally:
            uv_srv.should_exit = True
            th.join(timeout=5)
            server.STORE = real_store
            server.WORKSPACE_CACHE.clear()
            td.cleanup()


if __name__ == "__main__":
    unittest.main()
