"""Qapalı dövrə: operatorun cavabı sistemi dəyişir (human-in-the-loop).

  ✅ Səbəb tapıldı, tədbir görüldü → tədbir tarixi qeyd olunur → qənaət aktı (IPMVP Seçim C) HƏMİN tarixdən ölçülür →
     akt Telegram-a geri gedir. İsraf tədbirdən sonra da davam edirsə → "tədbir işləmədi" eskalasiyası.
  ❓ Səbəb tapılmadı                → eskalasiya gözləmədən növbəti məsula (servis podratçısı / baş energetik).
  ↩ Yanlış həyəcan                 → həmin xəbərdarlığın eskalasiyası dayanır; eyni səbəb + eyni günün hissəsi üzrə
     yeni xəbərdarlıqlar SUPPRESS_DAYS gün avtomatik göndərilmir (panelda görünür, "operator susdurub" qeydi ilə);
     operator dəqiqliyi (təsdiqlənən / cavablanan) hesablanır.

Vəziyyət: outputs/actions.json (.gitignore-dadır). Hər xəbərdarlıq üçün son cavab + tarixçə.
"Gün" — sistemin "bu günü": canlı rejimdə real tarix, nümayişdə sürgünün tarixi.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

import pandas as pd

SUPPRESS_DAYS = 14
FOUND, NOTFOUND, FALSE = 'found', 'notfound', 'false'
LABEL = {FOUND: '✅ tədbir görüldü', NOTFOUND: '❓ səbəb tapılmadı', FALSE: '↩ yanlış həyəcan'}
OFFHOURS_PARTS = ('gecə', 'səhər tezdən', 'axşam', 'bütün gün', 'qeyri-iş günü')


def _path(state_dir: str) -> str:
    return os.path.join(state_dir, 'actions.json')


def load(state_dir: str) -> dict:
    p = _path(state_dir)
    if os.path.exists(p):
        try:
            with open(p, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {}


def save(state_dir: str, actions: dict) -> None:
    os.makedirs(state_dir, exist_ok=True)
    tmp = _path(state_dir) + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(actions, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _path(state_dir))


def base_ref(ref: str) -> str:
    """Eskalasiya mesajının ('E…', 'N…') düyməsi əsas xəbərdarlığa aiddir."""
    return ref[1:] if ref[:1] in ('E', 'N') and ref[1:2].isdigit() else ref


def record(state_dir: str, ref: str, verdict: str, who: str, day, source: str = 'panel') -> dict:
    """Cavabı yazır. Eyni xəbərdarlığa sonrakı cavab əvvəlkini əvəz edir (tarixçə saxlanır)."""
    acts = load(state_dir)
    ref = base_ref(ref)
    e = {'verdict': verdict, 'day': pd.Timestamp(day).strftime('%Y-%m-%d'), 'who': who, 'source': source,
         'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
    old = acts.get(ref)
    e['history'] = (old.get('history', []) + [{k: old[k] for k in ('verdict', 'day', 'who')}]) if old else []
    e['sent'] = old.get('sent', []) if old else []
    acts[ref] = e
    save(state_dir, acts)
    return e


def mark_sent(state_dir: str, ref: str, what: str) -> None:
    acts = load(state_dir)
    if ref in acts and what not in acts[ref].setdefault('sent', []):
        acts[ref]['sent'].append(what)
        save(state_dir, acts)


def verdict(acts: dict, ref: str) -> str | None:
    e = acts.get(base_ref(ref))
    return e['verdict'] if e else None


def day_of(acts: dict, ref: str) -> pd.Timestamp | None:
    e = acts.get(base_ref(ref))
    return pd.Timestamp(e['day']) if e else None


# ----------------------------------------------------------------------------------------------- mapping
def alert_ref(alarm, seg) -> str:
    return f'{pd.Timestamp(alarm):%Y%m%d}-{seg}'


def finding_ref(row) -> str:
    return f'T{pd.Timestamp(row.start):%Y%m%d}-{pd.Timestamp(row.end):%m%d}'


def rows_for_alert(table: pd.DataFrame, a) -> list[int]:
    """Canlı xəbərdarlıq → rəsmi cədvəlin kəsişən sətirləri (eyni günün hissəsi qrupu)."""
    if table is None or not len(table):
        return []
    parts_ok = ('iş saatları', 'bütün gün') if a.seg == 'WH' else OFFHOURS_PARTS
    t = table.reset_index(drop=True)
    hit = t[(t.start <= a.end) & (t.end >= a.start) & t.part.isin(parts_ok)]
    return list(hit.index)


def interventions(acts: dict, table: pd.DataFrame, alerts: pd.DataFrame | None = None) -> dict[int, dict]:
    """Rəsmi cədvəlin sətri → ən erkən "tədbir görüldü" cavabı {'day', 'who', 'ref'}."""
    out: dict[int, dict] = {}
    if table is None or not len(table):
        return out
    t = table.reset_index(drop=True)
    by_ref = {}
    if alerts is not None and len(alerts):
        for a in alerts.itertuples():
            by_ref[alert_ref(a.alarm, a.seg)] = a
    fref = {finding_ref(r): i for i, r in enumerate(t.itertuples())}
    for ref, e in acts.items():
        if e.get('verdict') != FOUND:
            continue
        rows = [fref[ref]] if ref in fref else (rows_for_alert(t, by_ref[ref]) if ref in by_ref else [])
        for i in rows:
            d = pd.Timestamp(e['day'])
            if i not in out or d < out[i]['day']:
                out[i] = {'day': d, 'who': e.get('who', ''), 'ref': ref}
    return out


def suppressed(acts: dict, alerts: pd.DataFrame, a) -> dict | None:
    """Eyni səbəb + eyni hissə üzrə SUPPRESS_DAYS gün ərzində "yanlış həyəcan" cavabı varsa — həmin cavab."""
    if not acts or alerts is None:
        return None
    codes = {a.code, getattr(a, 'code_initial', a.code)}
    me = alert_ref(a.alarm, a.seg)
    for b in alerts.itertuples():
        ref = alert_ref(b.alarm, b.seg)
        e = acts.get(ref)
        if not e or e.get('verdict') != FALSE or ref == me:
            continue
        if b.seg != a.seg or not ({b.code, getattr(b, 'code_initial', b.code)} & codes):
            continue
        d = pd.Timestamp(e['day'])
        if pd.Timedelta(0) <= pd.Timestamp(a.alarm) - d <= pd.Timedelta(days=SUPPRESS_DAYS):
            return {'ref': ref, **e}
    return None


def stats(acts: dict) -> dict:
    v = [e.get('verdict') for e in acts.values()]
    n_f, n_n, n_x = v.count(FOUND), v.count(NOTFOUND), v.count(FALSE)
    judged = n_f + n_x
    return {'found': n_f, 'notfound': n_n, 'false': n_x, 'total': len(v),
            'precision': (n_f / judged) if judged else None}


def stats_text(acts: dict) -> str:
    s = stats(acts)
    if not s['total']:
        return 'Operator cavabı hələ yoxdur'
    p = f" · operator dəqiqliyi {s['precision'] * 100:.0f}%" if s['precision'] is not None else ''
    return f"Cavablar: ✅ {s['found']} · ❓ {s['notfound']} · ↩ {s['false']}{p}"


def notfound_text(a, building: str, title: str) -> str:
    return (f"⏫ ESKALASİYA — {building}: «{title}»\n"
            f"Operator səbəbi tapmadı ({pd.Timestamp(a.alarm):%d.%m.%Y} xəbərdarlığı). Gözləmədən növbəti məsula ötürülür: "
            f"servis podratçısı / baş energetik — elektrik yoxlama vərəqi ilə (sızma, boşda qoşulu avadanlıq, qrafik).")


def failed_text(act: dict, building: str) -> str:
    return (f"⏫ TƏDBİR İŞLƏMƏDİ — {building}, tapıntı №{act['no']} ({act['part']})\n"
            f"Tədbir {pd.Timestamp(act['intervention']):%d.%m.%Y} qeyd olunub, amma sonrakı {act['post_days']} gündə israf "
            f"davam edir (gündə {act['post_daily']:+.0f} kVt·saat). Səbəb yenidən yoxlanmalıdır; növbəti məsul: baş energetik.")
