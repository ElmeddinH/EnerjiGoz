#!/usr/bin/env python3
"""T15-1: Final məşqi — görünməmiş bir bina üzərində 11 dekabr axınının tam təkrarı (alət, funksiya deyil).

Hər seed üçün:
  1) kor test generatoru (`scripts/kor_test.py`, EnerjiGöz metodikası) ilə yeni bina: A-nın baza modeli + real
     gün qalıqlarının bootstrap-ı, üzərinə münsiflərin 4 tipindən (gecə kondisioneri, periodik boyler, izahsız artım,
     freon sızması) 3–6 nasazlıq yerləşdirilir; həqiqət ayrıca yazılır (mühərrik görmür);
  2) bina rəsmi dataset formatında CSV kimi yazılır (A-nın sütunları, yalnız sərfiyyat dəyişir);
  3) keşsiz (`VOLTIZ_MODEL_CACHE=0`) `cli.py` tam işlədilir — münsiflərin görəcəyi əmr;
  4) `Tapintilar_cedveli.csv` həqiqətlə rəsmi qaydalarla müqayisə olunur (kor_test.score: dövr kəsişir, ≤2× uzun,
     günün hissəsi düz; kVt·saat ±30%; heç bir həqiqi nasazlıqla kəsişməyən sətir — yanlış).

    .venv\\Scripts\\python scripts/final_mesq.py                 # 3 seed (9101 9102 9103)
    .venv\\Scripts\\python scripts/final_mesq.py --seeds 9104     # bir seed
Nəticə: exports/final_mesq/seed_<N>/ (bina CSV, həqiqət, cli çıxışı, müqayisə) + exports/final_mesq/xulase.csv + ekranda cədvəl.
Yeni paket yoxdur; orijinal data/ fayllarına toxunulmur.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import kor_test  # noqa: E402  (eyni generator və qiymətləndirmə)

OUT = ROOT / "exports" / "final_mesq"
SRC = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
COLS = ["Tarix", "Saat", "Elektrik enerjisi sərfiyyatı (kVt·saat)", "İş / qeyri-iş günü", "İş / qeyri-iş saatı",
        "Xarici temperatur (°C)", "İşçi / istifadəçi sayı (mövcuddursa)"]
DEFAULT_SEEDS = [9101, 9102, 9103]  # kor testdə istifadə olunmayıb (orada 1000–1069, 5000+)


def make_building(seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Görünməmiş bina: 3–6 nasazlıq, yalnız münsiflərin 4 tipi (kor_test.inject ilə)."""
    rng = np.random.default_rng(seed)
    df = kor_test.clean_building(seed)
    n = int(rng.integers(3, 7))
    taken, truth, tries = [], [], 0
    while len(truth) < n and tries < 40:
        tries += 1
        t = kor_test.inject(df, rng.choice(kor_test.JUDGE_KINDS), rng, taken, 26.4, 22.5)
        if t:
            truth.append(t)
    return df, pd.DataFrame(truth, columns=["kind", "start", "end", "part", "kwh"])


def write_csv(df: pd.DataFrame, path: Path) -> None:
    """Rəsmi dataset formatı: A-nın başlıqları və iş günü/saatı, temperatur, insan sayı; sərfiyyat — yeni bina."""
    src = pd.read_excel(SRC, header=9)[COLS].copy()
    src["Tarix"] = pd.to_datetime(src["Tarix"])
    ts = src["Tarix"].dt.normalize() + pd.to_timedelta(src["Saat"].astype(str).str.slice(0, 2).astype(int), unit="h")
    kwh = pd.Series(df["kwh"].to_numpy(float), index=pd.DatetimeIndex(df["ts"]))
    if not ts.isin(kwh.index).all():
        raise RuntimeError("Generatorun saatları rəsmi dataset saatları ilə üst-üstə düşmür")
    src[COLS[2]] = np.round(kwh.reindex(ts).to_numpy(), 2)
    src["Tarix"] = src["Tarix"].dt.strftime("%Y-%m-%d")
    src["Saat"] = src["Saat"].astype(str).str.slice(0, 5)
    src.to_csv(path, index=False, encoding="utf-8-sig")


def read_official(path: Path) -> pd.DataFrame:
    t = pd.read_csv(path, encoding="utf-8-sig")
    return pd.DataFrame({
        "start": pd.to_datetime(t["Başlanğıc tarixi"]), "end": pd.to_datetime(t["Son tarix"]),
        "part": t["Günün hissəsi"].astype(str), "kwh": t["Artıq istehlak, kVt·saat"].astype(float),
        "code": t["Ehtimal olunan səbəb"].astype(str),
    })


def run_seed(seed: int) -> dict:
    d = OUT / f"seed_{seed}"
    d.mkdir(parents=True, exist_ok=True)
    stages: dict[str, float] = {}

    t = time.perf_counter()
    df, truth = make_building(seed)
    stages["bina_qurulur"] = time.perf_counter() - t

    t = time.perf_counter()
    csv_path = d / f"gorunmemis_bina_{seed}.csv"
    write_csv(df, csv_path)
    truth.assign(start=truth["start"].dt.date, end=truth["end"].dt.date).to_csv(d / "heqiqet.csv", index=False, encoding="utf-8-sig")
    stages["csv_yazilir"] = time.perf_counter() - t

    t = time.perf_counter()
    env = dict(os.environ, VOLTIZ_MODEL_CACHE="0", PYTHONIOENCODING="utf-8")
    env.pop("VOLTIZ_ENGINE", None)  # defolt mühərrik — münsiflərin görəcəyi
    cp = subprocess.run([sys.executable, str(ROOT / "cli.py"), str(csv_path), "--out", str(d / "cli"),
                         "--building", f"Görünməmiş bina {seed}"],
                        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    stages["cli_py"] = time.perf_counter() - t
    (d / "cli_cixis.txt").write_text(cp.stdout + ("\n--- stderr ---\n" + cp.stderr if cp.stderr.strip() else ""), encoding="utf-8")
    if cp.returncode != 0:
        raise RuntimeError(f"cli.py xəta ilə bitdi (seed {seed}, kod {cp.returncode}): {cp.stderr.strip()[-400:]}")
    for line in cp.stdout.splitlines():  # cli.py-nin öz mərhələ vaxtları
        if line.startswith("Mərhələ vaxtları:"):
            for part in line.split(":", 1)[1].split("·"):
                k, v = part.strip().rsplit(" ", 2)[0], part.strip().rsplit(" ", 2)[1]
                stages[f"cli: {k}"] = float(v)

    t = time.perf_counter()
    kor_test.ENGINE = "enerjigoz"  # təsnifat cədvəli (CLASS_OK_EG); qiymətləndirmə qaydaları mühərrikdən asılı deyil
    rows = read_official(d / "cli" / "Tapintilar_cedveli.csv")
    sc, fp = kor_test.score(rows, truth)
    sc.to_csv(d / "muqayise.csv", index=False, encoding="utf-8-sig")
    stages["muqayise"] = time.perf_counter() - t

    res = {
        "seed": seed, "heqiqi": len(truth), "setir": len(rows),
        "tapildi": int(sc["found"].sum()) if len(sc) else 0,
        "kwh_30": int(sc["kwh_ok"].sum()) if len(sc) else 0,
        "yanlis_setir": int(fp),
        "heqiqi_kvts": round(float(truth["kwh"].sum())),
        "tapilan_kvts": round(float(rows["kwh"].sum())),
        **{f"vaxt_{k}": round(v, 1) for k, v in stages.items()},
    }
    print(f"\n── seed {seed}: {len(truth)} nasazlıq yerləşdirildi, rəsmi cədvəldə {len(rows)} sətir ──")
    print(sc[["kind", "part", "start", "end", "true_kwh", "found", "kwh", "kwh_ok", "code"]].to_string(index=False))
    print("Mərhələlər: " + " · ".join(f"{k} {v:.1f} san" for k, v in stages.items()))
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description="T15-1 final məşqi: görünməmiş bina → cli.py → rəsmi cədvəl ↔ həqiqət")
    ap.add_argument("--seeds", type=int, nargs="+", default=DEFAULT_SEEDS)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = [run_seed(s) for s in a.seeds]
    tab = pd.DataFrame(out)
    tab.to_csv(OUT / "xulase.csv", index=False, encoding="utf-8-sig")
    n_true = int(tab["heqiqi"].sum())
    print("\n" + "=" * 92)
    print(tab[["seed", "heqiqi", "setir", "tapildi", "kwh_30", "yanlis_setir", "vaxt_cli_py"]].to_string(index=False))
    print(f"CƏMİ: tapıldı {tab['tapildi'].sum()}/{n_true} ({100 * tab['tapildi'].sum() / max(n_true, 1):.0f}%), "
          f"±30% {tab['kwh_30'].sum()}/{n_true} ({100 * tab['kwh_30'].sum() / max(n_true, 1):.0f}%), "
          f"yanlış sətir {tab['yanlis_setir'].sum()} ({tab['yanlis_setir'].mean():.2f}/bina), "
          f"cli.py maks {tab['vaxt_cli_py'].max():.1f} san")
    print(f"Nəticə: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
