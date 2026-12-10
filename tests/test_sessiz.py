"""T31b: səssiz yanlışları səsli et — hər bənd üçün pozitiv test (A-dan törəmə scratch dataset) + flag ilə keçid testi.

  1 MVt·s: median < 1 → XƏTA, --vahid; «MVt·s» adlı sütun ×1000
  2 kumulyativ sayğac: --kumulyativ, sıfırlanma
  3 °F: ad / orta / maks → XƏTA, --temperatur-vahidi
  4 ≥ 21 gün boşluq: --boslugu-qebul-et
  5 sıfır/mənfi → boşluq + «Dataset keyfiyyəti»ndə dövrlər
Flag-lar TESLIM.bat və cli.py-yə ötürülür.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import config, deyer_yoxla, engine, forensics, ingest, precheck, teslim  # noqa: E402
from voltiz.engine_eg import findings as eg_findings  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
K, T = "Elektrik enerjisi sərfiyyatı (kVt·saat)", "Xarici temperatur (°C)"
COLS = ["Tarix", "Saat", K, "İş / qeyri-iş günü", "İş / qeyri-iş saatı", T, "İşçi / istifadəçi sayı (mövcuddursa)"]
ENVS = (deyer_yoxla.ENV_VAHID, deyer_yoxla.ENV_KUMULYATIV, deyer_yoxla.ENV_TEMP, deyer_yoxla.ENV_BOSLUQ, ingest.DATE_FORMAT_ENV)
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
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        for k in ENVS:
            os.environ.pop(k, None)

    def tearDown(self) -> None:
        self.env.stop()
        self.td.cleanup()

    def write(self, df: pd.DataFrame, name: str = "x.csv") -> Path:
        p = self.tmp / name
        df.to_csv(p, index=False, encoding="utf-8")
        return p

    def pre(self, p: Path) -> dict:
        return precheck.run(p, map_file=self.map)

    def items(self, rep: dict, movzu: str, seviyye: str | None = None) -> list[dict]:
        return [r for r in precheck.as_rows(rep) if r["movzu"] == movzu and (seviyye is None or r["seviyye"] == seviyye)]

    def codes(self, bds: ingest.BuildingDataset) -> list[str]:
        return [w["code"] for w in bds.data_warnings]


# ------------------------------------------------------------------------------------------------ 1) MVt·s
class TestVahid(Base):
    def test_mvt_median_xeta_hazir_emr(self) -> None:
        df = a_table(120)
        df[K] = df[K] / 1000.0  # MVt·s, adda kVt yazılıb
        p = self.write(df, "mvt.csv")
        rep = self.pre(p)
        self.assertEqual(rep["status"], precheck.ERR)
        err = self.items(rep, "Vahid", precheck.ERR)
        self.assertEqual(len(err), 1)
        self.assertIn("MVt·s ola bilər", err[0]["metn"])
        self.assertIn('TESLIM.bat "mvt.csv" --vahid mvts', err[0]["ne_etmeli"])
        self.assertIn("--vahid kvts", err[0]["ne_etmeli"])
        self.assertIn("KWH_UNIT_SUSPECT", self.codes(ingest.load_building_dataset(p)))

    def test_mvt_flag_kecir(self) -> None:
        a = a_table(120)
        df = a.copy()
        df[K] = df[K] / 1000.0
        p = self.write(df, "mvt.csv")
        os.environ[deyer_yoxla.ENV_VAHID] = "mvts"
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        self.assertFalse(self.items(rep, "Vahid", precheck.ERR))
        self.assertEqual(rep["binalar"][0]["spec"]["kwh_vahid"], "MVt")
        self.assertFalse(rep["birbasa"])  # kanonik CSV ×1000 ilə
        canon = precheck.canonical_frame(precheck.building_frame(precheck.read_sheets(p), rep["binalar"][0]["spec"]), rep["binalar"][0]["spec"])
        np.testing.assert_allclose(canon[K].to_numpy(dtype=float), a[K].to_numpy(dtype=float), rtol=1e-9)
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["kwh"].to_numpy(), a[K].to_numpy(dtype=float), rtol=1e-9)
        self.assertNotIn("KWH_UNIT_SUSPECT", self.codes(bds))

    def test_mvts_adli_sutun_x1000(self) -> None:
        """Sütun adında «MVt·s» → ×1000 (flag-sız), XƏTA yox; ingest və kanonik CSV eyni kVt·s."""
        a = a_table(60)
        col = "Elektrik enerjisi sərfiyyatı (MVt·s)"
        df = a.rename(columns={K: col})
        df[col] = df[col] / 1000.0
        p = self.write(df, "mvt_adli.csv")
        self.assertEqual(ingest.kwh_unit_from_name(col), "MVt")
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        self.assertEqual(rep["binalar"][0]["spec"]["kwh_vahid"], "MVt")
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["kwh"].to_numpy(), a[K].to_numpy(dtype=float), rtol=1e-9)
        self.assertIn("UNIT_CONVERTED", self.codes(bds))
        self.assertIn("×1000", next(w["text"] for w in bds.data_warnings if w["code"] == "UNIT_CONVERTED"))

    def test_cli_dayanir_flag_ile_kecir(self) -> None:
        df = a_table(90)
        df[K] = df[K] / 1000.0
        p = self.write(df, "mvt_cli.csv")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "VOLTIZ_MODEL_CACHE": "0"}
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "cli.py"), str(p), "--out", str(self.tmp / "o1")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=ROOT, timeout=300)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("MVt·s ola bilər", r.stderr)
        self.assertIn(f'python cli.py "{p}" --vahid mvts', r.stderr)
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "cli.py"), str(p), "--out", str(self.tmp / "o2"), "--vahid", "mvts"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=ROOT, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.tmp / "o2" / "Tapintilar_cedveli.csv").exists())


# ------------------------------------------------------------------------------------------------ 2) kumulyativ
class TestKumulyativ(Base):
    def test_kumulyativ_xeta_vt_diaqnozu_yox(self) -> None:
        df = a_table(120)
        df[K] = df[K].cumsum()  # median ≫ 20 000 — köhnə «çox güman Vt·s» diaqnozu çıxmamalıdır
        p = self.write(df, "kum.csv")
        rep = self.pre(p)
        self.assertEqual(rep["status"], precheck.ERR)
        err = self.items(rep, "Kumulyativ sayğac", precheck.ERR)
        self.assertEqual(len(err), 1)
        self.assertIn('TESLIM.bat "kum.csv" --kumulyativ', err[0]["ne_etmeli"])
        self.assertFalse([r for r in precheck.as_rows(rep) if "çox güman Vt·s" in r["metn"]])
        self.assertFalse(self.items(rep, "Vahid", precheck.ERR))
        self.assertIn("CUMULATIVE_SUSPECT", self.codes(ingest.load_building_dataset(p)))

    def test_kumulyativ_flag_sifirlanma(self) -> None:
        a = a_table(120)
        df = a.copy()
        c = df[K].cumsum()
        c.iloc[500:] = c.iloc[500:] - c.iloc[499] - 7.0  # sayğac sıfırlanması: 500-cü saatda mənfi fərq
        df[K] = c
        p = self.write(df, "kum_reset.csv")
        os.environ[deyer_yoxla.ENV_KUMULYATIV] = "1"
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        w = self.items(rep, "Kumulyativ sayğac", precheck.WARN)
        self.assertEqual(len(w), 1)
        self.assertIn("1 mənfi fərq", w[0]["metn"])
        bds = ingest.load_building_dataset(p)
        self.assertIn("CUMULATIVE_DIFF", self.codes(bds))
        self.assertEqual(len(bds.df), len(a) - 2)  # ilk saat + sıfırlanma → boşluq
        keep = a.drop(index=[0, 500])[K].to_numpy(dtype=float)
        np.testing.assert_allclose(bds.df["kwh"].to_numpy(), keep, rtol=1e-6, atol=1e-6)

    def test_teslim_kanonik_yol_bir_defe_cevirir(self) -> None:
        """--vahid mvts → kanonik CSV (birbaşa yol yox): ön yoxlama çevirir, ingest transforms=False — iki dəfə ×1000/fərq yox."""
        a = a_table(120)
        df = a.copy()
        df[K] = (df[K] / 1000.0).cumsum()
        p = self.write(df, "kum_mvt.csv")
        os.environ[deyer_yoxla.ENV_VAHID] = "mvts"
        os.environ[deyer_yoxla.ENV_KUMULYATIV] = "1"
        res = teslim.run(p, out_root=self.tmp / "out", stamp="k", map_file=self.map)
        self.assertFalse(res["report"]["birbasa"])
        kwh = res["results"][0]["bds"].df["kwh"].to_numpy()
        np.testing.assert_allclose(kwh, a[K].to_numpy(dtype=float)[1:], rtol=1e-6, atol=1e-6)


# ------------------------------------------------------------------------------------------------ 3) °F
class TestTemperatur(Base):
    def _f(self, name: str = "Xarici temperatur (°F)", days: int = 120) -> tuple[pd.DataFrame, Path]:
        a = a_table(days)
        df = a.rename(columns={T: name})
        df[name] = df[name] * 9.0 / 5.0 + 32.0
        return a, self.write(df, "f.csv")

    def test_f_sutun_adi_xeta(self) -> None:
        _, p = self._f()
        rep = self.pre(p)
        self.assertEqual(rep["status"], precheck.ERR)
        err = self.items(rep, "Temperatur vahidi", precheck.ERR)
        self.assertEqual(len(err), 1)
        self.assertIn("Fahrenheit", err[0]["metn"])
        self.assertIn('TESLIM.bat "f.csv" --temperatur-vahidi f', err[0]["ne_etmeli"])
        self.assertIn("TEMP_F_SUSPECT", self.codes(ingest.load_building_dataset(p)))

    def test_f_deyerler_ad_celsius(self) -> None:
        """Ad «°C», dəyərlər °F: orta > 35 (≥ 90 gün) və ya maks > 60 → XƏTA."""
        _, p = self._f(name=T, days=200)
        rep = self.pre(p)
        err = self.items(rep, "Temperatur vahidi", precheck.ERR)
        self.assertEqual(len(err), 1)
        self.assertRegex(err[0]["metn"], r"maksimum|orta")
        self.assertIsNotNone(deyer_yoxla.temp_f_reason("t", pd.date_range("2025-01-01", periods=100 * 24, freq="h"), np.full(100 * 24, 36.0)))
        self.assertIsNone(deyer_yoxla.temp_f_reason("t", pd.date_range("2025-01-01", periods=80 * 24, freq="h"), np.full(80 * 24, 36.0)))

    def test_f_flag_kecir(self) -> None:
        a, p = self._f()
        os.environ[deyer_yoxla.ENV_TEMP] = "f"
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        self.assertTrue(self.items(rep, "Temperatur vahidi", precheck.OK))
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float), atol=1e-9)
        self.assertIn("TEMP_CONVERTED", self.codes(bds))

    def test_c_flag_ad_ustunden(self) -> None:
        a = a_table(120)
        p = self.write(a.rename(columns={T: "Outdoor temp (F)"}), "c.csv")
        self.assertTrue(self.items(self.pre(p), "Temperatur vahidi", precheck.ERR))
        os.environ[deyer_yoxla.ENV_TEMP] = "c"
        rep = self.pre(p)
        self.assertFalse(self.items(rep, "Temperatur vahidi", precheck.ERR))
        np.testing.assert_allclose(ingest.load_building_dataset(p).df["temp"].to_numpy(), a[T].to_numpy(dtype=float))


# ------------------------------------------------------------------------------------------------ 5) sıfır / mənfi
class TestSifirMenfi(Base):
    def test_sifir_menfi_bosluq_dovrler(self) -> None:
        a = a_table(120)
        df = a.copy()
        df.loc[200:204, K] = 0.0   # 5 saat ardıcıl 0 → boşluq
        df.loc[300:301, K] = 0.0   # 2 saat — qalır (< 3)
        df.loc[[400, 401, 700], K] = -3.0  # bütün mənfi → boşluq
        p = self.write(df, "sifir.csv")
        rep = self.pre(p)
        w = self.items(rep, "Sıfır/mənfi sərfiyyat", precheck.WARN)
        self.assertEqual(len(w), 1)
        self.assertIn("1 dövr ≥ 3 saat ardıcıl dəqiq 0 (5 sətir)", w[0]["metn"])
        self.assertIn("3 mənfi dəyər", w[0]["metn"])
        dov = self.items(rep, "Sıfır/mənfi dövr")
        self.assertEqual(len(dov), 3)  # sıfır 5 saat; mənfi 400–401; mənfi 700
        t = ts_of(a)
        self.assertIn(f"{t[200]:%Y-%m-%d %H:%M} – {t[204]:%Y-%m-%d %H:%M}: 5 saat, sıfır", dov[0]["metn"])
        self.assertIn("2 saat, mənfi", dov[1]["metn"])
        self.assertNotEqual(rep["status"], precheck.ERR)
        bds = ingest.load_building_dataset(p)
        self.assertIn("ZERO_NEG", self.codes(bds))
        self.assertEqual(len(bds.df), len(a) - 5 - 3)
        self.assertEqual(int((bds.df["kwh"] == 0).sum()), 2)
        self.assertFalse((bds.df["kwh"] < 0).any())


# ------------------------------------------------------------------------------------------------ 4) ≥ 21 gün boşluq
class TestUzunBosluq(Base):
    def _gap(self) -> Path:
        df = a_table(150)
        return self.write(df.drop(index=range(30 * 24, 52 * 24)).reset_index(drop=True), "bosluq.csv")  # 22 gün

    def test_bosluq_xeta_hazir_emr(self) -> None:
        p = self._gap()
        os.environ[deyer_yoxla.ENV_VAHID] = "kvts"  # verilmiş flag hazır əmrdə qalır
        rep = self.pre(p)
        self.assertEqual(rep["status"], precheck.ERR)
        err = self.items(rep, "Boşluq", precheck.ERR)
        self.assertEqual(len(err), 1)
        self.assertIn('TESLIM.bat "bosluq.csv" --vahid kvts --boslugu-qebul-et', err[0]["ne_etmeli"])
        self.assertIn("python cli.py ... --boslugu-qebul-et", err[0]["ne_etmeli"])
        self.assertIn("DATA_GAP_LONG", self.codes(ingest.load_building_dataset(p)))

    def test_bosluq_flag_xeberdarliq_qalir(self) -> None:
        p = self._gap()
        os.environ[deyer_yoxla.ENV_BOSLUQ] = "1"
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        w = self.items(rep, "Boşluq", precheck.WARN)
        self.assertEqual(len(w), 1)
        self.assertIn("qəbul edildi", w[0]["metn"])
        bds = ingest.load_building_dataset(p)
        self.assertNotIn("DATA_GAP_LONG", self.codes(bds))
        self.assertIn("qəbul edildi", next(w["text"] for w in bds.data_warnings if w["code"] == "DATA_GAP"))

    @unittest.skipUnless(os.name == "nt", "TESLIM.bat yalnız Windows-da")
    def test_teslim_bat_5den_cox_flag(self) -> None:
        """TESLIM.bat əvvəl yalnız %2..%6 ötürürdü — 6-cı flag itirdi. İndi hamısı dataset_yoxla.py-yə çatır."""
        df = a_table(150)
        df[K] = df[K] / 1000.0
        p = self.write(df.drop(index=range(30 * 24, 52 * 24)).reset_index(drop=True), "bat.csv")
        env = {**os.environ, "VOLTIZ_NOPAUSE": "1"}
        r = subprocess.run(["cmd", "/c", str(ROOT / "TESLIM.bat"), str(p), "--tarix-formati", "auto", "--temperatur-vahidi", "c",
                            "--vahid", "mvts"], capture_output=True, env=env, cwd=ROOT, timeout=300)
        out = r.stdout.decode("utf-8", errors="replace") + r.stderr.decode("utf-8", errors="replace")
        self.assertEqual(r.returncode, 2, out)  # boşluq XƏTA-sı (flag verilməyib) — teslim başlamır
        self.assertIn("əl ilə (--vahid mvts)", out)
        self.assertIn("--boslugu-qebul-et", out)


if __name__ == "__main__":
    unittest.main()
