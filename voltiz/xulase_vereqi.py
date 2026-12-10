"""Excel "Xülasə" vərəqi: KPI-lar (tapıntı sayı, itki kVt·s və %, AZN, CO₂) + Pareto ilk 3 + openpyxl-in doğma bar qrafiki.

`meta` (hamısı opsionaldır): {"obyekt": "A binası", "illik_kwh": 1 200 000, "tarif": 0.125, "dovr_gun": 365, "kesilme": "…"}.
T31b: dovr_gun < 330 → «illik» əvəzinə «dövr üzrə (N gün)» (rəqəm çevrilmir); kesilme — >25 tapıntı kəsilməsinin dürüst mətni.
`illik_kwh` yoxdursa faiz "—" göstərilir. Tarif yoxdursa `forensics.TARIFF_COMMERCIAL`; CO₂ — `config.CO2_KG_PER_KWH`.
"""
from __future__ import annotations

from typing import Any

from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill

from .config import CO2_KG_PER_KWH
from .forensics import TARIFF_COMMERCIAL
from .deyer_yoxla import dovr_ifadesi
from .izah import _get, num, tip_adi

SHEET = "Xülasə"
TOP_N = 3
_DASH = "—"
_HDR_FILL = PatternFill("solid", fgColor="0F172A")


def xulase_hesabla(tapintilar: list[Any] | None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = meta or {}
    tarif = num(meta.get("tarif"))
    tarif = tarif if tarif is not None else TARIFF_COMMERCIAL
    items = []
    for t in tapintilar or []:
        w = num(_get(t, "waste_kwh"))
        items.append({"no": _get(t, "no"), "tip": tip_adi(_get(t, "code")), "kwh": w if w is not None and w > 0 else 0.0})
    toplam = sum(i["kwh"] for i in items)
    illik = num(meta.get("illik_kwh"))
    top = sorted(items, key=lambda i: -i["kwh"])[:TOP_N]
    kum = 0.0
    for i in top:
        kum += i["kwh"]
        i["pay"] = i["kwh"] / toplam * 100.0 if toplam > 0 else None
        i["kum"] = kum / toplam * 100.0 if toplam > 0 else None
    return {
        "say": len(items), "kwh": toplam,
        "pct": toplam / illik * 100.0 if illik and illik > 0 else None,
        "azn": toplam * tarif, "co2": toplam * CO2_KG_PER_KWH / 1000.0,
        "top": top, "obyekt": str(meta.get("obyekt") or "").strip(), "tarif": tarif,
        "dovr": dovr_ifadesi(meta.get("dovr_gun")), "kesilme": str(meta.get("kesilme") or "").strip(),
    }


def xulase_vereqi_yaz(wb: Any, tapintilar: list[Any] | None, meta: dict[str, Any] | None = None) -> Any:
    h = xulase_hesabla(tapintilar, meta)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET, 0)
    ws["A1"] = "Xülasə" + (f" — {h['obyekt']}" if h["obyekt"] else "")
    ws["A1"].font = Font(bold=True, size=14)
    for r, (k, v, fmt) in enumerate([
        ("Tapıntı sayı", h["say"], "0"),
        ("İtki, kVt·s", h["kwh"], "#,##0"),
        (f"İtki, {h['dovr'] or 'illik'} sərfiyyatın %-i", h["pct"] if h["pct"] is not None else _DASH, "0.0"),
        (f"İtki, AZN (tarif {h['tarif']:g})", h["azn"], "#,##0"),
        (f"CO₂, t (əmsal {CO2_KG_PER_KWH:g} kq/kVt·s)", h["co2"], "#,##0.0"),
    ], 3):
        ws.cell(r, 1, k).font = Font(bold=True)
        c = ws.cell(r, 2, round(v, 2) if isinstance(v, float) else v)
        c.number_format = fmt
        c.alignment = Alignment(horizontal="right")
    if h["kesilme"]:  # T31b: mühərrik > 25 tapıntını kəsibsə — dürüst say
        ws["A8"] = f"Cədvəl kəsilib: {h['kesilme']}"
        ws["A8"].font = Font(italic=True, color="B8502F")
    if not h["say"]:
        ws["A9"] = "Anomaliya aşkarlanmadı"
        ws["A9"].font = Font(bold=True, color="2E7D4F")
    else:
        ws["A9"] = f"Pareto: ən böyük {min(TOP_N, h['say'])} tapıntı"
        ws["A9"].font = Font(bold=True)
        for i, t in enumerate(["Tapıntı", "İtki, kVt·s", "Pay, %", "Yığma pay, %"], 1):
            c = ws.cell(10, i, t)
            c.fill, c.font = _HDR_FILL, Font(bold=True, color="FFFFFF")
        for r, t in enumerate(h["top"], 11):
            ws.cell(r, 1, f"№{t['no']} · {t['tip']}" if t["no"] is not None else t["tip"])
            ws.cell(r, 2, round(t["kwh"], 1)).number_format = "#,##0"
            ws.cell(r, 3, round(t["pay"], 1) if t["pay"] is not None else _DASH)
            ws.cell(r, 4, round(t["kum"], 1) if t["kum"] is not None else _DASH)
        last = 10 + len(h["top"])
        ch = BarChart()
        ch.type, ch.title = "col", "İtkinin ən böyük tapıntıları, kVt·s"
        ch.y_axis.title, ch.legend = "kVt·s", None
        ch.add_data(Reference(ws, min_col=2, min_row=10, max_row=last), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=11, max_row=last))
        ch.height, ch.width = 8, 16
        ws.add_chart(ch, "F3")
    ws.column_dimensions["A"].width = 44
    for col in "BCD":
        ws.column_dimensions[col].width = 16
    return ws
