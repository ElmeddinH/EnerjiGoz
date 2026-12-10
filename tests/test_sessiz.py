"""T31b: səssiz yanlışları səsli et — hər bənd üçün pozitiv test (A-dan törəmə scratch dataset) + flag ilə keçid testi.

  1 MVt·s: median < 1 → XƏTA, --vahid; «MVt·s» adlı sütun ×1000
  2 kumulyativ sayğac: --kumulyativ, sıfırlanma
  3 °F: bütün sütun (ad / orta) və ya ayrı dövr (ay / 7 gün, qonşudan > 15 °C) → avtomatik çevrilir + XƏBƏRDARLIQ; --temperatur-vahidi c söndürür
  4 ≥ 21 gün boşluq: --boslugu-qebul-et
  5 sıfır/mənfi → boşluq; donmuş sayğac (≥ 12 saat eyni dəyər); --sayqac-xetasi-yox; 1–3 saat sıçrayış → interpolasiya; ≥ 12 saat əmsal ×2/×0.5/×10 → ÷k; dövrlər «Dataset keyfiyyəti»ndə
  6 natamam il: «dövr üzrə (N gün)», rəqəm çevrilmir
  7 mühərrik > 25 tapıntını kəsir → Metod/Xülasə dürüst say
  8 tarif config ilə 4 yerdə eyni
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
ENVS = (deyer_yoxla.ENV_VAHID, deyer_yoxla.ENV_KUMULYATIV, deyer_yoxla.ENV_TEMP, deyer_yoxla.ENV_BOSLUQ, deyer_yoxla.ENV_SAYQAC, ingest.DATE_FORMAT_ENV)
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

    def test_f_sutun_adi_hamisi_cevrilir(self) -> None:
        """Ad °F → bütün sütun avtomatik çevrilir + XƏBƏRDARLIQ (XƏTA yox), söndürmə əmri göstərilir."""
        a, p = self._f()
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        w = self.items(rep, "Temperatur vahidi", precheck.WARN)
        self.assertEqual(len(w), 1)
        self.assertIn("Fahrenheit", w[0]["metn"])
        self.assertIn('TESLIM.bat "f.csv" --temperatur-vahidi c', w[0]["ne_etmeli"])
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float), atol=1e-9)
        self.assertIn("TEMP_F_CONVERTED", self.codes(bds))
        self.assertNotIn("TEMP_F_CONVERTED", deyer_yoxla.BLOCKING)

    def test_f_deyerler_ad_celsius_orta(self) -> None:
        """Ad «°C», dəyərlər °F, ≥ 90 gün orta > 35 → hamısı çevrilir."""
        a, p = self._f(name=T, days=200)
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float), atol=1e-9)
        self.assertIsNotNone(deyer_yoxla.temp_f_reason("t", pd.date_range("2025-01-01", periods=100 * 24, freq="h"), np.full(100 * 24, 36.0)))
        self.assertIsNone(deyer_yoxla.temp_f_reason("t", pd.date_range("2025-01-01", periods=80 * 24, freq="h"), np.full(80 * 24, 36.0)))

    def test_f_yalniz_bir_dovr(self) -> None:
        """Yalnız sentyabr °F (qonşulardan > 15 °C yüksək) → yalnız sentyabr çevrilir, dövr XƏBƏRDARLIQ və «°F dövrü»ndədir."""
        a = a_table()
        df = a.copy()
        t = ts_of(a)
        sep = ((t >= "2025-09-01") & (t < "2025-10-01")).to_numpy()
        df.loc[sep, T] = df.loc[sep, T] * 9.0 / 5.0 + 32.0
        p = self.write(df, "f_sep.csv")
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float), atol=1e-9)
        w = next(x for x in bds.data_warnings if x["code"] == "TEMP_F_CONVERTED")
        self.assertIn("01.09.2025 – 30.09.2025 (720 saat", w["text"])
        rep = self.pre(p)
        self.assertNotEqual(rep["status"], precheck.ERR)
        self.assertTrue(self.items(rep, "Temperatur vahidi", precheck.WARN))
        dov = self.items(rep, "°F dövrü")
        self.assertEqual(len(dov), 1)
        self.assertIn("2025-09-01 00:00 – 2025-09-30 23:00: 720 saat", dov[0]["metn"])
        canon = precheck.canonical_frame(precheck.building_frame(precheck.read_sheets(p), rep["binalar"][0]["spec"]), rep["binalar"][0]["spec"])
        np.testing.assert_allclose(canon[T].to_numpy(dtype=float), a[T].to_numpy(dtype=float), atol=1e-9)

    def test_a_ve_soyuq_dalga_cevrilmir(self) -> None:
        """A (real hava) və süni 16 °C sıçrayış (soyuq dalğanın sonu) °F sayılmır."""
        a = a_table()
        self.assertEqual(deyer_yoxla.temp_f_periods(ts_of(a), a[T].astype(float))[0], [])
        df = a.copy()
        t = ts_of(a)
        cold = ((t >= "2025-01-06") & (t < "2025-01-20")).to_numpy()
        df.loc[cold, T] = df.loc[cold, T] - 16.0
        self.assertEqual(deyer_yoxla.temp_f_periods(t, df[T].astype(float))[0], [])

    def test_c_flag_sondurur(self) -> None:
        a, p = self._f()
        os.environ[deyer_yoxla.ENV_TEMP] = "c"
        rep = self.pre(p)
        self.assertFalse(self.items(rep, "Temperatur vahidi", precheck.WARN))
        self.assertTrue(self.items(rep, "Temperatur vahidi", precheck.OK))
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float) * 9.0 / 5.0 + 32.0)
        self.assertNotIn("TEMP_F_CONVERTED", self.codes(bds))

    def test_f_flag_hamisini_cevirir(self) -> None:
        a = a_table(120)
        df = a.copy()
        df[T] = df[T] * 9.0 / 5.0 + 32.0
        p = self.write(df, "f_flag.csv")
        os.environ[deyer_yoxla.ENV_TEMP] = "f"
        rep = self.pre(p)
        self.assertTrue(self.items(rep, "Temperatur vahidi", precheck.OK))
        bds = ingest.load_building_dataset(p)
        np.testing.assert_allclose(bds.df["temp"].to_numpy(), a[T].to_numpy(dtype=float), atol=1e-9)
        self.assertIn("TEMP_CONVERTED", self.codes(bds))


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


class TestSayqacXetasi(Base):
    """5b/5c: sıçrayış və əmsal xətası düzəldilir, real israf (gündüz +X, gecə daxil +X) qalır."""

    def test_sicrayis_interpolasiya(self) -> None:
        a = a_table(120)
        df = a.copy()
        i = int(df.index[df["Saat"] == "03:00"][40])
        df.loc[i, K] = 1487.3
        p = self.write(df, "sicrayis.csv")
        bds = ingest.load_building_dataset(p)
        v = float(bds.df.loc[bds.df["ts"] == ts_of(a)[i], "kwh"].iloc[0])
        self.assertAlmostEqual(v, (float(a.loc[i - 1, K]) + float(a.loc[i + 1, K])) / 2, places=6)
        self.assertEqual(len(bds.df), len(a))
        self.assertIn("METER_FIX", self.codes(bds))
        rep = self.pre(p)
        self.assertTrue(self.items(rep, "Sayğac xətası", precheck.WARN))
        dov = self.items(rep, "Sayğac xətası dövrü")
        self.assertEqual(len(dov), 1)
        self.assertIn(f"{ts_of(a)[i]:%Y-%m-%d %H:%M}", dov[0]["metn"])
        self.assertIn("sıçrayış", dov[0]["metn"])

    def test_emsal_xetasi(self) -> None:
        a = a_table()
        t = ts_of(a)
        x = a[K].astype(float)
        for k, i0, n in ((2.0, 24 * 40 + 18, 30), (0.5, 24 * 100 + 20, 14), (10.0, 24 * 200 + 12, 48)):
            y = x.copy()
            y.iloc[i0:i0 + n] *= k
            out, per = deyer_yoxla.meter_errors(t, y)
            self.assertEqual([(p["nov"], p["emsal"], p["saat"]) for p in per], [("əmsal", k, n)], k)
            np.testing.assert_allclose(out.to_numpy(), x.to_numpy(), atol=1e-9)

    def test_real_israf_qalir_a_toxunulmur(self) -> None:
        a = a_table()
        t = ts_of(a)
        x = a[K].astype(float)
        self.assertEqual(deyer_yoxla.meter_errors(t, x)[1], [])
        for add, i0, n in ((95.0, 24 * 190 + 6, 16), (40.0, 24 * 120 + 18, 30), (60.0, 24 * 300, 48)):
            y = x.copy()
            y.iloc[i0:i0 + n] += add  # gündüz +95 kVt (06–21), gecə daxil +40/+60 — nisbət sabit deyil
            self.assertEqual(deyer_yoxla.meter_errors(t, y)[1], [], add)


class TestDonmus(Base):
    """T31c-f: donmuş sayğac (≥ 12 saat ardıcıl eyni dəyər ≠ 0), --sayqac-xetasi-yox, run_log XƏBƏRDARLIQ."""

    def test_24_saat_sabit_150_tapilir(self) -> None:
        a = a_table()
        t = ts_of(a)
        x = a[K].astype(float).copy()
        i0 = 24 * 90 + 8
        x.iloc[i0:i0 + 24] = 150.0
        lab, per = deyer_yoxla.frozen_runs(t, x)
        self.assertEqual([(p["nov"], p["saat"], p["deyer"]) for p in per], [("donmuş", 24, 150.0)])
        self.assertEqual(sorted(lab), list(range(i0, i0 + 24)))

    def test_gece_12_saat_kuylu_yuk_tapilmir_a_toxunulmur(self) -> None:
        a = a_table()
        t = ts_of(a)
        x = a[K].astype(float)
        self.assertEqual(deyer_yoxla.frozen_runs(t, x)[1], [])
        y = x.copy()
        y.iloc[24 * 50 + 20:24 * 50 + 32] = 60.0 + np.random.default_rng(1).normal(0, 0.5, 12)  # küylü sabit yük
        self.assertEqual(deyer_yoxla.frozen_runs(t, y)[1], [])
        y.iloc[24 * 60 + 20:24 * 60 + 31] = 150.0  # 11 saat — hədd 12-dir
        self.assertEqual(deyer_yoxla.frozen_runs(t, y)[1], [])

    def test_sifir_blok_ikiqat_sayilmir(self) -> None:
        a = a_table()
        x = a[K].astype(float).copy()
        x.iloc[1000:1020] = 0.0
        self.assertEqual(deyer_yoxla.frozen_runs(ts_of(a), x)[1], [])
        _, _, rep = deyer_yoxla.transform(ts_of(a), x, a[T].astype(float), T, deyer_yoxla.OFF)
        self.assertEqual([p["nov"] for p in rep["sifir"]], ["sıfır"])
        self.assertEqual([p for p in rep["sayqac"] if p["nov"] == "donmuş"], [])

    def test_xeberdarliq_flag_ve_runlog(self) -> None:
        a = a_table(120)
        df = a.copy()
        df.loc[500:523, K] = 150.0
        p = self.write(df, "donmus.csv")
        bds = ingest.load_building_dataset(p)
        self.assertEqual(int(bds.df["kwh"].isna().sum()) + len(a) - len(bds.df), 24)
        w = next(x for x in bds.data_warnings if x["code"] == "METER_FIX")
        self.assertIn("1 donmuş sayğac, cəmi 24 saat", w["text"])
        self.assertIn("--sayqac-xetasi-yox", w["text"])
        rep = self.pre(p)
        self.assertEqual(rep["status"], precheck.WARN if hasattr(precheck, "WARN") else rep["status"])
        warns = teslim.deyer_xeberdarliqlari(rep)
        self.assertEqual(len(warns), 1)
        self.assertIn("donmuş sayğac", warns[0])
        self.assertIn('TESLIM.bat "donmus.csv" --sayqac-xetasi-yox', warns[0])
        dov = self.items(rep, "Sayğac xətası dövrü")
        self.assertEqual(len(dov), 1)
        self.assertIn("24 saat, donmuş", dov[0]["metn"].replace("24.0", "24"))
        # flag söndürür
        os.environ[deyer_yoxla.ENV_SAYQAC] = "1"
        bds2 = ingest.load_building_dataset(p)
        self.assertNotIn("METER_FIX", self.codes(bds2))
        np.testing.assert_allclose(bds2.df["kwh"].to_numpy(), df[K].to_numpy(dtype=float))
        self.assertFalse(self.items(self.pre(p), "Sayğac xətası"))

    def test_flag_sicrayis_ve_emsali_da_sondurur(self) -> None:
        a = a_table()
        x = a[K].astype(float).copy()
        x.iloc[24 * 40 + 18:24 * 40 + 48] *= 2.0
        x.iloc[24 * 100 + 3] = 1487.3
        self.assertEqual(len(deyer_yoxla.transform(ts_of(a), x, a[T].astype(float), T, deyer_yoxla.OFF)[2]["sayqac"]), 2)
        s = {**deyer_yoxla.OFF, "sayqac_yox": True}
        k2, _, rep = deyer_yoxla.transform(ts_of(a), x, a[T].astype(float), T, s)
        self.assertEqual(rep["sayqac"], [])
        np.testing.assert_allclose(k2.to_numpy(), x.to_numpy())

    def test_flag_cli_teslim_bat_ve_hazir_emr(self) -> None:
        a = a_table(90)
        df = a.copy()
        df.loc[300:330, K] = 150.0
        p = self.write(df, "donmus_cli.csv")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "VOLTIZ_MODEL_CACHE": "0"}
        r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "cli.py"), str(p), "--out", str(self.tmp / "o"), "--sayqac-xetasi-yox"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=ROOT, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("donmuş", r.stdout + r.stderr)
        os.environ[deyer_yoxla.ENV_SAYQAC] = "1"
        self.assertIn("--sayqac-xetasi-yox", deyer_yoxla.active_flags())
        self.assertIn("--sayqac-xetasi-yox", (ROOT / "TESLIM.bat").read_text(encoding="utf-8"))

    def test_skill_flaglari_real(self) -> None:
        """.claude/skills + skill/ SKILL.md-də yazılan --flag adları real flag-lardır."""
        import argparse
        ap = argparse.ArgumentParser()
        deyer_yoxla.add_args(ap)
        ap.add_argument("--tarix-formati")
        real = {o for a in ap._actions for o in a.option_strings}
        for f in (".claude/skills/voltiz/SKILL.md", "skill/voltiz/SKILL.md"):
            txt = (ROOT / f).read_text(encoding="utf-8")
            for fl in set(re.findall(r"`(--[a-z-]+)", txt)):
                self.assertIn(fl, real, (f, fl))


# ------------------------------------------------------------------------------------------------ 6) natamam il (+ 5 TESLIM-də)
class TestDovr(Base):
    def test_natamam_il_xeberdarliq(self) -> None:
        rep = self.pre(self.write(a_table(120), "d120.csv"))
        w = [r["metn"] for r in self.items(rep, "Dövr", precheck.WARN)]
        self.assertEqual(len(w), 1)
        self.assertIn("120 gündür (< 330)", w[0])
        rep = self.pre(self.write(a_table(40), "d40.csv"))
        w = [r["metn"] for r in self.items(rep, "Dövr", precheck.WARN)]
        self.assertEqual(len(w), 2)
        self.assertIn("baza modeli üçün data azdır, nəticə etibarsızdır", w[1])
        self.assertEqual(deyer_yoxla.period_days(ts_of(a_table())), 365)
        self.assertEqual(deyer_yoxla.illik_evez("x (illik sərfiyyatın 7.8%-i)", 365), "x (illik sərfiyyatın 7.8%-i)")
        self.assertEqual(deyer_yoxla.illik_evez("x (illik istehlakın 7.8%-i)", 120), "x (dövr üzrə (120 gün) istehlakın 7.8%-i)")


class TestTeslimNatamamSifir(unittest.TestCase):
    """TESLIM: 120 gün + sıfır dövrü → «Dataset keyfiyyəti»ndə dövrlər, Tapıntılar-a sətir əlavə olunmur, «illik» yox."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.tmp = Path(cls.td.name)
        cls.env = mock.patch.dict(os.environ, {})
        cls.env.start()
        for k in ENVS:
            os.environ.pop(k, None)
        df = a_table(120)
        df.loc[1000:1009, K] = 0.0
        p = cls.tmp / "natamam.csv"
        df.to_csv(p, index=False, encoding="utf-8")
        cls.res = teslim.run(p, out_root=cls.tmp, stamp="n", map_file=cls.tmp / "map.json")
        cls.wb = openpyxl.load_workbook(cls.res["out_dir"] / teslim.XLSX_NAME)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        cls.td.cleanup()

    def _text(self, name: str) -> str:
        return "\n".join(str(v) for row in self.wb[name].iter_rows(values_only=True) for v in row if v is not None)

    def test_dataset_keyfiyyeti_dovrler(self) -> None:
        q = self._text("Dataset keyfiyyəti")
        self.assertIn("Sıfır/mənfi sərfiyyat", q)
        self.assertIn("2025-02-11 16:00 – 2025-02-12 01:00: 10 saat, sıfır (10 sətir)", q)

    def test_tapintilar_setir_elave_olunmur(self) -> None:
        n = sum(len(r["bundle"].findings) for r in self.res["results"])
        ws = self.wb["Tapıntılar"]
        self.assertEqual(ws.max_row - 1, max(n, 1))
        self.assertNotIn("Sıfır", self._text("Tapıntılar"))

    def test_illik_yox_dovr_uzre(self) -> None:
        self.assertEqual(self.wb["Xülasə"]["A5"].value, "İtki, dövr üzrə (120 gün) sərfiyyatın %-i")
        html = (self.res["out_dir"] / "qisa_hesabat.html").read_text(encoding="utf-8")
        for name, txt in (("Xülasə", self._text("Xülasə")), ("Metod", self._text("Metod")), ("Qənaət", self._text("Qənaət")),
                          ("qisa_hesabat", html)):
            self.assertNotRegex(txt.lower(), r"illik", name)
        self.assertIn("dövr 120 gün", html)
        self.assertIn("120 gün (< 330)", self._text("Metod"))
        self.assertIn("Qənaət dövr üzrədir (120 gün)", self._text("Qənaət"))
        ws = self.wb["Qənaət"]
        pay = [ws.cell(r, 13).value for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value not in (None,) and ws.cell(r, 2).value]
        self.assertTrue(all(v in ("—", None) for v in pay), pay)
        self.assertEqual(self.res["report"]["binalar"][0]["stats"]["dovr_gun"], 120)


# ------------------------------------------------------------------------------------------------ 7) > 25 tapıntı
class TestMuherrikKesmesi(unittest.TestCase):
    """A + 30 inyeksiya (gecə / axşam, 4 gün, hər 12 gün) → mühərrik 25-dən çox tapır və kəsir; Metod/Xülasə dürüst say."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.tmp = Path(cls.td.name)
        cls.env = mock.patch.dict(os.environ, {})
        cls.env.start()
        for k in ENVS:
            os.environ.pop(k, None)
        df = a_table()
        ts = ts_of(df)
        for i in range(30):
            s = pd.Timestamp("2025-01-03") + pd.Timedelta(days=12 * i)
            hrs = [0, 1, 2, 3, 4, 5] if i % 2 == 0 else [19, 20, 21, 22]
            df.loc[(ts >= s) & (ts < s + pd.Timedelta(days=4)) & ts.dt.hour.isin(hrs), K] += 40.0
        p = cls.tmp / "cox.csv"
        df.to_csv(p, index=False, encoding="utf-8")
        cls.res = teslim.run(p, out_root=cls.tmp, stamp="c", map_file=cls.tmp / "map.json")
        cls.wb = openpyxl.load_workbook(cls.res["out_dir"] / teslim.XLSX_NAME)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        cls.td.cleanup()

    def test_kesilme_durust(self) -> None:
        cut = self.res["results"][0]["bundle"].engine_cut
        self.assertIsNotNone(cut)
        self.assertGreater(cut["cemi"], forensics.OFFICIAL_MAX_ROWS)
        self.assertEqual(cut["kesildi"], cut["cemi"] - forensics.OFFICIAL_MAX_ROWS)
        self.assertGreater(cut["kwh"], 0)
        txt = (f"{cut['cemi']} tapıntıdan ən böyük 25-i (mühərrikin sübut balı (S + z/2) üzrə); "
               f"kəsilən {cut['kesildi']} sətir, Σ {teslim._n(cut['kwh'])} kVt·s")
        metod = {r[0]: r[1] for r in self.wb["Metod"].iter_rows(min_row=2, values_only=True)}
        self.assertIn(txt, metod["Sətir limiti"])
        self.assertNotIn("kəsilmə yoxdur", metod["Sətir limiti"])
        self.assertIn(txt, self.wb["Xülasə"]["A8"].value)
        self.assertIn(txt, (self.res["out_dir"] / "qisa_hesabat.html").read_text(encoding="utf-8"))
        self.assertIn(txt, (self.res["out_dir"] / "run_log.txt").read_text(encoding="utf-8"))
        self.assertLessEqual(self.wb["Tapıntılar"].max_row - 1, forensics.OFFICIAL_MAX_ROWS)

    def test_ilk_25_mühərrikle_eyni(self) -> None:
        """max_rows=∞ çağırışı əsas nəticəni dəyişmir: kəsilmədən sonrakı 25 = ən yüksək balı olan 25."""
        bds = self.res["results"][0]["bds"]
        rows = engine.eg_rows(bds)
        full = eg_findings.analyze(bds.df[["ts", "date", "h", "kwh", "temp", "occ", "work"]].copy(),
                                   bld=engine._eg_building(bds), max_rows=10 ** 9).table
        top = full.sort_values("score", ascending=False).head(25).sort_values("start")
        self.assertEqual([(pd.Timestamp(r["start"]), r["code"]) for r in rows], [(pd.Timestamp(s), c) for s, c in zip(top.start, top.code)])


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


# ------------------------------------------------------------------------------------------------ 8) tarif
class TestTarif(unittest.TestCase):
    def test_tarif_config_ile_eyni(self) -> None:
        t = config.TARIFF_AZN_PER_KWH
        src = (ROOT / "voltiz" / "config.py").read_text(encoding="utf-8")
        self.assertIn("Tarif Şurası 29.12.2024, qeyri-əhali, ƏDV daxil", src)
        self.assertEqual(forensics.TARIFF_COMMERCIAL, t)
        # dəyərin əl ilə yazıldığı 4 yer
        self.assertEqual(eg_findings.TARIFF, t)
        app = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertEqual(float(re.search(r'#wiTariff"\)\.value \|\| ([0-9.]+)', app).group(1)), t)
        idx = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(float(re.search(r'<option value="([0-9.]+)">[0-9.]+ AZN — Dövlət / Kommersiya', idx).group(1)), t)
        ty = (ROOT / "scripts" / "teslim_yoxla.py").read_text(encoding="utf-8")
        self.assertEqual(float(re.search(r"^TARIFF = ([0-9.]+)", ty, re.M).group(1)), t)
        for f in ("server.py", "voltiz/telegram_gateway.py"):  # kodda tarif rəqəmi yazılmır — config-dən
            self.assertNotIn("0.125", (ROOT / f).read_text(encoding="utf-8"), f)


if __name__ == "__main__":
    unittest.main()
