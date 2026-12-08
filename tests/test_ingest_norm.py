"""P12 (T1): iş günü dəyərlərinin normallaşdırılması və "iş günü məlumatı yoxdur → təqvim" qoruyucusu."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import ingest  # noqa: E402


def _csv(tmp: Path, daytype: list[str] | None, name: str = "t.csv") -> Path:
    """2 həftəlik saatlıq CSV (06.01.2025 B.e. – 19.01.2025 Bazar); daytype — gün üzrə dəyər və ya None (sütun yoxdur)."""
    days = pd.date_range("2025-01-06", periods=14, freq="D")
    rows = []
    for i, d in enumerate(days):
        for h in range(24):
            # occ: T9-dan sonra insan sayı sütunu yoxdursa OCC_MISSING xəbərdarlığı da çıxır — burada yalnız iş günü yoxlanılır
            r = {"date": d.strftime("%d.%m.%Y"), "hour": f"{h:02d}:00", "kwh": 20.0 + h, "temp": 5.0, "occ": 10}
            if daytype is not None:
                r["daytype"] = daytype[i]
            rows.append(r)
    path = tmp / name
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    return path


class TestNormText(unittest.TestCase):
    def test_workday_variants(self) -> None:
        for v in ("İş günü", "İŞ GÜNÜ", "iş günü", " İş  günü ", "is gunu", "Workday", "TRUE"):
            with self.subTest(v=v):
                self.assertIn(ingest.norm_text(v), ingest.WORKDAY_VALUES)

    def test_non_workday_variants(self) -> None:
        for v in ("Qeyri-iş günü", "QEYRİ-İŞ GÜNÜ", "bayram", "Həftəsonu", "0", "false", ""):
            with self.subTest(v=v):
                self.assertNotIn(ingest.norm_text(v), ingest.WORKDAY_VALUES)

    def test_column_patterns_lowercase(self) -> None:
        # _match_col nümunələri casefold etmir (\S → \s olardı); ona görə nümunələrdə böyük hərf olmamalıdır
        for key, pats in ingest.COL_PATTERNS.items():
            for pat in pats:
                with self.subTest(key=key, pat=pat):
                    self.assertEqual(pat, pat.lower())
                    re.compile(ingest._strip_marks(pat))

    def test_work_column_names(self) -> None:
        for col in ("İş / Qeyri-iş günü", "İŞ/QEYRİ-İŞ", "Gün tipi", "GÜN TİPİ", "daytype", "Workday"):
            with self.subTest(col=col):
                self.assertEqual(ingest._match_col(["Tarix", "Saat", col], ingest.COL_PATTERNS["work"]), col)


class TestWorkdayGuard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self._tmp.name)
        self.calendar = np.repeat(pd.date_range("2025-01-06", periods=14, freq="D").day_of_week < 5, 24)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_uppercase_values_read(self) -> None:
        vals = ["İŞ GÜNÜ" if d < 5 else "QEYRİ-İŞ GÜNÜ" for d in [i % 7 for i in range(14)]]
        vals[2] = "Qeyri-iş günü"  # çərşənbə bayramı: təqvimdən fərqli olmalıdır
        bds = ingest.load_building_dataset(_csv(self.tmp, vals), area_m2=1000.0)
        self.assertEqual(bds.data_warnings, [])
        expected = self.calendar.copy()
        expected[2 * 24:3 * 24] = False
        np.testing.assert_array_equal(bds.df["work"].to_numpy(), expected)

    def test_all_same_value_falls_back_to_calendar(self) -> None:
        for val in ("Qeyri-iş günü", "İş günü"):
            with self.subTest(val=val):
                with self.assertLogs("voltiz", level="WARNING"):
                    bds = ingest.load_building_dataset(_csv(self.tmp, [val] * 14), area_m2=1000.0)
                np.testing.assert_array_equal(bds.df["work"].to_numpy(), self.calendar)
                self.assertEqual([w["code"] for w in bds.data_warnings], ["WORKDAY_CALENDAR"])
                self.assertEqual(bds.data_warnings[0]["text"], ingest.WARN_WORKDAY_CALENDAR)

    def test_missing_column_falls_back_to_calendar(self) -> None:
        with self.assertLogs("voltiz", level="WARNING"):
            bds = ingest.load_building_dataset(_csv(self.tmp, None), area_m2=1000.0)
        np.testing.assert_array_equal(bds.df["work"].to_numpy(), self.calendar)
        self.assertEqual([w["code"] for w in bds.data_warnings], ["WORKDAY_CALENDAR"])


if __name__ == "__main__":
    unittest.main()
