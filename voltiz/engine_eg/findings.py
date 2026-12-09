# Mənbə: ElmeddinH/EnerjiGoz, branch main, commit fe414f6, enerjigoz/findings.py — dəyişdirilmədən kopyalanıb (T11, Variant C).
"""Rəsmi tapıntılar cədvəli: istənilən yeni datada israf hallarını tapır və tapşırığın formatında yazır.

Addımlar (hamısı baza modelin qalığı üzərində, əl ilə parametr yoxdur):
 1. Günün hissələri: iş günlərində gecə (23–04), səhər tezdən (05–07), iş saatları (08–17), axşam (18–22);
    qeyri-iş günləri ayrıca. Hər hissə üçün gündəlik artıq kVt·saat və robust z (median/MAD).
 2. Blok detektoru: hamarlanmış z ≥ 0.8 olan günlər blok yaradır (2 günlük boşluq birləşir);
    blok qəbul olunur, əgər Σz/√n ≥ S_MIN və ya bir gün z ≥ Z_DAY. Kiçik, amma davamlı artımları
    (gecə kondisioneri, tədricən artan soyutma) gündəlik z-həddindən daha həssas tutur.
 3. Saatlıq sıçrayış detektoru: (rejim, saat) üzrə robust z.
 4. Saat profili: blokun pəncərəsində 24 saatın orta qalığı → aktiv saatlar. 20+ saat aktivdirsə
    "bütün gün" (sabit və ya periodik əlavə yük), yoxsa ən böyük payı olan hissə.
 5. Həftəsonu rejimi: qeyri-iş və iş günü gecə modellərinin fərqi (il boyu xroniki hal).
 6. Səbəb (barmaq izi), sübut mətni, etibarlılıq; ≤25 sətir. Heç nə keçmirsə — açıq "anomaliya yoxdur" hökmü.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import baseline, building, detect

TARIFF = 0.125
PARTS = {'gecə': [23, 0, 1, 2, 3, 4], 'səhər tezdən': [5, 6, 7], 'iş saatları': list(range(8, 18)),
         'axşam': [18, 19, 20, 21, 22]}
NWP = 'qeyri-iş günü'
HOUR_PART = {h: p for p, hs in PARTS.items() for h in hs}
OFF_HOURS = [h for h in range(24) if h not in PARTS['iş saatları']]

# thresholds (tuned on tests/bench.py; see README)
SM_IN = 0.8        # smoothed z to enter a block
Z_EDGE = 0.5       # trim block edges below this raw z
GAP = 2            # merge blocks across <= GAP quiet days
QUIET_SPLIT = 3    # ...but split a block at >= QUIET_SPLIT consecutive raw-quiet days (z < Z_EDGE): the 3-day smoothing
                   # can bridge a short normal spell between two separate problems; a merged row longer than 2x either
                   # real one fails the official rule, while split rows of one problem are summed (no penalty)
QUIET_REL = 0.15  # ...where "quiet" is z < max(Z_EDGE, QUIET_REL x the block's median active z)
QUIET_CAL = 4     # ...or 2 quiet days when the active days around them are > QUIET_CAL calendar days apart
S_MIN = 5.0        # block significance  sum(z)/sqrt(n)
Z_DAY = 6.0        # single-day significance
E_MIN = 150.0      # minimum excess kWh of a block finding
E_MIN_SPIKE = 60.0 # minimum excess kWh of a spike
SPIKE_Z = 6.0      # hourly spike
SPIKE_Z2 = 4.5     # two consecutive hours
SEASON_DAYS = 30   # window of the per-part seasonal bias correction
WEEKEND_KW_MIN = 2.5  # chronic weekend regime gap, kW
KW_MIN = 3.0       # a block finding's mean excess, kW (smaller is inside model error)
KW_MIN_FRAC = 0.6  # a block's mean excess must be >= this x the part's hourly noise


@dataclass
class Findings:
    table: pd.DataFrame                    # rəsmi format + əlavə sütunlar
    bl: baseline.Baseline
    hourly: pd.DataFrame
    parts: pd.DataFrame
    verdict: str
    savings: pd.DataFrame = field(default_factory=pd.DataFrame)
    bld: building.Building | None = None   # bina (mərtəbə/otaq) + avadanlıq iş saatları simulyasiyası

    def official(self) -> pd.DataFrame:
        t = self.table
        return pd.DataFrame({'№': range(1, len(t) + 1),
                             'Başlanğıc tarixi': t.start.dt.strftime('%Y-%m-%d'),
                             'Son tarix': t.end.dt.strftime('%Y-%m-%d'),
                             'Günün hissəsi': t.part,
                             'Artıq istehlak, kVt·saat': t.kwh.round(-1).astype(int),
                             'Ehtimal olunan səbəb': t.cause,
                             'Sübut (qısa)': t.evidence})


# ----------------------------------------------------------------------------------------------- helpers
def _mad(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return np.nan
    return 1.4826 * np.median(np.abs(x - np.median(x))) + 1e-9


def _fmt(x):
    return f'{x:,.0f}'.replace(',', ' ')


def _hourly(df: pd.DataFrame, bl: baseline.Baseline) -> pd.DataFrame:
    d = df.copy()
    d['reg'] = baseline.regime_of(d)
    d['pred'] = bl.predict(d)
    d['res'] = d.kwh - d.pred
    d['part'] = np.where(~d.work, NWP, d.h.map(HOUR_PART))
    # robust hourly scale per (regime, hour) on normal days
    normal = np.zeros(len(d), bool)
    for r, ex in getattr(bl, 'excluded', {}).items():
        normal |= ((d.reg == r) & ~d.date.isin(ex)).values
    if not normal.any():
        normal[:] = True
    d['normal'] = normal
    sig = d[normal].groupby(['reg', 'h']).res.apply(_mad).rename('sig')
    d = d.join(sig, on=['reg', 'h'])
    d['sig'] = d.sig.fillna(d.sig.median())
    # seasonal bias of each part (e.g. summer nights a bit above the shared off-hours model):
    # rolling median of the part's mean hourly residual over normal days, ±SEASON_DAYS
    d['res_raw'] = d.res
    d['season'] = 0.0
    for p, g in d.groupby('part'):
        dm = g[g.normal].groupby('date').res.mean()
        if len(dm) < 30:
            continue
        sm = dm.rolling(f'{2 * SEASON_DAYS + 1}D', center=True, min_periods=10).median()
        full = sm.reindex(pd.date_range(d.date.min(), d.date.max())).interpolate(limit_direction='both')
        d.loc[g.index, 'season'] = full.reindex(g.date).values
    d['res'] = d.res_raw - d.season.fillna(0)
    d['zh'] = d.res / d.sig
    return d


def _part_table(h: pd.DataFrame) -> pd.DataFrame:
    g = h.groupby(['part', 'date'])
    t = g.agg(x=('res', 'sum'), base=('pred', 'sum'), kwh=('kwh', 'sum'), n=('h', 'size'),
              temp=('temp', 'mean'), normal=('normal', 'all')).reset_index()
    t['z'] = 0.0
    for p, s in t.groupby('part'):
        ref = s[s.normal] if s.normal.sum() >= 20 else s      # scale from the baseline's normal days only
        scale = _mad(ref.x.values)
        t.loc[s.index, 'z'] = (s.x - np.median(ref.x)) / scale
    return t.sort_values(['part', 'date']).reset_index(drop=True)


def _blocks(s: pd.DataFrame) -> list[tuple[int, int]]:
    """Index ranges [i, j] (inclusive) in the part's day sequence."""
    z = s.z.values
    dates = pd.to_datetime(s.date).reset_index(drop=True)
    sm = pd.Series(z).rolling(3, center=True, min_periods=1).mean().values
    act = (sm >= SM_IN) | (z >= Z_DAY * 0.6)
    idx = np.where(act)[0]
    if len(idx) == 0:
        return []
    out, a, b = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - b <= GAP + 1:
            b = i
        else:
            out.append((a, b)); a = b = i
    out.append((a, b))
    # split at runs of raw-quiet days inside a block. "Quiet" is relative to the block's own level: one noisy day
    # (z≈1.3) between two strong problems (z≈10) must not glue them into one row longer than 2x either of them
    split = []
    for a, b in out:
        zb = z[a:b + 1]
        level = float(np.median(zb[zb >= SM_IN])) if (zb >= SM_IN).any() else 0.0
        q = max(Z_EDGE, QUIET_REL * level)
        start, run = a, 0
        for i in range(a, b + 1):
            if z[i] < q:
                run += 1
            else:
                # 3 quiet days in the part's sequence, or 2 if the pause spans >= QUIET_CAL calendar days (a weekend)
                long_pause = run >= 2 and i - run - 1 >= a and (dates[i] - dates[i - run - 1]).days > QUIET_CAL
                if (run >= QUIET_SPLIT or long_pause) and i - run > start:
                    split.append((start, i - run - 1)); start = i
                run = 0
        split.append((start, b))
    out = split
    res = []
    for a, b in out:
        while a < b and z[a] < Z_EDGE:
            a += 1
        while b > a and z[b] < Z_EDGE:
            b -= 1
        a, b = _max_segment(z, a, b)
        zz = z[a:b + 1]
        S = zz.sum() / np.sqrt(len(zz))
        if S >= S_MIN or zz.max() >= Z_DAY:
            res.append((a, b))
    return res


def _max_segment(z, a, b):
    """Sub-interval of [a, b] with the largest sum(z)/sqrt(n): trims weak tails so the reported period
    stays close to the real one (rule: a row may not be more than 2x longer than the actual waste)."""
    if b - a > 120:
        return a, b
    cs = np.concatenate([[0.0], np.cumsum(z[a:b + 1])])
    best, bi, bj = -np.inf, 0, b - a
    n = b - a + 1
    for i in range(n):
        for j in range(i, n):
            v = (cs[j + 1] - cs[i]) / np.sqrt(j - i + 1)
            if v > best:
                best, bi, bj = v, i, j
    return a + bi, a + bj


def _profile(h: pd.DataFrame, s, e, work: bool):
    w = h[h.date.between(s, e) & (h.work == work)]
    if w.empty:
        return pd.DataFrame(columns=['m', 'se', 'n'])
    g = w.groupby('h')
    p = pd.DataFrame({'m': g.res.mean(), 'sd': g.sig.mean(), 'n': g.size()})
    p['se'] = p.sd / np.sqrt(p.n)
    return p


def _active_hours(prof: pd.DataFrame, seed_hours: list[int]) -> list[int]:
    """Hours whose mean excess is significant and of the same order as the seed part's excess,
    grown as a circular cluster from the seed hours."""
    if prof.empty:
        return []
    seed = [x for x in seed_hours if x in prof.index]
    if not seed:
        return []
    kw = prof.loc[seed, 'm'].mean()
    if kw <= 0:
        return seed
    ok = {hh for hh in prof.index if prof.m[hh] >= max(2.0 * prof.se[hh], 0.35 * kw) and prof.m[hh] <= 3.0 * kw + 3 * prof.se[hh]}
    ok |= set(seed)
    # circular cluster growth from seed
    cl = set(seed)
    changed = True
    while changed:
        changed = False
        for hh in list(cl):
            for nb in ((hh - 1) % 24, (hh + 1) % 24):
                if nb in ok and nb not in cl:
                    cl.add(nb); changed = True
    return sorted(cl)


def _label(hours: list[int], nw_only: bool) -> str:
    if nw_only:
        return NWP
    if len(hours) >= 20:
        return 'bütün gün'
    share = {p: len([x for x in hours if x in hs]) / len(hours) for p, hs in PARTS.items()}
    if share['iş saatları'] >= 0.3 and share['iş saatları'] < 0.7 and len(hours) >= 14:
        return 'bütün gün'
    # weight by the part's own coverage, so a 19–06 load reads as "gecə"
    return max(share, key=lambda p: (share[p], len(PARTS[p]) == 6))


def _periodicity(h: pd.DataFrame, s, e) -> tuple[int, float]:
    """Dominant cycle (hours) in the hourly residual of the window and its strength (ACF)."""
    w = h[h.date.between(s, e)].sort_values('ts')
    r = (w.res - w.res.rolling(24, center=True, min_periods=6).mean()).fillna(0).values
    if len(r) < 72 or np.std(r) == 0:
        return 0, 0.0
    r = (r - r.mean()) / r.std()
    best = (0, 0.0)
    for k in (2, 3, 4, 6):
        ac = float(np.mean(r[k:] * r[:-k]))
        ref = np.mean([float(np.mean(r[j:] * r[:-j])) for j in (k - 1, k + 1) if j >= 1])
        if ac - ref > best[1]:
            best = (k, ac - ref)
    return best


def _trend(daily: np.ndarray) -> float:
    if len(daily) < 4 or np.mean(daily) <= 0:
        return 0.0
    return float(np.polyfit(np.arange(len(daily)), daily, 1)[0] * len(daily) / max(np.mean(daily), 1e-6))


# ----------------------------------------------------------------------------------------------- causes
def _cause(f: dict, bl) -> tuple[str, str]:
    """(kod, səbəb mətni)"""
    m = bl.models.get('WH')
    th, tc = (m.th, m.tc) if m else (9.0, 22.5)
    T = f['temp']
    part = f['part']
    if f['spike']:
        return 'SPIKE', 'Qısa müddətli sıçrayış: avadanlığın əl ilə işə salınması, sınaq rejimi və ya sayğac xətası'
    if part == 'bütün gün':
        if f['period'] >= 2 and f['period_strength'] > 0.15:
            return 'CYCLING', (f"Periodik dövriyyə: hər {f['period']} saatdan bir avtomatik işə düşən avadanlıq "
                               f"(boyler/çaydan/su qızdırıcısı, kompressor) — sutka boyu, insan sayından asılı deyil")
        return 'CONSTANT', ('Sutka boyu sabit əlavə yük, havadan və insan sayından asılı deyil: qoşulu qalan avadanlıq '
                            '(nasos, kompressor, saatda bir işə düşən boyler/su qızdırıcısı) və ya elektrik itkisi '
                            '(yerə sızma cərəyanı, zəif torpaqlanma)')
    if part == NWP:
        return 'WEEKEND', 'Qeyri-iş günlərində HVAC/işıqlandırma cədvəli gecə rejiminə keçmir (binada 2–6 nəfər olsa da yük yüksəkdir)'
    if part == 'səhər tezdən':
        return 'EARLY_START', ('HVAC/AHU cədvəli erkən işə düşür: iş günü 08:00-da başlayır, sistemlər isə 05–07-də tam '
                               'gücə çıxır (binada hələ adam yoxdur)')
    if part in ('gecə', 'səhər tezdən', 'axşam'):
        when = {'gecə': 'gecə', 'səhər tezdən': 'səhər tezdən', 'axşam': 'iş günündən sonra (axşam)'}[part]
        if T >= tc - 4:
            return 'NIGHT_AC', f'Kondisionerlər/VRF {when} söndürülmür (soyutma mövsümü, binada insan yoxdur)'
        if T <= th:
            return 'NIGHT_HEAT', f'Elektrik qızdırıcıları/isitmə {when} söndürülmür'
        return 'NIGHT_SCHED', f'İşıqlandırma/AHU cədvəli {when} rejiminə keçmir'
    # iş saatları
    if f.get('occ_ratio', 1.0) < 0.8:
        return 'LOW_OCC', (f"Binada adam az olub (insan sayı normadan {(1 - f['occ_ratio']) * 100:.0f}% az), amma istehlak iş günü "
                           'səviyyəsində qalıb: işıqlandırma, HVAC və avadanlıq insan sayına görə azalmır (zona üzrə söndürmə yoxdur)')
    if f['zone'] == 'cooling' and f['days'] >= 8 and ((f['trend'] > 0.3 and f['cdh_corr'] > 0.2) or f['trend'] > 0.6):
        return 'CHILLER_DEGRADE', ('Soyutma səmərəliliyi tədricən pisləşir (freon sızması, kondensatorun çirklənməsi): '
                                   'eyni istiyə daha çox enerji, artıq gündən-günə böyüyür')
    if f['zone'] == 'deadband':
        return 'SIMUL_HC', 'Eyni vaxtda isitmə və soyutma (keçid mövsümü): hava nə isitmə, nə soyutma tələb etmir'
    if f['zone'] == 'heating':
        if T < 7:
            return 'HEATER', 'Soyuqda iş saatlarında fərdi elektrik qızdırıcıları (mərkəzi isitmə çatışmır, pik səhər 09:00)'
        return 'OVERHEAT', 'Həddən artıq / vaxtından əvvəl isitmə (yüksək setpoint)'
    if f['zone'] == 'cooling' and (f['cdh_corr'] > 0.3 or f['temp_corr'] > 0.15 or not f['flat']):
        return 'COOL_SETPOINT', 'Soyutma setpointi aşağı salınıb və ya VRF əl ilə idarə olunur'
    return 'UNEXPLAINED', ('İnsan sayı və temperaturla izah olunmayan sabit artım: iş saatlarında əl ilə qoşulmuş '
                           'əlavə avadanlıq və ya idarəetmə xətası')


# Mühəndis yoxlama siyahısı (operatora/Telegrama gedən "nə etməli" hissəsi; rəsmi cədvələ daxil deyil).
# Elektrik bəndləri komandanın elektrik-mexanik mühəndisinin səsli şərhlərindən götürülüb.
CHECK = {
    'CONSTANT': ('1) Elektrik paneli: yerə sızma cərəyanı, qoruyucu açarın (УЗО/RCD) işləməsi, torpaqlanma; '
                 '2) işləməyən, amma qoşulu qalan avadanlıq (nasos, kompressor, motor dolaqlarının qızdırıcısı); '
                 '3) son həftədə qoşulan yeni avadanlıq; 4) boyler/su qızdırıcısının taymeri'),
    'CYCLING': ('1) Boyler/su qızdırıcısı və çaydanların termostatı və taymeri; 2) kompressorun tez-tez işə düşməsi '
                '(təzyiq itkisi); 3) iş vaxtından sonra avtomatik söndürmə (ağıllı rozetka)'),
    'UNEXPLAINED': ('1) Son həftələrdə qoşulan avadanlıq (server, qızdırıcı, emalatxana avadanlığı); '
                    '2) BMS-də əl ilə ötürmə (override) rejimi; 3) panellər üzrə faza cərəyanlarını müqayisə edin — hansı xətt artıb'),
    'LOW_OCC': ('1) Turniket datası ilə mərtəbə/zona üzrə işıq və HVAC-ın avtomatik azaldılması; 2) boş mərtəbələrdə AHU və VRF '
                'cədvəli; 3) məzuniyyət/tədbir günləri üçün BMS təqvimi'),
    'SPIKE': '1) Həmin saatlarda işə salınan avadanlıq (sınaq, lift/nasos işə düşməsi); 2) sayğac xətası ehtimalı — ikinci sayğacla tutuşdurun',
    'EARLY_START': ('1) BMS-də AHU/çiller/qazanxana start vaxtı; 2) optimal start: xarici temperatura görə 30–90 dəq əvvəl, '
                    'sabit 05:00 yox; 3) bayram təqvimi'),
    'NIGHT_AC': '1) Kondisioner/VRF gecə cədvəli; 2) iş saatından sonra mərtəbə üzrə avtomatik söndürmə; 3) server otağı xaricindəki bloklar',
    'NIGHT_HEAT': '1) Elektrik qızdırıcıları gecə qoşulu qalır — mərtəbə gəzintisi; 2) isitmə cədvəlinin gecə rejimi',
    'NIGHT_SCHED': '1) İşıqlandırma və AHU cədvəli; 2) mühafizə postlarından kənar zonalarda işıqlar',
    'WEEKEND': '1) BMS təqvimində qeyri-iş günləri və bayramlar; 2) qazanxana nasosları, AHU, işıqlandırma həftə sonu rejimi',
    'HEATER': '1) Qazanxananın çıxış temperaturu; 2) şikayət gələn mərtəbələrin radiatorları; 3) fərdi qızdırıcıların sayı',
    'SIMUL_HC': '1) AHU-da qızdırıcı və soyuducu klapanların eyni anda açıq olması; 2) isitmə dövrəsini və ya çilleri dayandırın',
    'CHILLER_DEGRADE': '1) Kondensatorun təmizlənməsi; 2) freon təzyiqi və sızma; 3) kompressorun cərəyanı',
    'COOL_SETPOINT': '1) Mərkəzi setpointi 24 °C-yə qaytarın; 2) VRF pultlarında əl ilə dəyişiklikləri məhdudlaşdırın',
    'OVERHEAT': '1) İsitmə əyrisi (xarici temperatura görə su temperaturu); 2) otaq setpointləri ≤21 °C',
}
CHECK_DEFAULT = ('1) Elektrik paneli: yerə sızma cərəyanı, УЗО/RCD; 2) işləməyən, amma qoşulu avadanlıq (nasos, kompressor); '
                 '3) son həftədə qoşulan yeni avadanlıq')

LAG = {'LOW_OCC': 1, 'EARLY_START': 1, 'SPIKE': 0, 'CYCLING': 1, 'CONSTANT': 1, 'WEEKEND': 1, 'NIGHT_AC': 1, 'NIGHT_HEAT': 1, 'NIGHT_SCHED': 1,
       'CHILLER_DEGRADE': 4, 'UNEXPLAINED': 2, 'SIMUL_HC': 1, 'HEATER': 2, 'OVERHEAT': 1, 'COOL_SETPOINT': 1}


# ----------------------------------------------------------------------------------------------- main
def _weekend_weekly(h: pd.DataFrame, bl: baseline.Baseline) -> list[dict]:
    """Model-free weekend check: in the same week (same weather), non-working-day nights vs working-day nights
    (00–04, both with 2–6 people). Works for a whole-year problem (which the non-working-day model absorbs)
    and for a problem of a few months."""
    if 'WO' not in bl.models:
        return []
    n = h[h.h.isin([0, 1, 2, 3, 4])].copy()
    like = n.copy(); like['work'] = True
    n['r'] = n.kwh - bl.models['WO'].predict(like)
    n['wk'] = n.date.dt.to_period('W')
    g = n.groupby(['wk', 'work']).r.mean().unstack()
    if False not in g.columns or True not in g.columns:
        return []
    g = g.dropna()
    if len(g) < 8:
        return []
    diff = g[False] - g[True]
    scale = max(_mad(diff.values), 0.5)
    s = pd.DataFrame({'date': range(len(diff)), 'z': (diff / scale).values})
    out = []
    nwdates = pd.Series(sorted(h[~h.work].date.unique()))
    for a, b in _blocks(s):
        gap = float(diff.iloc[a:b + 1].mean())
        if gap < WEEKEND_KW_MIN:
            continue
        chronic = (b - a + 1) >= 0.8 * len(diff)
        wks = diff.index[a:b + 1]
        if chronic:
            dates = nwdates
        else:
            dates = nwdates[nwdates.dt.to_period('W').isin(wks)]
        if dates.empty:
            continue
        nn = n[n.date.isin(dates) | (n.work & n.wk.isin(wks))]
        out.append(dict(start=dates.min(), end=dates.max(), part=NWP, hours=list(range(24)),
                        kwh=gap * 24 * len(dates), S=float(s.z[a:b + 1].sum() / np.sqrt(b - a + 1)), zmax=float(s.z[a:b + 1].max()),
                        nw_in=True, wd_in=False, spike=False, part0=NWP, chronic=True,
                        wk=dict(gap_kw=gap, days=len(dates), weeks=b - a + 1, weeks_pos=int((diff.iloc[a:b + 1] > 0).sum()),
                                nw_night_kw=float(nn[~nn.work].kwh.mean()), wd_night_kw=float(nn[nn.work].kwh.mean()))))
    return out


def _exclusions(rows: list[dict]) -> dict:
    fx = {'WH': set(), 'WO': set(), 'NW': set()}
    for r in rows:
        if r.get('chronic') and (r['end'] - r['start']).days > 200:
            continue
        ds = pd.date_range(r['start'] - pd.Timedelta(days=1), r['end'] + pd.Timedelta(days=1))
        if r['part'] == 'iş saatları':
            regs = ['WH']
        elif r['part'] in ('gecə', 'səhər tezdən', 'axşam'):
            regs = ['WO'] + (['NW'] if r['nw_in'] else [])
        elif r['part'] == 'bütün gün':
            regs = ['WH', 'WO', 'NW']
        else:
            regs = ['NW']
        for g in regs:
            fx[g].update(ds)
    return fx


def _detect(df: pd.DataFrame, bl: baseline.Baseline):
    h = _hourly(df, bl)
    pt = _part_table(h)
    cand = []
    for p, s in pt.groupby('part'):
        s = s.reset_index(drop=True)
        for a, b in _blocks(s):
            cand.append(dict(part0=p, start=s.date[a], end=s.date[b], S=float(s.z[a:b + 1].sum() / np.sqrt(b - a + 1)),
                             zmax=float(s.z[a:b + 1].max())))
    rows = []
    for c in cand:
        s, e, p0 = c['start'], c['end'], c['part0']
        if p0 == NWP:
            hours = list(range(24)); nw_in = True; wd_in = False
            prof = _profile(h, s, e, False)
            hours = _active_hours(prof, list(range(24))) or list(range(24))
            label = NWP
        else:
            prof = _profile(h, s, e, True)
            hours = _active_hours(prof, PARTS[p0])
            label = _label(hours, False)
            wd_in = True
            # same hours elevated on non-working days of the window too?
            pn = _profile(h, s, e, False)
            hn = [x for x in hours if x in pn.index]
            nw_in = bool(hn) and pn.loc[hn, 'm'].mean() >= 0.5 * prof.loc[hours, 'm'].mean() and \
                pn.loc[hn, 'm'].mean() >= 2 * np.sqrt((pn.loc[hn, 'se'] ** 2).mean() / len(hn))
            if label == 'bütün gün':
                hours = list(range(24))
        # constant / periodic all-day load: the boundary hours 07 and 18 (low noise) carry the same excess as the
        # off-hours, which a night-only load (AC left on 19–06) does not
        if p0 in ('gecə', 'səhər tezdən', 'axşam') and label != 'bütün gün':
            wdw = h[h.date.between(s, e) & h.work]
            off = wdw[wdw.h.isin(OFF_HOURS)].res
            bnd = wdw[wdw.h.isin([7, 18])].res
            pm = [wdw[wdw.h.isin(PARTS[q])].res.mean() for q in ('gecə', 'səhər tezdən', 'axşam')]
            if len(bnd) > 4 and off.mean() > 0 and bnd.mean() >= 0.5 * off.mean() and min(pm) >= 0.4 * off.mean() and \
                    bnd.mean() >= 2 * bnd.std() / np.sqrt(len(bnd)) and \
                    wdw[wdw.h.isin(PARTS['iş saatları'])].res.mean() >= 0.3 * off.mean() - 2 * wdw.sig.mean() / np.sqrt(max(len(wdw) / 2.4, 1)):
                label = 'bütün gün'; hours = list(range(24))
                pn = _profile(h, s, e, False)
                nw_in = bool(len(pn)) and pn.m.mean() >= 0.4 * off.mean()
        sel = h.date.between(s, e) & h.h.isin(hours) & ((h.work & wd_in) | (~h.work & nw_in))
        w = h[sel]
        kwh = float(w.res.sum())
        if kwh < E_MIN:
            continue
        own = h[h.date.between(s, e) & (h.part == p0)]
        if own.res.mean() < KW_MIN_FRAC * own.sig.median() or kwh / max(len(w), 1) < KW_MIN:
            continue
        rows.append(dict(start=s, end=e, part=label, hours=hours, kwh=kwh, S=c['S'], zmax=c['zmax'], nw_in=nw_in,
                         wd_in=wd_in, spike=False, part0=p0))

    # hourly spikes (1 day, few hours)
    hs = h.sort_values('ts').reset_index(drop=True)
    big = (hs.zh >= SPIKE_Z) | ((hs.zh >= SPIKE_Z2) & ((hs.zh.shift(1) >= SPIKE_Z2) | (hs.zh.shift(-1) >= SPIKE_Z2)))
    for d, g in hs[big].groupby('date'):
        if len(g) > 6:
            continue
        hrs = sorted(g.h.tolist())
        # a spike inside a longer finding of the same hours is part of it
        if any(r['start'] <= d <= r['end'] and set(hrs) & set(r['hours']) for r in rows):
            continue
        kwh = float(g.res.sum())
        if kwh < E_MIN_SPIKE:
            continue
        part = NWP if not g.work.iloc[0] else max(PARTS, key=lambda p: len(set(hrs) & set(PARTS[p])))
        rows.append(dict(start=d, end=d, part=part, hours=hrs, kwh=kwh, S=float(g.zh.sum() / np.sqrt(len(g))),
                         zmax=float(g.zh.max()), nw_in=not g.work.iloc[0], wd_in=bool(g.work.iloc[0]), spike=True, part0=part))

    # merge duplicates: same label, overlapping windows
    rows.sort(key=lambda r: (r['part'], r['start']))
    merged = []
    for r in rows:
        if merged and merged[-1]['part'] == r['part'] and r['start'] <= merged[-1]['end'] + pd.Timedelta(days=GAP + 1) \
                and not r['spike'] and not merged[-1]['spike']:
            q = merged[-1]
            if set(q['hours']) & set(r['hours']) or q['part'] == 'bütün gün':
                q['end'] = max(q['end'], r['end']); q['start'] = min(q['start'], r['start'])
                q['hours'] = sorted(set(q['hours']) | set(r['hours'])); q['S'] = max(q['S'], r['S'])
                q['zmax'] = max(q['zmax'], r['zmax']); q['nw_in'] |= r['nw_in']
                sel = h.date.between(q['start'], q['end']) & h.h.isin(q['hours']) & ((h.work & q['wd_in']) | (~h.work & q['nw_in']))
                q['kwh'] = float(h[sel].res.sum())
                continue
        merged.append(dict(r))
    # a non-working-day block absorbed by an all-day or night finding that already includes NW days
    final = []
    for r in merged:
        if r['part'] == NWP and any(q is not r and q['nw_in'] and q['part'] != NWP and q['start'] <= r['end'] and r['start'] <= q['end']
                                    for q in merged):
            continue
        final.append(r)

    # weekend regime (same-week comparison of nights); replaces overlapping non-working-day blocks
    wkf = _weekend_weekly(h, bl)
    if wkf:
        final = [r for r in final if not (r['part'] == NWP and not r['spike'] and
                                          any(q['start'] <= r['end'] and r['start'] <= q['end'] for q in wkf))]
        final += wkf
    return final, h, pt


def analyze(df: pd.DataFrame, bl: baseline.Baseline | None = None, max_rows: int = 25, two_pass: bool = True,
            bld: building.Building | None = None) -> Findings:
    """Tam analiz. two_pass: tapılmış pəncərələr baza modelin təlimindən çıxarılıb model yenidən qurulur,
    sonra aşkarlama təkrarlanır — uzun israfın modelə "hopmasının" qarşısını alır və kVt·saat dəqiqləşir."""
    if bl is None:
        bl = baseline.fit(df)
    final, h, pt = _detect(df, bl)
    if two_pass and final:
        bl = baseline.fit(df, force_exclude=_exclusions(final))
        final, h, pt = _detect(df, bl)
    m = bl.models.get('WH')
    th, tc = (m.th, m.tc) if m else (9.0, 22.5)

    # features, cause, evidence
    out = []
    for r in final:
        s, e = r['start'], r['end']
        sel = h.date.between(s, e) & h.h.isin(r['hours']) & ((h.work & r['wd_in']) | (~h.work & r['nw_in']))
        w = h[sel]
        daily = w.groupby('date').res.sum()
        T = float(w.temp.mean()) if len(w) else float('nan')
        zone = 'heating' if T < th + 2 else ('cooling' if T > tc - 1 else 'deadband')
        cdh = w.assign(c=np.maximum(0, w.temp - tc)).groupby('date').c.sum()
        cdh_corr = float(np.corrcoef(daily.values, cdh.reindex(daily.index).values)[0, 1]) \
            if len(daily) >= 4 and daily.std() > 0 and cdh.std() > 0 else 0.0
        prof = w.groupby('h').res.mean()
        flat = bool(len(prof) >= 6 and prof.std() < 0.35 * max(prof.mean(), 1e-6))
        temp_corr = float(np.corrcoef(w.res, w.temp)[0, 1]) if len(w) > 10 and w.res.std() > 0 and w.temp.std() > 0 else 0.0
        period, pstr = _periodicity(h, s, e) if r['part'] == 'bütün gün' else (0, 0.0)
        # people in the window vs the same hours on normal days (the task's "few people, consumption does not fall")
        ref_occ = h[h.normal & h.h.isin(r['hours']) & (h.work == r['wd_in'])].groupby('h').occ.median()
        occ_ratio = float((w.occ / w.h.map(ref_occ)).replace([np.inf, -np.inf], np.nan).median()) \
            if len(w) and len(ref_occ) and ref_occ.median() >= 50 else 1.0
        f = dict(part=r['part'], temp=T, zone=zone, days=int(daily.size), trend=_trend(daily.values), cdh_corr=cdh_corr,
                 flat=flat, temp_corr=temp_corr, period=period, period_strength=pstr, spike=r['spike'],
                 occ_ratio=occ_ratio if not np.isnan(occ_ratio) else 1.0)
        code, cause = _cause(f, bl)
        hrs_n = len(r['hours'])
        n_h = max(len(w), 1)
        kw = r['kwh'] / n_h if not r.get('chronic') else r['wk']['gap_kw']
        if r.get('chronic'):
            daily = pd.Series(r['wk']['gap_kw'] * 24, index=pd.DatetimeIndex(sorted(h[~h.work & h.date.between(s, e)].date.unique())))
        base = float(w.pred.sum()) if len(w) else 0.0
        pct = r['kwh'] / base * 100 if base > 0 else 0.0
        # neighbours (normal) for the "before / after" comparison
        before = h[(h.date < s) & (h.date >= s - pd.Timedelta(days=14)) & h.h.isin(r['hours']) & (h.work == r['wd_in'])].res.mean()
        after = h[(h.date > e) & (h.date <= e + pd.Timedelta(days=14)) & h.h.isin(r['hours']) & (h.work == r['wd_in'])].res.mean()
        hr_txt = 'bütün saatlarda' if hrs_n >= 20 else f"{min(r['hours']):02d}–{max(r['hours']):02d} saatlarında" \
            if r['hours'] == list(range(min(r['hours']), max(r['hours']) + 1)) else \
            f"{r['hours'][0]:02d}…{r['hours'][-1]:02d} ({hrs_n} saat)"
        if r.get('chronic'):
            wk = r['wk']
            ev = (f"Eyni həftədə, eyni hava və 2–6 nəfərlə: qeyri-iş günü gecəsi (00–04) orta {wk['nw_night_kw']:.1f} kVt, "
                  f"iş günü gecəsi {wk['wd_night_kw']:.1f} kVt; fərq +{wk['gap_kw']:.1f} kVt × 24 saat × {wk['days']} gün; "
                  f"{wk['weeks']} həftənin {wk['weeks_pos']}-də müsbət")
            conf = 'orta'
        else:
            ev = (f"{f['days']} gün, {hr_txt} orta +{kw:.1f} kVt (+{pct:.0f}%); baza {_fmt(base)} → faktiki {_fmt(base + r['kwh'])} kVt·saat; "
                  f"z={r['zmax']:.1f}, S={r['S']:.1f}")
            if not np.isnan(before) or not np.isnan(after):
                ev += f"; əvvəlki/sonrakı 2 həftə {0 if np.isnan(before) else before:+.1f} / {0 if np.isnan(after) else after:+.1f} kVt"
            if code == 'CHILLER_DEGRADE':
                ev += f"; gündəlik artıq {_fmt(daily.iloc[:3].mean())} → {_fmt(daily.iloc[-3:].mean())} kVt·saat, istiyə korrelyasiya {cdh_corr:.2f}"
            if code == 'LOW_OCC':
                ev += f"; insan sayı normanın {f['occ_ratio'] * 100:.0f}%-i, istehlak isə azalmayıb"
            if code == 'CYCLING':
                ev += f"; qalıqda {period} saatlıq dövr (ACF +{pstr:.2f})"
            if r['nw_in'] and r['wd_in']:
                ev += '; qeyri-iş günləri də daxil'
            ev += f"; orta temperatur {T:.0f} °C"
            conf = 'yüksək' if r['S'] >= 2 * S_MIN or r['zmax'] >= 2 * Z_DAY else 'orta'
        out.append(dict(start=pd.Timestamp(s), end=pd.Timestamp(e), part=r['part'], kwh=r['kwh'], code=code, cause=cause,
                        evidence=ev, check=CHECK.get(code, CHECK_DEFAULT), confidence=conf, score=r['S'] + r['zmax'] / 2, mean_kw=kw, days=f['days'],
                        hours=','.join(map(str, r['hours'])), temp=T,
                        wd_in=r['wd_in'], nw_in=r['nw_in'], part0=r['part0'], chronic=bool(r.get('chronic')),
                        trend=f['trend'], cdh_corr=cdh_corr, temp_corr=temp_corr, flat=flat))
    tab = pd.DataFrame(out, columns=['start', 'end', 'part', 'kwh', 'code', 'cause', 'evidence', 'check', 'confidence', 'score',
                                     'mean_kw', 'days', 'hours', 'temp', 'wd_in', 'nw_in', 'part0', 'chronic',
                                     'trend', 'cdh_corr', 'temp_corr', 'flat'])
    # boş cədvəl ("anomaliya yoxdur") də düzgün tiplərlə qalmalıdır — ixrac və tətbiq .dt istifadə edir
    tab['start'] = pd.to_datetime(tab['start']); tab['end'] = pd.to_datetime(tab['end'])
    for c in ('kwh', 'score', 'mean_kw', 'temp', 'trend', 'cdh_corr', 'temp_corr'):
        tab[c] = pd.to_numeric(tab[c])
    if len(tab) > max_rows:
        tab = tab.sort_values('score', ascending=False).head(max_rows)
    tab = tab.sort_values('start').reset_index(drop=True)
    # bina və avadanlıq: hər tapıntı → ehtimal olunan avadanlıq qrupu + mərtəbə/otaq ölçüsündə fiziki izah
    bld = bld or building.Building()
    try:
        building.simulate(df, bl.predict(df), bld, th, tc)
        ex = [building.explain(r, h, bld) for r in tab.itertuples()]
    except Exception as err:          # simulyasiya köməkçidir: alınmasa, əsas cədvəl yenə çıxır
        bld.fit = {'error': str(err)}
        ex = [('—', '') for _ in range(len(tab))]
    tab['equip'] = [e[0] for e in ex]
    tab['physical'] = [e[1] for e in ex]
    short = {'HEATER', 'NIGHT_HEAT', 'NIGHT_AC', 'COOL_SETPOINT', 'WEEKEND', 'LOW_OCC'}
    tab['evidence'] = [ev + (f"; {ph.split('; ')[0].split(', ')[1]}" if code in short and ', otaq başına' in ph else '')
                       for ev, ph, code in zip(tab.evidence, tab.physical, tab.code)] if len(tab) else tab.evidence
    total = float(h.kwh.sum())
    if tab.empty:
        verdict = ('Əhəmiyyətli anomaliya tapılmadı: bütün günlər baza modelin normal diapazonundadır '
                   f'(blok həddi S≥{S_MIN}, gün həddi z≥{Z_DAY}).')
    else:
        verdict = (f"{len(tab)} israf halı, cəmi ≈{_fmt(tab.kwh.sum())} kVt·saat (illik istehlakın "
                   f"{tab.kwh.sum() / total * 100:.1f}%-i, ≈{_fmt(tab.kwh.sum() * TARIFF)} AZN).")
    res = Findings(tab, bl, h, pt, verdict, bld=bld)
    res.savings = savings(res)
    return res


def savings(fd: Findings) -> pd.DataFrame:
    """Sistem işləsəydi: xəbərdarlıq (səbəbli blok həddi keçilən gün) + reaksiya müddətindən sonrakı israf qarşısı alınardı.
    Baza: kataloq reaksiya müddəti, 100%; konservativ: müddət 2 dəfə, 70%."""
    h, pt = fd.hourly, fd.parts
    rows = []
    for r in fd.table.itertuples():
        hours = [int(x) for x in r.hours.split(',')]
        if r.chronic:
            dates = sorted(h[~h.work & h.date.between(r.start, r.end)].date.unique())
            d = pd.Series(r.mean_kw * 24, index=pd.DatetimeIndex(dates))
            alarm_idx = 6                      # ~3 həftəsonu lazımdır
        else:
            sel = h.date.between(r.start, r.end) & h.h.isin(hours) & ((h.work & r.wd_in) | (~h.work & r.nw_in))
            d = h[sel].groupby('date').res.sum().clip(lower=0)
            zp = pt[(pt.part == r.part0)].set_index('date').z.reindex(d.index).fillna(0)
            cs = np.cumsum(zp.values) / np.sqrt(np.arange(1, len(zp) + 1))
            hit = np.where((cs >= S_MIN) | (zp.values >= Z_DAY))[0]
            alarm_idx = int(hit[0]) if len(hit) else max(len(d) - 1, 0)
        lag = LAG.get(r.code, 1)
        base = float(d.iloc[alarm_idx + 1 + lag:].sum())
        cons = float(d.iloc[alarm_idx + 1 + 2 * lag:].sum()) * 0.7
        rows.append(dict(start=r.start.date(), end=r.end.date(), part=r.part, code=r.code, waste_kwh=float(d.sum()),
                         alarm=d.index[min(alarm_idx, len(d) - 1)].date() if len(d) else None,
                         avoided_baza=base, avoided_konservativ=cons))
    return pd.DataFrame(rows, columns=['start', 'end', 'part', 'code', 'waste_kwh', 'alarm', 'avoided_baza', 'avoided_konservativ'])
