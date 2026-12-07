"""Qənaət aktı: tapıntı bağlandıqdan sonra qənaətin ÖLÇÜLMƏSİ (IPMVP Seçim C — bütöv bina sayğacı).

Hər rəsmi tapıntı üçün:
  • israf dövrü: tapıntının günləri və saatları (eyni gün tipi), gündəlik artıq = faktiki − baza model
    (baza model hava və insan sayına görə düzəldilib, anomal günlər onun təlimindən çıxarılıb);
  • ölçmə dövrü: bağlanandan sonrakı N gün (standart 30), yalnız "bu günə qədər" məlum olan günlər (as_of);
  • yoxlama: ölçmə dövründə gündəlik artıq normal küy diapazonundadırsa (|orta| ≤ 2σ/√n və ya ≤ 15% əvvəlki səviyyə),
    israf aradan qalxıb — akt təsdiqlənir;
  • qarşısı alınan enerji = (bağlanmadan əvvəlki gündəlik artıq) × ölçülən gün − ölçmə dövründə faktiki qalan artıq.
    Bu, "tədbir görülməsəydi israf eyni sürətlə davam edərdi" fərziyyəsidir (IPMVP-nin "avoided energy" anlayışı).

Geriyə test qənaəti (findings.savings) "EnerjiGöz əvvəldən işləsəydi nə qədər qorunardı" sualına cavab verir;
qənaət aktı isə "tədbirdən sonra israf həqiqətən dayandımı" sualına — Fondun "ölçülmüş azalma" tələbi bunu soruşur."""
from __future__ import annotations

import numpy as np
import pandas as pd

TARIFF = 0.125
CO2 = 0.632
POST_DAYS = 30
MIN_POST_DAYS = 5


def _hours(row) -> list[int]:
    return [int(x) for x in str(row.hours).split(',') if x != '']


def prepare(fd) -> list[dict]:
    """Hər tapıntı üçün ölçməyə lazım olan hər şey (tətbiqdə keşlənir; as_of ilə ucuz yenidən hesablanır)."""
    h = fd.hourly
    work_of = h.groupby('date').work.first()
    out = []
    for i, t in enumerate(fd.table.itertuples()):
        hours = _hours(t)
        same = h.h.isin(hours) & ((h.work & bool(t.wd_in)) | (~h.work & bool(t.nw_in)))
        daily = h[same].groupby('date').res.sum()
        busy = set()
        for j, o in enumerate(fd.table.itertuples()):
            if j != i and set(_hours(o)) & set(hours):
                rng = work_of[(work_of.index >= o.start) & (work_of.index <= o.end)]
                busy |= set(rng.index[(rng & bool(o.wd_in)) | (~rng & bool(o.nw_in))])
        normal_days = h[same & h.normal].groupby('date').res.sum()
        sigma = float(normal_days.std()) if len(normal_days) > 10 else float(daily.std())
        pre = daily[(daily.index >= t.start) & (daily.index <= t.end)]
        out.append(dict(no=i + 1, start=t.start, end=t.end, part=t.part, code=t.code, cause=t.cause, waste_kwh=float(t.kwh),
                        daily=daily[~daily.index.isin(busy) | ((daily.index >= t.start) & (daily.index <= t.end))],
                        sigma=sigma, pre_rate=float(pre.clip(lower=0).mean()) if len(pre) else 0.0,
                        data_end=h.date.max()))
    return out


def act_from(p: dict, as_of=None, post_days: int = POST_DAYS, intervention=None, who: str = '') -> dict:
    """intervention: operatorun "tədbir görüldü" tarixi (Telegram/panel). Verilsə, ölçmə dövrü tapıntının datadakı
    sonundan yox, TƏDBİR tarixindən başlayır: tədbirdən sonra israf davam edirsə akt "təsdiqlənmədi" olur."""
    last = min(pd.Timestamp(as_of), p['data_end']) if as_of is not None else p['data_end']
    d = p['daily']
    t0 = pd.Timestamp(intervention) if intervention is not None else None
    anchor = t0 if t0 is not None else p['end']
    pre_rate = p['pre_rate']
    if t0 is not None and t0 >= p['start']:
        pre = d[(d.index >= p['start']) & (d.index <= min(p['end'], t0))]
        if len(pre):
            pre_rate = float(pre.clip(lower=0).mean())
    post = d[(d.index > anchor) & (d.index <= min(last, anchor + pd.Timedelta(days=post_days)))]
    out = dict(no=p['no'], start=p['start'], end=p['end'], part=p['part'], code=p['code'], cause=p['cause'],
               waste_kwh=p['waste_kwh'], pre_daily=pre_rate, sigma_daily=p['sigma'], post_days=int(len(post)),
               post_daily=float(post.mean()) if len(post) else float('nan'), status='gözlənilir', avoided_kwh=0.0, band=0.0,
               intervention=t0, who=who)
    if t0 is None and (p['end'] >= p['data_end'] - pd.Timedelta(days=1) or (as_of is not None and pd.Timestamp(as_of) <= p['end'])):
        out['status'] = 'davam edir'        # israf datanın sonuna qədər (və ya "bu günə" qədər) davam edir
        return out
    if len(post) < MIN_POST_DAYS:
        return out
    band = max(2 * p['sigma'] / np.sqrt(len(post)), 0.15 * pre_rate)
    resid = float(post.mean())
    out['band'] = band
    out['avoided_kwh'] = max(0.0, pre_rate * len(post) - float(post.clip(lower=0).sum()))
    out['status'] = 'təsdiqləndi' if resid <= band else ('qismən' if resid <= 0.5 * pre_rate else 'təsdiqlənmədi')
    return out


def act(fd, i: int, as_of=None, post_days: int = POST_DAYS) -> dict:
    """Rəsmi cədvəlin i-ci sətri üçün qənaət aktı. as_of: bu tarixə qədər məlum olan data (canlı rejim)."""
    return act_from(prepare(fd)[i], as_of, post_days)


def acts(fd_or_prep, as_of=None, interventions: dict | None = None) -> pd.DataFrame:
    """interventions: {sətir indeksi: {'day', 'who'}} — loop.interventions() çıxışı."""
    prep = fd_or_prep if isinstance(fd_or_prep, list) else prepare(fd_or_prep)
    iv = interventions or {}
    rows = [act_from(p, as_of, intervention=iv.get(i, {}).get('day'), who=iv.get(i, {}).get('who', ''))
            for i, p in enumerate(prep)]
    cols = ['no', 'start', 'end', 'part', 'code', 'cause', 'waste_kwh', 'pre_daily', 'sigma_daily', 'post_days',
            'post_daily', 'status', 'avoided_kwh', 'intervention', 'who']
    return pd.DataFrame(rows, columns=cols + ['band'])[cols]


def act_table(fd_or_prep, as_of=None, interventions: dict | None = None) -> pd.DataFrame:
    a = acts(fd_or_prep, as_of, interventions)
    out = pd.DataFrame({'№': a.no, 'Başlanğıc': pd.to_datetime(a.start).dt.date, 'Son': pd.to_datetime(a.end).dt.date,
                        'Günün hissəsi': a.part, 'İsraf, kVt·saat': a.waste_kwh.round(0),
                        'Bağlanmadan əvvəl, kVt·saat/gün': a.pre_daily.round(0),
                        'Ölçülən gün': a.post_days, 'Sonra, kVt·saat/gün': a.post_daily.round(0),
                        'Normal küy σ, kVt·saat/gün': a.sigma_daily.round(0), 'Status': a.status,
                        'Qarşısı alınan (ölçülmüş), kVt·saat': a.avoided_kwh.round(0),
                        'AZN': (a.avoided_kwh * TARIFF).round(0)})
    if interventions:
        out.insert(4, 'Tədbir (operator)', [f"{pd.Timestamp(d):%d.%m} · {w}" if pd.notna(d) else '—'
                                            for d, w in zip(a.intervention, a.who)])
    return out


def _n(x):
    return f'{x:,.0f}'.replace(',', ' ')


def act_text(a: dict, building: str) -> str:
    icon = {'təsdiqləndi': '✅', 'qismən': '🟡', 'təsdiqlənmədi': '❌', 'gözlənilir': '⏳', 'davam edir': '🔴'}[a['status']]
    lines = [f"{icon} QƏNAƏT AKTI — {building}, tapıntı №{a['no']} ({a['part']})",
             f"Dövr: {a['start']:%d.%m.%Y}–{a['end']:%d.%m.%Y}; səbəb: {a['cause'].split(':')[0]}",
             f"İsraf: {_n(a['waste_kwh'])} kVt·saat ≈ {_n(a['waste_kwh'] * TARIFF)} AZN; bağlanmadan əvvəl gündə ≈{_n(a['pre_daily'])} kVt·saat"]
    if a.get('intervention') is not None:
        lines.append(f"Tədbir: {pd.Timestamp(a['intervention']):%d.%m.%Y}" + (f" ({a['who']})" if a.get('who') else '') +
                     ' — ölçmə tədbir tarixindən başlayır')
    if a['status'] == 'davam edir':
        lines.append('İsraf hələ davam edir: akt tədbir görülüb israf dayandıqdan sonra açılır.')
    elif a['status'] == 'gözlənilir':
        lines.append(f"Ölçmə davam edir: {'tədbirdən' if a.get('intervention') is not None else 'bağlandıqdan'} sonra {a['post_days']} gün var, ən azı {MIN_POST_DAYS} gün lazımdır.")
    else:
        since = 'Tədbirdən' if a.get('intervention') is not None else 'Bağlandıqdan'
        lines.append(f"{since} sonra {a['post_days']} gün: gündəlik artıq {a['post_daily']:+.0f} kVt·saat "
                     f"(normal küy ±{a.get('band', 0):.0f}) → {a['status']}")
        lines.append(f"Tədbir görülməsəydi israf gündə ≈{_n(a['pre_daily'])} kVt·saat davam edərdi. "
                     f"Qarşısı alınan (ölçülmüş, {a['post_days']} gün): {_n(a['avoided_kwh'])} kVt·saat ≈ "
                     f"{_n(a['avoided_kwh'] * TARIFF)} AZN, {a['avoided_kwh'] * CO2 / 1000:.1f} t CO₂")
    lines.append('Metod: IPMVP Seçim C — bütöv bina sayğacı, baza model hava və insan sayına görə düzəldilib.')
    return '\n'.join(lines)
