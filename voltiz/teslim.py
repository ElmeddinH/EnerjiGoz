"""T19-b: təhvil boru kəməri — yeni dataset → teslim/<tarix_saat>/ (tapıntılar Excel/CSV, metod, keyfiyyət, qısa hesabat, jurnal).

Aşkarlama mühərriki toxunulmur: hər bina üçün `cli.py` ilə eyni zəncir (ingest → baza modeli → `forensics.run_forensics`).
Baza modeli disk keşindən gələ bilər (bit-bit eyni — tests/test_model_cache.py); keş həm də tüstü testini/nümayişi sürətləndirir.

    from voltiz import teslim
    res = teslim.run("yeni.xlsx")      # → res["out_dir"]
"""
from __future__ import annotations

import html
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

from . import baseline, engine as voltiz_engine, forensics, ingest, komanda, precheck
from .config import CO2_KG_PER_KWH, CO2_SOURCE
from .engine_eg import detect as eg_detect
from .engine_eg import findings as eg_findings

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODEL_CACHE_DIR = DATA_DIR / "model_cache"
OUT_ROOT = ROOT / "teslim"
MAX_ROWS = forensics.OFFICIAL_MAX_ROWS
TARIFF = forensics.TARIFF_COMMERCIAL
CONF_RANK = {"yüksək": 0, "orta": 1, "aşağı": 2}
NO_ANOMALY = "anomaliya yoxdur"

# static/app.js → CODE_INFO.label ilə eyni (UI və cədvəl bir ad)
CODE_LABEL = {
    "WEEKEND": "Həftəsonu və bayram günləri rejimi", "HEATER": "Fərdi elektrik qızdırıcıları",
    "SIMUL_HC": "Eyni anda isitmə və soyutma", "CHILLER_DEGRADE": "Çillerin səmərəliliyi düşür",
    "COOL_SETPOINT": "Soyutma həddən aşağı qurulub", "OVERHEAT": "Həddən artıq isitmə",
    "NIGHT_AC": "İş vaxtından sonra kondisioner açıq qalır", "NIGHT_HEAT": "İş vaxtından sonra isitmə açıq qalır",
    "NIGHT_SCHED": "İş vaxtından sonra işıq/AHU sönmür", "CYCLING": "Dövri qoşulan cihaz (boyler/kompressor)",
    "CONSTANT": "Söndürülməyən daimi yük", "EARLY_START": "Sistem səhər çox tez işə düşür",
    "LOW_OCC": "Adam az, sərfiyyat azalmır", "UNEXPLAINED": "İzahsız artım (insan sayı və hava ilə izah olunmur)",
    "SPIKE": "Qısa müddətli sıçrayış",
}
COLS = ["№", "Bina", "Başlanğıc", "Son", "Gün hissəsi", "Növ", "Artıq kVt·s", "AZN", "CO₂ kq", "Etibarlılıq",
        "Sübut", "Kimə", "İlk addım", "Analitik qeyd"]
OFFICIAL_COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]


class TeslimError(RuntimeError):
    """İstifadəçiyə göstərilən aydın Azərbaycanca xəta (dataset ön yoxlamadan keçmədi və s.)."""


def _git(*args: str) -> str:
    try:
        cp = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
        return cp.stdout.strip() if cp.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


# ------------------------------------------------------------------------------------------------ bina təhlili
def analyze_building(inp: Path, sp: dict[str, Any], equipment: str | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    bds = ingest.load_building_dataset(inp, equipment_path=equipment, building_name=sp["ad"],
                                       area_m2=float(sp["sahe_m2"]) if sp.get("sahe_m2") else None)
    t1 = time.perf_counter()
    model, cinfo = baseline.fit_baseline_cached(bds.df, MODEL_CACHE_DIR)
    t2 = time.perf_counter()
    bundle = forensics.run_forensics(bds, model)
    t3 = time.perf_counter()
    return {"spec": sp, "input": inp, "bds": bds, "model": model, "bundle": bundle, "cache": cinfo.get("cache"),
            "seconds": {"oxuma": t1 - t0, "baza_modeli": t2 - t1, "askarlama": t3 - t2}}


def finding_rows(res: dict[str, Any], kat: dict[str, Any]) -> list[dict[str, Any]]:
    b = res["bundle"]
    name = res["spec"]["ad"]
    rows = []
    for f in b.findings[:MAX_ROWS]:
        os_ = komanda.owner_and_steps(f.code, f.owner, f.checklist, DATA_DIR, kat=kat)
        kwh = float(f.waste_kwh)
        rows.append({
            "№": f.no, "Bina": name, "Başlanğıc": f.start.strftime("%Y-%m-%d"), "Son": f.end.strftime("%Y-%m-%d"),
            "Gün hissəsi": f.part, "Növ": CODE_LABEL.get(f.code, f.code), "Artıq kVt·s": int(round(kwh)),
            "AZN": round(kwh * TARIFF, 1), "CO₂ kq": int(round(kwh * CO2_KG_PER_KWH)), "Etibarlılıq": f.confidence,
            "Sübut": f.evidence_text, "Kimə": os_["kime"], "İlk addım": (os_["ne_etmeli"] or ["—"])[0], "Analitik qeyd": "",
            "_code": f.code, "_cause": f.cause_text, "_kwh": kwh,
        })
    if not rows:
        rows.append({"№": "—", "Bina": name, "Başlanğıc": "", "Son": "", "Gün hissəsi": "", "Növ": NO_ANOMALY,
                     "Artıq kVt·s": 0, "AZN": 0.0, "CO₂ kq": 0, "Etibarlılıq": "", "Sübut": b.verdict, "Kimə": "",
                     "İlk addım": "", "Analitik qeyd": "", "_code": "", "_cause": "", "_kwh": 0.0})
    return rows


def combine(rows: list[dict[str, Any]], n_buildings: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """>25 sətir → etibarlılığa (sonra kVt·s-ə) görə sırala və kəs; ≤25 — mühərrikin xronoloji sırası qalır."""
    real = [r for r in rows if r["Növ"] != NO_ANOMALY]
    none = [r for r in rows if r["Növ"] == NO_ANOMALY]
    cut = {"cemi": len(real), "kesildi": 0, "qayda": ""}
    if len(real) + len(none) > MAX_ROWS:
        real = sorted(real, key=lambda r: (CONF_RANK.get(r["Etibarlılıq"], 9), -r["_kwh"]))
        keep = MAX_ROWS - len(none)
        cut.update(kesildi=len(real) - keep, qayda=f"Etibarlılıq (yüksək → orta → aşağı), sonra artıq kVt·s azalan; ilk {keep} sətir saxlanıldı",
                   hedd_kwh=round(real[keep - 1]["_kwh"], 1) if keep > 0 else None)
        real = real[:keep]
    out = real + none
    if n_buildings > 1 or cut["kesildi"]:
        for i, r in enumerate(out, start=1):
            r["Sıra"] = i
    return out, cut


# ------------------------------------------------------------------------------------------------ yazanlar
_HDR_FILL = PatternFill("solid", fgColor="12261A")
_HDR_FONT = Font(bold=True, color="FFFFFF")


def _sheet(ws, header: list[str], rows: list[list[Any]], widths: dict[int, int] | None = None, wrap_from: int = 99) -> None:
    for c, name in enumerate(header, start=1):
        cell = ws.cell(1, c, name)
        cell.fill, cell.font = _HDR_FILL, _HDR_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r, vals in enumerate(rows, start=2):
        for c, v in enumerate(vals, start=1):
            cell = ws.cell(r, c, v)
            cell.alignment = Alignment(vertical="top", wrap_text=c >= wrap_from)
    for c in range(1, len(header) + 1):
        letter = ws.cell(1, c).column_letter
        w = (widths or {}).get(c)
        if w is None:
            w = min(max([len(str(header[c - 1]))] + [len(str(rw[c - 1] or "")) for rw in rows] + [8]) + 2, 40)
        ws.column_dimensions[letter].width = w
    ws.freeze_panes = "A2"


def method_rows(results: list[dict[str, Any]], cut: dict[str, Any], rep: dict[str, Any]) -> list[list[Any]]:
    rows: list[list[Any]] = [
        ["Aşkarlama mühərriki", f"EnerjiGöz mühərriki (voltiz/engine_eg, main {voltiz_engine.SOURCE_COMMIT[:7]}-dən dəyişdirilmədən kopya); aktiv: {voltiz_engine.engine_name()}"],
        ["Aşkarlama qaydası", f"Gün-gün (səbəbli) baza modeli qalığı rejim üzrə: z = artıq ÷ (σ·√saat); xəbərdarlıq z ≥ {eg_detect.Z1:g} "
                              f"və ya iki gün ardıcıl z ≥ {eg_detect.Z2:g}; epizod z ≥ {eg_detect.Z_KEEP:g} davam edir, {eg_detect.CLOSE_DAYS} normal gündən sonra bağlanır; "
                              "iki keçid (tapılan pəncərələr modelin təlimindən çıxarılıb model yenidən qurulur)"],
        ["Baza model (qrafiklər, M&V)", "Voltİz fiziki dəyişmə-nöqtəli model: 3 rejim (iş saatı WH, iş günü qeyri-iş saatı WO, qeyri-iş günü NW), "
                                        "isitmə/soyutma balans nöqtəsi, insan sayı; anomal günlər iterativ çıxarılır (|z| > 3)"],
        ["ASHRAE Guideline 14 hədləri", "Saatlıq: CV(RMSE) ≤ 30%, |NMBE| ≤ 10%"],
    ]
    for r in results:
        v = r["model"].validation
        for key, lbl in (("WH", "iş saatları"), ("WO", "iş günü, qeyri-iş saatı"), ("NW", "qeyri-iş günü"), ("overall", "ümumi")):
            if key in v:
                m = v[key]
                ok = "keçir" if m.get("ashrae_pass", m["cvrmse_pct"] <= 30 and abs(m["nmbe_pct"]) <= 10) else "KEÇMİR"
                rows.append([f"{r['spec']['ad']}: model ({lbl})", f"CV(RMSE) {m['cvrmse_pct']:.2f}% · NMBE {m['nmbe_pct']:+.3f}% · R² {m.get('r2', float('nan')):.3f} · {m.get('hours', 0)} saat · G14 {ok}"])
    rows += [
        ["Tarif", f"{TARIFF} AZN/kVt·s — Voltİz-in bütün hesablarında eyni (forensics.TARIFF_COMMERCIAL, EnerjiGöz main ilə eyni); "
                  "rəsmi tarif qərarı ilə uzlaşdırılması komandanın üzərindədir"],
        ["CO₂ əmsalı", f"{CO2_KG_PER_KWH} kq/kVt·s — {CO2_SOURCE}"],
        ["Artıq kVt·s", "Faktiki − baza modeli, yalnız tapıntının günləri və saatlarında (AZN = kVt·s × tarif, CO₂ = kVt·s × əmsal)"],
        ["Kimə / ilk addım", "data/tovsiye/katalog.json (komanda kataloqu, mənbəli) — İnsident konsolu və Telegram ilə eyni qayda; yoxdursa Voltİz kataloqu"],
        ["Sətir limiti", f"≤ {MAX_ROWS} sətir (təşkilatçı formatı). " + (f"{cut['cemi']} tapıntıdan {cut['kesildi']}-i kəsildi: {cut['qayda']}"
                                                                         + (f"; kəsmə həddi ≈ {_n(cut['hedd_kwh'])} kVt·s" if cut.get("hedd_kwh") else "")
                                                                         if cut["kesildi"] else f"kəsilmə yoxdur ({cut['cemi']} tapıntı)")],
        ["Etibarlılıq", f"Mühərrikin öz qiyməti: «yüksək» — epizodun yığılmış sübutu S ≥ {2 * eg_findings.S_MIN:g} və ya günlük z ≥ {2 * eg_findings.Z_DAY:g}, "
                        "əks halda «orta» (engine_eg/findings.py). >25 sətirdə sıralama: yüksək → orta → aşağı, sonra kVt·s"],
        ["Ön yoxlama", f"Status {rep.get('status')}; sütun xəritəsi: {rep.get('xerite', {}).get('menbe', '—')}; giriş: "
                       + ("orijinal fayl (cli.py ilə eyni yol)" if rep.get("birbasa") else "kanonik CSV (_giris/) — sütun adları/vahid/bina filtri normallaşdırıldı")],
        ["Səbəb", "Fərziyyədir (sübut sütununa bax); 3D əkiz və avadanlıq bölgüsü simulyasiyadır"],
    ]
    return rows


def write_xlsx(path: Path, rows: list[dict[str, Any]], results: list[dict[str, Any]], cut: dict[str, Any], rep: dict[str, Any]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tapıntılar"
    cols = (["Sıra"] if rows and "Sıra" in rows[0] else []) + COLS
    _sheet(ws, cols, [[r.get(c, "") for c in cols] for r in rows], wrap_from=cols.index("Sübut") + 1,
           widths={cols.index("Sübut") + 1: 60, cols.index("Kimə") + 1: 34, cols.index("İlk addım") + 1: 60, cols.index("Analitik qeyd") + 1: 30})
    for r in range(2, len(rows) + 2):
        ws.cell(r, cols.index("Artıq kVt·s") + 1).number_format = "#,##0"
        ws.cell(r, cols.index("AZN") + 1).number_format = "#,##0.0"
        ws.cell(r, cols.index("CO₂ kq") + 1).number_format = "#,##0"

    ws2 = wb.create_sheet("Rəsmi cədvəl")
    multi = len(results) > 1
    hdr = (["Bina"] if multi else []) + OFFICIAL_COLS
    off_rows = []
    for res in results:
        df = res["bundle"].official_dataframe()
        for vals in df.itertuples(index=False):
            off_rows.append(([res["spec"]["ad"]] if multi else []) + list(vals))
    _sheet(ws2, hdr, off_rows, wrap_from=len(hdr) - 1, widths={len(hdr) - 1: 50, len(hdr): 60})

    ws3 = wb.create_sheet("Metod")
    _sheet(ws3, ["Bənd", "Dəyər"], method_rows(results, cut, rep), widths={1: 34, 2: 120}, wrap_from=2)

    ws4 = wb.create_sheet("Dataset keyfiyyəti")
    q = precheck.as_rows(rep)
    _sheet(ws4, ["Bina", "Mövzu", "Səviyyə", "Nə tapıldı", "Nə etməli"],
           [[r.get("bina"), r.get("movzu"), r.get("seviyye"), r.get("metn"), r.get("ne_etmeli")] for r in q],
           widths={4: 90, 5: 70}, wrap_from=4)
    buf = io.BytesIO()
    wb.save(buf)
    path.write_bytes(buf.getvalue())


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    cols = (["Sıra"] if rows and "Sıra" in rows[0] else []) + COLS
    pd.DataFrame([[r.get(c, "") for c in cols] for r in rows], columns=cols).to_csv(path, index=False, sep=",", decimal=".", encoding="utf-8-sig")


def write_html(path: Path, rows: list[dict[str, Any]], results: list[dict[str, Any]], cut: dict[str, Any], rep: dict[str, Any], stamp: str) -> None:
    e = html.escape
    blocks = []
    for res in results:
        b, h = res["bundle"], res["bundle"].hourly
        ann = float(h["kwh"].sum())
        tot = sum(float(f.waste_kwh) for f in b.findings)
        blocks.append(
            f"<tr><td><b>{e(res['spec']['ad'])}</b></td><td>{pd.Timestamp(h['date'].min()):%d.%m.%Y} – {pd.Timestamp(h['date'].max()):%d.%m.%Y}</td>"
            f"<td class=n>{_n(ann)}</td><td class=n>{len(b.findings)}</td><td class=n>{_n(tot)}</td><td class=n>{tot / max(ann, 1) * 100:.1f}%</td>"
            f"<td class=n>{_n(tot * TARIFF)}</td><td class=n>{tot * CO2_KG_PER_KWH / 1000:.1f}</td></tr>")
    top = sorted([r for r in rows if r["Növ"] != NO_ANOMALY], key=lambda r: -r["_kwh"])[:8]
    trs = "".join(f"<tr><td>{e(str(r['№']))}</td><td>{e(r['Bina'])}</td><td>{e(r['Başlanğıc'])} – {e(r['Son'])}</td><td>{e(r['Gün hissəsi'])}</td>"
                  f"<td>{e(r['Növ'])}</td><td class=n>{_n(r['Artıq kVt·s'])}</td><td class=n>{_n(r['AZN'])}</td><td>{e(r['Etibarlılıq'])}</td></tr>" for r in top)
    if not top:
        trs = f"<tr><td colspan=8><b>{NO_ANOMALY}</b> — {e(results[0]['bundle'].verdict) if results else ''}</td></tr>"
    q_items = [r for r in precheck.as_rows(rep) if r.get("seviyye") != precheck.OK]
    qual = "".join(f"<li><b>{e(r['seviyye'])}</b> · {e(r.get('bina') or '')} {e(r['movzu'])}: {e(r['metn'])}</li>" for r in q_items[:8]) or "<li>Problem tapılmadı.</li>"
    cut_txt = f"<p class=s>Cədvəl {MAX_ROWS} sətirlə məhdudlaşdırıldı: {cut['kesildi']} sətir kəsildi ({e(cut['qayda'])}).</p>" if cut["kesildi"] else ""
    doc = f"""<!DOCTYPE html><html lang="az"><head><meta charset="utf-8"><title>Voltİz — qısa hesabat ({e(rep['fayl'])})</title>
<style>@page{{size:A4 landscape;margin:12mm}}body{{font-family:Segoe UI,Arial,sans-serif;color:#12261A;margin:18px;font-size:12.5px}}
h1{{font-size:19px;margin:0 0 2px}}.s{{color:#5F7A99;margin:2px 0 10px}}table{{border-collapse:collapse;width:100%;margin:6px 0 12px}}
th,td{{border-bottom:1px solid #DDE6DA;padding:4px 6px;text-align:left;vertical-align:top}}th{{background:#12261A;color:#fff;font-weight:600}}
td.n{{text-align:right;white-space:nowrap}}h2{{font-size:14px;margin:12px 0 4px}}ul{{margin:4px 0 8px 18px;padding:0}}.box{{background:#EEF3EC;border-radius:10px;padding:8px 12px}}</style></head>
<body><h1>Voltİz — enerji israfı tapıntıları: qısa hesabat</h1>
<p class=s>Dataset: <b>{e(rep['fayl'])}</b> · ön yoxlama: <b>{e(str(rep.get('status')))}</b> · hazırlanıb: {e(stamp)} · mühərrik: EnerjiGöz ({voltiz_engine.SOURCE_COMMIT[:7]})</p>
<table><tr><th>Bina</th><th>Dövr</th><th>Sərfiyyat, kVt·s</th><th>Tapıntı</th><th>İsraf, kVt·s</th><th>Pay</th><th>AZN</th><th>t CO₂</th></tr>{''.join(blocks)}</table>
<h2>Ən böyük tapıntılar</h2>
<table><tr><th>№</th><th>Bina</th><th>Dövr</th><th>Gün hissəsi</th><th>Növ</th><th>kVt·s</th><th>AZN</th><th>Etibarlılıq</th></tr>{trs}</table>{cut_txt}
<div class=box><h2 style="margin-top:0">Data keyfiyyəti</h2><ul>{qual}</ul>
<p class=s style="margin:0">Metod: artıq = faktiki − baza modeli (tapıntının günləri və saatları); tarif {TARIFF} AZN/kVt·s; CO₂ {CO2_KG_PER_KWH} kq/kVt·s (UNFCCC IFI v3.2).
Səbəb fərziyyədir — sahədə yoxlanmalıdır. Tam cədvəl: tapintilar.xlsx.</p></div></body></html>"""
    path.write_text(doc, encoding="utf-8")


def write_log(path: Path, info: dict[str, Any]) -> None:
    lines = [f"{k}: {v}" for k, v in info.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------------ əsas
def run(dataset: str | Path, out_root: Path = OUT_ROOT, stamp: str | None = None, equipment: str | None = None,
        map_file: Path = precheck.MAP_FILE) -> dict[str, Any]:
    t0 = time.perf_counter()
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    p = Path(dataset)
    stamp = stamp or time.strftime("%Y%m%d_%H%M%S")
    out = Path(out_root) / stamp
    out.mkdir(parents=True, exist_ok=True)
    rep = precheck.run(p, map_file=map_file)
    (out / "dataset_yoxlama.md").write_text(precheck.to_markdown(rep), encoding="utf-8")
    (out / "dataset_yoxlama.json").write_text(precheck.to_json({k: v for k, v in rep.items()}), encoding="utf-8")
    if map_file.exists():
        shutil.copy2(map_file, out / "sutun_xeritesi.json")
    t_pre = time.perf_counter() - t0
    errs = [r for r in precheck.as_rows(rep) if r.get("seviyye") == precheck.ERR]
    if rep.get("status") == precheck.ERR:
        msg = "; ".join(f"{r.get('bina') or ''} {r['movzu']}: {r['metn']} → {r.get('ne_etmeli') or ''}".strip() for r in errs)
        write_log(out / "run_log.txt", {"status": "XƏTA (ön yoxlama)", "dataset": str(p), "xeta": msg})
        raise TeslimError(f"Dataset ön yoxlamadan keçmədi: {msg}  (ətraflı: {out / 'dataset_yoxlama.md'})")

    sheets = precheck.read_sheets(p) if not rep["birbasa"] else None
    results = []
    for b in rep["binalar"]:
        sp = b["spec"]
        if rep["birbasa"]:
            inp = p
        else:
            gdir = out / "_giris"
            gdir.mkdir(exist_ok=True)
            inp = gdir / f"bina_{sp['no']}.csv"
            precheck.canonical_frame(precheck.building_frame(sheets, sp), sp).to_csv(inp, index=False, encoding="utf-8-sig")
        try:
            results.append(analyze_building(inp, sp, equipment))
        except ingest.DatasetError as exc:
            write_log(out / "run_log.txt", {"status": "XƏTA (oxuma)", "dataset": str(p), "bina": sp["ad"], "xeta": str(exc)})
            raise TeslimError(f"«{sp['ad']}» oxunmadı: {exc}") from exc

    t_w = time.perf_counter()
    kat = komanda.read_katalog(DATA_DIR)
    all_rows = [r for res in results for r in finding_rows(res, kat)]
    rows, cut = combine(all_rows, len(results))
    write_xlsx(out / "tapintilar.xlsx", rows, results, cut, rep)
    write_csv(out / "tapintilar.csv", rows)
    write_html(out / "qisa_hesabat.html", rows, results, cut, rep, started)
    manifest = {"dataset": str(p.resolve()), "birbasa": rep["birbasa"], "stamp": stamp,
                "binalar": [{"no": r["spec"]["no"], "ad": r["spec"]["ad"], "giris": str(Path(r["input"]).resolve()),
                             "sahe_m2": r["bds"].area_m2, "tapinti": len(r["bundle"].findings),
                             "israf_kvts": round(sum(float(f.waste_kwh) for f in r["bundle"].findings), 1)} for r in results]}
    (out / "teslim_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    t_write = time.perf_counter() - t_w

    secs = time.perf_counter() - t0
    import numpy, openpyxl as _ox, starlette  # noqa: E401 — versiyalar jurnal üçün
    dirty = _git("status", "--porcelain", "--untracked-files=no")
    info = {
        "status": "OK", "baslandi": started, "muddet_san": f"{secs:.1f}",
        "merheleler": f"ön yoxlama {t_pre:.1f} san · " + " · ".join(
            f"{r['spec']['ad']}: " + ", ".join(f"{k} {v:.1f}" for k, v in r["seconds"].items()) + f" (model keşi: {r['cache']})" for r in results)
            + f" · yazma {t_write:.1f} san",
        "dataset": str(p.resolve()), "dataset_sha1": rep.get("sha1"), "on_yoxlama": rep.get("status"),
        "giris_yolu": "orijinal fayl" if rep["birbasa"] else "kanonik CSV (_giris/)",
        "binalar": "; ".join(f"{r['spec']['ad']}: {len(r['bundle'].findings)} tapıntı, {_n(sum(float(f.waste_kwh) for f in r['bundle'].findings))} kVt·s" for r in results),
        "cedvel_setir": len(rows), "kesildi": cut["kesildi"],
        "git_commit": (_git("rev-parse", "HEAD") or "?") + (" (+ commit olunmamış dəyişikliklər)" if dirty else ""),
        "versiya": _git("describe", "--tags", "--always") or "?", "branch": _git("rev-parse", "--abbrev-ref", "HEAD") or "?",
        "muherrik": f"{voltiz_engine.engine_name()} (engine_eg {voltiz_engine.SOURCE_COMMIT[:7]})",
        "python": f"{platform.python_version()} ({sys.executable})", "platforma": platform.platform(),
        "paketler": f"numpy {numpy.__version__}, pandas {pd.__version__}, openpyxl {_ox.__version__}, starlette {starlette.__version__}",
        "env": ", ".join(f"{k}={os.environ[k]}" for k in ("VOLTIZ_ENGINE", "VOLTIZ_MODEL_CACHE", "VOLTIZ_SERIAL") if k in os.environ) or "defolt",
    }
    write_log(out / "run_log.txt", info)
    return {"out_dir": out, "rows": rows, "cut": cut, "results": results, "report": rep, "seconds": secs, "manifest": manifest}
