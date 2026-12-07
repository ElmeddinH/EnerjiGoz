"""EnerjiGöz — komanda sətri.

İstifadə:
    python run.py <data.xlsx|data.csv> [--out outputs] [--building "A binası"] [--fast]

Nəticələr (outputs/):
    Tapintilar_cedveli.xlsx  RƏSMİ TƏHVİL CƏDVƏLİ (tapşırığın formatı) + ətraflı, qənaət, hökm vərəqləri
    Tapintilar_cedveli.csv   eyni cədvəl CSV kimi
    alerts.csv            hər israf epizodu: tarixlər, səbəb, ciddilik, kVt·saat, AZN
    alerts.txt            operatora gedəcək xəbərdarlıq mesajları (Telegram/e-poçt mətni)
    savings_summary.csv   RƏSMİ qənaət: tapıntılar üzrə geriyə test (konservativ / baza / tavan) — slayd rəqəmləri bunlardır
    qenaet_aktlari.csv    hər tapıntı üçün qənaət aktı (IPMVP Seçim C, bağlandıqdan sonra ölçülmüş)
    canli_muherrik_qenaet.csv, canli_muherrik_epizodlar.csv  gündəlik xəbərdarlıq mühərrikinin öz geriyə testi (yalnız müqayisə)
    model.json            baza modelin parametrləri və ASHRAE Guideline 14 göstəriciləri
    avadanliq_simulyasiyasi.csv  6 avadanlıq qrupunun saatlıq simulyasiya olunmuş yükü (12 mərtəbə × 55 otaq bina modeli)
    daily.csv             gündəlik faktiki/baza/artıq cədvəli
"""
import argparse
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')

from enerjigoz import building, export, findings, mv, pipeline  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='EnerjiGöz: israfı tap, səbəbini de, qənaəti hesabla')
    ap.add_argument('data')
    ap.add_argument('--out', default='outputs')
    ap.add_argument('--building', default='A binası')
    ap.add_argument('--fast', action='store_true', help='tapıntılar üçün ikinci keçidi (modelin yenidən qurulması) ötür')
    ap.add_argument('--equipment', help='avadanlıqlar üzrə illik istehlak faylı (.xlsx); verilməsə 2025 payları')
    ap.add_argument('--area', type=float, help='sahə, m² (verilməsə fayl başlığından və ya 18 600)')
    ap.add_argument('--floors', type=int, default=building.FLOORS)
    ap.add_argument('--rooms', type=int, default=building.ROOMS_PER_FLOOR, help='hər mərtəbədə otaq sayı')
    a = ap.parse_args()
    bld = building.Building(area_m2=a.area or building.read_area(a.data) or building.AREA_M2, floors=a.floors, rooms_per_floor=a.rooms)
    if a.equipment:
        sh = building.read_shares(a.equipment)
        if sh:
            bld.shares, bld.shares_source = sh, f'alt-sayğac payları ({os.path.basename(a.equipment)})'
        else:
            print(f'Xəbərdarlıq: {a.equipment} faylından avadanlıq payları oxunmadı, 2025 payları istifadə olunur')
    t = time.time()
    r = pipeline.run(a.data, a.building)
    os.makedirs(a.out, exist_ok=True)
    cols = ['building', 'seg', 'start', 'alarm', 'end', 'days', 'code', 'title', 'severity',
            'excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp', 'zone']
    r.alerts[cols].round({c: 1 for c in ('excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp')}).to_csv(os.path.join(a.out, 'alerts.csv'), index=False, encoding='utf-8-sig')
    with open(os.path.join(a.out, 'alerts.txt'), 'w', encoding='utf-8') as f:
        for m in r.alerts.message:
            f.write(m + '\n\n')
    # gündəlik xəbərdarlıq mühərrikinin geriyə testi — rəsmi rəqəm DEYİL (rəsmi: savings_summary.csv, aşağıda)
    r.summary.round(1).to_csv(os.path.join(a.out, 'canli_muherrik_qenaet.csv'), index=False, encoding='utf-8-sig')
    r.per_episode.round(1).to_csv(os.path.join(a.out, 'canli_muherrik_epizodlar.csv'), index=False, encoding='utf-8-sig')
    r.daily.drop(columns=[c for c in r.daily.columns if c.startswith('r') and c[1:].isdigit()]) \
        .round({c: 2 for c in ('kwh', 'base', 'excess', 'var', 'temp', 'z')}).to_csv(os.path.join(a.out, 'daily.csv'), index=False, encoding='utf-8-sig')
    model = {k: {'coef': {kk: float(vv) for kk, vv in m.coef.items()}, 'sigma_kwh': m.sigma}
             for k, m in r.bl.models.items()}
    model['validation'] = r.bl.metrics
    model['weekend_check'] = {k: v for k, v in r.weekend.items() if k != 'daily_kwh'}
    with open(os.path.join(a.out, 'model.json'), 'w', encoding='utf-8') as f:
        json.dump(model, f, ensure_ascii=False, indent=2, default=str)

    print(f'EnerjiGöz — {a.building}: {len(r.df)} saat oxundu, model {r.bl.metrics["WH"]["cvrmse_pct"]:.1f}% CV(RMSE) (iş saatları)')
    big = r.alerts[r.alerts.severity != 'məlumat']
    print('--- Canlı xəbərdarlıq mühərriki (gündəlik, yalnız o günə qədərki data). RƏSMİ rəqəmlər aşağıdadır ---')
    print(f'{len(big)} əhəmiyyətli israf epizodu (+{len(r.alerts) - len(big)} kiçik siqnal):')
    for _, x in big.iterrows():
        print(f'  {x.start:%d.%m}–{x.end:%d.%m}  {x.severity:7s}  {pipeline.fmt(x.excess_kwh):>7s} kVt·saat  {x.title}')
    w = r.weekend
    if w.get('significant'):
        print(f'Təkrarlanan: qeyri-iş günləri iş günü gecəsindən +{w["gap_kw"]:.1f} kVt yüksək → ≈{pipeline.fmt(w["excess_kwh_year"])} kVt·saat/il '
              f'(gecə fərqi {w["months"]} ayın {w["months_positive"]}-də müsbət)')
    elif w['days']:
        print(f'Təkrarlanan: qeyri-iş günü fərqi əhəmiyyətli deyil ({w["gap_kw"]:+.1f} kVt, {w["months_positive"]}/{w["months"]} ay müsbət) — israf sayılmır')
    else:
        print('Təkrarlanan: datada qeyri-iş günü yoxdur, müqayisə aparılmadı')
    print('Mühərrikin öz geriyə testi (müqayisə üçün, slayda getmir):')
    for _, s in r.summary.iterrows():
        print(f'  {s.scenario:12s} {pipeline.fmt(s.total_kwh):>7s} kVt·saat  {pipeline.fmt(s.azn):>6s} AZN  {s.t_co2:5.1f} t CO2')
    # ---- rəsmi tapıntılar cədvəli
    fd = findings.analyze(r.df, r.bl, two_pass=not a.fast, bld=bld)
    if fd.bld is not None and fd.bld.sim is not None:
        sim = fd.bld.sim.round(2).copy(); sim.insert(0, 'ts', r.df.ts.values)
        sim.columns = ['ts'] + [building.GROUP_NAME[c] for c in sim.columns[1:]]
        sim.to_csv(os.path.join(a.out, 'avadanliq_simulyasiyasi.csv'), index=False, encoding='utf-8-sig')
        b = fd.bld
        print(f"Bina: {b.area_m2:,.0f} m², {b.floors} mərtəbə × {b.rooms_per_floor} otaq = {b.rooms} otaq (≈{b.room_area:.0f} m²); "
              f"EUI {r.df.kwh.sum() / b.area_m2:.1f} kVt·saat/m²·il".replace(',', ' '))
        if 'r2' in b.fit:
            print(f"Avadanlıq iş saatları simulyasiyası: R²={b.fit['r2']:.2f}; paylar (sayğac → simulyasiya): " +
                  ', '.join(f"{building.SHORT[g]} {b.fit['share_meter'][g] * 100:.0f}→{b.fit['share_sim'][g] * 100:.0f}%" for g, _, _ in building.GROUPS))
    xp = os.path.join(a.out, 'Tapintilar_cedveli.xlsx')
    export.to_xlsx(fd, xp)
    fd.official().to_csv(os.path.join(a.out, 'Tapintilar_cedveli.csv'), index=False, encoding='utf-8-sig')
    print()
    print('=' * 100)
    print(f'RƏSMİ TAPINTILAR CƏDVƏLİ → {os.path.abspath(xp)}')
    print(fd.verdict)
    for i, x in enumerate(fd.table.itertuples(), 1):
        print(f'  {i:2d}. {x.start:%Y-%m-%d} – {x.end:%Y-%m-%d}  {x.part:14s} {pipeline.fmt(x.kwh):>7s} kVt·saat  [{x.confidence}]  {x.cause[:70]}')
        if getattr(x, 'physical', ''):
            print(f'      ↳ {x.physical[:150]}')
    if len(fd.table):
        at = mv.acts(fd)
        print('Qənaət aktları (bağlandıqdan sonra ölçülmüş, IPMVP Seçim C):')
        for x in at.itertuples():
            extra = f"{x.post_days} gün sonra gündə {x.post_daily:+.0f} kVt·saat → ölçülmüş qənaət {pipeline.fmt(x.avoided_kwh)} kVt·saat" \
                if x.status not in ('davam edir', 'gözlənilir') else ''
            print(f'  {x.no:2d}. {x.status:13s} {extra}')
    ss = export.savings_summary(fd)
    ss.to_csv(os.path.join(a.out, 'savings_summary.csv'), index=False, encoding='utf-8-sig')
    if len(fd.table):
        mv.act_table(fd).to_csv(os.path.join(a.out, 'qenaet_aktlari.csv'), index=False, encoding='utf-8-sig')
    print('RƏSMİ QƏNAƏT (tapıntılar üzrə geriyə test; slayd/Excel/nitqdə bu rəqəmlər):')
    for _, x in ss.iterrows():
        print(f"  {x['Ssenari']:20s} {pipeline.fmt(x['Qənaət, kVt·saat/il']):>7s} kVt·saat  {pipeline.fmt(x['AZN/il']):>6s} AZN  {x['t CO₂/il']:5.1f} t CO2")
    print('=' * 100)
    print(f'Nəticələr: {os.path.abspath(a.out)}  ({time.time() - t:.0f} san)')


if __name__ == '__main__':
    main()
