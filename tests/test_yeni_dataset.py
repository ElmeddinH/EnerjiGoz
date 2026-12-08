"""T9: yeni dataset dayanıqlığı — A-dan 8 variant (tests/fixtures/qur.py).

Hər variant: ingest (xəbərdarlıq kodları), cli.py (rəsmi cədvəl, ≤60 san keşsiz), server (upload → dashboard, data_warnings).
Temperatur sütunu olmayan variant aydın Azərbaycanca xəta verir — çökmə (traceback) yox.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import ingest, storage  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
GOLDEN_FORENSICS = ROOT / "tests" / "golden" / "a_binasi_2025__forensics.json"
OFFICIAL_COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]

# fayl → (gözlənilən data_warnings kodları, nəticə A ilə eynidir?, saat sayı)
EXPECT: dict[str, tuple[set[str], bool, int]] = {
    "a_basliq_3.xlsx": (set(), True, 8760),
    "a_basliq_10.csv": (set(), True, 8760),
    "b_ingilisce.csv": (set(), True, 8760),
    "c_noqteli_vergul.csv": (set(), True, 8760),
    "c_vergul_dirnaq.csv": (set(), True, 8760),
    "d_15deqiqe.csv": ({"INTERVAL_AGG"}, True, 8760),
    "e_bosluq_48.csv": ({"DATA_GAP"}, False, 8712),
    "f_insan_yox.csv": ({"OCC_MISSING"}, False, 8760),
    "g_isgunu_yox.csv": ({"WORKDAY_CALENDAR"}, False, 8760),
}
BAD = "h_temp_yox.csv"


def setUpModule() -> None:
    spec = importlib.util.spec_from_file_location("fixtures_qur", FIX / "qur.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if any(not (FIX / f).exists() for f in mod.FILES):
        mod.build_all(FIX)


def _golden_official() -> pd.DataFrame:
    rows = json.loads(GOLDEN_FORENSICS.read_text(encoding="utf-8"))["official_table"]
    return pd.DataFrame(rows, columns=OFFICIAL_COLS)


class TestIngestVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.a = ingest.load_building_dataset(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx").df

    def test_variants_read_with_expected_warnings(self) -> None:
        for name, (codes, same, hours) in EXPECT.items():
            with self.subTest(fayl=name):
                b = ingest.load_building_dataset(FIX / name)
                self.assertEqual({w["code"] for w in b.data_warnings}, codes)
                self.assertTrue(all(w["text"] for w in b.data_warnings))
                self.assertEqual(len(b.df), hours)
                if same:
                    self.assertAlmostEqual(float(b.df["kwh"].sum()), float(self.a["kwh"].sum()), delta=1e-6)
                    self.assertTrue((b.df["work"].to_numpy() == self.a["work"].to_numpy()).all())
                    self.assertAlmostEqual(float(b.df["temp"].sum()), float(self.a["temp"].sum()), delta=1e-6)

    def test_missing_temperature_is_clear_error(self) -> None:
        with self.assertRaises(ingest.DatasetError) as cm:
            ingest.load_building_dataset(FIX / BAD)
        msg = str(cm.exception)
        self.assertIn("Xarici temperatur sütunu tapılmadı", msg)
        self.assertIn("Faylda olan sütunlar", msg)

    def test_gap_warning_names_period(self) -> None:
        b = ingest.load_building_dataset(FIX / "e_bosluq_48.csv")
        txt = next(w["text"] for w in b.data_warnings if w["code"] == "DATA_GAP")
        self.assertIn("10.03.2025 12:00", txt)
        self.assertIn("48 saat", txt)


class TestCliVariants(unittest.TestCase):
    """cli.py → rəsmi cədvəl hər variant üçün (h istisna: aydın xəta, kod 2); vaxt ≤ 60 san, keşsiz."""

    def _cli(self, path: Path, out: Path) -> tuple[subprocess.CompletedProcess, float]:
        t0 = time.perf_counter()
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "cli.py"), str(path), "--out", str(out)],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=180)
        return r, time.perf_counter() - t0

    def test_cli_each_variant(self) -> None:
        golden = _golden_official()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            for name, (codes, same, _hours) in EXPECT.items():
                with self.subTest(fayl=name):
                    out = Path(td) / name
                    r, secs = self._cli(FIX / name, out)
                    self.assertEqual(r.returncode, 0, r.stderr[-800:])
                    self.assertLessEqual(secs, 60.0)
                    self.assertTrue((out / "Tapintilar_cedveli.xlsx").read_bytes().startswith(b"PK"))
                    tab = pd.read_csv(out / "Tapintilar_cedveli.csv", encoding="utf-8-sig")
                    self.assertEqual(list(tab.columns), OFFICIAL_COLS)
                    self.assertLessEqual(len(tab), 25)
                    self.assertEqual(r.stdout.count("XƏBƏRDARLIQ:"), len(codes))
                    if same:
                        pd.testing.assert_frame_equal(tab.reset_index(drop=True), golden, check_dtype=False)

    def test_cli_missing_temperature(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            r, _ = self._cli(FIX / BAD, Path(td))
        self.assertEqual(r.returncode, 2)
        self.assertIn("XƏTA: Xarici temperatur sütunu tapılmadı", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


class TestServerVariants(unittest.TestCase):
    """Server: upload → dashboard açılır, data_warnings düzgündür; h → 400 + aydın mesaj."""

    def test_upload_and_dashboard(self) -> None:
        import requests
        import uvicorn

        import server

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        store = storage.OperationalStore(Path(td.name) / "t9.db")
        patches = [mock.patch.object(server, "STORE", store), mock.patch.object(server, "UPLOAD_DIR", Path(td.name) / "uploads")]
        for p in patches:
            p.start()
        server.WORKSPACE_CACHE.clear()
        uv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error"))
        th = threading.Thread(target=uv.run, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(50):
                try:
                    if requests.get(f"{base}/api/health", timeout=2).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.2)
            for name, (codes, _same, _hours) in EXPECT.items():
                with self.subTest(fayl=name):
                    with open(FIX / name, "rb") as fh:
                        up = requests.post(f"{base}/api/workspaces/upload", files={"dataset": (name, fh)},
                                           data={"name": name, "area_m2": "18600"}, timeout=180)
                    self.assertEqual(up.status_code, 200, up.text[:500])
                    ws = up.json()["ws_id"]
                    dash = requests.get(f"{base}/api/workspaces/{ws}/dashboard", timeout=120)
                    self.assertEqual(dash.status_code, 200)
                    d = dash.json()
                    self.assertEqual({w["code"] for w in d.get("data_warnings", [])}, codes)
                    self.assertIn("kpis", d)
            with open(FIX / BAD, "rb") as fh:
                bad = requests.post(f"{base}/api/workspaces/upload", files={"dataset": (BAD, fh)}, data={"name": BAD}, timeout=60)
            self.assertEqual(bad.status_code, 400)
            self.assertIn("Xarici temperatur sütunu tapılmadı", bad.json()["error"])
        finally:
            uv.should_exit = True
            th.join(timeout=5)
            for p in patches:
                p.stop()
            server.WORKSPACE_CACHE.clear()
            td.cleanup()


if __name__ == "__main__":
    unittest.main()
