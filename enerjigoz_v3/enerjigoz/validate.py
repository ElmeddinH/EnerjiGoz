"""How accurate is the "normal consumption" baseline? Three honest views, per regime (WH / WO / NW).

  train  the days the model was trained on (abnormal days excluded) = the usual ASHRAE Guideline 14 figures
         (identical to r.bl.metrics);
  all    every day, waste days included: higher by construction, the difference is the waste itself;
  lomo   leave-one-month-out: for each month the regime model is refitted on the other months only (same fitting
         code, baseline._fit_regime, same excluded days) and predicts that month's normal days; residuals pooled.
         A full baseline.fit per month (with its own exclusion loop) takes ~10 s x 12 on a year of data, so only the
         regime model is refitted; the set of excluded days comes from the full fit.

CV(RMSE) = RMS of hourly residuals / mean hourly consumption; NMBE = mean residual / mean consumption (both %),
the same definitions as baseline.fit."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from . import baseline

# change-point search grids: the same as baseline._fit
GRIDS = {'WH': (np.arange(6, 18, 0.5), np.arange(12, 27, 0.5)),
         'WO': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0)),
         'NW': (np.arange(2, 20, 1.0), np.arange(14, 31, 1.0))}
NAMES = {'WH': 'iş saatları', 'WO': 'iş günlərinin digər saatları', 'NW': 'qeyri-iş günləri'}
ASHRAE_CV, ASHRAE_NMBE = 30.0, 10.0      # Guideline 14, hourly data


def _metrics(res: np.ndarray, y: np.ndarray) -> dict:
    res, y = np.asarray(res, float), np.asarray(y, float)
    if len(y) == 0 or y.mean() == 0:
        return {'cvrmse_pct': float('nan'), 'nmbe_pct': float('nan'), 'hours': 0}
    return {'cvrmse_pct': float(np.sqrt(np.mean(res ** 2)) / y.mean() * 100),
            'nmbe_pct': float(res.mean() / y.mean() * 100), 'hours': int(len(y))}


def _pct(x: float) -> str:
    return f'{x:.1f}'.replace('.', ',')


def accuracy_report(r) -> dict:
    """{'WH': {'train': {...}, 'all': {...}, 'lomo': {...}}, 'WO': ..., 'NW': ..., 'months': n, 'capped': [...],
    'seconds': s, 'text': plain-Azerbaijani paragraph}. Each {...} = cvrmse_pct, nmbe_pct, hours.
    Takes ~20-30 s on a year of data (36 regime refits): cache the result in the UI."""
    t0 = time.time()
    df = r.df.copy()
    df['reg'] = baseline.regime_of(df)
    df['res'] = df.kwh - r.bl.predict(df)
    df['ym'] = df.date.dt.to_period('M')
    months = sorted(df.ym.unique())
    excluded = getattr(r.bl, 'excluded', {}) or {}
    out: dict = {}
    for reg, model in r.bl.models.items():
        sub = df[df.reg == reg]
        keep = ~sub.date.isin(excluded.get(reg, set())).values
        rep = {'train': _metrics(sub.res.values[keep], sub.kwh.values[keep]),
               'all': _metrics(sub.res.values, sub.kwh.values)}
        res_l, y_l = [], []
        if len(months) >= 2:
            for m in months:
                test = (sub.ym == m).values
                train = ~test
                if not (keep & test).any() or (keep & train).sum() < 50:
                    continue
                tr = sub[train]
                mm = baseline._fit_regime(tr, keep[train], *GRIDS[reg])
                te = sub[test & keep]
                res_l.append(te.kwh.values - mm.predict(te))
                y_l.append(te.kwh.values)
        rep['lomo'] = (_metrics(np.concatenate(res_l), np.concatenate(y_l)) if res_l
                       else {'cvrmse_pct': float('nan'), 'nmbe_pct': float('nan'), 'hours': 0})
        out[reg] = rep
    out['months'] = len(months)
    out['capped'] = list(getattr(r.bl, 'capped', []) or [])
    out['seconds'] = round(time.time() - t0, 1)
    out['text'] = _text(out)
    return out


def _text(rep: dict) -> str:
    regs = [k for k in ('WH', 'WO', 'NW') if k in rep]
    if not regs:
        return 'Baza model qurulmayıb: dəqiqliyi yoxlamaq mümkün deyil.'
    k = 'WH' if 'WH' in regs else regs[0]
    w = rep[k]
    s = (f'Normal istehlak modelinin dəqiqliyi üç üsulla yoxlanıb ({NAMES[k]} üzrə). '
         f'Modelin öyrədildiyi normal günlərdə saatlıq orta xəta (CV(RMSE)) {_pct(w["train"]["cvrmse_pct"])}%, '
         f'sistematik meyl (NMBE) {_pct(w["train"]["nmbe_pct"])}% təşkil edir; beynəlxalq ASHRAE Guideline 14 '
         f'standartı saatlıq model üçün {ASHRAE_CV:.0f}% və ±{ASHRAE_NMBE:.0f}% həddinə icazə verir. ')
    if np.isfinite(w['lomo']['cvrmse_pct']):
        s += (f'Daha sərt yoxlamada hər ay növbə ilə kənara qoyulub, model qalan aylarla yenidən öyrədilib və həmin '
              f'ayı heç görmədən proqnozlaşdırıb: xəta {_pct(w["lomo"]["cvrmse_pct"])}%, meyl '
              f'{_pct(w["lomo"]["nmbe_pct"])}% olub' +
              (', yəni model tanımadığı dövrdə də etibarlıdır. '
               if w['lomo']['cvrmse_pct'] <= ASHRAE_CV and abs(w['lomo']['nmbe_pct']) <= ASHRAE_NMBE else
               ': bu, standart həddindən yüksəkdir, nəticələri ehtiyatla qiymətləndirin. '))
    s += (f'İsraf günləri də daxil olmaqla bütün günlərdə xəta {_pct(w["all"]["cvrmse_pct"])}%-dir: bu rəqəmin '
          f'yüksək olması gözləniləndir, çünki həmin günlərdə faktiki istehlak normadan çoxdur və bu fərq məhz '
          f'aşkarlanan israfdır.')
    weak = [NAMES[x] for x in regs if not (rep[x]['train']['cvrmse_pct'] <= ASHRAE_CV
                                           and abs(rep[x]['train']['nmbe_pct']) <= ASHRAE_NMBE)]
    if weak:
        s += f' Diqqət: {", ".join(weak)} üzrə xəta standart həddindən yüksəkdir.'
    if rep.get('capped'):
        s += (' Binanın istehlakı il ərzində kəskin dəyişdiyi üçün bütün günlər üzrə xətanın bir hissəsi israf deyil, '
              'rejim dəyişikliyidir.')
    return s
