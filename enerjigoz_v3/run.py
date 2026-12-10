"""EnerjiGöz — komanda sətri.

İstifadə:
    python run.py <data.xlsx|data.csv> [--out outputs] [--building "A binası"] [--table tapintilar.xlsx]

Nəticələr (outputs/):
    alerts.csv            hər israf epizodu: tarixlər, səbəb, ciddilik, kVt·saat, AZN
    alerts.txt            operatora gedəcək xəbərdarlıq mesajları (Telegram/e-poçt mətni)
    savings_summary.csv   3 ssenari üzrə illik qənaət (kVt·saat, AZN, t CO2)
    savings_by_episode.csv
    audit.csv             hər gün təkrarlanan israf (HVAC cədvəli, həftə sonu bloku, bayram, baza yükü pilləsi)
    model.json            baza modelin parametrləri və ASHRAE Guideline 14 göstəriciləri
    daily.csv             gündəlik faktiki/baza/artıq cədvəli

Tapıntılar cədvəli (rəsmi format, ən çox 25 sətir):
    --table PATH     .xlsx və ya .csv faylına yazır (enerjigoz/table.py)

Telegram (istəyə bağlı, internet lazımdır; qurulma: enerjigoz/notify.py):
    --telegram new   datanın son günü yaranan xəbərdarlıqları göndərir (hər axşam işə salmaq üçün)
    --telegram all   bütün xəbərdarlıqları göndərir (nümayiş üçün)
"""
import argparse
import json
import os
import sys
import time

import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

from enerjigoz import notify, pipeline, query, savings, table  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='EnerjiGöz: israfı tap, səbəbini de, qənaəti hesabla')
    ap.add_argument('data')
    ap.add_argument('--out', default='outputs')
    ap.add_argument('--building', default='A binası')
    ap.add_argument('--table', metavar='PATH', help='tapıntılar cədvəlini rəsmi formatda yaz (.xlsx və ya .csv)')
    ap.add_argument('--telegram', choices=['new', 'all'], help='xəbərdarlıqları Telegram-a göndər (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID)')
    a = ap.parse_args()
    t = time.time()
    try:
        r = pipeline.run(a.data, a.building)
    except ValueError as e:
        sys.exit(f'Fayl oxunmadı: {e}')
    for n in r.df.attrs.get('notes', []):
        print(f'ℹ️  {n}')
    os.makedirs(a.out, exist_ok=True)
    cols = ['building', 'seg', 'start', 'alarm', 'end', 'days', 'code', 'title', 'severity',
            'excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp', 'zone']
    r.alerts[cols].round({c: 1 for c in ('excess_kwh', 'excess_azn', 'mean_excess_kw', 'temp')}).to_csv(os.path.join(a.out, 'alerts.csv'), index=False, encoding='utf-8-sig')
    with open(os.path.join(a.out, 'alerts.txt'), 'w', encoding='utf-8') as f:
        for m in r.alerts.message:
            f.write(m + '\n\n')
        if r.baseload['detected']:
            f.write(pipeline.baseload_text(r.baseload, a.building) + '\n\n')
    r.summary.round(1).to_csv(os.path.join(a.out, 'savings_summary.csv'), index=False, encoding='utf-8-sig')
    r.per_episode.round(1).to_csv(os.path.join(a.out, 'savings_by_episode.csv'), index=False, encoding='utf-8-sig')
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
    print(f'{len(big)} əhəmiyyətli israf epizodu (+{len(r.alerts) - len(big)} kiçik siqnal):')
    for _, x in big.iterrows():
        print(f'  {x.start:%d.%m}–{x.end:%d.%m}  {x.severity:7s}  {pipeline.fmt(x.excess_kwh):>7s} kVt·saat  {x.title}')
    n_insp = int(r.alerts.inspection.notna().sum()) if len(r.alerts) else 0
    if n_insp:
        print(f'🔧 {n_insp} epizodda səbəb kataloqa uyğun deyil: mühəndis yoxlaması tələb olunur (alerts.txt)')
    if r.baseload['detected']:
        print(f"🔧 Gecə baza yükü {r.baseload['start']:%d.%m.%Y}-dən +{r.baseload['increase_kw']:.1f} kVt artıb: mühəndis yoxlaması (alerts.txt)")
    else:
        print(f"Gecə baza yükü sabitdir (≈{r.baseload['night_kw']:.0f} kVt), yavaş artım yoxdur")
    w = r.weekend
    aud_wk = next((f for f in (r.audit.findings if r.audit is not None else []) if f.kind == 'weekend'), None)
    if aud_wk is not None:
        print(f'Qeyri-iş günləri: şənbə/bazar iş saatlarında yük bayram günlərindən +{aud_wk.info["gap_kw"]:.1f} kVt yüksəkdir '
              f'(cədvəl yoxlaması, aşağıda)')
    elif w['days'] and w['gap_kw'] <= -0.5:
        print(f'Qeyri-iş günləri: gecə yükü iş günü gecəsindən {-w["gap_kw"]:.1f} kVt aşağıdır — həftə sonu rejimi qaydasındadır')
    elif w['days'] and w['gap_kw'] < 0.5:
        print(f'Qeyri-iş günləri: gecə yükü iş günü gecəsi ilə eynidir (fərq {round(w["gap_kw"], 1) + 0.0:.1f} kVt) — həftə sonu rejimi qaydasındadır')
    elif w['days']:
        print(f'Təkrarlanan: qeyri-iş günləri iş günü gecəsindən +{w["gap_kw"]:.1f} kVt yüksək → ≈{pipeline.fmt(w["excess_kwh_year"])} kVt·saat/il '
              f'(gecə fərqi {w["months"]} ayın {w["months_positive"]}-də müsbət)')
    else:
        print('Təkrarlanan: datada qeyri-iş günü yoxdur, müqayisə aparılmadı')
    ex = r.explained if r.explained is not None else pd.DataFrame()
    if len(ex):
        n_a, n_e = int((ex.explained_by == 'audit').sum()), int((ex.explained_by == 'event').sum())
        print(f'{len(ex)} iş vaxtından kənar epizod ayrıca sayılmadı: {n_a}-i cədvəl yoxlamasının tapıntısıdır, '
              f'{n_e}-i yalnız tədbir günləridir (binada adam olub)')
    aud = r.audit
    if aud is not None and aud.findings:
        print(f'Cədvəl yoxlaması (hər gün təkrarlanan israf): {len(aud.findings)} tapıntı, ≈{pipeline.fmt(aud.total_kwh)} kVt·saat')
        for f in aud.findings:
            print(f'  {f.start:%d.%m}–{f.end:%d.%m}  {f.part:13s} {pipeline.fmt(f.kwh):>7s} kVt·saat  {query.AUDIT_NAMES.get(f.kind, f.kind)}')
        pd.DataFrame([dict(kind=f.kind, part=f.part, start=f.start.date(), end=f.end.date(), days=len(f.days),
                           hours=' '.join(str(h) for h in f.hours), kwh=round(f.kwh, 1),
                           azn=round(f.kwh * savings.TARIFF_AZN_PER_KWH, 1)) for f in aud.findings]) \
            .to_csv(os.path.join(a.out, 'audit.csv'), index=False, encoding='utf-8-sig')
    d0, d1 = pd.Timestamp(r.df.date.min()), pd.Timestamp(r.df.date.max())
    print(f'Qənaət (geriyə test, {d0:%d.%m.%Y}–{d1:%d.%m.%Y}):')
    for _, s in r.summary.iterrows():
        print(f'  {s.scenario:12s} {pipeline.fmt(s.total_kwh):>7s} kVt·saat  {pipeline.fmt(s.azn):>6s} AZN  {s.t_co2:5.1f} t CO2')
    if a.table:
        try:
            ft = table.export(r, a.table)
            print(f'Tapıntılar cədvəli ({len(ft)} sətir): {os.path.abspath(a.table)}')
        except (ValueError, OSError) as e:
            print(f'Tapıntılar cədvəli yazılmadı: {e}')
    print(f'Nəticələr: {os.path.abspath(a.out)}  ({time.time() - t:.0f} san)')
    if a.telegram:
        send_telegram(r, a.building, a.telegram, a.out)


def messages(r, building: str, mode: str) -> list[str]:
    """Göndəriləcək mətnlər. 'new': yalnız datanın son günü yaranan xəbərdarlıqlar (gündəlik iş üçün)."""
    last = pd.Timestamp(r.df.date.max()).normalize()
    al = r.alerts[r.alerts.severity != 'məlumat']
    if mode == 'new':
        al = al[pd.to_datetime(al.alarm).dt.normalize() == last]
    out = list(al.message)
    b = r.baseload
    if b['detected'] and (mode == 'all' or pd.Timestamp(b['start']).normalize() + pd.Timedelta(days=13) == last):
        out.append(pipeline.baseload_text(b, building))
    return out


def send_telegram(r, building: str, mode: str, out: str = 'outputs'):
    msgs = messages(r, building, mode)
    if not msgs:
        print(f'Telegram: {pd.Timestamp(r.df.date.max()):%d.%m.%Y} tarixində yeni xəbərdarlıq yoxdur, mesaj göndərilmədi')
        return
    ok = 0
    for i, m in enumerate(msgs):
        if i:
            time.sleep(1.1)                 # Telegram: bir söhbətə saniyədə ≈1 mesaj
        good, info = notify.send(m)
        if not good:
            print(f'Telegram: göndərilmədi — {info}. Mətnlər {os.path.join(out, "alerts.txt")} faylındadır.')
            break
        ok += 1
    if ok:
        print(f'Telegram: {ok} mesaj göndərildi')


if __name__ == '__main__':
    main()
