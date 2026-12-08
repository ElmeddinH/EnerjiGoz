"""T6: Nazirlik DEMO portfeli — sərhəd (Qarabağ və Naxçıvan daxil), sabit seed, anonim adlar, real pipeline, API."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, ingest, portfel, storage  # noqa: E402

GEO = ROOT / "static" / "vendor" / "geo" / "azerbaijan.geojson"


def _inside(pt: tuple[float, float], ring: list) -> bool:
    x, y = pt
    c = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


class TestPortfelGeo(unittest.TestCase):
    def test_border_includes_nakhchivan_and_karabakh(self) -> None:
        geo = json.loads(GEO.read_text(encoding="utf-8"))
        polys = []
        for ft in geo["features"]:
            g = ft["geometry"]
            polys += g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        points = {"Naxçıvan": (45.41, 39.21), "Xankəndi": (46.75, 39.82), "Şuşa": (46.75, 39.76), "Bakı": (49.87, 40.41)}
        for name, pt in points.items():
            with self.subTest(name=name):
                self.assertTrue(any(_inside(pt, p[0]) and not any(_inside(pt, h) for h in p[1:]) for p in polys), name)

    def test_city_coordinates_inside_border(self) -> None:
        geo = json.loads(GEO.read_text(encoding="utf-8"))
        polys = [p for ft in geo["features"] for p in ft["geometry"]["coordinates"]]
        for city, c in portfel.CITIES.items():
            with self.subTest(city=city):
                self.assertTrue(any(_inside((c["lon"], c["lat"]), p[0]) for p in polys), city)


class TestPortfelPlan(unittest.TestCase):
    def test_plan_deterministic_and_anonymous(self) -> None:
        a, b = portfel.plan_portfolio(), portfel.plan_portfolio()
        self.assertEqual([vars(s) for s in a], [vars(s) for s in b])
        admin = [s for s in a if s.kind == "inzibati bina"]
        self.assertEqual(len(admin), 30)
        self.assertEqual(sum(1 for s in admin if not s.faults), portfel.N_CLEAN)
        self.assertEqual(sum(1 for s in a if s.kind == "sənaye obyekti"), len(portfel.INDUSTRIAL_PLAN))
        self.assertEqual(len({s.obj_id for s in a}), len(a))
        name_re = re.compile(r"^Obyekt-\d{3} · (" + "|".join(portfel.CITIES) + r") · (inzibati bina|sənaye obyekti) · [\d ]+ m²$")
        for s in a:
            self.assertRegex(s.name, name_re)


class TestPortfelPipeline(unittest.TestCase):
    """Bir anomaliyalı və bir təmiz obyekt tam pipeline-dan keçir (CSV → ingest → baza → forensika → M&V)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = ingest.load_building_dataset(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
        cls.model, _ = baseline.fit_baseline_cached(cls.base.df, ROOT / "data" / "model_cache")
        cls.specs = portfel.plan_portfolio()

    def _run(self, spec):
        df, injected = portfel.synth_dataframe(spec, self.base.df, self.model, np.random.default_rng(1))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            csv = Path(td) / "obj.csv"
            portfel.write_csv(df, csv)
            res, _meta = portfel.analyze_csv(csv, spec, None)
        return res, injected

    def test_faulty_object_detected(self) -> None:
        spec = next(s for s in self.specs if len(s.faults) >= 2)
        res, injected = self._run(spec)
        self.assertGreaterEqual(res["findings_count"], 1)
        overlaps = [any(f["start"] <= i["end"] and i["start"] <= f["end"] for f in res["findings"]) for i in injected]
        self.assertTrue(any(overlaps), f"yerləşdirilən nasazlıq tapılmadı: {injected} / {res['findings']}")
        self.assertAlmostEqual(res["priority"], res["waste_azn"] * res["confidence"], delta=0.2)

    def test_clean_object_has_no_findings(self) -> None:
        spec = next(s for s in self.specs if s.kind == "inzibati bina" and not s.faults)
        res, injected = self._run(spec)
        self.assertEqual(injected, [])
        self.assertEqual(res["findings_count"], 0)
        self.assertEqual(res["priority"], 0.0)


class TestPortfelApi(unittest.TestCase):
    def test_not_ready_then_open(self) -> None:
        import server
        from starlette.requests import Request

        def req(path_params=None, method="GET"):
            return Request({"type": "http", "method": method, "path_params": path_params or {}, "headers": [], "query_string": b""})

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            pdir = Path(td) / "portfel"
            store = storage.OperationalStore(Path(td) / "t.db")
            with mock.patch.object(server, "PORTFEL_DIR", pdir), mock.patch.object(server, "STORE", store):
                server._PORTFEL_CACHE.update(mtime=None, data=None)
                r = json.loads(asyncio.run(server.api_portfolio(req())).body)
                self.assertFalse(r["ready"])
                self.assertIn("DEMO PORTFEL", r["badge"])

                pdir.mkdir()
                (pdir / "obyekt-001.csv").write_text("date,hour,kwh,temp\n", encoding="utf-8")
                objs = [
                    {"id": "Obyekt-001", "name": "Obyekt-001 · Bakı · inzibati bina · 10 000 m²", "connected": True, "csv": "obyekt-001.csv",
                     "area_m2": 10000.0, "floors": 9, "rooms_per_floor": 39},
                    {"id": "Obyekt-002", "name": "Obyekt-002 · Gəncə · sənaye obyekti · 9 000 m²", "connected": False},
                    {"id": "A binası", "name": "A binası · real dataset", "connected": True, "ws_id": "a_binasi_2025"},
                ]
                (pdir / "portfel.json").write_text(json.dumps({"badge": portfel.BADGE, "objects": objs}, ensure_ascii=False), encoding="utf-8")
                r = json.loads(asyncio.run(server.api_portfolio(req())).body)
                self.assertTrue(r["ready"])
                self.assertEqual(len(r["objects"]), 3)

                r1 = json.loads(asyncio.run(server.api_portfolio_open(req({"obj_id": "Obyekt-001"}, "POST"))).body)
                self.assertEqual(r1["ws_id"], "pf_obyekt_001")
                self.assertEqual(store.get_workspace("pf_obyekt_001")["area_m2"], 10000.0)
                r2 = asyncio.run(server.api_portfolio_open(req({"obj_id": "Obyekt-002"}, "POST")))
                self.assertEqual(r2.status_code, 400)
                r3 = json.loads(asyncio.run(server.api_portfolio_open(req({"obj_id": "A binası"}, "POST"))).body)
                self.assertEqual(r3["ws_id"], "a_binasi_2025")
                server._PORTFEL_CACHE.update(mtime=None, data=None)


if __name__ == "__main__":
    unittest.main()
