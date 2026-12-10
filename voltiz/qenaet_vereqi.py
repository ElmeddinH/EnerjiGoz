"""Excel "Qənaət" vərəqi — tapıntı üzrə qənaət aralığı, AZN, CO₂, sensor xərci, geri ödəmə.

Qənaət metodları (hər ikisi mövcud kodun nəticəsidir, yeni formul yoxdur):
  "interval"  — Voltİz IPMVP geriyə testi: `mv_esco.compute_mv_and_passport` → `episode_breakdown[].avoided_cons_kwh / avoided_base_kwh`
                (konservativ / baza). A 2025: cəmi 36 504 – 61 654 kVt·s.  Aşağı = konservativ, yuxarı = baza, mərkəz = orta.
  "enerjigoz" — EnerjiGöz `engine_eg/findings.py:619 savings()` → `avoided_konservativ / avoided_baza`
                (main-də 49 273 / 79 905). `eg_qenaet_hesabla(bds)` onu hesablayır (mühərrik adapteri bu sütunları atır).
Tapıntıya ssenari məlumatı çatmırsa (nə tapıntıda, nə `mv_data`/`eg_savings`-də): qənaət xanaları "—", CƏM-ə daxil edilmir,
"Əminlik" = "ssenari yoxdur — qənaətə daxil edilməyib". `waste_kwh` heç vaxt qənaət kimi işlənmir.
`mv_data` yeni datasetdə də (tədbir aktı/DB boş) hər tapıntı üçün yaranır: `mv_esco` ep_rows-u tədbirdən asılı olmadan qurur.

Tarif — `forensics.TARIFF_COMMERCIAL`; CO₂ — `config.CO2_KG_PER_KWH`; sensor qiyməti — `komanda.read_sensors` (data/norma/sensorlar.csv).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl.styles import Alignment, Font, PatternFill

from .config import CO2_KG_PER_KWH
from .forensics import FAULT_CATALOG, TARIFF_COMMERCIAL
from .izah import _get, num, tip_adi

SHEET = "Qənaət"
METODLAR = ("interval", "enerjigoz")
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
TEDBIR_MAX = 160
HEADERS = [
    "№", "Tip", "İtki, kVt·s",
    "Qənaət aşağı, kVt·s", "Qənaət mərkəz, kVt·s", "Qənaət yuxarı, kVt·s",
    "AZN aşağı", "AZN mərkəz", "AZN yuxarı", "CO₂, t",
    "Tədbir", "Sensor xərci, AZN", "Geri ödəmə, ay", "Əminlik",
]
_DASH = "—"


def _date_key(x: Any) -> str:
    return str(x)[:10] if x is not None else ""


def mv_qenaet_xerite(mv_data: dict[str, Any] | None) -> dict[Any, dict[str, float]]:
    """"interval": `mv_data["episode_breakdown"]` → {tapıntı №: {cons, base}}."""
    out: dict[Any, dict[str, float]] = {}
    for r in (mv_data or {}).get("episode_breakdown", []) or []:
        c, b = num(r.get("avoided_cons_kwh")), num(r.get("avoided_base_kwh"))
        if c is not None and b is not None:
            out[r.get("no")] = {"cons": c, "base": b}
    return out


def eg_qenaet_hesabla(bds: Any) -> list[dict[str, Any]]:
    """"enerjigoz": EnerjiGöz `savings()` nəticəsi (~20 san, keşsiz). Qaytarır: [{start, code, avoided_konservativ, avoided_baza}]."""
    from . import engine  # gec import: ağır modullar
    from .engine_eg import findings as eg_findings

    df = bds.df[["ts", "date", "h", "kwh", "temp", "occ", "work"]].copy()
    fd = eg_findings.analyze(df, bld=engine._eg_building(bds))
    return [{"start": str(s.start)[:10], "code": str(s.code),
             "avoided_konservativ": float(s.avoided_konservativ), "avoided_baza": float(s.avoided_baza)}
            for s in fd.savings.itertuples()]


def _eg_xerite(eg_savings: list[dict[str, Any]] | None) -> dict[tuple[str, str], dict[str, float]]:
    out: dict[tuple[str, str], dict[str, float]] = {}
    for r in eg_savings or []:
        c, b = num(r.get("avoided_konservativ")), num(r.get("avoided_baza"))
        if c is not None and b is not None:
            out[(_date_key(r.get("start")), str(r.get("code")))] = {"cons": c, "base": b}
    return out


def _tedbir(kod: str, katalog: dict[str, Any]) -> str:
    todo = (katalog.get(kod) or {}).get("ne_etmeli") or (FAULT_CATALOG.get(kod) or {}).get("checklist") or []
    s = str(todo[0]).strip() if todo else ""
    if not s:
        return _DASH
    return s if len(s) <= TEDBIR_MAX else s[:TEDBIR_MAX - 1].rstrip() + "…"


def qenaet_hesabla(tapintilar: list[Any] | None, metod: str = "interval", *, mv_data: dict[str, Any] | None = None,
                   eg_savings: list[dict[str, Any]] | None = None, tarif: float | None = None,
                   data_dir: Path | str | None = None, dovr_gun: int | None = None) -> dict[str, Any]:
    """Sətirlər + cəm. Sıfıra bölmə yoxdur; qənaət/xərc yoxdursa geri ödəmə None (yazılışda '—').
    T31b: dovr_gun < 330 (natamam il) — qənaət dövr üzrədir; geri ödəmə illik qənaət tələb edir → None (rəqəm çevrilmir)."""
    from .deyer_yoxla import dovr_ifadesi
    natamam = dovr_ifadesi(dovr_gun) is not None
    if metod not in METODLAR:
        raise ValueError(f"naməlum qənaət metodu: {metod!r} (mümkün: {', '.join(METODLAR)})")
    from . import komanda  # gec import

    tarif = num(tarif) if num(tarif) is not None else TARIFF_COMMERCIAL
    ddir = Path(data_dir) if data_dir else DATA_DIR
    try:
        sensors = komanda.read_sensors(ddir).get("items", [])
        katalog = komanda.read_katalog(ddir).get("items", {})
    except Exception:  # komanda faylları opsionaldır
        sensors, katalog = [], {}
    mv_map, eg_map = mv_qenaet_xerite(mv_data), _eg_xerite(eg_savings)

    rows: list[dict[str, Any]] = []
    for t in tapintilar or []:
        kod = str(_get(t, "code", "") or "").strip()
        waste = num(_get(t, "waste_kwh"))
        waste = waste if waste is not None and waste > 0 else 0.0
        if metod == "interval":
            c, b = num(_get(t, "avoided_cons_kwh")), num(_get(t, "avoided_base_kwh"))
            sc = {"cons": c, "base": b} if c is not None and b is not None else mv_map.get(_get(t, "no"))
        else:
            c, b = num(_get(t, "avoided_konservativ")), num(_get(t, "avoided_baza"))
            sc = ({"cons": c, "base": b} if c is not None and b is not None
                  else eg_map.get((_date_key(_get(t, "start")), kod)))
        if sc:
            lo, hi = max(0.0, min(sc["cons"], sc["base"])), max(0.0, max(sc["cons"], sc["base"]))
            mid = (lo + hi) / 2.0
        else:
            lo = mid = hi = None
        sens = komanda.sensors_for(kod, sensors) if sensors else []
        sensor_azn = sum(num(s.get("texmini_qiymet_azn")) or 0.0 for s in sens)
        conf = str(_get(t, "confidence", "") or "").strip() or _DASH
        rows.append({
            "no": _get(t, "no"), "tip": tip_adi(kod), "kod": kod, "waste": waste,
            "kwh": (lo, mid, hi),
            "azn": (None, None, None) if sc is None else (lo * tarif, mid * tarif, hi * tarif),
            "co2": None if sc is None else mid * CO2_KG_PER_KWH / 1000.0,
            "tedbir": _tedbir(kod, katalog), "sensor_azn": sensor_azn,
            "payback": None if sc is None or natamam else _payback(sensor_azn, mid * tarif),
            "emin": "ssenari yoxdur — qənaətə daxil edilməyib" if sc is None else conf, "ssenari_yox": sc is None,
        })
    ok = [r for r in rows if not r["ssenari_yox"]]  # CƏM yalnız ssenarisi olan tapıntılardan
    cem = {
        "waste": sum(r["waste"] for r in rows),
        "kwh": tuple(sum(r["kwh"][i] for r in ok) for i in range(3)),
        "azn": tuple(sum(r["azn"][i] for r in ok) for i in range(3)),
        "co2": sum(r["co2"] for r in ok), "sensor_azn": sum(r["sensor_azn"] for r in ok),
        "ssenarili": len(ok),
    }
    cem["payback"] = None if natamam else _payback(cem["sensor_azn"], cem["azn"][1])
    return {"metod": metod, "tarif": tarif, "rows": rows, "cem": cem, "dovr_gun": dovr_gun if natamam else None}


def _payback(sensor_azn: float, azn_mid_yearly: float) -> float | None:
    """Ay = sensor xərci ÷ aylıq qənaət. Qənaət və ya xərc 0-dırsa None (sıfıra bölmə yoxdur)."""
    if azn_mid_yearly > 0 and sensor_azn > 0:
        return sensor_azn / (azn_mid_yearly / 12.0)
    return None


def _hdr(ws, row: int = 1) -> None:
    for i, h in enumerate(HEADERS, 1):
        c = ws.cell(row, i, h)
        c.fill, c.font = PatternFill("solid", fgColor="0F172A"), Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def qenaet_vereqi_yaz(wb: Any, tapintilar: list[Any] | None, metod: str = "interval", *, mv_data: dict[str, Any] | None = None,
                      eg_savings: list[dict[str, Any]] | None = None, tarif: float | None = None,
                      data_dir: Path | str | None = None, dovr_gun: int | None = None) -> Any:
    """`wb`-yə "Qənaət" vərəqi əlavə edir (varsa əvəz edir) və vərəqi qaytarır."""
    h = qenaet_hesabla(tapintilar, metod, mv_data=mv_data, eg_savings=eg_savings, tarif=tarif, data_dir=data_dir, dovr_gun=dovr_gun)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET)
    _hdr(ws)
    if not h["rows"]:
        ws.cell(2, 1, "Anomaliya aşkarlanmadı").font = Font(bold=True)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(HEADERS))
        _finish(ws, h)
        return ws

    def put(r: int, row: dict[str, Any], bold: bool = False) -> None:
        d = lambda v: _DASH if v is None else v  # noqa: E731
        no_sc = row.get("ssenari_yox", False)
        vals = [d(row["no"]), row["tip"], row["waste"], *map(d, row["kwh"]), *map(d, row["azn"]), d(row["co2"]),
                row["tedbir"], _DASH if no_sc else row["sensor_azn"], d(row["payback"]), row["emin"]]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, round(v, 2) if isinstance(v, float) else v)
            c.alignment = Alignment(vertical="top", wrap_text=(i in (2, 11, 14)))
            if bold:
                c.font = Font(bold=True)
            if i in (3, 4, 5, 6, 7, 8, 9, 12):
                c.number_format = "#,##0"
            elif i in (10, 13):
                c.number_format = "#,##0.0"

    for r, row in enumerate(h["rows"], 2):
        put(r, row)
    cem = h["cem"]
    put(len(h["rows"]) + 2, {"no": _DASH, "tip": "CƏM", "waste": cem["waste"], "kwh": cem["kwh"], "azn": cem["azn"], "co2": cem["co2"],
                             "tedbir": "", "sensor_azn": cem["sensor_azn"], "payback": cem["payback"], "emin": ""}, bold=True)
    _finish(ws, h)
    return ws


def _finish(ws: Any, h: dict[str, Any]) -> None:
    n = len(h["rows"]) + (2 if h["rows"] else 1)
    qeyd = ("Geri ödəmə yalnız monitorinq sensorlarının xərcinə görədir; təmir/avadanlıq xərci daxil deyil. "
            "Aşağı/yuxarı = M&V konservativ/baza ssenarisi, mərkəz = orta. "
            f"Tarif {h['tarif'] * 100:g} qəpik/kVt·s, CO2 {CO2_KG_PER_KWH:g} kq/kVt·s.")
    if h["metod"] == "enerjigoz":
        qeyd = qeyd.replace("M&V konservativ/baza", "EnerjiGöz konservativ/baza")
    if h.get("dovr_gun"):  # T31b: natamam il — rəqəm çevrilmir
        qeyd += (f" Qənaət dövr üzrədir ({h['dovr_gun']} gün), il üzrə deyil; geri ödəmə il üzrə qənaət tələb etdiyi üçün "
                 "hesablanmır («—»).")
    ws.cell(n + 2, 1, qeyd).font = Font(italic=True, color="555555")
    widths = [6, 26, 13, 15, 15, 15, 11, 11, 11, 9, 60, 13, 12, 22]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"
