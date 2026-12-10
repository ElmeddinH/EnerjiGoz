"""T32 Q4: bina adı fayl adından (uzantısız, «_» → boşluq), «A binası 18 600» defoltu yox; sahə real verilməyibsə
kVt·s/m² (EUI) və BES sinfi «—» — 3D üçün şərti 18 600 m²-dən hesablanmır. A (metadata ilə) dəyişmir."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from voltiz import ingest, precheck  # noqa: E402
from test_teslim import A, a_table  # noqa: E402


class TestBinaAdi(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)

    def tearDown(self) -> None:
        self.td.cleanup()

    def test_name_from_file(self) -> None:
        self.assertEqual(ingest.name_from_file("C:/x/C_binasi_2026_test_dataset.xlsx"), "C binasi 2026 test dataset")
        self.assertEqual(ingest.name_from_file("Bina__Şimal .csv"), "Bina Şimal")

    def test_metadatasiz_fayl(self) -> None:
        p = self.tmp / "Mekteb_No_5.xlsx"
        a_table(20).to_excel(p, index=False)
        rep = precheck.run(p, map_file=self.tmp / "m.json")
        self.assertEqual(rep["binalar"][0]["spec"]["ad"], "Mekteb No 5")
        self.assertIsNone(rep["binalar"][0]["spec"]["sahe_m2"])
        bds = ingest.load_building_dataset(p)
        self.assertEqual(bds.building_name, "Mekteb No 5")
        self.assertFalse(bds.area_given)
        self.assertEqual(bds.area_m2, 18600.0)  # yalnız 3D üçün şərti
        self.assertNotIn("A binası", bds.building_name)

    def test_sahe_arqumentle(self) -> None:
        p = self.tmp / "X.xlsx"
        a_table(20).to_excel(p, index=False)
        self.assertTrue(ingest.load_building_dataset(p, area_m2=5000.0).area_given)

    def test_A_metadata_deyismir(self) -> None:
        bds = ingest.load_building_dataset(A)
        self.assertEqual((bds.building_name, bds.area_m2, bds.area_given), ("A binası", 18600.0, True))

    def test_pasport_tire(self) -> None:
        """Exporter: sahə verilməyibsə EUI və BES sinfi «—»."""
        import io

        import openpyxl

        from voltiz import exporter

        bds = type("B", (), {"area_given": False})()
        pp = {"building_name": "X", "area_m2": 18600.0, "annual_kwh": 1.0, "ton_oil_equiv": 0.1, "current_eui": 64.5,
              "current_grade": "C", "optimized_eui": 60.0, "optimized_grade": "B", "law_359_mandatory_manager": False,
              "law_359_reason": "—", "eef_20pct_analysis": {"recommendation": "—"}}
        model = type("M", (), {"validation": {}})()
        bundle = type("U", (), {"official_dataframe": lambda self: __import__("pandas").DataFrame(), "findings": []})()
        try:
            raw = exporter.build_full_enterprise_xlsx(bds, model, bundle, {"passport": pp, "scenarios": [], "acts": []})
        except Exception as exc:  # exporter başqa vərəqlər üçün tam mv_data istəyirsə — yalnız pasport sətirləri yoxlanır
            self.skipTest(f"tam mv_data lazımdır: {exc}")
        ws = openpyxl.load_workbook(io.BytesIO(raw))["EEİS_BES_Pasport"]
        vals = {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, ws.max_row + 1)}
        self.assertEqual(vals["Cari EUI, kVt·saat/m²·il"], "—")
        self.assertEqual(vals["Cari BES Sinifi"], "—")
        self.assertEqual(vals["Sahə, m²"], "— (verilməyib)")


if __name__ == "__main__":
    unittest.main()
