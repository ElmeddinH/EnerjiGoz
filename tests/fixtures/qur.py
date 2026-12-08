#!/usr/bin/env python3
"""T9: yeni dataset dayanıqlığı üçün A binasının datasından 8 variant (orijinal data/ fayllarına toxunulmur).

  .venv\\Scripts\\python tests/fixtures/qur.py        # tests/fixtures/*.csv|xlsx yaradır (gitignore)

Variantlar (fayl → gözlənilən davranış):
  a_basliq_3.xlsx      başlıq 3-cü sətirdə                     → A ilə eyni nəticə
  a_basliq_10.csv      başlıq 10-cu sətirdə, üstündə metadata   → A ilə eyni nəticə
  b_ingilisce.csv      ingiliscə, BÖYÜK hərf, artıq boşluq      → A ilə eyni nəticə
  c_noqteli_vergul.csv ";" ayırıcı, onluq vergül                → A ilə eyni nəticə
  c_vergul_dirnaq.csv  "," ayırıcı, dırnaq içində onluq vergül  → A ilə eyni nəticə
  d_15deqiqe.csv       15 dəqiqəlik interval (kVt·s / 4)        → saatlığa yığılır + xəbərdarlıq
  e_bosluq_48.csv      48 saatlıq boşluq                        → xəbərdarlıq + davam
  f_insan_yox.csv      insan sayı sütunu yoxdur                 → xəbərdarlıq + davam
  g_isgunu_yox.csv     iş günü sütunu yoxdur                    → təqvim + xəbərdarlıq
  h_temp_yox.csv       temperatur sütunu yoxdur                 → aydın Azərbaycanca xəta, çökmə yox
"""
from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SRC = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"

C_DATE, C_HOUR, C_KWH = "Tarix", "Saat", "Elektrik enerjisi sərfiyyatı (kVt·saat)"
C_DAY, C_HOURTYPE, C_TEMP = "İş / qeyri-iş günü", "İş / qeyri-iş saatı", "Xarici temperatur (°C)"
C_OCC, C_NOTE = "İşçi / istifadəçi sayı (mövcuddursa)", "Qeyd (mövcuddursa)"

GAP_START = pd.Timestamp("2025-03-10 12:00")
GAP_HOURS = 48

FILES = ["a_basliq_3.xlsx", "a_basliq_10.csv", "b_ingilisce.csv", "c_noqteli_vergul.csv", "c_vergul_dirnaq.csv",
         "d_15deqiqe.csv", "e_bosluq_48.csv", "f_insan_yox.csv", "g_isgunu_yox.csv", "h_temp_yox.csv"]


def _base() -> pd.DataFrame:
    df = pd.read_excel(SRC, header=9)
    df = df[[C_DATE, C_HOUR, C_KWH, C_DAY, C_HOURTYPE, C_TEMP, C_OCC]].copy()
    df[C_DATE] = pd.to_datetime(df[C_DATE]).dt.strftime("%Y-%m-%d")
    df[C_HOUR] = df[C_HOUR].astype(str).str.slice(0, 5)
    return df


def build_all(out_dir: Path = HERE) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    df = _base()
    paths: list[Path] = []

    # a) başlıq 3-cü sətirdə (xlsx): 2 başlıq sətri + cədvəl
    p = out_dir / "a_basliq_3.xlsx"
    with pd.ExcelWriter(p) as xw:
        pd.DataFrame([["Test obyekti — başlıq 3-cü sətirdə"], [None]]).to_excel(xw, header=False, index=False)
        df.to_excel(xw, startrow=2, index=False)
    paths.append(p)

    # a) başlıq 10-cu sətirdə (CSV): 9 metadata sətri (fərqli sahə sayı ilə)
    p = out_dir / "a_basliq_10.csv"
    meta = ["HAKATON ÜÇÜN TEST DATASETİ", "Obyektin adı:,Test binası", "Obyektin sahəsi (m²):,18600", "", "Dövr:,2025-01-01,2025-12-31",
            "Məlumat intervalı:,1 saatlıq", "Qeyd:,\"Saat\" intervalın başlanğıcıdır", "", "ENERJİ İSTEHLAKI MƏLUMATLARI"]
    p.write_text("\n".join(meta) + "\n" + df.to_csv(index=False, lineterminator="\n"), encoding="utf-8")
    paths.append(p)

    # b) ingiliscə, böyük hərf, artıq boşluq
    p = out_dir / "b_ingilisce.csv"
    eng = df.rename(columns={C_DATE: "  DATE ", C_HOUR: "HOUR  ", C_KWH: " ELECTRICITY CONSUMPTION (KWH)", C_DAY: "WORKDAY / NON-WORKDAY ",
                             C_HOURTYPE: "WORK HOUR TYPE", C_TEMP: "  OUTDOOR TEMPERATURE (°C)", C_OCC: "OCCUPANTS "})
    work_map = {"İş günü": "WORKDAY", "Qeyri-iş günü": "NON-WORKDAY"}
    eng["WORKDAY / NON-WORKDAY "] = eng["WORKDAY / NON-WORKDAY "].map(lambda v: work_map.get(v, v))
    eng.to_csv(p, index=False, encoding="utf-8")
    paths.append(p)

    # c) ";" ayırıcı + onluq vergül; "," ayırıcı + dırnaq içində onluq vergül
    p = out_dir / "c_noqteli_vergul.csv"
    df.to_csv(p, index=False, sep=";", decimal=",", encoding="utf-8")
    paths.append(p)
    p = out_dir / "c_vergul_dirnaq.csv"
    df.to_csv(p, index=False, sep=",", decimal=",", quoting=csv.QUOTE_ALL, encoding="utf-8")
    paths.append(p)

    # d) 15 dəqiqəlik interval: hər saat 4 sətir, kVt·s / 4 (cəmi saatlıq ilə eyni)
    p = out_dir / "d_15deqiqe.csv"
    q = df.loc[df.index.repeat(4)].copy()
    q["_m"] = [0, 15, 30, 45] * len(df)
    q[C_HOUR] = q[C_HOUR].str.slice(0, 3) + q["_m"].map(lambda m: f"{m:02d}")
    q[C_KWH] = q[C_KWH] / 4.0
    q.drop(columns="_m").to_csv(p, index=False, encoding="utf-8")
    paths.append(p)

    # e) 48 saatlıq boşluq
    p = out_dir / "e_bosluq_48.csv"
    ts = pd.to_datetime(df[C_DATE]) + pd.to_timedelta(df[C_HOUR].str.slice(0, 2).astype(int), unit="h")
    gap = (ts >= GAP_START) & (ts < GAP_START + pd.Timedelta(hours=GAP_HOURS))
    df[~gap].to_csv(p, index=False, encoding="utf-8")
    paths.append(p)

    # f) insan sayı yoxdur · g) iş günü yoxdur (hər iki iş/qeyri-iş sütunu) · h) temperatur yoxdur
    for name, drop in (("f_insan_yox.csv", [C_OCC]), ("g_isgunu_yox.csv", [C_DAY, C_HOURTYPE]), ("h_temp_yox.csv", [C_TEMP])):
        p = out_dir / name
        df.drop(columns=drop).to_csv(p, index=False, encoding="utf-8")
        paths.append(p)
    return paths


if __name__ == "__main__":
    for path in build_all():
        print(f"{path.relative_to(ROOT)} · {path.stat().st_size // 1024} KB")
