"""T11 — EnerjiGöz mühərriki Voltİz-in içində (Variant C): bir mühərrik, bir rəqəm.

1. Defolt mühərrik enerjigoz-dur; A binası: 7 sətir, 93 964 kVt·s (main ilə ±1%), kodlar main-dəki kimi.
2. Rəsmi cədvəl main-in `outputs/Tapintilar_cedveli.csv`-i ilə eyni dövr / hissə / kVt·s verir (fayl git-dən oxunur; yoxdursa — keçilir).
3. VOLTIZ_ENGINE=voltiz köhnə mühərrikə qayıdır (ehtiyat).
4. Kopyalanmış fayllar mənbə commit-ini başlıqda saxlayır; paralel grid axtarışı ardıcılla eyni nöqtəni seçir.
5. Disk keşi: miss → hit eyni sətirlər.
"""
from __future__ import annotations

import io
import re
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, engine, forensics, ingest  # noqa: E402
from voltiz.engine_eg import baseline as eg_baseline  # noqa: E402

SAMPLE = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
MAIN_KWH = 93964.0
MAIN_CODES = ["WEEKEND", "HEATER", "SIMUL_HC", "CHILLER_DEGRADE", "COOL_SETPOINT", "COOL_SETPOINT", "OVERHEAT"]


class TestEnginePick(unittest.TestCase):
    def test_default_and_override(self):
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": ""}):
            self.assertEqual(engine.engine_name(), "enerjigoz")
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "voltiz"}):
            self.assertEqual(engine.engine_name(), "voltiz")
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "nonsense"}):
            self.assertEqual(engine.engine_name(), "enerjigoz")

    def test_copied_files_have_source_header(self):
        for name in ("baseline", "building", "detect", "findings"):
            first = (ROOT / "voltiz" / "engine_eg" / f"{name}.py").read_text(encoding="utf-8").splitlines()[0]
            self.assertIn("Mənbə: ElmeddinH/EnerjiGoz, branch main, commit", first)
            self.assertIn(f"enerjigoz/{name}.py", first)

    def test_all_eg_codes_in_catalog(self):
        from voltiz.engine_eg import building as eb
        for code in eb.CODE_GROUPS:
            self.assertIn(code, forensics.FAULT_CATALOG, code)


class TestEngineA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bds = ingest.load_building_dataset(SAMPLE)
        cls.model = baseline.fit_baseline(cls.bds.df)
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "enerjigoz"}):
            cls.bundle = forensics.run_forensics(cls.bds, cls.model)

    def test_a_matches_main(self):
        b = self.bundle
        self.assertEqual(b.engine, "enerjigoz")
        self.assertEqual(len(b.findings), 7)
        self.assertEqual([f.code for f in b.findings], MAIN_CODES)
        tot = sum(f.waste_kwh for f in b.findings)
        self.assertLessEqual(abs(tot / MAIN_KWH - 1), 0.01, tot)

    def test_official_equals_main_output(self):
        try:
            raw = subprocess.run(["git", "show", "origin/main:outputs/Tapintilar_cedveli.csv"], cwd=ROOT, capture_output=True, check=True).stdout
        except Exception:
            self.skipTest("origin/main əlçatan deyil")
        main = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
        ours = self.bundle.official_dataframe()
        for col in ("Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat"):
            self.assertEqual([str(x) for x in main[col]], [str(x) for x in ours[col]], col)
        # T13-0 P1: WEEKEND sübutunda "fərq" → "həftə-həftə cütlənmiş fərq" icazəli əlavədir;
        # T14-2: yalnız WEEKEND sətrində iki gecə ortası (eyni seçim) fərqlənə bilər — qalanı main ilə hərf-hərf eyni
        codes = [f.code for f in self.bundle.findings]
        means = re.compile(r"orta [0-9.]+ kVt, iş günü gecəsi [0-9.]+ kVt")
        norm = lambda x, c: means.sub("orta X kVt, iş günü gecəsi Y kVt", x) if c == "WEEKEND" else x  # noqa: E731
        # M3: «; otaq başına N Vt (660 otaq)» şərti 12×55 binadandır — otaq sayı verilməyibsə bizdə çıxır (engine._ROOM_RE)
        self.assertEqual([norm(engine._ROOM_RE.sub("", str(x)), c) for x, c in zip(main["Sübut (qısa)"], codes)],
                         [norm(str(x).replace("həftə-həftə cütlənmiş fərq +", "fərq +"), c) for x, c in zip(ours["Sübut (qısa)"], codes)])
        wk = [str(x) for x, c in zip(ours["Sübut (qısa)"], codes) if c == "WEEKEND"]
        self.assertTrue(wk and all("həftə-həftə cütlənmiş fərq +" in x for x in wk))
        self.assertEqual([str(x) for x in main["Ehtimal olunan səbəb"]],
                         [str(x).replace(" (fərziyyə)", "") for x in ours["Ehtimal olunan səbəb"]])

    def test_records_have_voltiz_schema(self):
        for f in self.bundle.findings:
            self.assertTrue(f.hourly_profile.get("hours"))
            self.assertTrue(f.checklist)
            self.assertTrue(f.system)
            self.assertTrue(f.cause_text.endswith("(fərziyyə)"))
        wk = self.bundle.findings[0]
        self.assertIn("night_compare", wk.hourly_profile)
        nc = wk.hourly_profile["night_compare"]
        # T13-0 P1: qrafikdəki "Fərq" = mühərrikin rəqəmi (sübut mətnindəki ilə eyni); sadə orta fərq ayrıca açarda
        self.assertIn(f"həftə-həftə cütlənmiş fərq +{nc['engine_gap_kw']:.1f} kVt", wk.evidence_text)
        self.assertIn("mean_diff_kw", nc)
        # T14-2: mətndəki iki ortanın fərqi = qrafikdəki sadə fərq (±0.1) — eyni seçim
        m = re.search(r"orta ([0-9.]+) kVt, iş günü gecəsi ([0-9.]+) kVt", wk.evidence_text)
        self.assertIsNotNone(m)
        self.assertAlmostEqual(float(m.group(1)) - float(m.group(2)), nc["mean_diff_kw"], delta=0.1)
        self.assertAlmostEqual(float(m.group(1)), nc["nonwork_mean_kw"], delta=0.05)
        self.assertAlmostEqual(float(m.group(2)), nc["work_mean_kw"], delta=0.05)
        self.assertNotIn("gap_kw", nc)
        self.assertEqual(nc["occ_band"], [2.0, 6.0])

    def test_voltiz_fallback(self):
        with mock.patch.dict(os.environ, {"VOLTIZ_ENGINE": "voltiz"}):
            b = forensics.run_forensics(self.bds, self.model)
        self.assertEqual(b.engine, "voltiz")
        self.assertEqual(len(b.findings), 7)
        self.assertAlmostEqual(sum(f.waste_kwh for f in b.findings), 93646.4, delta=1.0)


class TestParallelSearch(unittest.TestCase):
    def test_parallel_equals_serial(self):
        df = ingest.load_building_dataset(SAMPLE).df.copy()
        df["reg"] = eg_baseline.regime_of(df)
        sub = df[df.reg == "WH"]
        keep = ~eg_baseline.atypical_occupancy(sub)
        hours = sorted(sub.h.unique())
        gh, gc = np.arange(6, 18, 2.0), np.arange(12, 27, 2.0)
        par = engine._search_parallel(sub, hours, sub.kwh.values, keep, gh, gc)
        ser = engine._ORIG_SEARCH(sub, hours, sub.kwh.values, keep, gh, gc)
        self.assertEqual((par[1], par[2]), (ser[1], ser[2]))
        self.assertAlmostEqual(float(par[0]), float(ser[0]), places=9)


class TestEgCache(unittest.TestCase):
    def test_miss_then_hit(self):
        df = ingest.load_building_dataset(SAMPLE).df.copy()
        df = df[df["date"] < "2025-07-01"].reset_index(drop=True)  # yarım il — tez
        bds = ingest.BuildingDataset(df=df)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(engine, "EG_CACHE_DIR", Path(tmp)), \
                mock.patch.dict(os.environ, {"VOLTIZ_MODEL_CACHE": "1"}):
            a = engine.eg_rows(bds)
            self.assertEqual(len(list(Path(tmp).glob("eg_*.json"))), 1)
            with mock.patch.object(engine.eg_findings, "analyze", side_effect=AssertionError("keş istifadə olunmadı")):
                b = engine.eg_rows(bds)
        self.assertEqual(a, b)


class TestKorTestCard(unittest.TestCase):
    """T12: kart yalnız data/kor_test.json EnerjiGöz mühərrikinin nəticəsidirsə görünür (köhnə 61.3% göstərilmir)."""

    def _call(self, root: Path):
        import asyncio
        import json as _json
        import server
        from starlette.requests import Request
        req = Request({"type": "http", "method": "GET", "path_params": {}, "headers": [], "query_string": b""})
        with mock.patch.object(server, "ROOT", root):
            r = asyncio.run(server.api_kor_test(req))
        return r.status_code, _json.loads(r.body)

    def test_missing_old_and_new(self):
        import json as _json
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data").mkdir()
            self.assertEqual(self._call(root)[0], 404)
            (root / "data" / "kor_test.json").write_text(_json.dumps({"engine": "voltiz", "recall_pct": 61.3}), encoding="utf-8")
            self.assertEqual(self._call(root)[0], 404)
            (root / "data" / "kor_test.json").write_text(_json.dumps({"engine": "enerjigoz", "recall_pct": 94.3, "scenarios": 70}), encoding="utf-8")
            code, body = self._call(root)
            self.assertEqual(code, 200)
            self.assertEqual(body["recall_pct"], 94.3)
            self.assertEqual(body["scenarios"], 70)

    def test_ui_has_no_hardcoded_result(self):
        js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for txt in ("61.3", "94.3", "90.2"):
            self.assertNotIn(txt, js)
            self.assertNotIn(txt, html)
        self.assertIn('id="korTestCard" hidden', html)


if __name__ == "__main__":
    unittest.main()
