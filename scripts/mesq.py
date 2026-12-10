#!/usr/bin/env python3
"""T19-f: təhvil məşqi — 3 görünməmiş dataset (gizli cavablarla), hər biri TESLIM.bat + tustu_testi.py sonadək.

    .venv\\Scripts\\python scripts/mesq.py                 # 3 dataset
    .venv\\Scripts\\python scripts/mesq.py --only 2        # yalnız 2-ci
    .venv\\Scripts\\python scripts/mesq.py --skip-tustu    # tüstü testi olmadan (sürətli)

Datasetlər (kor test generatoru — scripts/kor_test.py, EnerjiGöz metodikası; həqiqət ayrıca yazılır, boru kəməri görmür):
  1) mesq1_basqa_il.xlsx — A-nın strukturu (metadata, başlıq 10-cu sətirdə), tarixlər +364 gün (həftə günü saxlanır → 2026)
  2) mesq2_sutunlar.csv  — sütun adları ingiliscə/qarışıq, ardıcıllıq dəyişik («İş saatı» «İş günü»ndən əvvəl), sərfiyyat Vt·s-də,
                           əlavə «Reaktiv enerji (kVAr·saat)» sütunu (səhv seçilməməlidir), ";" ayırıcı + onluq vergül
  3) mesq3_iki_bina.xlsx — 1-ci vərəq: 2 həftəlik boşluq + 48 dublikat saat; 2-ci vərəq: əlavə bina (0.55× miqyas)
Qiymətləndirmə: kor_test.score (rəsmi qaydalar: dövr kəsişir, ≤2× uzun, günün hissəsi düz; kVt·s ±30%).
Nəticə: exports/mesq/<n>/ + exports/mesq/xulase.md. Orijinal data/ fayllarına toxunulmur.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import final_mesq  # noqa: E402  (make_building: 3–6 nasazlıq, münsiflərin 4 tipi)
import kor_test  # noqa: E402

from voltiz import teslim  # noqa: E402

OUT = ROOT / "exports" / "mesq"
SHIFT = pd.Timedelta(days=364)
SEEDS = {1: 9201, 2: 9202, 3: 9203, "3b": 9204}
LABEL_TO_CODE = {v: k for k, v in teslim.CODE_LABEL.items()}


def _meta_rows(name: str, area: float, period: str) -> list[list]:
    rows = [["HAKATON ÜÇÜN ENERJİ İSTEHLAKI DATASETİ (MƏŞQ)"], ["Obyektin adı:", f"{name} — inzibati bina (məşq)", None, None, "Obyektin təyinatı:", "İnzibati bina"],
            ["Obyektin sahəsi (m²):", area, None, None, "İşçi sayı:", "1600 (ştat)"],
            ["İş günləri:", "Bazar ertəsi – cümə"], ["Məlumatların əhatə etdiyi dövr:", period], ["Əsas sistemlər:", "çiller/VRF, qazanxana, AHU"],
            ['Qeyd: "Saat" sütunu saatlıq intervalın başlanğıcıdır.'], [], ["ENERJİ İSTEHLAKI MƏLUMATLARI"]]
    return [r + [None] * (6 - len(r)) for r in rows]


def _a_table(df: pd.DataFrame) -> pd.DataFrame:
    ts = pd.to_datetime(df["ts"])
    work_day = np.where(df["work"].to_numpy(bool), "İş günü", "Qeyri-iş günü")
    work_hour = np.where(df["work"].to_numpy(bool) & ts.dt.hour.between(8, 17).to_numpy(), "İş saatı", "Qeyri-iş saatı")
    return pd.DataFrame({"Tarix": ts.dt.strftime("%Y-%m-%d"), "Saat": ts.dt.strftime("%H:00"),
                         "Elektrik enerjisi sərfiyyatı (kVt·saat)": np.round(df["kwh"].to_numpy(float), 2),
                         "İş / qeyri-iş günü": work_day, "İş / qeyri-iş saatı": work_hour,
                         "Xarici temperatur (°C)": np.round(df["temp"].to_numpy(float), 1),
                         "İşçi / istifadəçi sayı (mövcuddursa)": df["occ"].round().astype(int).to_numpy(), "Qeyd (mövcuddursa)": None})


def _write_a_xlsx(path: Path, sheets: list[tuple[str, str, float, pd.DataFrame]]) -> None:
    with pd.ExcelWriter(path) as xw:
        for sheet, name, area, df in sheets:
            tab = _a_table(df)
            period = f"{tab['Tarix'].iloc[0]} / {tab['Tarix'].iloc[-1]}"
            pd.DataFrame(_meta_rows(name, area, period)).to_excel(xw, sheet_name=sheet, header=False, index=False)
            tab.to_excel(xw, sheet_name=sheet, startrow=9, index=False)


def _shift(df: pd.DataFrame, truth: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = df.copy()
    df["ts"] = pd.to_datetime(df["ts"]) + SHIFT
    df["date"] = pd.to_datetime(df["date"]) + SHIFT
    t = truth.copy()
    t["start"], t["end"] = t["start"] + SHIFT, t["end"] + SHIFT
    return df, t


def build(n: int, d: Path) -> tuple[Path, dict[str, pd.DataFrame], str]:
    """Dataset faylı + bina adı → həqiqət."""
    if n == 1:
        df, truth = _shift(*final_mesq.make_building(SEEDS[1]))
        p = d / "mesq1_basqa_il.xlsx"
        _write_a_xlsx(p, [("Dataset", "M binası", 18600.0, df)])
        return p, {"M binası": truth}, "A strukturu, tarixlər 2025-12-31 – 2026-12-30"
    if n == 2:
        df, truth = final_mesq.make_building(SEEDS[2])
        tab = _a_table(df)
        out = pd.DataFrame({
            "Outdoor temp, °C": tab["Xarici temperatur (°C)"],
            "DATE": pd.to_datetime(tab["Tarix"]).dt.strftime("%d.%m.%Y"),
            "Hour": tab["Saat"],
            "İş / qeyri-iş saatı": tab["İş / qeyri-iş saatı"],
            "Reaktiv enerji (kVAr·saat)": np.round(tab["Elektrik enerjisi sərfiyyatı (kVt·saat)"] * 0.31, 2),
            "Day type": tab["İş / qeyri-iş günü"].map({"İş günü": "Workday", "Qeyri-iş günü": "Non-workday"}),
            "People": tab["İşçi / istifadəçi sayı (mövcuddursa)"],
            "Aktiv enerji sərfiyyatı (Vt·saat)": np.round(tab["Elektrik enerjisi sərfiyyatı (kVt·saat)"] * 1000.0, 0),
        })
        p = d / "mesq2_sutunlar.csv"
        out.to_csv(p, index=False, sep=";", decimal=",", encoding="utf-8")
        return p, {p.stem: truth}, "sütunlar ingiliscə/qarışıq və dəyişik ardıcıllıqda, sərfiyyat Vt·s, reaktiv sütun, ';' + onluq vergül"
    # 3: boşluq + dublikat + əlavə bina
    rng = np.random.default_rng(SEEDS[3])
    df, truth = final_mesq.make_building(SEEDS[3])
    dates = pd.Series(sorted(pd.to_datetime(df["date"]).unique()))
    for _ in range(500):  # 14 günlük boşluq — həqiqi nasazlıqlardan ≥3 gün aralı
        s = dates.iloc[int(rng.integers(20, len(dates) - 34))]
        e = s + pd.Timedelta(days=13)
        if all(e < a - pd.Timedelta(days=3) or s > b + pd.Timedelta(days=3) for a, b in zip(truth["start"], truth["end"])):
            break
    gap = pd.to_datetime(df["date"]).between(s, e)
    df_g = df[~gap.to_numpy()].reset_index(drop=True)
    dup_idx = np.sort(rng.choice(len(df_g), size=48, replace=False))
    df_g = pd.concat([df_g, df_g.iloc[dup_idx]]).sort_values("ts", kind="stable").reset_index(drop=True)
    df_b, truth_b = final_mesq.make_building(SEEDS["3b"])
    k = 0.55
    df_b = df_b.assign(kwh=df_b["kwh"] * k, occ=(df_b["occ"] * k).round())
    truth_b = truth_b.assign(kwh=truth_b["kwh"] * k)
    p = d / "mesq3_iki_bina.xlsx"
    _write_a_xlsx(p, [("Bina X", "X binası", 18600.0, df_g), ("Bina Y", "Y binası", 10200.0, df_b)])
    return p, {"X binası": truth, "Y binası": truth_b}, f"X: boşluq {s:%d.%m}–{e:%d.%m} (14 gün) + 48 dublikat saat; Y: əlavə bina (0.55×)"


def _run(cmd: list[str], log: Path, env: dict[str, str] | None = None) -> tuple[int, float, str]:
    t = time.perf_counter()
    cp = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    secs = time.perf_counter() - t
    log.write_text(cp.stdout + "\n--- stderr ---\n" + cp.stderr, encoding="utf-8")
    return cp.returncode, secs, cp.stdout + cp.stderr


def score(teslim_dir: Path, truths: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, list[dict]]:
    tab = pd.read_csv(teslim_dir / teslim.CSV_NAME, encoding="utf-8-sig")
    kor_test.ENGINE = "enerjigoz"
    per, allsc = [], []
    for name, truth in truths.items():
        t = tab[(tab["Bina"] == name) & (tab["Tip"] != teslim.NO_ANOMALY)]
        h = teslim.HEADER  # T36: fayldakı başlıqlar (texniki tapşırıq §4)
        rows = pd.DataFrame({"start": pd.to_datetime(t[h["Başlanğıc"]]), "end": pd.to_datetime(t[h["Son"]]), "part": t["Günün hissəsi"].astype(str),
                             "kwh": t[h["Artıq kVt·s"]].astype(float), "code": t["Tip"].map(LABEL_TO_CODE).fillna("")}).reset_index(drop=True)
        sc, fp = kor_test.score(rows, truth)
        sc.insert(0, "bina", name)
        allsc.append(sc)
        per.append({"bina": name, "heqiqi": len(truth), "setir": len(rows), "tapildi": int(sc["found"].sum()),
                    "kwh_30": int(sc["kwh_ok"].sum()), "yanlis": int(fp)})
    return pd.concat(allsc, ignore_index=True), per


def run_one(n: int, port: int, skip_tustu: bool) -> dict:
    d = OUT / str(n)
    d.mkdir(parents=True, exist_ok=True)
    path, truths, desc = build(n, d)
    pd.concat([t.assign(bina=b) for b, t in truths.items()]).to_csv(d / "heqiqet_GIZLI.csv", index=False, encoding="utf-8-sig")
    env = dict(os.environ, VOLTIZ_NOPAUSE="1", PYTHONIOENCODING="utf-8")
    stamp = f"mesq{n}_{time.strftime('%H%M%S')}"
    rc, t_teslim, out = _run(["cmd", "/c", str(ROOT / "TESLIM.bat"), str(path), "--stamp", stamp], d / "teslim_cixis.txt", env)
    tdir = ROOT / "teslim" / stamp
    res = {"n": n, "dataset": path.name, "tesvir": desc, "teslim_rc": rc, "teslim_san": round(t_teslim, 1), "teslim_dir": str(tdir)}
    if rc != 0 or not (tdir / teslim.CSV_NAME).exists():
        res.update(ok=False, xeta=out[-600:])
        return res
    sc, per = score(tdir, truths)
    sc.to_csv(d / "muqayise.csv", index=False, encoding="utf-8-sig")
    res.update(per=per, heqiqi=sum(p["heqiqi"] for p in per), tapildi=sum(p["tapildi"] for p in per),
               kwh_30=sum(p["kwh_30"] for p in per), yanlis=sum(p["yanlis"] for p in per))
    res["status"] = json.loads((tdir / "dataset_yoxlama.json").read_text(encoding="utf-8")).get("status")
    if not skip_tustu:
        rc2, t_tustu, out2 = _run([sys.executable, str(ROOT / "scripts" / "tustu_testi.py"), str(path), "--teslim", str(tdir), "--port", str(port),
                                   "--dir", str(d / "tustu")], d / "tustu_cixis.txt")
        j = json.loads((d / "tustu" / "tustu_netice.json").read_text(encoding="utf-8")) if (d / "tustu" / "tustu_netice.json").exists() else {}
        res.update(tustu_rc=rc2, tustu_san=round(t_tustu, 1), tustu_yoxlama=len(j.get("results", [])), tustu_xeta=j.get("bad"))
    res["ok"] = rc == 0 and (skip_tustu or res.get("tustu_rc") == 0)
    print(f"\n── {n}) {path.name}: {desc}")
    print(sc[["bina", "kind", "part", "start", "end", "true_kwh", "found", "kwh", "kwh_ok", "code"]].to_string(index=False))
    print(f"TESLIM {res['teslim_san']} san · tapıldı {res['tapildi']}/{res['heqiqi']} · ±30% {res['kwh_30']} · yanlış sətir {res['yanlis']}"
          + ("" if skip_tustu else f" · tüstü {res.get('tustu_yoxlama')} yoxlama, xəta {res.get('tustu_xeta')} ({res.get('tustu_san')} san)"))
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="T19-f təhvil məşqi")
    ap.add_argument("--only", type=int, nargs="*", default=[1, 2, 3])
    ap.add_argument("--port", type=int, default=8097)
    ap.add_argument("--skip-tustu", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = [run_one(n, a.port, a.skip_tustu) for n in a.only]
    md = ["# T19 məşqi — xülasə", "", "| # | Dataset | Ön yoxlama | Tapıldı | ±30% kVt·s | Yanlış sətir | TESLIM, san | Tüstü (yoxlama / xəta / san) | Nəticə |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in out:
        pct = f"{r.get('tapildi', 0)}/{r.get('heqiqi', 0)} ({100 * r.get('tapildi', 0) / max(r.get('heqiqi', 0), 1):.0f}%)"
        tu = "—" if a.skip_tustu else f"{r.get('tustu_yoxlama')} / {r.get('tustu_xeta')} / {r.get('tustu_san')}"
        md.append(f"| {r['n']} | {r['dataset']} | {r.get('status', '—')} | {pct} | {r.get('kwh_30', '—')} | {r.get('yanlis', '—')} | {r['teslim_san']} | {tu} | {'✓' if r.get('ok') else '✗ ' + str(r.get('xeta', ''))[:80]} |")
    (OUT / "xulase.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (OUT / "xulase.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("\n" + "\n".join(md))
    return 0 if all(r.get("ok") for r in out) else 1


if __name__ == "__main__":
    sys.exit(main())
