"""T9-3: təşkilatçının rəsmi cədvəli — 7 sütun (ad, sıra, vahid), ≤25 sətir, tarix/rəqəm formatı."""
from __future__ import annotations

import dataclasses
import io
from pathlib import Path
import re
import sys
import unittest

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, exporter, forensics, ingest  # noqa: E402

OFFICIAL_COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]
PARTS = {"gecə", "səhər tezdən", "iş saatları", "axşam", "bütün gün", "qeyri-iş günü"}


class TestOfficialTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bds = ingest.load_building_dataset(ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
        model, _ = baseline.fit_baseline_cached(bds.df, ROOT / "data" / "model_cache")
        cls.bundle = forensics.run_forensics(bds, model)

    def _sheet(self, bundle) -> list[tuple]:
        wb = openpyxl.load_workbook(io.BytesIO(exporter.build_official_hackathon_xlsx(bundle)))
        return list(wb.active.iter_rows(values_only=True)), wb.active

    def test_columns_order_and_units(self) -> None:
        df = self.bundle.official_dataframe()
        self.assertEqual(list(df.columns), OFFICIAL_COLS)
        rows, ws = self._sheet(self.bundle)
        self.assertEqual(list(rows[0]), OFFICIAL_COLS)
        self.assertEqual(len(rows) - 1, len(df))
        self.assertEqual(ws.cell(2, 5).number_format, "#,##0")

    def test_row_values_format(self) -> None:
        df = self.bundle.official_dataframe()
        self.assertEqual(df["№"].tolist(), list(range(1, len(df) + 1)))
        iso = re.compile(r"^\d{4}-\d{2}-\d{2}$")
        for r in df.itertuples(index=False):
            with self.subTest(no=r[0]):
                self.assertRegex(r[1], iso)
                self.assertRegex(r[2], iso)
                self.assertLessEqual(r[1], r[2])
                self.assertIn(r[3], PARTS)
                kwh = r[4]
                self.assertIsInstance(kwh, int)
                self.assertGreater(kwh, 0)
                if kwh >= 200:
                    self.assertEqual(kwh % 10, 0)  # ≥200 kVt·saat onluğa yuvarlaqlaşdırılır
                self.assertTrue(r[5].endswith("(fərziyyə)"))
                self.assertTrue(r[6].strip())

    def test_max_25_rows(self) -> None:
        f0 = self.bundle.findings[0]
        many = [dataclasses.replace(f0, no=i + 1) for i in range(30)]
        big = dataclasses.replace(self.bundle, findings=many)
        self.assertEqual(len(big.official_dataframe()), forensics.OFFICIAL_MAX_ROWS)
        rows, _ = self._sheet(big)
        self.assertEqual(len(rows) - 1, 25)


if __name__ == "__main__":
    unittest.main()
