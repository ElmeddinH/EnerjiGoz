"""T31b-0: Saat 24:00 səssiz 23:00-a sıxılmır (əvvəl ingest clip(0, 23) dublikat yaradıb bir saatı itirirdi).
Saatlar {1..24} (0 yox) → «saatın sonu»: hamısından 1 saat çıxılır + XƏBƏRDARLIQ; bəzi sətirlərdə 24:00 → növbəti günün 00:00.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import ingest, precheck  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
K, T = "Elektrik enerjisi sərfiyyatı (kVt·saat)", "Xarici temperatur (°C)"
COLS = ["Tarix", "Saat", K, "İş / qeyri-iş günü", "İş / qeyri-iş saatı", T, "İşçi / istifadəçi sayı (mövcuddursa)"]
_CACHE: dict[str, pd.DataFrame] = {}


def a_table(days: int | None = None) -> pd.DataFrame:
    if "a" not in _CACHE:
        df = pd.read_excel(A, header=9)[COLS].copy()
        df["Tarix"] = pd.to_datetime(df["Tarix"]).dt.strftime("%Y-%m-%d")
        df["Saat"] = df["Saat"].astype(str).str.slice(0, 5)
        _CACHE["a"] = df
    df = _CACHE["a"]
    return (df.iloc[: days * 24] if days else df).copy().reset_index(drop=True)


def ts_of(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["Tarix"]) + pd.to_timedelta(df["Saat"].str.slice(0, 2).astype(int), unit="h")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)
        self.map = self.tmp / "map.json"

    def tearDown(self) -> None:
        self.td.cleanup()

    def write(self, df: pd.DataFrame, name: str) -> Path:
        p = self.tmp / name
        df.to_csv(p, index=False, encoding="utf-8")
        return p

    def pre(self, p: Path) -> dict:
        return precheck.run(p, map_file=self.map)

    def items(self, rep: dict, movzu: str, seviyye: str | None = None) -> list[dict]:
        return [r for r in precheck.as_rows(rep) if r["movzu"] == movzu and (seviyye is None or r["seviyye"] == seviyye)]

    def codes(self, bds: ingest.BuildingDataset) -> list[str]:
        return [w["code"] for w in bds.data_warnings]


class TestSaat24(Base):
    def test_saatin_sonu_1_24(self) -> None:
        """Saat 1..24 (0 yox) → hamısından 1 çıxılır: sətir sayı, Σ və çatışmayan saat dəyişmir, XƏBƏRDARLIQ var."""
        a = a_table(60)
        df = a.copy()
        h = df["Saat"].str.slice(0, 2).astype(int) + 1
        df["Saat"] = h.map(lambda x: f"{x:02d}:00")
        df["Tarix"] = pd.to_datetime(df["Tarix"]).dt.strftime("%Y-%m-%d")
        p = self.write(df, "s24.csv")
        bds = ingest.load_building_dataset(p)
        self.assertEqual(len(bds.df), len(a))
        self.assertAlmostEqual(float(bds.df["kwh"].sum()), float(a[K].sum()), places=6)
        self.assertEqual(list(bds.df["ts"]), list(ts_of(a)))
        self.assertIn("HOUR_24", self.codes(bds))
        rep = self.pre(p)
        st = rep["binalar"][0]["stats"]
        self.assertEqual(st["catismayan_saat"], 0)
        self.assertEqual(st["dublikat"], 0)
        self.assertTrue(self.items(rep, "Saat 24:00", precheck.WARN))

    def test_bezi_setirde_24_novbeti_gun(self) -> None:
        """0–23 + bir sətirdə «24:00» (əvvəlki günün sonu) → növbəti günün 00:00; 23:00-a sıxılmır (dublikat yaranmır)."""
        a = a_table(10)
        df = a.copy()
        i = int(df.index[(df["Saat"] == "00:00")][3])  # 4-cü gün 00:00 → 3-cü gün «24:00»
        df.loc[i, "Tarix"] = df.loc[i - 1, "Tarix"]
        df.loc[i, "Saat"] = "24:00"
        p = self.write(df, "s24b.csv")
        bds = ingest.load_building_dataset(p)
        self.assertEqual(list(bds.df["ts"]), list(ts_of(a)))
        self.assertIn("HOUR_24", self.codes(bds))
        rep = self.pre(p)
        self.assertEqual(rep["binalar"][0]["stats"]["dublikat"], 0)

    def test_a_xeberdarliqsiz(self) -> None:
        self.assertNotIn("HOUR_24", self.codes(ingest.load_building_dataset(A)))


if __name__ == "__main__":
    unittest.main()
