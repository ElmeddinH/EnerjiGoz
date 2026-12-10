"""T26: scripts/teslim_yoxla.py — TESLIM çıxışının cavab faylı olmadan ağlabatanlıq yoxlaması.
A-nın TESLIM çıxışı → 0 XƏTA; süni pozulmuş nüsxə (AZN dəyişdirilib, İzah boş) → XƏTA, exit 1."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from voltiz import teslim  # noqa: E402
import teslim_yoxla as ty  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"


class TestTeslimYoxla(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.tmp = Path(cls.td.name)
        cls.out = Path(teslim.run(A, out_root=cls.tmp, stamp="A", map_file=cls.tmp / "map.json")["out_dir"])

    @classmethod
    def tearDownClass(cls) -> None:
        cls.td.cleanup()

    def _status(self, y: ty.Yoxlama) -> dict[str, str]:
        return {no: st for no, _, st, _ in y.items}

    def test_A_sifir_xeta(self) -> None:
        y = ty.check(self.out, self.out / ty.XLSX_NAME)
        self.assertEqual(len(y.items), 12)  # T37: 12 — rəsmi fayl (7 sütun)
        self.assertEqual(y.errors(), 0, y.items)
        self.assertIn("7.83%", dict((no, sb) for no, _, _, sb in y.items)["5"])
        self.assertEqual(ty.main([str(self.out)]), 0)
        md = (self.out / "teslim_yoxla.md").read_text(encoding="utf-8")
        self.assertIn("0 XƏTA", md)
        self.assertEqual(ty.main([str(self.out / ty.XLSX_NAME)]), 0)  # xlsx yolu da qəbul olunur

    def test_pozulmus_nusxe(self) -> None:
        bad = self.tmp / "pozulmus"
        shutil.copytree(self.out, bad)
        wb = openpyxl.load_workbook(bad / ty.XLSX_NAME)
        ws = wb["Tapıntılar"]
        head = [c.value for c in ws[1]]
        ws.cell(row=2, column=head.index("AZN") + 1).value = 9999.0
        ws.cell(row=3, column=head.index("İzah") + 1).value = None
        wb.save(bad / ty.XLSX_NAME)
        y = ty.check(bad, bad / ty.XLSX_NAME)
        st = self._status(y)
        self.assertEqual((st["2"], st["4"]), (ty.ERR, ty.ERR))
        txt = " ".join(sb for _, _, _, sb in y.items)
        self.assertIn("İzah", txt)
        self.assertIn("AZN 9999", txt)
        self.assertEqual(ty.main([str(bad)]), 1)

    def test_tip_hisse_xeberdarliq(self) -> None:
        bad = self.tmp / "hisse"
        shutil.copytree(self.out, bad)
        wb = openpyxl.load_workbook(bad / ty.XLSX_NAME)
        ws = wb["Tapıntılar"]
        head = [c.value for c in ws[1]]
        ws.cell(row=3, column=head.index("Günün hissəsi") + 1).value = "gecə"  # №2 qızdırıcı → gecə
        wb.save(bad / ty.XLSX_NAME)
        y = ty.check(bad, bad / ty.XLSX_NAME)
        self.assertEqual(self._status(y)["8"], ty.WARN)
        # T37: yalnız ətraflı xlsx dəyişdi → rəsmi fayl onunla eyni deyil (12 XƏTA), başqa XƏTA yoxdur
        self.assertEqual(self._status(y)["12"], ty.ERR)
        self.assertEqual(y.errors(), 1)


if __name__ == "__main__":
    unittest.main()
