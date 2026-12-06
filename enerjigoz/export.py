"""Tapıntılar cədvəlinin təhvil formatında Excel/CSV ixracı."""
from __future__ import annotations

import io

import pandas as pd
from openpyxl.styles import Alignment

from . import building, mv
from .findings import TARIFF, Findings

CO2 = 0.632   # kq/kVt·saat, Azərbaycan 2025 (Ember / Our World in Data)


def savings_summary(fd: Findings) -> pd.DataFrame:
    s = fd.savings
    rows = []
    for name, col in (('baza', 'avoided_baza'), ('konservativ', 'avoided_konservativ')):
        k = float(s[col].sum()) if len(s) else 0.0
        rows.append({'Ssenari': name, 'Qənaət, kVt·saat/il': round(k), 'AZN/il': round(k * TARIFF),
                     't CO₂/il': round(k * CO2 / 1000, 1)})
    k = float(fd.table.kwh.sum()) if len(fd.table) else 0.0
    rows.append({'Ssenari': 'aşkar israf (tavan)', 'Qənaət, kVt·saat/il': round(k), 'AZN/il': round(k * TARIFF),
                 't CO₂/il': round(k * CO2 / 1000, 1)})
    return pd.DataFrame(rows)


def details(fd: Findings) -> pd.DataFrame:
    t = fd.table
    return pd.DataFrame({'№': range(1, len(t) + 1), 'Başlanğıc': t.start.dt.date, 'Son': t.end.dt.date, 'Günün hissəsi': t.part,
                         'kVt·saat': t.kwh.round(0), 'AZN': (t.kwh * TARIFF).round(0), 'Orta artıq, kVt': t.mean_kw.round(1),
                         'Gün': t.days, 'Saatlar': t.hours, 'Orta T, °C': t.temp.round(1), 'Kod': t.code,
                         'Etibarlılıq': t.confidence, 'Bal': t.score.round(1), 'Səbəb': t.cause, 'Sübut': t.evidence,
                         'Ehtimal olunan avadanlıq': t.get('equip', ''), 'Fiziki izah (mərtəbə/otaq)': t.get('physical', ''),
                         'Mühəndis yoxlaması': t.check})


def to_xlsx(fd: Findings, path_or_buffer=None):
    """path verilməsə bytes qaytarır (Streamlit yükləmə düyməsi üçün)."""
    buf = path_or_buffer or io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as xw:
        fd.official().to_excel(xw, sheet_name='Tapıntılar', index=False)
        details(fd).to_excel(xw, sheet_name='Ətraflı', index=False)
        sv = fd.savings.copy()
        sv.columns = ['Başlanğıc', 'Son', 'Günün hissəsi', 'Kod', 'İsraf, kVt·saat', 'Xəbərdarlıq günü',
                      'Qarşısı alınardı (baza)', 'Qarşısı alınardı (konservativ)'][:len(sv.columns)]
        sv.round(0).to_excel(xw, sheet_name='Qənaət (epizodlar)', index=False)
        savings_summary(fd).to_excel(xw, sheet_name='Qənaət (cəmi)', index=False)
        if len(fd.table):
            mv.act_table(fd).to_excel(xw, sheet_name='Qənaət aktları', index=False)
        if fd.bld is not None and fd.bld.fit.get('share_sim'):
            b = fd.bld
            summ = pd.DataFrame(list(b.summary(float(fd.hourly.kwh.sum())).items()), columns=['Göstərici', 'Dəyər'])
            summ.to_excel(xw, sheet_name='Bina və avadanlıq', index=False)
            st = building.share_table(b)
            st.to_excel(xw, sheet_name='Bina və avadanlıq', index=False, startrow=len(summ) + 2)
            pd.DataFrame({'Qeyd': [f"Avadanlıq iş saatları simulyasiyadır (ASHRAE 90.1 ofis qrafikləri məntiqi + binanın öz datası), "
                                   f"{b.shares_source} ilə kalibrlənib; saatlıq uyğunluq R²={b.fit['r2']:.2f}, CV(RMSE)={b.fit['cvrmse_pct']:.0f}%. "
                                   f"Sahə, 12 mərtəbə × 55 otaq təşkilatçının məlumatıdır; otaq sahəsi bərabər bölünüb."]}) \
                .to_excel(xw, sheet_name='Bina və avadanlıq', index=False, startrow=len(summ) + len(st) + 4)
        pd.DataFrame({'Hökm': [fd.verdict],
                      'Model (iş saatları) CV(RMSE), %': [round(fd.bl.metrics.get('WH', {}).get('cvrmse_pct', float('nan')), 1)],
                      'NMBE, %': [round(fd.bl.metrics.get('WH', {}).get('nmbe_pct', float('nan')), 2)]}) \
            .to_excel(xw, sheet_name='Hökm', index=False)
        widths = {'Tapıntılar': [5, 14, 14, 16, 14, 70, 90], 'Ətraflı': [5, 12, 12, 16, 10, 8, 10, 6, 30, 8, 16, 10, 8, 70, 90, 40, 70, 80],
                  'Bina və avadanlıq': [45, 22, 22], 'Qənaət aktları': [5, 12, 12, 16, 14, 16, 10, 14, 14, 14, 18, 10]}
        for sh, ws in xw.sheets.items():
            for i, col in enumerate(ws.columns):
                w = widths.get(sh, [])
                ws.column_dimensions[col[0].column_letter].width = w[i] if i < len(w) else 22
                for c in col[1:]:
                    c.alignment = Alignment(wrap_text=True, vertical='top')
            ws.freeze_panes = 'A2'
    if path_or_buffer is None:
        return buf.getvalue()
    return path_or_buffer
