"""Parametrik 3D bina (voltiz/bina_qur.py) və mərtəbə yük bölgüsü (twin.compute_floor_load) testləri."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import bina_qur, twin  # noqa: E402
from voltiz.ingest import CANONICAL_EQUIP  # noqa: E402

CASES = {
    "A": (18600.0, 12, 55),    # server.py default iş mühitləri
    "B": (12400.0, 8, 40),
    "L": (40000.0, 4, 60),     # uzun lövhə → L-forma
    "kicik": (2500.0, 3, 12),
}
GOLDEN = ROOT / "tests" / "golden"


class TestBinaQur(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.built = {k: bina_qur.build(*v, name=k) for k, v in CASES.items()}

    def test_01_glb_header_and_chunks(self) -> None:
        for key, (glb, _) in self.built.items():
            magic, version, total = struct.unpack_from("<III", glb, 0)
            self.assertEqual(glb[:4], b"glTF", key)
            self.assertEqual((magic, version, total), (0x46546C67, 2, len(glb)), key)
            json_len, kind = struct.unpack_from("<I4s", glb, 12)
            self.assertEqual(kind, b"JSON")
            bin_len, bin_kind = struct.unpack_from("<I4s", glb, 20 + json_len)
            self.assertEqual(bin_kind, b"BIN\0")
            self.assertEqual(20 + json_len + 8 + bin_len, len(glb))
            gltf = bina_qur.read_glb_json(glb)
            self.assertEqual(gltf["asset"]["version"], "2.0")
            self.assertEqual(gltf["buffers"][0]["byteLength"], bin_len)

    def test_02_nodes_and_extras(self) -> None:
        canonical = {k for k, _, _ in CANONICAL_EQUIP}
        self.assertEqual(set(bina_qur.SYSTEMS), canonical)
        for key, (glb, meta) in self.built.items():
            floors = CASES[key][1]
            gltf = bina_qur.read_glb_json(glb)
            nodes = gltf["nodes"]
            # kök + fasad, dam, nüvə, zirzəmi + N mərtəbə + 6 avadanlıq node-u
            self.assertEqual(len(nodes), 1 + 4 + floors + 6, key)
            names = [n["name"] for n in nodes[1:]]
            self.assertEqual([n for n in names if n.startswith("mertebe_")], [f"mertebe_{k:02d}" for k in range(1, floors + 1)])
            systems_marked = {n["extras"]["system"] for n in nodes if "system" in n.get("extras", {})}
            systems_floor = {s for n in nodes for s in n.get("extras", {}).get("systems", [])}
            self.assertTrue(systems_marked <= canonical, key)
            self.assertEqual(systems_marked | systems_floor, canonical, key)
            for n in nodes[1:]:
                if "system" in n["extras"]:
                    self.assertTrue(n["name"].startswith(n["extras"]["system"] + "__"), n["name"])
            self.assertEqual(meta["nodes"], names)
            self.assertEqual({a["id"] for a in meta["avadanliq"]}, {n for n in names if "__" in n})
            self.assertTrue(set(bina_qur.MARKER_NODES) <= set(names))
            self.assertIn("simulyasiya", nodes[0]["extras"]["status"])

    def test_03_size_and_shape(self) -> None:
        for key, (glb, meta) in self.built.items():
            self.assertLess(len(glb), 3 * 1024 * 1024, f"{key}: {len(glb):,} bayt")
            area, floors, _ = CASES[key]
            self.assertAlmostEqual(meta["olculer"]["mertebe_sahesi_m2"] * floors, area, delta=floors * 0.1)
        self.assertEqual(self.built["A"][1]["olculer"]["forma"], "düzbucaqlı")
        self.assertEqual(self.built["L"][1]["olculer"]["forma"], "L-forma")

    def test_04_ferziyyeler(self) -> None:
        f = self.built["A"][1]["ferziyyeler"]
        for key in ("mertebe_hundurluyu_m", "derinlik_m", "esas_fasad", "avadanliq_yerleri", "yuk_bolgusu"):
            self.assertIn(key, f)
        self.assertEqual(f["derinlik_m"], 18.0)
        self.assertEqual(set(f["avadanliq_yerleri"]), set(bina_qur.SYSTEMS))
        self.assertEqual(set(f["yuk_bolgusu"]), set(bina_qur.SYSTEMS))
        self.assertEqual(f["ahu_vav_qurgu_sayi"], self.built["A"][1]["giris"]["floors"] + 1)  # T4: N+1 qurğu
        json.dumps(self.built["A"][1], ensure_ascii=False)  # bina.json seriallaşır

    def test_05_floor_load_preserves_totals(self) -> None:
        for ws, floors in (("a_binasi_2025", 12), ("b_binasi_demo", 8)):
            twin_data = json.loads((GOLDEN / f"{ws}__twin.json").read_text(encoding="utf-8"))
            fl = twin.compute_floor_load(twin_data, floors)
            self.assertEqual(set(fl["profiles"]), set(twin_data["typical_profiles"]))
            for slug, prof in twin_data["typical_profiles"].items():
                out = fl["profiles"][slug]
                self.assertEqual(len(out["floors"]), floors)
                for h in range(24):
                    expected = sum(s["kw"][h] for s in prof["series"].values())
                    got = sum(f["total_kw"][h] for f in out["floors"]) + sum(m["kw"][h] for m in out["markers"])
                    self.assertAlmostEqual(got, expected, delta=0.001 * (floors + 3), msg=f"{ws}/{slug}/{h}")
                    # sistem üzrə də cəm saxlanılır
                    for sys_key, s in prof["series"].items():
                        on_floors = sum(f["systems"].get(sys_key, [0.0] * 24)[h] for f in out["floors"])
                        on_markers = sum(m["kw"][h] for m in out["markers"] if m["system"] == sys_key)
                        self.assertAlmostEqual(on_floors + on_markers, s["kw"][h], delta=0.001 * (floors + 2))
                # server_ac yalnız 1-ci mərtəbədə, paylanan yüklər bərabər
                self.assertTrue(all("server_ac" not in f["systems"] for f in out["floors"][1:]))
                lit = [f["systems"]["lighting_it"][14] for f in out["floors"]]
                self.assertAlmostEqual(max(lit), min(lit), places=6)
            self.assertEqual({m["id"] for m in fl["profiles"]["summer_workday"]["markers"]}, set(bina_qur.MARKER_NODES))
            # 6 avadanlıq node-unun yükü: cəmi + heaters_plugs (node-suz) = profil cəmi
            for slug, prof in twin_data["typical_profiles"].items():
                out = fl["profiles"][slug]
                self.assertEqual({e["id"] for e in out["equipment"]}, set(bina_qur.MARKER_NODES) | set(bina_qur.FLOOR_EQUIP_NODES))
                for h in (3, 14):
                    eq = sum(e["kw"][h] for e in out["equipment"]) + prof["series"]["heaters_plugs"]["kw"][h]
                    self.assertAlmostEqual(eq, out["total_kw"][h], delta=0.001 * (floors + 6))
                self.assertEqual(out["peak_floor_kw"], max(max(f["total_kw"]) for f in out["floors"]))


class TestBinaEndpoints(unittest.TestCase):
    """model.glb / bina.json: building_meta STORE-dan gəlir, tam təhlil işə düşmür, boş keşdə < 5 san."""

    def test_06_endpoints_cold_cache(self) -> None:
        import asyncio
        import tempfile
        import time

        import server
        from starlette.requests import Request
        from voltiz import storage

        old_store, old_cache = server.STORE, server.BINA_CACHE_DIR
        with tempfile.TemporaryDirectory(prefix="voltiz_bina_", ignore_cleanup_errors=True) as tmp:
            try:
                server.STORE = storage.OperationalStore(Path(tmp) / "t.db")
                server.BINA_CACHE_DIR = Path(tmp) / "bina_cache"
                server._bootstrap_default_workspaces()
                server.WORKSPACE_CACHE.clear()
                for ws in ("a_binasi_2025", "b_binasi_demo"):
                    req = Request({"type": "http", "method": "GET", "path_params": {"ws_id": ws}, "headers": [], "query_string": b""})
                    t0 = time.perf_counter()
                    resp = asyncio.run(server.api_model_glb(req))
                    dt = time.perf_counter() - t0
                    self.assertEqual(resp.status_code, 200, ws)
                    self.assertLess(dt, 5.0, f"{ws}: boş keşdə {dt:.2f} san")
                    self.assertEqual(Path(resp.path).read_bytes()[:4], b"glTF")
                    meta = json.loads(Path(asyncio.run(server.api_bina_json(req)).path).read_text(encoding="utf-8"))
                    ws_meta = server.STORE.get_workspace(ws)
                    self.assertEqual(meta["giris"]["floors"], ws_meta["floors"])
                    self.assertEqual(meta["giris"]["area_m2"], round(ws_meta["area_m2"], 1))
                self.assertEqual(server.WORKSPACE_CACHE, {}, "model.glb tam təhlili işə salmamalıdır")
                missing = Request({"type": "http", "method": "GET", "path_params": {"ws_id": "yoxdur"}, "headers": [], "query_string": b""})
                self.assertEqual(asyncio.run(server.api_model_glb(missing)).status_code, 404)
            finally:
                server.STORE, server.BINA_CACHE_DIR = old_store, old_cache


if __name__ == "__main__":
    unittest.main()
