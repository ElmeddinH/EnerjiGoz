"""T21 BUG-1: tək tarix parseri (`ingest.parse_datetimes`) — tək Timestamp sütununda GG.AA.İİİİ gün birinci, ISO açıq formatla;
precheck, ingest və dataset_yoxla eyni hökmü verir; fayl sırası ↔ zaman sırası qoruyucusu (gün/ay qarışması) XƏTA verir."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import ingest, precheck  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
KWH = "Elektrik enerjisi sərfiyyatı (kVt·saat)"
COLS = ["Tarix", "Saat", KWH, "İş / qeyri-iş günü", "Xarici temperatur (°C)", "İşçi / istifadəçi sayı (mövcuddursa)"]
DAYS = 60  # yanvar–fevral: gün ≤ 12 və > 12


def _a() -> tuple[pd.DataFrame, pd.Series]:
    df = pd.read_excel(A, header=9)[COLS].iloc[: DAYS * 24].copy()
    ts = pd.to_datetime(df["Tarix"]).dt.normalize() + pd.to_timedelta(df["Saat"].astype(str).str.slice(0, 2).astype(int), unit="h")
    return df, ts


def _single(df: pd.DataFrame, ts_text: pd.Series) -> pd.DataFrame:
    out = df.drop(columns=["Tarix", "Saat"])
    out.insert(0, "Timestamp", ts_text.to_numpy())
    return out


def _load_dataset_yoxla():
    spec = importlib.util.spec_from_file_location("dataset_yoxla", ROOT / "scripts" / "dataset_yoxla.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestParser(unittest.TestCase):
    def test_dmy_gun_birinci(self) -> None:
        s = pd.Series(["01.07.2026 08:00", "12.07.2026 09:00", "13.07.2026 10:00:30", "31/12/2026 23:00", "05-01-2026"])
        r, fmt, warn = ingest.parse_datetimes(s)
        self.assertEqual(fmt, "dmy")
        self.assertIsNone(warn)
        self.assertEqual(list(r), [pd.Timestamp("2026-07-01 08:00"), pd.Timestamp("2026-07-12 09:00"), pd.Timestamp("2026-07-13 10:00:30"),
                                   pd.Timestamp("2026-12-31 23:00"), pd.Timestamp("2026-01-05")])

    def test_iso_gun_12den_kicik(self) -> None:
        r, fmt, warn = ingest.parse_datetimes(pd.Series(["2025-01-05", "2025-01-05 07:00", "2025-02-03T08:30:00"]))
        self.assertEqual(fmt, "iso")
        self.assertIsNone(warn)
        self.assertEqual(list(r), [pd.Timestamp("2025-01-05"), pd.Timestamp("2025-01-05 07:00"), pd.Timestamp("2025-02-03 08:30")])

    def test_taninmayan_mixed_ve_xeberdarliq(self) -> None:
        r, fmt, warn = ingest.parse_datetimes(pd.Series(["Jan 5 2025", "Jan 6 2025"]))
        self.assertEqual(fmt, "mixed")
        self.assertTrue(warn)
        self.assertEqual(r.iloc[0], pd.Timestamp("2025-01-05"))

    def test_qoruyucu(self) -> None:
        ts = pd.Series(pd.date_range("2026-01-01", "2026-12-31 23:00", freq="h"))
        txt = ts.dt.strftime("%d.%m.%Y %H:%M")
        self.assertIsNone(ingest.date_order_problem(ingest.parse_datetimes(txt)[0]))
        self.assertIsNone(ingest.date_order_problem(ts[::-1]))  # tərs sıra normaldır
        wrong = pd.to_datetime(txt, format="mixed")  # köhnə yol: 01.07 → 7 yanvar
        self.assertEqual(wrong[ts == pd.Timestamp("2026-07-01 08:00")].iloc[0], pd.Timestamp("2026-01-07 08:00"))
        self.assertIsNotNone(ingest.date_order_problem(wrong))


class TestFayllar(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.df, cls.ts = _a()

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)
        self.map = self.tmp / "sutun_xeritesi.json"

    def tearDown(self) -> None:
        self.td.cleanup()

    def _check_same(self, p: Path, fmt_label: str) -> None:
        rep = precheck.run(p, map_file=self.map)
        self.assertNotEqual(rep["status"], precheck.ERR, precheck.to_markdown(rep))
        st = rep["binalar"][0]["stats"]
        self.assertEqual(st["tarix_formati"], ingest.DATE_FMT_LABEL[fmt_label])
        self.assertEqual((st["baslangic"], st["son"]), (f"{self.ts.min():%Y-%m-%d %H:%M}", f"{self.ts.max():%Y-%m-%d %H:%M}"))
        bds = ingest.load_building_dataset(p)
        self.assertFalse({"DATE_FORMAT", "DATE_ORDER"} & {w["code"] for w in bds.data_warnings})
        got = bds.df.set_index("ts")["kwh"]
        exp = pd.Series(self.df[KWH].to_numpy(), index=self.ts.to_numpy())
        self.assertEqual(len(got), len(exp))
        self.assertTrue((got.index.to_numpy() == exp.index.to_numpy()).all())
        self.assertTrue(((got - exp).abs() < 1e-9).all())
        for t in ("2025-01-07 08:00", "2025-01-13 08:00", "2025-02-01 10:00"):  # gün ≤ 12 və > 12
            self.assertAlmostEqual(float(got[pd.Timestamp(t)]), float(exp[pd.Timestamp(t)]))

    def test_dmy_tek_sutun(self) -> None:
        p = self.tmp / "dmy.csv"
        _single(self.df, self.ts.dt.strftime("%d.%m.%Y %H:%M")).to_csv(p, index=False, encoding="utf-8")
        self._check_same(p, "dmy")

    def test_iso_tek_sutun(self) -> None:
        p = self.tmp / "iso.csv"
        _single(self.df, self.ts.dt.strftime("%Y-%m-%d %H:%M")).to_csv(p, index=False, encoding="utf-8")
        self._check_same(p, "iso")

    def test_iki_sutun_kohne_yol(self) -> None:
        p = self.tmp / "iki.csv"
        d = self.df.copy()
        d["Tarix"] = pd.to_datetime(d["Tarix"]).dt.strftime("%d.%m.%Y")
        d["Saat"] = d["Saat"].astype(str).str.slice(0, 5)
        d.to_csv(p, index=False, encoding="utf-8")
        self._check_same(p, "dmy")
        old = pd.to_datetime(d["Tarix"].str.slice(0, 10), dayfirst=True, format="mixed").dt.normalize()  # T21-dən əvvəlki yol
        self.assertTrue(old.equals(ingest._parse_dates(d["Tarix"])))

    def test_qeyri_mueyyen_xeta_ve_dataset_yoxla(self) -> None:
        p = self.tmp / "qarisiq.csv"  # 2 rəqəmli il → regex tanımır → mixed (ay birinci) → 01.02 = 2 yanvar
        _single(self.df, self.ts.dt.strftime("%d.%m.%y %H:%M")).to_csv(p, index=False, encoding="utf-8")
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(rep["status"], precheck.ERR)
        err = [r for r in precheck.as_rows(rep) if r["seviyye"] == precheck.ERR]
        self.assertTrue(any("qeyri-müəyyən" in r["metn"] and r["ne_etmeli"] for r in err), err)
        self.assertTrue(any(r["seviyye"] == precheck.WARN and "tanınmadı" in r["metn"] for r in precheck.as_rows(rep)))
        codes = {w["code"] for w in ingest.load_building_dataset(p).data_warnings}
        self.assertTrue({"DATE_FORMAT", "DATE_ORDER"} <= codes)
        # dataset_yoxla eyni parseri (precheck.run) çağırır: eyni fayl → eyni hökm
        mod = _load_dataset_yoxla()
        orig = precheck.run
        good = self.tmp / "dmy.csv"
        _single(self.df, self.ts.dt.strftime("%d.%m.%Y %H:%M")).to_csv(good, index=False, encoding="utf-8")
        with mock.patch.object(precheck, "run", side_effect=lambda f: orig(f, map_file=self.map)), \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            with mock.patch.object(sys, "argv", ["dataset_yoxla.py", str(p)]):
                self.assertEqual(mod.main(), 2)
            with mock.patch.object(sys, "argv", ["dataset_yoxla.py", str(good)]):
                self.assertEqual(mod.main(), 0)


class TestOverride(unittest.TestCase):
    """T22: --tarix-formati auto|dmy|mdy|iso (VOLTIZ_TARIX_FORMATI). Məşq 2-dəki AA/GG/İİİİ faylı: auto → XƏTA + hazır əmr,
    mdy → XƏTA-sız və düzgün tarixlər; A: auto = iso (Excel tarix tipi yenidən parse edilmir)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.df, cls.ts = _a()

    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)
        self.map = self.tmp / "sutun_xeritesi.json"
        self.p = self.tmp / "mdy.csv"
        _single(self.df, self.ts.dt.strftime("%m/%d/%Y %H:%M")).to_csv(self.p, index=False, encoding="utf-8")

    def tearDown(self) -> None:
        self.td.cleanup()

    def test_parser_mdy_ve_sehv_secim(self) -> None:
        r, fmt, warn = ingest.parse_datetimes(pd.Series(["01/13/2025 08:00", "12/31/2025 23:00"]), fmt="mdy")
        self.assertEqual((fmt, warn), ("mdy", None))
        self.assertEqual(list(r), [pd.Timestamp("2025-01-13 08:00"), pd.Timestamp("2025-12-31 23:00")])
        r, fmt, warn = ingest.parse_datetimes(pd.Series(["2025-01-13", "13.01.2025"]), errors="coerce", fmt="iso")
        self.assertTrue(pd.isna(r.iloc[1]) and warn and "1 sətir" in warn)
        with self.assertRaises(ingest.DatasetError):
            ingest.date_format_setting("ymd")

    def test_auto_xeta_ve_hazir_emr(self) -> None:
        rep = precheck.run(self.p, map_file=self.map)
        self.assertEqual(rep["status"], precheck.ERR)
        err = [r for r in precheck.as_rows(rep) if r["seviyye"] == precheck.ERR and "qeyri-müəyyən" in r["metn"]]
        self.assertTrue(err)
        self.assertIn('TESLIM.bat "mdy.csv" --tarix-formati mdy', err[0]["ne_etmeli"])

    def test_mdy_ile_xetasiz(self) -> None:
        with mock.patch.dict(os.environ, {ingest.DATE_FORMAT_ENV: "mdy"}):
            rep = precheck.run(self.p, map_file=self.map)
            self.assertNotEqual(rep["status"], precheck.ERR, precheck.to_markdown(rep))
            st = rep["binalar"][0]["stats"]
            self.assertIn("--tarix-formati mdy", st["tarix_formati"])
            self.assertEqual((st["baslangic"], st["son"], st["catismayan_saat"]),
                             (f"{self.ts.min():%Y-%m-%d %H:%M}", f"{self.ts.max():%Y-%m-%d %H:%M}", 0))
            bds = ingest.load_building_dataset(self.p)
            self.assertTrue((bds.df["ts"].to_numpy() == self.ts.to_numpy()).all())
            self.assertFalse({"DATE_FORMAT", "DATE_ORDER"} & {w["code"] for w in bds.data_warnings})
            mod = _load_dataset_yoxla()
            orig = precheck.run
            with mock.patch.object(precheck, "run", side_effect=lambda f: orig(f, map_file=self.map)), \
                    mock.patch("sys.stdout"), mock.patch("sys.stderr"), \
                    mock.patch.object(sys, "argv", ["dataset_yoxla.py", str(self.p), "--tarix-formati", "mdy", "--equipment", "x.xlsx"]):
                self.assertEqual(mod.main(), 0)

    def test_A_auto_iso_eyni(self) -> None:
        a = ingest.load_building_dataset(A).df
        with mock.patch.dict(os.environ, {ingest.DATE_FORMAT_ENV: "iso"}):
            b = ingest.load_building_dataset(A).df
        pd.testing.assert_frame_equal(a, b)


class TestTeslimEmri(unittest.TestCase):
    """T27: dataset_yoxla-nın hazır əmri istifadəçinin verdiyi yolu saxlayır (yalnız fayl adı yox)."""

    def test_yol_olduğu_kimi(self) -> None:
        mod = _load_dataset_yoxla()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VOLTIZ_DS_ARG", None)
            self.assertEqual(mod.teslim_emri(r"gelen\x.xlsx"), r"TESLIM.bat gelen\x.xlsx")
            self.assertEqual(mod.teslim_emri(r"C:\a b\x.xlsx"), r'TESLIM.bat "C:\a b\x.xlsx"')
        with mock.patch.dict(os.environ, {"VOLTIZ_DS_ARG": r"gelen\x.xlsx"}):  # TESLIM.bat tam yol ötürür, orijinal env-də
            self.assertEqual(mod.teslim_emri(r"C:\repo\gelen\x.xlsx"), r"TESLIM.bat gelen\x.xlsx")


if __name__ == "__main__":
    unittest.main()
