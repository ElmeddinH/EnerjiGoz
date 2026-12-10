"""T19: təhvil boru kəməri — bayram təqvimi, ingest düzəlişləri (məşqdə tapılan buglar), ön yoxlama, TESLIM çıxışları,
Telegram mesajı (kataloq), paket sirr skanı. Aşkarlama nəticəsi dəyişmir: A → 7 tapıntı, 93 964 kVt·s."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest, komanda, mv_esco, precheck, telegram_gateway, teqvim, teslim  # noqa: E402

A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
A_COLS = ["Tarix", "Saat", "Elektrik enerjisi sərfiyyatı (kVt·saat)", "İş / qeyri-iş günü", "İş / qeyri-iş saatı",
          "Xarici temperatur (°C)", "İşçi / istifadəçi sayı (mövcuddursa)"]
_A_CACHE: dict[str, pd.DataFrame] = {}


def a_table(days: int | None = None) -> pd.DataFrame:
    if "a" not in _A_CACHE:
        df = pd.read_excel(A, header=9)[A_COLS].copy()
        df["Tarix"] = pd.to_datetime(df["Tarix"]).dt.strftime("%Y-%m-%d")
        df["Saat"] = df["Saat"].astype(str).str.slice(0, 5)
        _A_CACHE["a"] = df
    df = _A_CACHE["a"]
    return (df.iloc[: days * 24] if days else df).copy()


def _load_paket():
    spec = importlib.util.spec_from_file_location("paket", ROOT / "scripts" / "paket.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestTeqvim(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)

    def tearDown(self) -> None:
        self.td.cleanup()

    def _csv_without_work(self) -> Path:
        p = self.tmp / "isgunu_yox.csv"
        a_table(120).drop(columns=["İş / qeyri-iş günü", "İş / qeyri-iş saatı"]).to_csv(p, index=False, encoding="utf-8")
        return p

    def test_fayl_yoxdursa_kohne_teqvim(self) -> None:
        with mock.patch.object(teqvim, "BAYRAM_FILE", self.tmp / "yoxdur.csv"):
            bds = ingest.load_building_dataset(self._csv_without_work())
        day = bds.df.groupby("date")["work"].first()
        self.assertTrue(bool(day[pd.Timestamp("2025-01-01")]))  # çərşənbə — köhnə təqvimdə iş günü
        self.assertEqual(int((~day).sum()), int((day.index.day_of_week >= 5).sum()))
        self.assertNotIn("bayram", bds.data_warnings[-1]["text"] if bds.data_warnings else "")

    def test_fayl_varsa_bayram_qeyri_is(self) -> None:
        f = self.tmp / "bayramlar.csv"
        f.write_text("tarix,ad,tip,il,menbe\n2025-01-01,Yeni il,bayram,2025,test\n2025-01-20,Hüzn günü,hüzn günü,2025,test\n", encoding="utf-8")
        with mock.patch.object(teqvim, "BAYRAM_FILE", f):
            bds = ingest.load_building_dataset(self._csv_without_work())
        day = bds.df.groupby("date")["work"].first()
        self.assertFalse(bool(day[pd.Timestamp("2025-01-01")]))
        self.assertFalse(bool(day[pd.Timestamp("2025-01-20")]))
        self.assertTrue(bool(day[pd.Timestamp("2025-01-21")]))
        txt = next(w["text"] for w in bds.data_warnings if w["code"] == "WORKDAY_CALENDAR")
        self.assertIn("2 həftəiçi bayram/istirahət günü qeyri-iş", txt)

    def test_kocurulmus_is_gunu(self) -> None:
        # şənbə (04.01.2025) köçürülmüş iş günü → iş; cümə (03.01.2025) köçürülmüş istirahət → qeyri-iş
        f = self.tmp / "bayramlar.csv"
        f.write_text("tarix,ad,tip,il,menbe\n2025-01-04,Köçürülmüş iş günü,kocurulmus_is_gunu,2025,NK\n"
                     "2025-01-03,Köçürülmüş istirahət günü,kocurulmus_istirahet,2025,NK\n", encoding="utf-8")
        with mock.patch.object(teqvim, "BAYRAM_FILE", f):
            bds = ingest.load_building_dataset(self._csv_without_work())
        day = bds.df.groupby("date")["work"].first()
        self.assertTrue(bool(day[pd.Timestamp("2025-01-04")]))
        self.assertFalse(bool(day[pd.Timestamp("2025-01-03")]))
        self.assertFalse(bool(day[pd.Timestamp("2025-01-05")]))
        txt = next(w["text"] for w in bds.data_warnings if w["code"] == "WORKDAY_CALENDAR")
        self.assertIn("1 köçürülmüş iş günü", txt)
        self.assertFalse(teqvim.is_workday_type("Qeyri-iş günü"))

    def test_is_gunu_sutunu_varsa_teqvim_tesir_etmir(self) -> None:
        # A-da iş günü sütunu var → bayram faylı nəticəyə təsir etmir (qızıl nüsxə)
        bds = ingest.load_building_dataset(A)
        self.assertEqual(int(bds.df["work"].sum()), 5760)
        self.assertFalse(any(w["code"] == "WORKDAY_CALENDAR" for w in bds.data_warnings))

    def test_repo_fayli_ve_ehate(self) -> None:
        # Komanda faylı (məzmunu komandanındır): oxunur, xəbərdarlıqsız, hər sətrin mənbəyi var, 2025-i əhatə edir
        hol = teqvim.load_holidays()
        self.assertEqual(hol["status"], "ok")
        self.assertEqual(hol["warnings"], [])
        self.assertIn(2025, hol["years"])
        self.assertTrue(all(v["menbe"] for v in hol["dates"].values()))
        out_year = max(hol["years"]) + 1
        cov = teqvim.coverage([2025, out_year], hol)
        self.assertFalse(cov["ok"])
        self.assertEqual(cov["missing"], [out_year])
        chk = precheck.calendar_check([out_year])
        self.assertEqual(chk["seviyye"], precheck.WARN)
        self.assertIn(str(out_year), chk["metn"])
        self.assertEqual(precheck.calendar_check([2025])["seviyye"], precheck.OK)

    def test_qusurlu_setir_atilir(self) -> None:
        f = self.tmp / "b.csv"
        f.write_text("tarix,ad,tip,il,menbe\n2025-13-01,səhv,bayram,2025,x\n2025-05-28,Müstəqillik,bayram,2025,x\n", encoding="utf-8")
        hol = teqvim.load_holidays(f)
        self.assertEqual(hol["status"], "ok")
        self.assertEqual(len(hol["dates"]), 1)
        self.assertTrue(hol["warnings"])


class TestIngestT19(unittest.TestCase):
    """Məşqdə tapılan buglar: «İş / qeyri-iş saatı» iş günü kimi seçilirdi, «Day type» tanınmırdı, Vt·s 1000× oxunurdu,
    reaktiv enerji sütunu sərfiyyat kimi seçilə bilərdi."""

    def test_is_gunu_saat_sutunu_secilmir(self) -> None:
        self.assertEqual(ingest._match_work_col(["Tarix", "İş / qeyri-iş saatı", "İş / qeyri-iş günü"]), "İş / qeyri-iş günü")
        self.assertEqual(ingest._match_work_col(["DATE", "Hour", "İş / qeyri-iş saatı", "Day type"]), "Day type")
        self.assertEqual(ingest._match_work_col(["Tarix", "İş günü"]), "İş günü")
        self.assertIsNone(ingest._match_work_col(["Tarix", "İş / qeyri-iş saatı"]))

    def test_reaktiv_ve_vt(self) -> None:
        self.assertEqual(ingest._match_kwh_col(["Reaktiv enerji (kVAr·saat)", "Aktiv enerji sərfiyyatı (Vt·saat)"]),
                         "Aktiv enerji sərfiyyatı (Vt·saat)")
        self.assertEqual(ingest.kwh_unit_from_name("Elektrik enerjisi sərfiyyatı (kVt·saat)"), "kVt")
        self.assertEqual(ingest.kwh_unit_from_name("Energy (Wh)"), "Vt")
        self.assertEqual(ingest.kwh_unit_from_name("kwh"), "kVt")
        self.assertIsNone(ingest.kwh_unit_from_name("Sərfiyyat"))
        # güc sütunu (kVt) sərfiyyat kimi seçilmir və geniş formatda «ikinci bina» sayılmır
        cols = ["Tarix", "Saat", "Güc (kVt)", "Elektrik enerjisi sərfiyyatı (kVt·saat)", "Xarici temperatur (°C)"]
        m = precheck.auto_columns(cols)
        self.assertEqual(m["kwh"], "Elektrik enerjisi sərfiyyatı (kVt·saat)")
        self.assertEqual(precheck.kwh_candidates(cols, m), ["Elektrik enerjisi sərfiyyatı (kVt·saat)"])
        wide = ["Tarix", "Saat", "A binası (kVt·saat)", "B binası (kVt·saat)", "Temperatur"]
        self.assertEqual(len(precheck.kwh_candidates(wide, precheck.auto_columns(wide))), 2)

    def test_qarisiq_sutunlar_vt_ile_eyni_netice(self) -> None:
        base = a_table(60)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            p0, p1 = Path(td) / "a.csv", Path(td) / "b.csv"
            base.to_csv(p0, index=False, encoding="utf-8")
            mixed = pd.DataFrame({"Outdoor temp, °C": base["Xarici temperatur (°C)"], "DATE": base["Tarix"], "Hour": base["Saat"],
                                  "İş / qeyri-iş saatı": base["İş / qeyri-iş saatı"],
                                  "Reaktiv enerji (kVAr·saat)": base["Elektrik enerjisi sərfiyyatı (kVt·saat)"] * 0.3,
                                  "Day type": base["İş / qeyri-iş günü"].map({"İş günü": "Workday", "Qeyri-iş günü": "Non-workday"}),
                                  "People": base["İşçi / istifadəçi sayı (mövcuddursa)"],
                                  "Aktiv enerji (Vt·saat)": base["Elektrik enerjisi sərfiyyatı (kVt·saat)"] * 1000.0})
            mixed.to_csv(p1, index=False, sep=";", decimal=",", encoding="utf-8")
            a, b = ingest.load_building_dataset(p0), ingest.load_building_dataset(p1)
        np.testing.assert_allclose(a.df["kwh"].to_numpy(), b.df["kwh"].to_numpy(), rtol=1e-9)
        np.testing.assert_array_equal(a.df["work"].to_numpy(), b.df["work"].to_numpy())
        self.assertTrue(any(w["code"] == "UNIT_CONVERTED" for w in b.data_warnings))
        self.assertFalse(any(w["code"] == "WORKDAY_CALENDAR" for w in b.data_warnings))


class TestPrecheck(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)
        self.map = self.tmp / "sutun_xeritesi.json"

    def tearDown(self) -> None:
        self.td.cleanup()

    def test_A_ok_birbasa(self) -> None:
        rep = precheck.run(A, map_file=self.map)
        self.assertEqual(rep["status"], precheck.OK)
        self.assertTrue(rep["birbasa"])
        self.assertEqual(len(rep["binalar"]), 1)
        st = rep["binalar"][0]["stats"]
        self.assertEqual((st["setir"], st["catismayan_saat"], st["dublikat"], st["addim_deq"]), (8760, 0, 0, 60.0))
        self.assertEqual(rep["binalar"][0]["spec"]["ad"], "A binası")
        self.assertTrue(self.map.exists())
        self.assertFalse(json.loads(self.map.read_text(encoding="utf-8"))["el_ile"])

    def test_sahe_yoxdur_tek_bina_xeberdarliq(self) -> None:
        """T29: tək binada da sahə yoxdursa XƏBƏRDARLIQ — nəyə təsir etdiyi və nə etməli dürüst yazılır."""
        p = self.tmp / "sahesiz.xlsx"
        a_table(20).to_excel(p, index=False)
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(len(rep["binalar"]), 1)
        sahe = [i for i in rep["umumi"] if i["movzu"] == "Sahə"]
        self.assertEqual(len(sahe), 1)
        self.assertEqual(sahe[0]["seviyye"], precheck.WARN)
        self.assertEqual(sahe[0]["metn"], precheck.SAHE_YOX_METN)
        self.assertIn("18 600 m² (A binası)", sahe[0]["metn"])
        self.assertIn(r"data\teslim\sutun_xeritesi.json", sahe[0]["ne_etmeli"])
        self.assertEqual(rep["status"], precheck.WARN)

    def test_iki_vereq_bosluq_dublikat_vt(self) -> None:
        base = a_table(40)
        gap = base.drop(index=range(100, 148)).reset_index(drop=True)
        dup = pd.concat([gap, gap.iloc[[5, 6, 7]]]).sort_index(kind="stable").reset_index(drop=True)
        y = base.rename(columns={"Elektrik enerjisi sərfiyyatı (kVt·saat)": "Sərfiyyat (Vt·saat)"})
        y["Sərfiyyat (Vt·saat)"] = y["Sərfiyyat (Vt·saat)"] * 1000
        p = self.tmp / "iki.xlsx"
        with pd.ExcelWriter(p) as xw:
            dup.to_excel(xw, sheet_name="X", index=False)
            y.to_excel(xw, sheet_name="Y", startrow=4, index=False)
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(len(rep["binalar"]), 2)
        self.assertFalse(rep["birbasa"])
        sx, sy = rep["binalar"][0]["stats"], rep["binalar"][1]["stats"]
        self.assertEqual((sx["catismayan_saat"], sx["dublikat"]), (48, 3))
        self.assertEqual(rep["binalar"][1]["spec"]["kwh_vahid"], "Vt")
        self.assertAlmostEqual(sy["kwh_cemi"], round(float(base["Elektrik enerjisi sərfiyyatı (kVt·saat)"].sum()), 1), delta=0.5)
        self.assertEqual(rep["status"], precheck.WARN)
        canon = precheck.canonical_frame(precheck.building_frame(precheck.read_sheets(p), rep["binalar"][1]["spec"]), rep["binalar"][1]["spec"])
        self.assertIn("Elektrik enerjisi sərfiyyatı (kVt·saat)", canon.columns)
        self.assertAlmostEqual(float(canon["Elektrik enerjisi sərfiyyatı (kVt·saat)"].sum()),
                               float(base["Elektrik enerjisi sərfiyyatı (kVt·saat)"].sum()), places=4)

    def test_bina_sutunu_uzun_format(self) -> None:
        a, b = a_table(20).assign(Bina="Şimal"), a_table(20).assign(Bina="Cənub")
        p = self.tmp / "uzun.csv"
        pd.concat([a, b]).to_csv(p, index=False, encoding="utf-8")
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(sorted(x["spec"]["ad"] for x in rep["binalar"]), ["Cənub", "Şimal"])
        self.assertTrue(all(x["stats"]["dublikat"] == 0 for x in rep["binalar"]))

    def test_dst_izi(self) -> None:
        df = a_table()
        ts = pd.to_datetime(df["Tarix"]) + pd.to_timedelta(df["Saat"].str.slice(0, 2).astype(int), unit="h")
        p = self.tmp / "dst.csv"
        df[ts != pd.Timestamp("2025-03-30 04:00")].to_csv(p, index=False, encoding="utf-8")
        rep = precheck.run(p, map_file=self.map)
        self.assertIn("30.03.2025 04:00", str(rep["binalar"][0]["stats"]["dst"]))

    def test_temperatur_yoxdur_xeta_ve_ne_etmeli(self) -> None:
        p = self.tmp / "temp_yox.csv"
        a_table(10).drop(columns=["Xarici temperatur (°C)"]).to_csv(p, index=False, encoding="utf-8")
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(rep["status"], precheck.ERR)
        err = [r for r in precheck.as_rows(rep) if r["seviyye"] == precheck.ERR]
        self.assertTrue(err and err[0]["ne_etmeli"])
        with self.assertRaises(teslim.TeslimError):
            teslim.run(p, out_root=self.tmp / "out", stamp="x", map_file=self.map)

    def test_el_ile_xerite(self) -> None:
        base = a_table(30)
        p = self.tmp / "el.csv"
        base.rename(columns={"Elektrik enerjisi sərfiyyatı (kVt·saat)": "Sərfiyyat"}).assign(
            Sərfiyyat=lambda d: d["Sərfiyyat"] * 1000).to_csv(p, index=False, encoding="utf-8")
        rep = precheck.run(p, map_file=self.map)
        self.assertEqual(rep["binalar"][0]["spec"]["kwh_vahid"], "kVt")  # adda vahid yoxdur → fərz
        doc = json.loads(self.map.read_text(encoding="utf-8"))
        doc["el_ile"] = True
        doc["binalar"][0]["kwh_vahid"] = "Vt"
        doc["binalar"][0]["sahe_m2"] = 9000
        self.map.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        rep2 = precheck.run(p, map_file=self.map)
        self.assertEqual(rep2["xerite"]["menbe"], "əl ilə")
        self.assertEqual(rep2["binalar"][0]["spec"]["kwh_vahid"], "Vt")
        self.assertFalse(rep2["birbasa"])
        self.assertAlmostEqual(rep2["binalar"][0]["stats"]["kwh_median"], float(np.median(base["Elektrik enerjisi sərfiyyatı (kVt·saat)"])), delta=0.01)


class TestTeslimA(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.tmp = Path(cls.td.name)
        cls.res = teslim.run(A, out_root=cls.tmp, stamp="A", map_file=cls.tmp / "map.json")
        cls.out = cls.res["out_dir"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.td.cleanup()

    def test_fayllar(self) -> None:
        for f in (teslim.XLSX_NAME, teslim.CSV_NAME, "qisa_hesabat.html", "run_log.txt", "dataset_yoxlama.md", "teslim_manifest.json"):
            self.assertTrue((self.out / f).exists(), f)
        self.assertFalse((self.out / "tapintilar.xlsx").exists())
        self.assertFalse((self.out / "_giris").exists())  # A — birbaşa yol (cli.py ilə eyni)

    def test_resmi_reqemler_deyismir(self) -> None:
        tab = pd.read_csv(self.out / teslim.CSV_NAME, encoding="utf-8-sig")
        self.assertEqual(len(tab), 7)
        self.assertAlmostEqual(float(sum(r["_kwh"] for r in self.res["rows"])), 93964.4, delta=1.0)
        self.assertEqual(list(tab.columns), teslim.OUT_COLS)
        # T36: texniki tapşırıq §4 — ilk 7 sütun dəqiq bu ad və sırada
        self.assertEqual(list(tab.columns[:7]), ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat",
                                                 "Ehtimal olunan səbəb", "Sübut (qısa)"])
        self.assertEqual(list(tab.columns[7:14]), ["Orta / maks artıq kVt", "Forma", "Tip", "İzah", "Əminlik", "AZN", "CO2 t"])
        for kwh, azn in zip(tab["Artıq istehlak, kVt·saat"], tab["AZN"]):  # sətir daxilində AZN = kVt·s × tarif
            self.assertAlmostEqual(float(azn), float(kwh) * forensics.TARIFF_COMMERCIAL, delta=0.01)
        self.assertAlmostEqual(float(tab["AZN"].sum()), 11746.2, delta=2.0)

    def test_tapintilar_cli_resmi_cedveli_ile_eyni(self) -> None:
        """T36: Tapıntılar vərəqinin və CSV-nin ilk 7 sütunu = cli.py-ın rəsmi cədvəli (ad, sıra, dəyər)."""
        bds = ingest.load_building_dataset(A)
        bundle = forensics.run_forensics(bds, baseline.fit_baseline_cached(bds.df, teslim.MODEL_CACHE_DIR)[0])
        ref = bundle.official_dataframe()
        for got in (pd.read_excel(self.out / teslim.XLSX_NAME, sheet_name="Tapıntılar"),
                    pd.read_csv(self.out / teslim.CSV_NAME, encoding="utf-8-sig")):
            got = got.iloc[:, :7]
            self.assertEqual(list(got.columns), list(ref.columns))
            pd.testing.assert_frame_equal(got.astype(str), ref.astype(str), check_dtype=False)
        self.assertEqual([r for res in self.res["results"] for r in res.get("xeberdarliq", [])], [])  # hissə saatlardan = rəsmi

    def test_csv_formati(self) -> None:
        raw = (self.out / teslim.CSV_NAME).read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        head = raw.decode("utf-8-sig").splitlines()[0]
        self.assertEqual(head.split(",")[0], "№")
        self.assertNotIn(";", head)

    def test_vereqler_ve_metod(self) -> None:
        import openpyxl
        wb = openpyxl.load_workbook(self.out / teslim.XLSX_NAME, read_only=True)
        self.assertEqual(wb.sheetnames, ["Tapıntılar", "Qənaət", "Xülasə", "Metod", "Dataset keyfiyyəti"])
        metod = " ".join(str(c.value) for row in wb["Metod"].iter_rows() for c in row if c.value)
        for s in ("CV(RMSE)", "NMBE", "0.384", "UNFCCC", "0.125", "≤ 25", "Forma", "Günün hissəsi", "konservativ"):
            self.assertIn(s, metod)

    def test_bos_ve_nan_yoxdur(self) -> None:
        import math
        import openpyxl
        wb = openpyxl.load_workbook(self.out / teslim.XLSX_NAME, data_only=True)
        for ws in wb:
            for row in ws.iter_rows():
                for c in row:
                    v = c.value
                    self.assertFalse(isinstance(v, float) and not math.isfinite(v), f"{ws.title}!{c.coordinate}")
                    if v is not None:  # boş xana (məs. CƏM sətrinin «Tədbir»-i) mətn deyil
                        self.assertNotIn(str(v).strip(), ("None", "nan", "NaN", "#DIV/0!", "inf"), f"{ws.title}!{c.coordinate}")
        t = wb["Tapıntılar"]
        for row in t.iter_rows(min_row=1, max_row=t.max_row):
            for c in row:
                self.assertTrue(c.value is not None and str(c.value).strip() != "", f"boş xana {c.coordinate}")

    def test_qenaet_cem_ve_ui(self) -> None:
        """Qənaət CƏM = 36 504 / 49 079 / 61 654 kVt·s; AZN aşağı/yuxarı = UI hero (mv_esco konservativ/baza ssenarisi)."""
        q = self.res["qenaet"]
        self.assertEqual([round(x) for x in q["qenaet_cem_kwh"]], [36504, 49079, 61654])
        self.assertEqual(self.res["xeberdarliq"], [])
        r = self.res["results"][0]
        sc = {s["key"]: s for s in mv_esco.compute_mv_and_passport(r["bds"], r["model"], r["bundle"], interventions={})["scenarios"]}
        self.assertEqual(round(q["qenaet_cem_azn"][0]), round(sc["konservativ"]["total_azn"]))
        self.assertEqual(round(q["qenaet_cem_azn"][2]), round(sc["baza"]["total_azn"]))

    def test_resmi_fayllar_deqiq_7_sutun(self) -> None:
        """T37: tapintilar_resmi_KhanVision.xlsx (1 vərəq) + .csv (BOM) — dəqiq 7 sütun, sətirlər = Tapıntılar-ın ilk 7 sütunu."""
        import openpyxl
        wb = openpyxl.load_workbook(self.out / teslim.RESMI_XLSX)
        self.assertEqual(wb.sheetnames, ["Tapıntılar"])
        wb.close()
        x = pd.read_excel(self.out / teslim.RESMI_XLSX, sheet_name="Tapıntılar")
        c = pd.read_csv(self.out / teslim.RESMI_CSV, encoding="utf-8-sig")
        self.assertTrue((self.out / teslim.RESMI_CSV).read_bytes().startswith(b"\xef\xbb\xbf"))
        full = pd.read_excel(self.out / teslim.XLSX_NAME, sheet_name="Tapıntılar").iloc[:, :7]
        for df in (x, c):
            self.assertEqual(list(df.columns), teslim.OFFICIAL_COLS)
            self.assertEqual(len(df.columns), 7)
            pd.testing.assert_frame_equal(df.astype(str), full.astype(str), check_dtype=False)
        self.assertEqual(len(x), 7)
        self.assertEqual(int(x["Artıq istehlak, kVt·saat"].sum()), int(full["Artıq istehlak, kVt·saat"].sum()))

    def test_maks_olculen_artiqdan_boyuk_deyil(self) -> None:
        """T21 BUG-5 (P24): maks = max(min(paylanmış israf, max(0, sayğac − baza))); A №1 6.8 / 67.0 → 6.8 / 14.8. kVt·s dəyişmir."""
        tab = pd.read_excel(self.out / teslim.XLSX_NAME, sheet_name="Tapıntılar")
        self.assertEqual(tab["Orta / maks artıq kVt"].iloc[0], "6.8 / 14.8")
        self.assertEqual(int(tab["Artıq istehlak, kVt·saat"].iloc[0]), 20340)
        b = self.res["results"][0]["bundle"]
        meas = np.clip(b.hourly["res"].to_numpy(float), 0.0, None)
        for f, cell in zip(b.findings, tab["Orta / maks artıq kVt"]):
            orta, maks = (float(x) for x in cell.split(" / "))
            self.assertLessEqual(maks, max(orta, float(meas[teslim.twin.finding_mask(b.hourly, f)].max())) + 0.05)
        met = pd.read_excel(self.out / teslim.XLSX_NAME, sheet_name="Metod")
        self.assertTrue(met.astype(str).apply(lambda c: c.str.contains("sayğac_saat − baza_saat")).any().any())

    def test_alternativ_tip_A_da_yoxdur(self) -> None:
        """T22-5: A-da tip və əminlik mühərrikinkidir (alternativ qeydi yoxdur)."""
        tab = pd.read_excel(self.out / teslim.XLSX_NAME, sheet_name="Tapıntılar")
        b = self.res["results"][0]["bundle"]
        self.assertEqual(list(tab["Əminlik"]), [f.confidence for f in b.findings])
        self.assertFalse(tab["İzah"].str.contains("alternativ").any())

    def test_qoruyucu_qenaet_bos(self) -> None:
        """Tapıntı > 0, ssenari yoxdur → çökmə yox, xəbərdarlıq qaytarılır."""
        res = dict(self.res["results"][0])
        res["mv_data"] = {"episode_breakdown": []}
        rows, cut = teslim.combine(teslim.finding_rows(res, {"items": {}}), 1)
        info = teslim.write_xlsx(self.tmp / "qoruyucu.xlsx", rows, [res], cut, self.res["report"])
        self.assertTrue(info["xeberdarliq"] and "Qənaət CƏM" in info["xeberdarliq"][0])

    def test_dataset_keyfiyyeti_teqvim_melumat(self) -> None:
        import openpyxl
        ws = openpyxl.load_workbook(self.out / teslim.XLSX_NAME, read_only=True)["Dataset keyfiyyəti"]
        rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[1] == "İş günü ↔ rəsmi təqvim"]
        self.assertEqual(len(rows), 7)  # xülasə + 6 gün
        self.assertTrue(all(r[2] == precheck.INFO for r in rows))
        txt = " ".join(r[3] for r in rows)
        for d in ("10.03.2025", "27.03.2025", "28.03.2025", "01.04.2025", "21.06.2025", "27.06.2025"):
            self.assertIn(d, txt)
        self.assertEqual(self.res["report"]["status"], precheck.OK)

    def test_kime_ilk_addim_kataloqdan(self) -> None:
        kat = komanda.read_katalog(ROOT / "data")
        tab = pd.read_csv(self.out / teslim.CSV_NAME, encoding="utf-8-sig")
        r = tab.iloc[0]
        e = kat["items"]["WEEKEND"]
        self.assertEqual(r["Kimə"], e["kime"])
        self.assertEqual(r["İlk addım"], e["ne_etmeli"][0])
        self.assertTrue((tab["Analitik qeyd"] == teslim.DASH).all())

    def test_run_log(self) -> None:
        log = (self.out / "run_log.txt").read_text(encoding="utf-8")
        for k in ("git_commit:", "versiya:", "muddet_san:", "python: 3.", "dataset_sha1:"):
            self.assertIn(k, log)


class TestCombine(unittest.TestCase):
    @staticmethod
    def _row(i: int, conf: str, kwh: float, bina: str = "X") -> dict:
        return {"№": i, "Bina": bina, "Tip": "Dövri yük", "Əminlik": conf, "_kwh": kwh}

    def test_25den_cox_etibarliliga_gore(self) -> None:
        rows = [self._row(i, ["aşağı", "orta", "yüksək"][i % 3], 1000 - i) for i in range(30)]
        out, cut = teslim.combine(rows, 2)
        self.assertEqual(len(out), 25)
        self.assertEqual(cut["kesildi"], 5)
        self.assertEqual([r["Əminlik"] for r in out[:10]], ["yüksək"] * 10)
        self.assertEqual(sum(r["Əminlik"] == "aşağı" for r in out), 5)
        self.assertTrue(cut["qayda"] and cut["hedd_kwh"])
        self.assertEqual(out[0]["Sıra"], 1)

    def test_25_ve_az_sira_deyismir(self) -> None:
        rows = [self._row(i, "orta" if i % 2 else "yüksək", 10 * i) for i in range(7)]
        out, cut = teslim.combine(rows, 1)
        self.assertEqual([r["№"] for r in out], list(range(7)))
        self.assertEqual(cut["kesildi"], 0)
        self.assertNotIn("Sıra", out[0])

    def test_anomaliya_yoxdur_setri(self) -> None:
        class B:
            findings: list = []
            verdict = "Əhəmiyyətli enerji israfı aşkarlanmadı"
        rows = teslim.finding_rows({"bundle": B(), "spec": {"ad": "Təmiz bina"}}, {"items": {}})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Tip"], teslim.NO_ANOMALY)
        self.assertTrue(all(v not in (None, "") for k, v in rows[0].items() if not k.startswith("_")))
        out, cut = teslim.combine(rows, 1)
        self.assertEqual(len(out), 1)


class TestTelegramKatalog(unittest.TestCase):
    def test_mesaj_kataloqdan_ve_vergul_qalir(self) -> None:
        kat = komanda.read_katalog(ROOT / "data")
        os_ = komanda.owner_and_steps("HEATER", "köhnə məsul", ["köhnə addım"], ROOT / "data", kat=kat)
        self.assertEqual(os_["source"], "komanda faylı")
        msg = telegram_gateway.incident_message("A binası", 2, "2025-01-21 → 2025-01-31", "iş saatları", 5355.4, "Qızdırıcılar",
                                                os_["kime"], os_["ne_etmeli"])
        self.assertIn(f"Məsul: {kat['items']['HEATER']['kime']}", msg)
        self.assertIn(f"İlk addım: {kat['items']['HEATER']['ne_etmeli'][0]}", msg)
        self.assertIn("5 355 kVt·saat", msg)
        self.assertIn(",", kat["items"]["HEATER"]["ne_etmeli"][0])  # vergüllər artıq silinmir

    def test_kataloq_yoxdursa_tapintinin_oz_deyeri(self) -> None:
        os_ = komanda.owner_and_steps("HEATER", "Baş energetik", ["Yoxla"], ROOT / "data", kat={"items": {}})
        self.assertEqual((os_["kime"], os_["ne_etmeli"], os_["source"]), ("Baş energetik", ["Yoxla"], "Voltİz kataloqu"))


class TestPaketSkan(unittest.TestCase):
    def test_token_ve_qadagan_fayl_tapilir(self) -> None:
        paket = _load_paket()
        fake = ("7" * 10 + ":" + "Q" * 35).encode()  # token formalı sətir koda yazılmır (test_07), işləmə vaxtı qurulur
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            z = Path(td) / "p.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("voltiz/ok.py", "print('salam')\n")
                zf.writestr("voltiz/conf.py", b"T = '" + fake + b"'\n")
                zf.writestr("voltiz/.env", "X=1\n")
                zf.writestr("voltiz/data/voltiz.db", "x")
            found, files = paket.scan(z)
        self.assertEqual(len(files), 4)
        self.assertTrue(any("Telegram" in f and "conf.py" in f for f in found))
        self.assertTrue(any(".env" in f for f in found))
        self.assertTrue(any("voltiz.db" in f for f in found))
        self.assertFalse(any("ok.py" in f for f in found))


class TestPaketTerkibi(unittest.TestCase):
    """T29: tərtibatçı/AI agent iş qeydləri paketə düşmür; README.md və README_TESLIM.md qalır."""

    def test_dev_fayllari_yoxdur(self) -> None:
        import subprocess
        if not subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip():
            self.skipTest("git repozitoriyası yoxdur")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            z = Path(td) / "p.zip"
            cp = subprocess.run([sys.executable, str(ROOT / "scripts" / "paket.py"), "--out", str(z)], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            with zipfile.ZipFile(z) as zf:
                names = {n[len("voltiz/"):] for n in zf.namelist()}
        for x in ("CLAUDE.md", "docs/HESABAT.md", "docs/VEZIYYET.md", "docs/KONTEKST.md", "docs/NOVBETI_TAPSIRIQLAR.md",
                  "GIT_BAGLA.bat", "VSCode_AC.bat"):
            self.assertNotIn(x, names)
        self.assertFalse(any(n.startswith((".claude/", ".vscode/")) for n in names))
        for x in ("README.md", "README_TESLIM.md", "VERSION", "server.py", "cli.py", "docs/BINA_JSON.md", "docs/KOMANDA_FAYLLARI.md"):
            self.assertIn(x, names)


class TestVersiyaZip(unittest.TestCase):
    """T23: paket.py zip-ə VERSION yazır; .git olmayan (zip-dən açılmış) nüsxədə TESLIM-in run_log-unda commit hash var."""

    def test_zipden_qurulan_nusxede_hash(self) -> None:
        import subprocess
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if not head:
            self.skipTest("git repozitoriyası yoxdur")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td = Path(td)
            z = td / "p.zip"
            cp = subprocess.run([sys.executable, str(ROOT / "scripts" / "paket.py"), "--out", str(z)], cwd=ROOT,
                                capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(cp.returncode, 0, cp.stderr)
            with zipfile.ZipFile(z) as zf:
                ver = zf.read("voltiz/VERSION").decode("utf-8")
                zf.extractall(td / "x")
            self.assertIn(f"commit: {head}", ver)
            self.assertRegex(ver, r"tarix: \d{4}-\d\d-\d\dT")
            copy = td / "x" / "voltiz"
            self.assertFalse((copy / ".git").exists())
            # nüsxə heç bir git repozitoriyasının içində deyil (temp qovluq) → mənbə yalnız VERSION
            cp = subprocess.run([sys.executable, str(copy / "scripts" / "teslim.py"), str(copy / "data" / A.name),
                                 "--out", str(td / "out"), "--stamp", "t"], cwd=copy, capture_output=True, text=True,
                                encoding="utf-8", timeout=300)
            self.assertEqual(cp.returncode, 0, cp.stderr[-2000:])
            log = (td / "out" / "t" / "run_log.txt").read_text(encoding="utf-8")
        line = next(x for x in log.splitlines() if x.startswith("git_commit:"))
        self.assertIn(head, line)
        self.assertIn("VERSION faylından", line)

    def test_version_info_fayldan(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            p = Path(td) / "VERSION"
            p.write_text("commit: abc123\ntarix: 2026-12-09T10:00:00+04:00\nversiya: x-1\nbranch: b\n", encoding="utf-8")
            with mock.patch.object(teslim, "VERSION_FILE", p), mock.patch.object(teslim, "_git", return_value=""):
                v = teslim.version_info()
            self.assertTrue(v["git_commit"].startswith("abc123 (VERSION faylından"))
            self.assertEqual((v["versiya"], v["branch"]), ("x-1", "b"))
            with mock.patch.object(teslim, "VERSION_FILE", Path(td) / "yox"), mock.patch.object(teslim, "_git", return_value=""):
                self.assertTrue(teslim.version_info()["git_commit"].startswith("?"))


if __name__ == "__main__":
    unittest.main()


class TestFormat(unittest.TestCase):
    def test_forma_xeritesi(self) -> None:
        self.assertEqual(teslim.forma("WEEKEND"), "sabit plato (qeyri-iş günləri)")
        self.assertEqual(teslim.forma("YENI_KOD"), "qeyri-müntəzəm")
        self.assertEqual(teslim.forma(None), "qeyri-müntəzəm")
        self.assertTrue(set(forensics.FAULT_CATALOG) <= set(teslim.FORMA))

    def test_saat_araligi(self) -> None:
        self.assertEqual(teslim.saat_araligi([23, 0, 1, 2, 3, 4]), "23:00–05:00")
        self.assertEqual(teslim.saat_araligi(range(24)), "00:00–24:00")
        self.assertEqual(teslim.saat_araligi([8, 9, 10, 18, 19]), "08:00–11:00, 18:00–20:00")
        self.assertEqual(teslim.saat_araligi([22, 23]), "22:00–24:00")

    def test_gunun_hissesi_saatlardan(self) -> None:
        class F:
            def __init__(self, h, wd, nw):
                self.hours_list, self.wd_in, self.nw_in = h, wd, nw
        self.assertEqual(teslim.gunun_hissesi(F(list(range(24)), False, True)), "qeyri-iş günü")
        self.assertEqual(teslim.gunun_hissesi(F([23, 0, 1, 2, 3, 4], True, False)), "gecə")
        self.assertEqual(teslim.gunun_hissesi(F(list(range(8, 18)), True, False)), "iş saatları")
        self.assertEqual(teslim.gunun_hissesi(F(list(range(24)), True, True)), "bütün gün")
