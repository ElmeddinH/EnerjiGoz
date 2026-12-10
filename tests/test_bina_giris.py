"""T34-B: 3D bina girişinin dayanıqlığı — mərtəbə/otaq/sahə nə olursa olsun server düşmür, donmur.

Hallar: metadata yoxdur; 1, 3, 5, 25, 60 mərtəbə; 47 otaq (mərtəbəyə bölünmür); otaq 0 / 5000;
sahə yoxdur; mənfi / qeyri-rəqəm / NaN; 1e9 m² və 5000 mərtəbə (əvvəl donurdu). A/B görünüşü dəyişmir.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import bina_qur, ingest, storage  # noqa: E402

# (sahə, mərtəbə, otaq/mərtəbə, otaq cəmi) → gözlənilən (mərtəbə, otaq/mərtəbə, şərti)
CASES = {
    "metadata_yox": ((None, None, None, None), (12, 55, True)),
    "1_mertebe": ((3000, 1, 20, None), (1, 20, False)),
    "3_mertebe": ((6000, 3, 30, None), (3, 30, False)),
    "5_mertebe_47_otaq": ((8000, 5, None, 47), (5, 10, False)),
    "25_mertebe": ((30000, 25, 40, None), (25, 40, False)),
    "60_mertebe": ((90000, 60, 120, None), (60, 120, False)),
    "otaq_0": ((18600, 12, 0, None), (12, 55, True)),
    "otaq_5000": ((18600, 12, 5000, None), (12, 120, False)),
    "sahe_yox": ((None, 8, 40, None), (8, 40, True)),
    "menfi": ((-5, -3, -4, None), (12, 55, True)),
    "qeyri_reqem": (("abc", "x", "?", None), (12, 55, True)),
    "nan_inf": ((float("nan"), float("inf"), None, None), (12, 55, True)),
    "nehəng": ((1e9, 5000, 55, None), (60, 55, False)),
    "metn_reqem": (("18 600", "12 mərtəbə", "55,0", None), (12, 55, False)),
}
# A/B GLB-si T34-dən əvvəlki bina_qur.build ilə (sha256, ilk 16) — görünüş dəyişməməlidir
AB_GLB_SHA = {("A binası", 18600.0, 12, 55): "42660e49a50fe5e6", ("B binası", 12400.0, 8, 40): "2811bd78ce5ecefa"}


class TestBinaGiris(unittest.TestCase):
    def test_01_sanitize_all_cases(self) -> None:
        for key, ((a, f, r, tot), (ef, er, es)) in CASES.items():
            with self.subTest(key):
                p = bina_qur.sanitize_params(a, f, r, tot)
                self.assertEqual((p["floors"], p["rooms_per_floor"], p["sertli"]), (ef, er, es))
                lo, hi = bina_qur.FLOORS_RANGE
                self.assertTrue(lo <= p["floors"] <= hi)
                lo, hi = bina_qur.ROOMS_PF_RANGE
                self.assertTrue(lo <= p["rooms_per_floor"] <= hi)
                self.assertTrue(bina_qur.AREA_MIN_M2 <= p["area_m2"] <= bina_qur.AREA_MAX_M2)
                self.assertLessEqual(p["area_m2"] / p["floors"], bina_qur.PLATE_MAX_M2 + 1e-9)
                if es:
                    self.assertTrue(any("şərti" in q for q in p["qeydler"]), p["qeydler"])

    def test_02_build_every_case_fast(self) -> None:
        for key, ((a, f, r, tot), _) in CASES.items():
            with self.subTest(key):
                p = bina_qur.sanitize_params(a, f, r, tot)
                t0 = time.perf_counter()
                glb, meta = bina_qur.build(p["area_m2"], p["floors"], p["rooms_per_floor"], key)
                self.assertLess(time.perf_counter() - t0, 5.0)
                self.assertEqual(glb[:4], b"glTF")
                self.assertEqual(len(meta["mertebeler"]), p["floors"])
                self.assertLess(len(glb), 12 * 1024 * 1024)

    def test_03_ab_unchanged(self) -> None:
        for (name, a, f, r), sha in AB_GLB_SHA.items():
            p = bina_qur.sanitize_params(a, f, r)
            self.assertEqual((p["area_m2"], p["floors"], p["rooms_per_floor"], p["sertli"], p["qeydler"]), (a, f, r, False, []))
            glb, _ = bina_qur.build(p["area_m2"], p["floors"], p["rooms_per_floor"], name)
            self.assertEqual(hashlib.sha256(glb).hexdigest()[:16], sha, name)

    def test_04_metadata_floors_rooms(self) -> None:
        top = pd.DataFrame([["Obyektin adı:", "C binası"], ["Obyektin sahəsi (m²):", "8 000"],
                            ["Mərtəbə sayı:", "5"], ["Otaq sayı:", "47"], ["Tarix", "Saat"]])
        meta = ingest._extract_excel_metadata(top)
        self.assertEqual((meta["area_m2"], meta["floors"], meta["rooms_total"]), (8000.0, "5", "47"))
        p = bina_qur.sanitize_params(meta["area_m2"], meta["floors"], meta.get("rooms_per_floor"), meta["rooms_total"])
        self.assertEqual((p["floors"], p["rooms_per_floor"], p["sertli"]), (5, 10, False))
        # A-nın metadatasında mərtəbə/otaq yoxdur → əvvəlki kimi
        a_meta = ingest.read_building_meta(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
        self.assertNotIn("floors", a_meta)
        self.assertNotIn("rooms_total", a_meta)
        self.assertEqual(ingest.read_building_meta(ROOT / "yoxdur.xlsx"), {})

    def test_05_api_bad_db_values(self) -> None:
        """Bazada (köhnə/əl ilə) pis dəyər olsa da /model.glb və /bina.json 200, «şərti» etiketi bina.json-da."""
        import server
        from starlette.requests import Request

        old_store, old_cache = server.STORE, server.BINA_CACHE_DIR
        try:
            with tempfile.TemporaryDirectory() as tmp:
                server.STORE = storage.OperationalStore(Path(tmp) / "t.db")
                server.BINA_CACHE_DIR = Path(tmp) / "bina_cache"
                rows = {"ws_neg": (-5, -3, -4, None), "ws_big": (1e9, 5000, 5000, None), "ws_zero": (0, 0, 0, None),
                        "ws_sertli": (18600, 12, 55, json.dumps({"sertli": True, "qeydler": ["mərtəbə verilməyib — şərti 12 götürüldü"]}))}
                for ws, (a, f, r, info) in rows.items():
                    server.STORE.upsert_workspace(ws, f"{ws} — test", str(Path(tmp) / "yox.csv"), None, a, f, r, bina_info=info)
                for ws in rows:
                    req = Request({"type": "http", "method": "GET", "path_params": {"ws_id": ws}, "headers": []})
                    t0 = time.perf_counter()
                    resp = asyncio.run(server.api_model_glb(req))
                    self.assertEqual(resp.status_code, 200, ws)
                    self.assertLess(time.perf_counter() - t0, 5.0, ws)
                    self.assertEqual(Path(resp.path).read_bytes()[:4], b"glTF")
                    meta = json.loads(Path(asyncio.run(server.api_bina_json(req)).path).read_text(encoding="utf-8"))
                    self.assertTrue(1 <= meta["giris"]["floors"] <= 60, ws)
                    self.assertTrue(1 <= meta["giris"]["rooms_per_floor"] <= 120, ws)
                    self.assertIn("sertli", meta)
                    if ws in ("ws_neg", "ws_zero", "ws_sertli"):
                        self.assertTrue(meta["sertli"], ws)
                    self.assertTrue(meta["giris_qeydleri"], ws)
                # A/B: sertli yoxdur, qeyd yoxdur
                server._bootstrap_default_workspaces()
                for ws in ("a_binasi_2025", "b_binasi_demo"):
                    if server.STORE.get_workspace(ws) is None:
                        continue
                    req = Request({"type": "http", "method": "GET", "path_params": {"ws_id": ws}, "headers": []})
                    meta = json.loads(Path(asyncio.run(server.api_bina_json(req)).path).read_text(encoding="utf-8"))
                    self.assertEqual((meta["sertli"], meta["giris_qeydleri"]), (False, []), ws)
        finally:
            server.STORE, server.BINA_CACHE_DIR = old_store, old_cache

    def test_06_api_upload_bad_form_unicode_name(self) -> None:
        """Brauzerdən yükləmə: «A binası 2026 (yekun).xlsx», mərtəbə «abc», otaq 5000, sahə boş → 200 (əvvəl 500)."""
        import io

        import server
        from starlette.datastructures import FormData, UploadFile

        class _Req:  # api_upload_workspace yalnız request.form() oxuyur
            def __init__(self, form: FormData) -> None:
                self._form = form

            async def form(self) -> FormData:
                return self._form

        saved = (server.STORE, server.BINA_CACHE_DIR, server.UPLOAD_DIR, dict(server.WORKSPACE_CACHE))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                server.STORE = storage.OperationalStore(Path(tmp) / "t.db")
                server.BINA_CACHE_DIR = Path(tmp) / "bina_cache"
                server.UPLOAD_DIR = Path(tmp) / "Yükləmə qovluğu"
                raw = (ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx").read_bytes()
                up = UploadFile(file=io.BytesIO(raw), filename="A binası 2026 (yekun).xlsx")
                form = FormData([("dataset", up), ("name", ""), ("area_m2", ""), ("floors", "abc"), ("rooms_per_floor", "5000")])
                resp = asyncio.run(server.api_upload_workspace(_Req(form)))
                body = json.loads(resp.body)
                self.assertEqual(resp.status_code, 200, body)
                self.assertEqual(body["name"], "A binası 2026 (yekun)")
                self.assertEqual((body["bina"]["floors"], body["bina"]["rooms_per_floor"], body["bina"]["sertli"]), (12, 120, True))
                self.assertEqual(body["bina"]["area_m2"], 18600.0)  # A metadatasındakı sahə
                self.assertTrue(list(server.UPLOAD_DIR.glob("ws_*.xlsx")), "ASCII ad ilə saxlanmalıdır")
                from starlette.requests import Request
                req = Request({"type": "http", "method": "GET", "path_params": {"ws_id": body["ws_id"]}, "headers": []})
                meta = json.loads(Path(asyncio.run(server.api_bina_json(req)).path).read_text(encoding="utf-8"))
                self.assertTrue(meta["sertli"])
                self.assertTrue(any("abc" in q for q in meta["giris_qeydleri"]))
                # dataset seçilməyib → aydın 400
                resp = asyncio.run(server.api_upload_workspace(_Req(FormData([("name", "x")]))))
                self.assertEqual(resp.status_code, 400)
        finally:
            server.STORE, server.BINA_CACHE_DIR, server.UPLOAD_DIR = saved[:3]
            server.WORKSPACE_CACHE.clear()
            server.WORKSPACE_CACHE.update(saved[3])


if __name__ == "__main__":
    unittest.main()
