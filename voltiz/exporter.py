"""Rəsmi Hakaton Excel İxracatçısı (7 sütun, <=25 sətir) və Tam Çoxvərəqli M&V Analitik Hesabat İxracı."""
from __future__ import annotations

import io
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from .baseline import BaselineModel
from .forensics import ForensicsBundle
from .ingest import BuildingDataset


def _autosize_columns(ws) -> None:
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 13), 58)


def build_official_hackathon_xlsx(bundle: ForensicsBundle) -> bytes:
    """Rəsmi hakaton formatında (№, Başlanğıc tarixi, Son tarix, Günün hissəsi, Artıq istehlak, Ehtimal olunan səbəb, Sübut) .xlsx."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tapıntılar"

    hdr_fill = PatternFill("solid", fgColor="0F172A")
    hdr_font = Font(bold=True, color="FFFFFF")

    df = bundle.official_dataframe()
    for c_idx, col_name in enumerate(df.columns, start=1):
        cell = ws.cell(1, c_idx, col_name)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r_idx, row in enumerate(df.itertuples(index=False), start=2):
        for c_idx, val in enumerate(row, start=1):
            c = ws.cell(r_idx, c_idx, val)
            if c_idx == 5:
                c.number_format = "#,##0"
            c.alignment = Alignment(vertical="top", wrap_text=(c_idx >= 6))

    _autosize_columns(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_full_enterprise_xlsx(
    bds: BuildingDataset,
    model: BaselineModel,
    bundle: ForensicsBundle,
    mv_data: dict[str, Any],
) -> bytes:
    wb = openpyxl.Workbook()
    hdr_fill = PatternFill("solid", fgColor="0F172A")
    hdr_font = Font(bold=True, color="FFFFFF")

    # 1. Rəsmi Tapıntılar
    ws1 = wb.active
    ws1.title = "Rəsmi_Tapıntılar"
    df_off = bundle.official_dataframe()
    for c_i, name in enumerate(df_off.columns, 1):
        c = ws1.cell(1, c_i, name)
        c.fill = hdr_fill
        c.font = hdr_font
    for r_i, row in enumerate(df_off.itertuples(index=False), 2):
        for c_i, val in enumerate(row, 1):
            ws1.cell(r_i, c_i, val)

    # 2. IPMVP Qənaət Aktları
    ws2 = wb.create_sheet("IPMVP_Qənaət_Aktları")
    act_headers = [
        "№", "Başlanğıc", "Son", "Günün hissəsi", "İsraf, kVt·saat",
        "Əvvəl, kVt·saat/gün", "Müdaxilə tarixi", "Ölçülən gün",
        "Sonra, kVt·saat/gün", "Status", "Təsdiqlənmiş Qənaət, kVt·saat", "AZN"
    ]
    for c_i, h in enumerate(act_headers, 1):
        c = ws2.cell(1, c_i, h)
        c.fill = hdr_fill
        c.font = hdr_font
    for r_i, a in enumerate(mv_data["acts"], 2):
        vals = [
            a["no"], a["start"], a["end"], a["part"], a["waste_kwh"],
            a["pre_daily_kwh"], a["intervention_date"] or "—", a["post_days"],
            a["post_daily_kwh"] if a["post_daily_kwh"] is not None else "—",
            a["status"], a["avoided_measured_kwh"], a["avoided_measured_azn"],
        ]
        for c_i, v in enumerate(vals, 1):
            ws2.cell(r_i, c_i, v)

    # 3. Ssenarilər & ROI
    ws3 = wb.create_sheet("Ssenarilər_ROI")
    sc_headers = ["Ssenari", "Qənaət, kVt·saat/il", "İllik Pay, %", "Elektrik, AZN/il", "Qaz Bonusu, AZN/il", "Cəmi, AZN/il", "Geri ödəmə, ay", "CO₂, t/il"]
    for c_i, h in enumerate(sc_headers, 1):
        c = ws3.cell(1, c_i, h)
        c.fill = hdr_fill
        c.font = hdr_font
    for r_i, s in enumerate(mv_data["scenarios"], 2):
        vals = [
            s["label"], s["kwh"], s["share_of_annual_pct"], s["electricity_azn"],
            s["gas_bonus_azn"], s["total_azn"], s["payback_months"] or "—", s["co2_tonnes"],
        ]
        for c_i, v in enumerate(vals, 1):
            ws3.cell(r_i, c_i, v)

    # 4. ASHRAE Guideline 14 Model
    ws4 = wb.create_sheet("ASHRAE_G14_Model")
    m_headers = ["Rejim", "Saat sayı", "CV(RMSE), %", "NMBE, %", "R²", "ASHRAE G14 Status"]
    for c_i, h in enumerate(m_headers, 1):
        c = ws4.cell(1, c_i, h)
        c.fill = hdr_fill
        c.font = hdr_font
    for r_i, rk in enumerate(["WH", "WO", "NW", "overall"], 2):
        if rk not in model.validation:
            continue
        mv_r = model.validation[rk]
        vals = [rk, mv_r["hours"], mv_r["cvrmse_pct"], mv_r["nmbe_pct"], mv_r["r2"], "PASS" if mv_r["ashrae_pass"] else "FAIL"]
        for c_i, v in enumerate(vals, 1):
            ws4.cell(r_i, c_i, v)

    # 5. EEİS & BES Pasport
    ws5 = wb.create_sheet("EEİS_BES_Pasport")
    pp = mv_data["passport"]
    ag = bool(getattr(bds, "area_given", True))  # T32 Q4: sahə verilməyibsə m²-dən asılı göstəricilər «—» (şərti 18 600-dən deyil)
    p_rows = [
        ("Obyekt", pp["building_name"]),
        ("Sahə, m²", pp["area_m2"] if ag else "— (verilməyib)"),
        ("İllik elektrik sərfiyyatı, kVt·saat", pp["annual_kwh"]),
        ("Neft ekvivalenti, ton n.e.", pp["ton_oil_equiv"]),
        ("Cari EUI, kVt·saat/m²·il", pp["current_eui"] if ag else "—"),
        ("Cari BES Sinifi", pp["current_grade"] if ag else "—"),
        ("Optimallaşmış EUI, kVt·saat/m²·il", pp["optimized_eui"] if ag else "—"),
        ("Optimallaşmış BES Sinifi", pp["optimized_grade"] if ag else "—"),
        ("Qanun 359-VIQ Enerji Meneceri", "Bəli" if pp["law_359_mandatory_manager"] else "Xeyr"),
        ("Qanun 359-VIQ Əsas", pp["law_359_reason"]),
        ("Enerji Effektivliyi Fondu", pp["eef_20pct_analysis"]["recommendation"]),
    ]
    for r_i, (k_txt, v_txt) in enumerate(p_rows, 1):
        ws5.cell(r_i, 1, k_txt).font = Font(bold=True)
        ws5.cell(r_i, 2, v_txt)

    for sheet in wb.worksheets:
        _autosize_columns(sheet)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
