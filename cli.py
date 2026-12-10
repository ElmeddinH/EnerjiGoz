#!/usr/bin/env python3
"""Voltİz Enterprise CLI — Canlı Hakaton Dataset İxracı (<=25 sətir rəsmi Excel + M&V Hesabatı)."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from voltiz import baseline, deyer_yoxla, exporter, forensics, ingest, mv_esco  # noqa: E402


def _mensubiyyet(n: int) -> str:
    """Rəqəmdən sonra III şəxs mənsubiyyət şəkilçisi (0-ı, 1-i, 2-si, 3-ü, 6-sı, 10-u, 40-ı, 100-ü …)."""
    n = abs(int(n))
    if n == 0:
        return "ı"
    if n % 10:
        return {1: "i", 2: "si", 3: "ü", 4: "ü", 5: "i", 6: "sı", 7: "si", 8: "i", 9: "u"}[n % 10]
    if n % 100:
        return {10: "u", 20: "si", 30: "u", 40: "ı", 50: "si", 60: "ı", 70: "i", 80: "i", 90: "ı"}[n % 100]
    return "ü" if n % 1000 else "i"


def _yerlik(n: int) -> str:
    """Rəqəmdən sonra yerlik hal şəkilçisi (5-də, 6-da, 10-da …) — sait ahəngi mənsubiyyət şəkilçisindən."""
    return "da" if set(_mensubiyyet(n)) & {"ı", "u"} else "də"


def main() -> None:
    ap = argparse.ArgumentParser(description="Voltİz Enterprise — Analitik CLI Mühərriki")
    ap.add_argument("dataset", help="Saatlıq sayğac faylı (.xlsx və ya .csv)")
    ap.add_argument("--equipment", default=None, help="Avadanlıqlar üzrə illik istehlak (.xlsx, istəyə bağlı)")
    ap.add_argument("--building", default=None, help="Obyektin adı")
    ap.add_argument("--area", type=float, default=None, help="Sahə (m²)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "exports"), help="Çıxış qovluğu (defolt: layihənin exports\\)")
    ap.add_argument("--tarix-formati", default="auto", choices=ingest.DATE_FORMATS, help="Tarix formatı: auto (defolt, avtomatik aşkarlama) | dmy (GG.AA.İİİİ) | mdy (AA/GG/İİİİ) | iso (İİİİ-AA-GG)")
    deyer_yoxla.add_args(ap)  # T31b: --vahid, --kumulyativ, --temperatur-vahidi, --boslugu-qebul-et
    args = ap.parse_args()
    if args.tarix_formati != "auto":  # T22: ingest bu dəyəri mühitdən oxuyur
        os.environ[ingest.DATE_FORMAT_ENV] = args.tarix_formati
    deyer_yoxla.apply_args(args)

    t0 = time.time()
    try:
        bds = ingest.load_building_dataset(args.dataset, equipment_path=args.equipment, building_name=args.building, area_m2=args.area)
    except (ingest.DatasetError, FileNotFoundError) as exc:
        # T9: aydın Azərbaycanca mesaj, traceback yox
        print(f"XƏTA: {exc}", file=sys.stderr)
        sys.exit(2)
    block = [w for w in bds.data_warnings if w.get("code") in deyer_yoxla.BLOCKING]
    for w in bds.data_warnings:
        if w not in block:
            print(f"XƏBƏRDARLIQ: {w['text']}")
    if block:  # T31b: səssiz yanlış → XƏTA + hazır əmr (TESLIM ön yoxlaması ilə eyni qayda)
        for w in block:
            alt = f" və ya {deyer_yoxla.hazir_emr(args.dataset, w['alt'], cli=True)}" if w.get("alt") else ""
            print(f"XƏTA: {w['text']}.\n  Hazır əmr: {deyer_yoxla.hazir_emr(args.dataset, w['flag'], cli=True)}{alt}", file=sys.stderr)
        sys.exit(2)
    stages = {"oxuma": time.time() - t0}  # T15-1: mərhələ vaxtları (final məşqi üçün)
    t = time.time()
    model = baseline.fit_baseline(bds.df)
    stages["baza_modeli"] = time.time() - t
    t = time.time()
    bundle = forensics.run_forensics(bds, model)
    stages["askarlama"] = time.time() - t
    t = time.time()
    mv_data = mv_esco.compute_mv_and_passport(bds, model, bundle)
    stages["mv"] = time.time() - t
    t = time.time()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    off_xlsx = out_dir / "Tapintilar_cedveli.xlsx"
    off_csv = out_dir / "Tapintilar_cedveli.csv"
    full_xlsx = out_dir / "VoltIz_Analitik_Hesabat.xlsx"

    off_xlsx.write_bytes(exporter.build_official_hackathon_xlsx(bundle))
    bundle.official_dataframe().to_csv(off_csv, index=False, encoding="utf-8-sig")
    full_xlsx.write_bytes(exporter.build_full_enterprise_xlsx(bds, model, bundle, mv_data))
    stages["ixrac"] = time.time() - t

    wh_v = model.validation.get("WH", model.validation["overall"])
    print("=" * 92)
    print(f"Voltİz Enterprise — {bds.building_name} ({bds.area_m2:,.0f} m² | {len(bds.df)} saat)")
    print(f"ASHRAE G14 Baza Model: WH CV(RMSE)={wh_v['cvrmse_pct']:.2f}% | NMBE={wh_v['nmbe_pct']:+.3f}% | R²={model.validation['overall']['r2']:.4f}")
    print(f"Hökm: {bundle.verdict}")
    print("-" * 92)
    for f in bundle.findings:
        print(f"  #{f.no:02d}  {f.start:%Y-%m-%d} → {f.end:%Y-%m-%d}  [{f.part:13s}]  {f.waste_kwh:8,.0f} kVt·s  {f.code:15s}  {f.cause_text}")
    print("-" * 92)
    for sc in mv_data["scenarios"]:
        print(f"  {sc['key']:12s}: {sc['kwh']:9,.0f} kVt·saat/il  |  {sc['total_azn']:8,.0f} AZN/il  |  {sc['co2_tonnes']:5.1f} t CO₂  |  Geri ödəmə: {sc['payback_months']} ay")
    acts = mv_data["acts_summary"]  # T29: confirmed = normallaşdı + təsdiqləndi; «təsdiqləndi» yalnız tədbirlə (verified)
    print(f"IPMVP Seçim C: {acts['measurable']} ölçülə bilən epizoddan {acts['confirmed']}-{_yerlik(acts['confirmed'])} sayğac normala qayıtdı, "
          f"{acts['verified']}-{_mensubiyyet(acts['verified'])} tədbirlə təsdiqləndi.")
    print(f"BES Enerji Pasportu: Cari sinif [{mv_data['passport']['current_grade']}] ({mv_data['passport']['current_eui']} kVt·s/m²) → Optimallaşmış [{mv_data['passport']['optimized_grade']}] ({mv_data['passport']['optimized_eui']} kVt·s/m²)")
    print(f"İxrac tamamlandı ({time.time() - t0:.1f} san): {off_xlsx.resolve()}")
    print("Mərhələ vaxtları: " + " · ".join(f"{k} {v:.1f} san" for k, v in stages.items()))
    print("=" * 92)


if __name__ == "__main__":
    main()
