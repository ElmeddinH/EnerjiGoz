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

import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd

from dataclasses import asdict

from . import baseline, deyer_yoxla, engine as voltiz_engine, forensics, ingest, komanda, mv_esco, precheck, twin
from .config import CO2_KG_PER_KWH, CO2_SOURCE
from .engine_eg import detect as eg_detect
from .engine_eg import findings as eg_findings
from .izah import izah_cumlesi
from .qenaet_vereqi import qenaet_hesabla, qenaet_vereqi_yaz
from .xulase_vereqi import xulase_vereqi_yaz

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
    "SPIKE": "Qısa müddətli sıçrayış", "CHRONIC_SCHED": "HVAC cədvəli iş saatından kənar işləyir (xronik)",
}
# T36 (texniki tapşırıq §4, 10.12): ilk 7 sütun = tapşırığın «Tapıntılar cədvəlinin formatı» — eyni ad, eyni sıra;
# sonra münsif brifinqi əlavələri (T20). COLS — daxili açarlar (sətir dict-ləri), HEADER — fayldakı başlıq.
OFFICIAL_COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]
COLS = ["№", "Başlanğıc", "Son", "Günün hissəsi", "Artıq kVt·s", "Ehtimal olunan səbəb", "Sübut",
        "Orta / maks artıq kVt", "Forma", "Tip", "İzah", "Əminlik", "AZN", "CO2 t", "Bina", "Kimə", "İlk addım", "Analitik qeyd"]
HEADER = dict(zip(COLS[:7], OFFICIAL_COLS))  # Başlanğıc → Başlanğıc tarixi, Son → Son tarix, Artıq kVt·s → …, Sübut → Sübut (qısa)
OUT_COLS = [HEADER.get(c, c) for c in COLS]
COL_BINA_NO = "Bina daxili №"  # yalnız bir neçə bina / kəsmə olanda (№ = ümumi sıra)
XLSX_NAME, CSV_NAME = "tapintilar_KhanVision.xlsx", "tapintilar_KhanVision.csv"
# T37: rəsmi təhvil faylları — DƏQİQ 7 sütun (texniki tapşırıq §4), Tapıntılar-ın ilk 7 sütunu, eyni sətir/rəqəm
RESMI_XLSX, RESMI_CSV = "tapintilar_resmi_KhanVision.xlsx", "tapintilar_resmi_KhanVision.csv"
SHEETS = ["Tapıntılar", "Qənaət", "Xülasə", "Metod", "Dataset keyfiyyəti"]
DASH = "—"

# Forma — tipdən deterministik xəritə (yükün zamanda necə göründüyü; fərziyyə deyil, tipin tərifidir). Naməlum → "qeyri-müntəzəm"
FORMA = {
    "WEEKEND": "sabit plato (qeyri-iş günləri)", "NIGHT_AC": "gecə platosu", "NIGHT_SCHED": "gecə platosu",
    "NIGHT_HEAT": "gecə platosu", "EARLY_START": "səhər erkən pillə", "CONSTANT": "sutkaboyu sabit əlavə",
    "CYCLING": "dövri impulslar", "SPIKE": "qısa sıçrayış", "CHILLER_DEGRADE": "tədrici artım (trend)",
    "HEATER": "soyuqda artan (temperatura bağlı)", "OVERHEAT": "isitmə mövsümündə artım (temperatura bağlı)",
    "COOL_SETPOINT": "istidə artan (temperatura bağlı)", "SIMUL_HC": "keçid mövsümündə qabarma",
    "LOW_OCC": "insan sayından asılı olmayan plato", "UNEXPLAINED": "qeyri-müntəzəm",
    "CHRONIC_SCHED": "hər iş günü eyni saatlarda pillə (xronik)",
}
FORMA_DEFAULT = "qeyri-müntəzəm"


def forma(code: str) -> str:
    return FORMA.get(str(code or "").strip(), FORMA_DEFAULT)


def gunun_hissesi(f: Any) -> str:
    """Epizod saatlarından (hours_list, wd_in/nw_in) — mühərrikin öz qaydası (engine_eg/findings.py `_label`):
    yalnız qeyri-iş günləri → "qeyri-iş günü", əks halda saatların hissələrə payı. Nəticə rəsmi cədvəlin «Günün hissəsi» ilə eynidir."""
    hours = sorted({int(h) for h in (f.hours_list or range(24))})
    if bool(f.nw_in) and not bool(f.wd_in):
        return eg_findings.NWP
    return eg_findings._label(hours, False)


def saat_araligi(hours: Any) -> str:
    """[23,0,1,2,3,4] → "23:00–05:00"; bütün sutka → "00:00–24:00"; bir neçə blok vergüllə (dairəvi)."""
    hs = sorted({int(h) % 24 for h in (hours or range(24))})
    if len(hs) == 24:
        return "00:00–24:00"
    s = set(hs)
    starts = [h for h in hs if (h - 1) % 24 not in s]
    out = []
    for a in starts:
        b = a
        while (b + 1) % 24 in s:
            b = (b + 1) % 24
        out.append(f"{a:02d}:00–{(b + 1) if b == 23 else (b + 1) % 24:02d}:00")
    return ", ".join(out)


def orta_maks_kw(hourly: pd.DataFrame, f: Any) -> tuple[float, float]:
    """Orta = mühərrikin orta artığı (mean_excess_kw); maks (T21 BUG-5, P24) = tapıntının saatları üzrə
    max( min(paylanmış israf_saat, max(0, sayğac_saat − baza_saat)) ) — ölçülən artıqdan böyük ola bilməz. Paylanmış israf =
    twin.finding_waste_series (3D saat-saat təkrar ilə eyni, cəm = waste_kwh). maks ≥ orta."""
    orta = float(f.mean_excess_kw or 0.0)
    try:
        m = twin.finding_mask(hourly, f)
        meas = forensics.measured_excess(hourly)  # sayğac − baza modeli, ≥ 0 (T24: bir funksiya)
        cap = np.minimum(twin.finding_waste_series(hourly, f), meas)
        maks = float(np.max(cap[m])) if m.any() else orta
    except Exception:  # qoruyucu: paylanma alınmasa — orta
        maks = orta
    if not np.isfinite(maks):
        maks = orta
    return orta, max(orta, maks)


# T22-5 → T24: alternativ tip və «aşağı» əminlik forensics-dədir (`forensics._apply_alternative_type`, bir qat: UI = rəsmi
# cədvəl = Excel). Burada yalnız İzah cümləsi FindingRecord-dan qurulur.


class TeslimError(RuntimeError):
    """İstifadəçiyə göstərilən aydın Azərbaycanca xəta (dataset ön yoxlamadan keçmədi və s.)."""


def _git(*args: str) -> str:
    try:
        cp = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        return cp.stdout.strip() if cp.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


VERSION_FILE = ROOT / "VERSION"  # T23: scripts/paket.py zip-ə yazır (commit, tarix, versiya, branch) — .git olmayan nüsxə üçün


def read_version_file(path: Path | None = None) -> dict[str, str]:
    """VERSION faylı («açar: dəyər» sətirləri) → dict; yoxdursa və ya oxunmursa — boş."""
    try:
        txt = (path or VERSION_FILE).read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for line in txt.splitlines():
        k, sep, v = line.partition(":")
        if sep and k.strip():
            out[k.strip()] = v.strip()
    return out


def version_info() -> dict[str, str]:
    """run_log üçün git_commit / versiya / branch. Mənbə: bu qovluğun öz git repozitoriyası (kök = ROOT; zip başqa repo
    içində açılıbsa, həmin repo sayılmır), yoxdursa VERSION faylı (paket.py yazır), o da yoxdursa «?»."""
    top = _git("rev-parse", "--show-toplevel")
    if top and Path(top).resolve() == ROOT.resolve():
        dirty = _git("status", "--porcelain", "--untracked-files=no")
        return {"git_commit": (_git("rev-parse", "HEAD") or "?") + (" (+ commit olunmamış dəyişikliklər)" if dirty else ""),
                "versiya": _git("describe", "--tags", "--always") or "?", "branch": _git("rev-parse", "--abbrev-ref", "HEAD") or "?"}
    v = read_version_file()
    if v.get("commit"):
        return {"git_commit": f"{v['commit']} (VERSION faylından, commit tarixi {v.get('tarix', '?')})",
                "versiya": v.get("versiya", "?"), "branch": v.get("branch", "?")}
    return {"git_commit": "? (.git və VERSION faylı yoxdur)", "versiya": "?", "branch": "?"}


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


# ------------------------------------------------------------------------------------------------ bina təhlili
def analyze_building(inp: Path, sp: dict[str, Any], equipment: str | None = None, canonical: bool = False) -> dict[str, Any]:
    """canonical=True (T31b): giriş ön yoxlamanın kanonik CSV-sidir — T31b çevirmələri artıq tətbiq olunub, ingest təkrarlamır."""
    t0 = time.perf_counter()
    bds = ingest.load_building_dataset(inp, equipment_path=equipment, building_name=sp["ad"],
                                       area_m2=float(sp["sahe_m2"]) if sp.get("sahe_m2") else None, transforms=not canonical)
    t1 = time.perf_counter()
    model, cinfo = baseline.fit_baseline_cached(bds.df, MODEL_CACHE_DIR)
    t2 = time.perf_counter()
    bundle = forensics.run_forensics(bds, model)
    t3 = time.perf_counter()
    # M&V ssenariləri (Qənaət vərəqi) — UI hero ilə eyni funksiya; ep_rows tədbirdən asılı deyil (interventions boş)
    mv_data = mv_esco.compute_mv_and_passport(bds, model, bundle, interventions={})
    t4 = time.perf_counter()
    return {"spec": sp, "input": inp, "bds": bds, "model": model, "bundle": bundle, "mv_data": mv_data, "cache": cinfo.get("cache"),
            "dovr_gun": deyer_yoxla.period_days(bds.df["ts"]),
            "seconds": {"oxuma": t1 - t0, "baza_modeli": t2 - t1, "askarlama": t3 - t2, "mv": t4 - t3}}


T31B_MOVZU = ("Saat 24:00", "Temperatur vahidi", "Sıfır/mənfi sərfiyyat", "Sayğac xətası")


def deyer_xeberdarliqlari(rep: dict[str, Any]) -> list[str]:
    """T31c: ön yoxlamanın avtomatik düzəliş XƏBƏRDARLIQ-ları (saat 24:00, °F, sıfır/mənfi, sayğac xətası) run_log-a:
    nə tapıldı, neçə saat dəyişdi (mətndə), söndürmə flag-ı («Nə etməli»dən)."""
    out = []
    for b in rep.get("binalar", []):
        for it in b.get("stats", {}).get("items", []):
            if it["seviyye"] == precheck.WARN and it["movzu"] in T31B_MOVZU:
                out.append(f"{b['spec']['ad']}: {it['movzu']}: {it['metn']} {it['ne_etmeli']}".strip())
    return out


def dovr_gun(results: list[dict[str, Any]]) -> int | None:
    """T31b: TESLIM-in dövrü (gün) — binaların ən uzunu; nəticə yoxdursa None."""
    return max((int(r["dovr_gun"]) for r in results), default=None)


def kesilme_metni(cut: dict[str, Any]) -> str | None:
    """T31b (bənd 7): mühərrik > 25 tapıntını kəsibsə dürüst mətn: «N tapıntıdan ən böyük 25-i; kəsilən M sətir, Σ X kVt·s»."""
    items = cut.get("muherrik") or []
    if not items:
        return None
    multi = len(cut.get("binalar_ad") or []) > 1
    return "; ".join((f"{m['bina']}: " if multi else "") + f"{m['cemi']} tapıntıdan ən böyük {MAX_ROWS}-i ({m['qayda']} üzrə); "
                     f"kəsilən {m['kesildi']} sətir, Σ {_n(m['kwh'])} kVt·s" for m in items)


def finding_rows(res: dict[str, Any], kat: dict[str, Any]) -> list[dict[str, Any]]:
    """Tapıntılar vərəqinin sətirləri. «Artıq kVt·s» = rəsmi cədvəlin dəyəri (cli.py ilə eyni yuvarlaqlaşdırma);
    AZN və CO2 həmin sətrin kVt·s-indən (sətir daxilində AZN = kVt·s × tarif)."""
    b = res["bundle"]
    name = res["spec"]["ad"]
    off = b.official_dataframe() if b.findings else pd.DataFrame(columns=OFFICIAL_COLS)
    off_kwh = dict(zip(off["№"], off["Artıq istehlak, kVt·saat"]))
    off_part = dict(zip(off["№"], off["Günün hissəsi"]))
    rows = []
    for f in b.findings[:MAX_ROWS]:
        os_ = komanda.owner_and_steps(f.code, f.owner, f.checklist, DATA_DIR, kat=kat)
        kwh_off = int(off_kwh[f.no])
        part = gunun_hissesi(f)
        if part != off_part[f.no]:  # olmamalıdır — mühərrikin qaydası; olsa rəsmi dəyər qalır, jurnala düşür
            res.setdefault("xeberdarliq", []).append(f"{name} №{f.no}: Günün hissəsi saatlardan «{part}», rəsmi «{off_part[f.no]}» — rəsmi saxlanıldı")
            part = off_part[f.no]
        orta, maks = orta_maks_kw(b.hourly, f)
        azn = round(kwh_off * TARIFF, 2)
        izah = izah_cumlesi({"no": f.no, "code": f.code, "start": f.start, "end": f.end,
                             "part": f"{part}, saat {saat_araligi(f.hours_list)}", "waste_kwh": kwh_off, "waste_azn": azn})
        sig = forensics.signature_note(f)  # T23: imza qaydası (forensics) — UI sübutundakı eyni qeyd
        if sig:
            izah = f"{izah} Tip: {sig}."
        alt = forensics.alternative_code(f)  # T24: əminlik «aşağı» forensics-dən (UI ilə eyni)
        conf = f.confidence or DASH
        if alt:
            izah = f"{izah} Tip qəti deyil — alternativ: {CODE_LABEL.get(alt, alt)}."
        rows.append({
            "№": f.no, "Başlanğıc": f.start.strftime("%Y-%m-%d"), "Son": f.end.strftime("%Y-%m-%d"), "Günün hissəsi": part,
            "Artıq kVt·s": kwh_off, "Orta / maks artıq kVt": f"{orta:.1f} / {maks:.1f}", "Forma": forma(f.code),
            "Ehtimal olunan səbəb": f.cause_text or CODE_LABEL.get(f.code, f.code), "Tip": CODE_LABEL.get(f.code, f.code),
            "İzah": izah, "Əminlik": conf, "AZN": azn, "CO2 t": round(kwh_off * CO2_KG_PER_KWH / 1000.0, 3),
            "Bina": name, "Sübut": f.evidence_text or DASH, "Kimə": os_["kime"] or DASH,
            "İlk addım": (os_["ne_etmeli"] or [DASH])[0], "Analitik qeyd": forensics.overlap_note(f) or DASH,
            "_code": f.code, "_kwh": float(f.waste_kwh), "_f": f, "_res": res,
        })
    if not rows:
        verdict = deyer_yoxla.illik_evez(b.verdict, res.get("dovr_gun"))  # T31b: natamam ildə «illik» yox
        rows.append({"№": DASH, "Başlanğıc": DASH, "Son": DASH, "Günün hissəsi": DASH, "Artıq kVt·s": 0, "Orta / maks artıq kVt": DASH,
                     "Forma": DASH, "Ehtimal olunan səbəb": NO_ANOMALY, "Tip": NO_ANOMALY, "İzah": verdict, "Əminlik": DASH,
                     "AZN": 0.0, "CO2 t": 0.0, "Bina": name, "Sübut": verdict, "Kimə": DASH, "İlk addım": DASH, "Analitik qeyd": DASH,
                     "_code": "", "_kwh": 0.0, "_f": None, "_res": res})
    return rows


def combine(rows: list[dict[str, Any]], n_buildings: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """>25 sətir → əminliyə (sonra kVt·s-ə) görə sırala və kəs; ≤25 — mühərrikin xronoloji sırası qalır."""
    real = [r for r in rows if r["Tip"] != NO_ANOMALY]
    none = [r for r in rows if r["Tip"] == NO_ANOMALY]
    cut = {"cemi": len(real), "kesildi": 0, "qayda": ""}
    if len(real) + len(none) > MAX_ROWS:
        real = sorted(real, key=lambda r: (CONF_RANK.get(r["Əminlik"], 9), -r["_kwh"]))
        keep = MAX_ROWS - len(none)
        cut.update(kesildi=len(real) - keep, qayda=f"Əminlik (yüksək → orta → aşağı), sonra artıq kVt·s azalan; ilk {keep} sətir saxlanıldı",
                   hedd_kwh=round(real[keep - 1]["_kwh"], 1) if keep > 0 else None)
        real = real[:keep]
    out = real + none
    if n_buildings > 1 or cut["kesildi"]:
        for i, r in enumerate(out, start=1):
            r["Sıra"] = i
    return out, cut


def table_cols(rows: list[dict[str, Any]]) -> list[str]:
    """Fayldakı başlıqlar (ilk 7 = tapşırığın formatı)."""
    return OUT_COLS + ([COL_BINA_NO] if rows and "Sıra" in rows[0] else [])


def table_values(rows: list[dict[str, Any]]) -> list[list[Any]]:
    """№ = ümumi sıra (bir neçə bina / kəsmə), əks halda mühərrikin №-si (rəsmi cədvəllə eyni)."""
    multi = bool(rows) and "Sıra" in rows[0]
    out = []
    for r in rows:
        vals = [r.get(c, DASH) for c in COLS]
        if multi:
            vals[0] = r["Sıra"]
            vals.append(r["№"])
        out.append(vals)
    return out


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


def setir_limiti(cut: dict[str, Any]) -> str:
    """Metod «Sətir limiti»: bir neçə bina üzrə kəsmə (combine) və mühərrikin öz kəsməsi (T31b) — ikisi də dürüst."""
    parts = []
    if cut["kesildi"]:
        parts.append(f"{cut['cemi']} tapıntıdan {cut['kesildi']}-i kəsildi: {cut['qayda']}"
                     + (f"; kəsmə həddi ≈ {_n(cut['hedd_kwh'])} kVt·s" if cut.get("hedd_kwh") else ""))
    if kesilme_metni(cut):
        parts.append("mühərrik kəsdi — " + kesilme_metni(cut))
    return f"≤ {MAX_ROWS} sətir (təşkilatçı formatı). " + ("; ".join(parts) or f"kəsilmə yoxdur ({cut['cemi']} tapıntı)")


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
        ["Sütunlar", "Tapıntılar vərəqinin ilk 7 sütunu texniki tapşırığın «Tapıntılar cədvəlinin formatı»dır (№, Başlanğıc tarixi, Son tarix, "
                     "Günün hissəsi, Artıq istehlak kVt·saat, Ehtimal olunan səbəb, Sübut (qısa)); sonrakılar əlavə izahdır"],
        ["Artıq istehlak, kVt·saat", "Faktiki − baza modeli, yalnız tapıntının günləri və saatlarında. Cədvəldə rəsmi cədvəlin (cli.py) yuvarlaqlaşdırması: "
                        "≥ 200 kVt·s → 10-a, əks halda 1-ə. AZN = həmin kVt·s × tarif, CO2 t = kVt·s × əmsal ÷ 1000. "
                        "Xülasə və Qənaət vərəqləri yuvarlaqlaşdırılmamış dəyərlə (UI ilə eyni cəm)"],
        ["Günün hissəsi", "Epizodun saatlarından, mühərrikin qaydası ilə: yalnız qeyri-iş günləri → «qeyri-iş günü»; ≥ 20 saat → «bütün gün»; "
                          "əks halda saatların ən böyük payı: gecə 23–04, səhər tezdən 05–07, iş saatları 08–17, axşam 18–22. Dəqiq saatlar «İzah» sütunundadır"],
        ["Orta / maks artıq kVt", "Orta — mühərrikin epizod üzrə orta artığı; maks — tapıntının saatları üzrə max(min(paylanmış israf_saat, "
                                  "max(0, sayğac_saat − baza_saat))): paylanmış israf = tapıntının kVt·s-i ölçülmüş artığa mütənasib saatlara "
                                  "(3D «saat-saat təkrar» ilə eyni), saat üzrə ölçülən artıqdan böyük götürülmür. Artıq kVt·s, AZN, CO2 bundan asılı deyil"],
        ["Üst-üstə düşən saatlar", "Eyni saatı iki tapıntı tutursa (məs. 24/7 dövri yük + iş saatı isitməsi), saat bir dəfə sayılır: kVt·s-i böyük "
                                   "tapıntıda qalır, kiçikdən həmin saatların payı (yuxarıdakı paylanma ilə) çıxılır; bütün saatları başqa tapıntının "
                                   "içində olan tapıntı ayrıca sətir olmur. «Analitik qeyd» sütununda göstərilir. Aşkarlama mühərrikinə toxunulmur"],
        ["Fraqment", f"Kiçik tapıntının saatlarının ≥ {forensics.FRAG_COVER:.0%}-i böyük tapıntının saatlarıdırsa (dövr ∩ saatlar ∩ gün tipi) "
                     f"və kVt·s-i böyüyün {forensics.FRAG_RATIO:.0%}-indən azdırsa VƏ səbəb (tip), gün tipi eynidir, saat zolaqları kəsişir "
                     "(T32; fərqli səbəb → ayrı sətir), ayrıca sətir olmur: kVt·s böyük tapıntıya əlavə olunur "
                     "(cəm dəyişmir), «Analitik qeyd»də «əlaqəli: tip, kVt·s»; № yenidən ardıcıl"],
        ["Ağlabatanlıq qoruyucuları (T32)", f"Data problemi — sətir çıxır (Tapıntılar, Qənaət), «Dataset keyfiyyəti»ndə rəqəmlə, run_log XƏBƏRDARLIQ: "
                                            f"pəncərədə baza ≤ 0 saatlar ≥ {forensics.DP_BASE_LE0_FRAC:.0%}; və ya artıq > ümumi sərfiyyatın {forensics.DP_TOTAL_FRAC:.0%}-i; "
                                            f"və ya hər hansı təqvim həftəsində artıq > həmin həftənin bazasının {forensics.DP_WEEK_FRAC:.0%}-i. "
                                            f"Bir günlük sətir yalnız artıq ≥ orta gündəlik sərfiyyatın {forensics.SPIKE_DAY_FRAC:.0%}-i olduqda qalır "
                                            f"(qalanı «qısa sıçrayışlar (hədddən aşağı)»); eyni gün tipi + saat zolağında ≥ {forensics.SPIKE_REPEAT_MIN} "
                                            "bir günlük sıçrayış → bir «təkrarlanan qısa sıçrayış» sətri (dövr ilk–son, kVt·s cəm). UI və rəsmi cədvəl eyni siyahı"],
        ["Forma", "Tipdən sabit xəritə: " + "; ".join(f"{CODE_LABEL.get(k, k)} → {v}" for k, v in FORMA.items()) + f"; naməlum tip → {FORMA_DEFAULT}"],
        ["Qənaət vərəqi", "IPMVP geriyə test (voltiz/mv_esco.py, UI «Real nə qədər qənaət olar?» ilə eyni funksiya): aşağı = konservativ "
                          "(2× gec reaksiya, 70% effekt), yuxarı = baza (kataloq reaksiyası), mərkəz = orta. Ssenarisi olmayan tapıntı «—», CƏM-ə düşmür"],
        ["Kimə / ilk addım", "data/tovsiye/katalog.json (komanda kataloqu, mənbəli) — İnsident konsolu və Telegram ilə eyni qayda; yoxdursa Voltİz kataloqu"],
        ["Sətir limiti", setir_limiti(cut)],
        ["Əminlik", f"Mühərrikin öz qiyməti: «yüksək» — epizodun yığılmış sübutu S ≥ {2 * eg_findings.S_MIN:g} və ya günlük z ≥ {2 * eg_findings.Z_DAY:g}, "
                        "əks halda «orta» (engine_eg/findings.py). «aşağı» — tip qəti deyil, qonşu tip yaxındır (İzah-da «alternativ»): "
                        f"daimi yük ↔ dövri yük, əgər mühərrikin periodiklik ölçüsü (ACF) {forensics.CYCLING_ACF:g} həddinə {forensics.CYCLING_ACF_NEAR:g}-dən yaxındır "
                        "(voltiz/forensics.py, UI və rəsmi cədvəlin «Sübut»u ilə eyni); tip və kVt·s dəyişmir. >25 sətirdə sıralama: yüksək → orta → aşağı, sonra kVt·s"],
        ["Tip imza qaydası", "Spesifik səbəb imza tələb edir, imza yoxdursa «izahsız artım» (voltiz/forensics.py, UI və rəsmi cədvəllə eyni): "
                             f"«eyni anda isitmə və soyutma» — |r(artıq, temperatur)| < {forensics.SIG_TEMP_R:g} və gündən-günə CV < {forensics.SIG_CV_DAY:g} "
                             f"və saat üzrə CV < {forensics.SIG_CV_HOUR:g} (≥ {forensics.SIG_MIN_DAYS} gün) olanda imza yoxdur → «izahsız artım», Əminlik «orta», "
                             "İzah-da rəqəmlər. Aşkarlama, pəncərə və kVt·s dəyişmir"],
        ["Ön yoxlama", f"Status {rep.get('status')}; sütun xəritəsi: {rep.get('xerite', {}).get('menbe', '—')}; giriş: "
                       + ("orijinal fayl (cli.py ilə eyni yol)" if rep.get("birbasa") else "kanonik CSV (_giris/) — sütun adları/vahid/bina filtri normallaşdırıldı")],
        ["Səbəb", "Fərziyyədir (sübut sütununa bax); 3D əkiz və avadanlıq bölgüsü simulyasiyadır"],
    ]
    d = dovr_gun(results)
    if deyer_yoxla.dovr_ifadesi(d):  # T31b: natamam il — dürüst, rəqəm çevrilmir
        rows.append(["Dövr", f"{d} gün (< {deyer_yoxla.PERIOD_MIN_DAYS}): bütün kVt·s, AZN, CO₂ və qənaət dövr üzrədir "
                             f"(«dövr üzrə ({d} gün)»), 365 günə çevrilmir; geri ödəmə hesablanmır"
                             + (f". Dövr < {deyer_yoxla.PERIOD_TOO_SHORT} gün — baza modeli üçün data azdır, nəticə etibarsızdır"
                                if d < deyer_yoxla.PERIOD_TOO_SHORT else "")])
    return rows


def savings_inputs(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Qənaət/Xülasə girişi: asdict(FindingRecord) (№ = Tapıntılar-dakı №) + mv_data (episode_breakdown eyni №-lə).
    Bir bina: mv_data mv_esco-nun öz nəticəsidir; bir neçə bina: bina üzrə episode_breakdown birləşdirilir (№ ümumi sıra)."""
    ts, eps = [], []
    real = [r for r in rows if r["_f"] is not None]
    multi = bool(rows) and "Sıra" in rows[0]
    if not multi and real:
        mv = real[0]["_res"]["mv_data"]
        return [asdict(r["_f"]) for r in real], mv
    for r in real:
        f, no = r["_f"], r.get("Sıra", r["№"])
        d = asdict(f)
        d["no"] = no
        ts.append(d)
        for ep in r["_res"]["mv_data"].get("episode_breakdown", []):
            if ep.get("no") == f.no:
                eps.append({**ep, "no": no})
    return ts, {"episode_breakdown": eps}


def write_xlsx(path: Path, rows: list[dict[str, Any]], results: list[dict[str, Any]], cut: dict[str, Any], rep: dict[str, Any]) -> dict[str, Any]:
    """5 vərəq, bu sırada: Tapıntılar, Qənaət, Xülasə, Metod, Dataset keyfiyyəti. Qaytarır: qənaət cəmi + xəbərdarlıqlar."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tapıntılar"
    cols = table_cols(rows)
    vals = table_values(rows)
    ix = {c: COLS.index(c) + 1 for c in COLS}  # daxili açar → sütun nömrəsi
    _sheet(ws, cols, vals, wrap_from=99,
           widths={ix["Başlanğıc"]: 12, ix["Son"]: 12, ix["Günün hissəsi"]: 15, ix["Artıq kVt·s"]: 12, ix["Orta / maks artıq kVt"]: 14,
                   ix["Forma"]: 24, ix["Ehtimal olunan səbəb"]: 50, ix["Tip"]: 30, ix["İzah"]: 70, ix["Əminlik"]: 10, ix["AZN"]: 11,
                   ix["CO2 t"]: 9, ix["Bina"]: 18, ix["Sübut"]: 60, ix["Kimə"]: 34, ix["İlk addım"]: 60, ix["Analitik qeyd"]: 20})
    for r in range(2, len(rows) + 2):
        for c in ("Forma", "Ehtimal olunan səbəb", "Tip", "İzah", "Sübut", "Kimə", "İlk addım"):
            ws.cell(r, ix[c]).alignment = Alignment(vertical="top", wrap_text=True)
        ws.cell(r, ix["Artıq kVt·s"]).number_format = "#,##0"
        ws.cell(r, ix["AZN"]).number_format = "#,##0.00"
        ws.cell(r, ix["CO2 t"]).number_format = "0.000"

    ts, mv_data = savings_inputs(rows)
    dg = dovr_gun(results)
    qenaet_vereqi_yaz(wb, ts, "interval", mv_data=mv_data, tarif=TARIFF, data_dir=DATA_DIR, dovr_gun=dg)
    q = qenaet_hesabla(ts, "interval", mv_data=mv_data, tarif=TARIFF, data_dir=DATA_DIR, dovr_gun=dg)
    warns: list[str] = []
    if ts and (q["cem"]["ssenarili"] == 0 or not q["cem"]["kwh"][1] or q["cem"]["kwh"][1] <= 0):
        warns.append(f"Qənaət CƏM boşdur/0: {len(ts)} tapıntı var, ssenarisi olan {q['cem']['ssenarili']} — Qənaət vərəqini əl ilə yoxla")
    ann = sum(float(r["bundle"].hourly["kwh"].sum()) for r in results)
    xulase_vereqi_yaz(wb, ts, {"obyekt": ", ".join(r["spec"]["ad"] for r in results), "illik_kwh": ann, "tarif": TARIFF,
                               "dovr_gun": dg, "kesilme": kesilme_metni(cut)})

    ws3 = wb.create_sheet("Metod")
    _sheet(ws3, ["Bənd", "Dəyər"], method_rows(results, cut, rep), widths={1: 34, 2: 120}, wrap_from=2)

    ws4 = wb.create_sheet("Dataset keyfiyyəti")
    qrows = precheck.as_rows(rep)
    _sheet(ws4, ["Bina", "Mövzu", "Səviyyə", "Nə tapıldı", "Nə etməli"],
           [[r.get("bina") or DASH, r.get("movzu") or DASH, r.get("seviyye") or DASH, r.get("metn") or DASH, r.get("ne_etmeli") or DASH] for r in qrows],
           widths={4: 90, 5: 70}, wrap_from=4)
    _qoruyucu_yaz(ws4, results)  # T32
    wb._sheets = [wb[n] for n in SHEETS]
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    path.write_bytes(buf.getvalue())
    return {"qenaet_cem_kwh": q["cem"]["kwh"], "qenaet_cem_azn": q["cem"]["azn"], "ssenarili": q["cem"]["ssenarili"], "xeberdarliq": warns}


# ------------------------------------------------------------------------------------------------ T32: qoruyucular
QORUYUCU_MOVZU = {"data_problemi": "Data problemi", "qisa_sicrayis": "Qısa sıçrayışlar"}


def qoruyucu_rows(results: list[dict[str, Any]]) -> list[list[Any]]:
    """T32: qoruyucuların tapıntılardan çıxardığı sətirlər → «Dataset keyfiyyəti» (Bina, Mövzu, Səviyyə, Nə tapıldı, Nə etməli).
    Q1 data problemi — XƏBƏRDARLIQ (hər sətir ayrıca, rəqəmlə); Q3 qısa sıçrayışlar (hədddən aşağı) — MƏLUMAT, bir sətir cəmlə."""
    out: list[list[Any]] = []
    for r in results:
        name = r["spec"]["ad"]
        rem = list(getattr(r["bundle"], "quality_removed", None) or [])
        for e in [x for x in rem if x["kind"] == "data_problemi"]:
            out.append([name, QORUYUCU_MOVZU["data_problemi"], precheck.WARN,
                        f"{forensics.DATA_PROBLEM_LABEL}: {e['start']:%Y-%m-%d}–{e['end']:%Y-%m-%d}, {e['part']}, "
                        f"{CODE_LABEL.get(e['code'], e['code'])}, {_n(e['kwh'])} kVt·s — " + "; ".join(e["reasons"]),
                        "Sayğac/fayl formatını yoxla (vahid, kumulyativ sayğac, sürüşmə). Sətir Tapıntılar və Qənaət vərəqlərinə daxil edilmədi"])
        sp = [x for x in rem if x["kind"] == "qisa_sicrayis"]
        if sp:
            days = ", ".join(f"{x['start']:%d.%m}" for x in sp[:20]) + (" …" if len(sp) > 20 else "")
            out.append([name, QORUYUCU_MOVZU["qisa_sicrayis"], precheck.INFO,
                        f"qısa sıçrayışlar (hədddən aşağı): {len(sp)} bir günlük sətir, Σ {_n(sum(x['kwh'] for x in sp))} kVt·s ({days}) — "
                        + (sp[0]["reasons"][0] if sp[0]["reasons"] else ""),
                        "Tapıntılara daxil edilmədi; təkrarlanırsa jurnalla tutuşdur"])
    return out


def qoruyucu_xeberdarliq(results: list[dict[str, Any]]) -> list[str]:
    """T32 Q1: run_log XƏBƏRDARLIQ — data problemi sətirləri."""
    return [f"{r['spec']['ad']}: {forensics.DATA_PROBLEM_LABEL} — {e['start']:%Y-%m-%d}–{e['end']:%Y-%m-%d}, {_n(e['kwh'])} kVt·s "
            f"tapıntılardan çıxarıldı ({'; '.join(e['reasons'])})"
            for r in results for e in (getattr(r["bundle"], "quality_removed", None) or []) if e["kind"] == "data_problemi"]


def _qoruyucu_yaz(ws: Any, results: list[dict[str, Any]]) -> None:
    """«Dataset keyfiyyəti» vərəqinin sonuna T32 qoruyucu sətirləri (ön yoxlama sətirlərinə toxunmur)."""
    for vals in qoruyucu_rows(results):
        ws.append(vals)
        for c in (4, 5):
            ws.cell(ws.max_row, c).alignment = Alignment(vertical="top", wrap_text=True)


def resmi_values(rows: list[dict[str, Any]]) -> list[list[Any]]:
    """T37: Tapıntılar-ın ilk 7 sütunu (№ = ümumi sıra, bir neçə bina olanda da)."""
    return [v[:7] for v in table_values(rows)]


def write_resmi(xlsx_path: Path, csv_path: Path, rows: list[dict[str, Any]]) -> None:
    """T37: təşkilatçının formatı — 1 vərəq «Tapıntılar», dəqiq 7 sütun; CSV UTF-8 BOM, eyni 7 sütun."""
    vals = resmi_values(rows)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tapıntılar"
    _sheet(ws, OFFICIAL_COLS, vals, widths={1: 5, 2: 14, 3: 12, 4: 15, 5: 14, 6: 60, 7: 80}, wrap_from=6)
    for r in range(2, len(vals) + 2):
        ws.cell(r, 5).number_format = "#,##0"
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_path.write_bytes(buf.getvalue())
    pd.DataFrame(vals, columns=OFFICIAL_COLS).to_csv(csv_path, index=False, sep=",", decimal=".", encoding="utf-8-sig")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    pd.DataFrame(table_values(rows), columns=table_cols(rows)).to_csv(path, index=False, sep=",", decimal=".", encoding="utf-8-sig")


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
    top = sorted([r for r in rows if r["Tip"] != NO_ANOMALY], key=lambda r: -r["_kwh"])[:8]
    trs = "".join(f"<tr><td>{e(str(r.get('Sıra', r['№'])))}</td><td>{e(r['Bina'])}</td><td>{e(r['Başlanğıc'])} – {e(r['Son'])}</td><td>{e(r['Günün hissəsi'])}</td>"
                  f"<td>{e(r['Tip'])}</td><td class=n>{_n(r['Artıq kVt·s'])}</td><td class=n>{_n(r['AZN'])}</td><td>{e(r['Əminlik'])}</td></tr>" for r in top)
    dg = dovr_gun(results)
    if not top:
        trs = f"<tr><td colspan=8><b>{NO_ANOMALY}</b> — {e(deyer_yoxla.illik_evez(results[0]['bundle'].verdict, dg)) if results else ''}</td></tr>"
    q_items = [r for r in precheck.as_rows(rep) if r.get("seviyye") in (precheck.WARN, precheck.ERR)]
    qual = "".join(f"<li><b>{e(r['seviyye'])}</b> · {e(r.get('bina') or '')} {e(r['movzu'])}: {e(r['metn'])}</li>" for r in q_items[:8]) or "<li>Problem tapılmadı.</li>"
    cut_txt = f"<p class=s>Cədvəl {MAX_ROWS} sətirlə məhdudlaşdırıldı: {cut['kesildi']} sətir kəsildi ({e(cut['qayda'])}).</p>" if cut["kesildi"] else ""
    if kesilme_metni(cut):  # T31b
        cut_txt += f"<p class=s><b>Mühərrik cədvəli kəsdi:</b> {e(kesilme_metni(cut))}.</p>"
    dovr_txt = (f" · <b>dövr {dg} gün — rəqəmlər dövr üzrədir, il üzrə deyil</b>" if deyer_yoxla.dovr_ifadesi(dg) else "")
    doc = f"""<!DOCTYPE html><html lang="az"><head><meta charset="utf-8"><title>Voltİz — qısa hesabat ({e(rep['fayl'])})</title>
<style>@page{{size:A4 landscape;margin:12mm}}body{{font-family:Segoe UI,Arial,sans-serif;color:#12261A;margin:18px;font-size:12.5px}}
h1{{font-size:19px;margin:0 0 2px}}.s{{color:#5F7A99;margin:2px 0 10px}}table{{border-collapse:collapse;width:100%;margin:6px 0 12px}}
th,td{{border-bottom:1px solid #DDE6DA;padding:4px 6px;text-align:left;vertical-align:top}}th{{background:#12261A;color:#fff;font-weight:600}}
td.n{{text-align:right;white-space:nowrap}}h2{{font-size:14px;margin:12px 0 4px}}ul{{margin:4px 0 8px 18px;padding:0}}.box{{background:#EEF3EC;border-radius:10px;padding:8px 12px}}</style></head>
<body><h1>Voltİz — enerji israfı tapıntıları: qısa hesabat</h1>
<p class=s>Dataset: <b>{e(rep['fayl'])}</b> · ön yoxlama: <b>{e(str(rep.get('status')))}</b> · hazırlanıb: {e(stamp)} · mühərrik: EnerjiGöz ({voltiz_engine.SOURCE_COMMIT[:7]}){dovr_txt}</p>
<table><tr><th>Bina</th><th>Dövr</th><th>Sərfiyyat, kVt·s</th><th>Tapıntı</th><th>İsraf, kVt·s</th><th>Pay</th><th>AZN</th><th>t CO₂</th></tr>{''.join(blocks)}</table>
<h2>Ən böyük tapıntılar</h2>
<table><tr><th>№</th><th>Bina</th><th>Dövr</th><th>Günün hissəsi</th><th>Tip</th><th>kVt·s</th><th>AZN</th><th>Əminlik</th></tr>{trs}</table>{cut_txt}
<div class=box><h2 style="margin-top:0">Data keyfiyyəti</h2><ul>{qual}</ul>
<p class=s style="margin:0">Metod: artıq = faktiki − baza modeli (tapıntının günləri və saatları); tarif {TARIFF} AZN/kVt·s; CO₂ {CO2_KG_PER_KWH} kq/kVt·s (UNFCCC IFI v3.2).
Səbəb fərziyyədir — sahədə yoxlanmalıdır. Tam cədvəl: {XLSX_NAME}.</p></div></body></html>"""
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
            results.append(analyze_building(inp, sp, equipment, canonical=not rep["birbasa"]))
        except ingest.DatasetError as exc:
            write_log(out / "run_log.txt", {"status": "XƏTA (oxuma)", "dataset": str(p), "bina": sp["ad"], "xeta": str(exc)})
            raise TeslimError(f"«{sp['ad']}» oxunmadı: {exc}") from exc

    t_w = time.perf_counter()
    kat = komanda.read_katalog(DATA_DIR)
    all_rows = [r for res in results for r in finding_rows(res, kat)]
    rows, cut = combine(all_rows, len(results))
    cut["binalar_ad"] = [r["spec"]["ad"] for r in results]  # T31b: mühərrik kəsilməsi (bənd 7)
    cut["muherrik"] = [{"bina": r["spec"]["ad"], **r["bundle"].engine_cut} for r in results
                       if r["bundle"].engine_cut and r["bundle"].engine_cut.get("kesildi")]
    xinfo = write_xlsx(out / XLSX_NAME, rows, results, cut, rep)
    write_csv(out / CSV_NAME, rows)
    write_resmi(out / RESMI_XLSX, out / RESMI_CSV, rows)  # T37
    warns = ([w for res in results for w in res.get("xeberdarliq", [])] + xinfo["xeberdarliq"] + qoruyucu_xeberdarliq(results)  # T32 Q1
             + deyer_xeberdarliqlari(rep))  # T31c-b
    write_html(out / "qisa_hesabat.html", rows, results, cut, rep, started)
    manifest = {"dataset": str(p.resolve()), "birbasa": rep["birbasa"], "stamp": stamp,
                "binalar": [{"no": r["spec"]["no"], "ad": r["spec"]["ad"], "giris": str(Path(r["input"]).resolve()),
                             "sahe_m2": r["bds"].area_m2 if getattr(r["bds"], "area_given", True) else None, "tapinti": len(r["bundle"].findings),
                             "israf_kvts": round(sum(float(f.waste_kwh) for f in r["bundle"].findings), 1)} for r in results]}
    (out / "teslim_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    t_write = time.perf_counter() - t_w

    secs = time.perf_counter() - t0
    import numpy, openpyxl as _ox, starlette  # noqa: E401 — versiyalar jurnal üçün
    info = {
        "status": "OK", "baslandi": started, "muddet_san": f"{secs:.1f}",
        "merheleler": f"ön yoxlama {t_pre:.1f} san · " + " · ".join(
            f"{r['spec']['ad']}: " + ", ".join(f"{k} {v:.1f}" for k, v in r["seconds"].items()) + f" (model keşi: {r['cache']})" for r in results)
            + f" · yazma {t_write:.1f} san",
        "dataset": str(p.resolve()), "dataset_sha1": rep.get("sha1"), "on_yoxlama": rep.get("status"),
        "giris_yolu": "orijinal fayl" if rep["birbasa"] else "kanonik CSV (_giris/)",
        "binalar": "; ".join(f"{r['spec']['ad']}: {len(r['bundle'].findings)} tapıntı, {_n(sum(float(f.waste_kwh) for f in r['bundle'].findings))} kVt·s" for r in results),
        "cedvel_setir": len(rows), "kesildi": cut["kesildi"],
        "muherrik_kesdi": kesilme_metni(cut) or "yox", "dovr_gun": dovr_gun(results),
        "fayllar": f"{XLSX_NAME} ({', '.join(SHEETS)}), {CSV_NAME}; rəsmi (7 sütun): {RESMI_XLSX}, {RESMI_CSV}",
        "qenaet_cem_kvts": " / ".join(_n(x) for x in xinfo["qenaet_cem_kwh"]) + " (aşağı / mərkəz / yuxarı)",
        "qenaet_cem_azn": " / ".join(_n(x) for x in xinfo["qenaet_cem_azn"]),
        **version_info(),
        "muherrik": f"{voltiz_engine.engine_name()} (engine_eg {voltiz_engine.SOURCE_COMMIT[:7]})",
        "python": f"{platform.python_version()} ({sys.executable})", "platforma": platform.platform(),
        "paketler": f"numpy {numpy.__version__}, pandas {pd.__version__}, openpyxl {_ox.__version__}, starlette {starlette.__version__}",
        "env": ", ".join(f"{k}={os.environ[k]}" for k in ("VOLTIZ_ENGINE", "VOLTIZ_MODEL_CACHE", "VOLTIZ_SERIAL") if k in os.environ) or "defolt",
    }
    for i, w in enumerate(warns, 1):
        info[f"XEBERDARLIQ_{i}"] = w
    write_log(out / "run_log.txt", info)
    return {"out_dir": out, "rows": rows, "cut": cut, "results": results, "report": rep, "seconds": secs, "manifest": manifest,
            "qenaet": xinfo, "xeberdarliq": warns}
