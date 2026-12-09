# Mənbə: ElmeddinH/EnerjiGoz, branch main, commit fe414f6, enerjigoz/building.py — dəyişdirilmədən kopyalanıb (T11, Variant C).
"""Bina modeli və avadanlıq iş saatlarının simulyasiyası.

Təşkilatçının verdiyi məlumat (07.12.2026): sahə 18 600 m², 12 mərtəbə, mərtəbələrin sahəsi eynidir, hər mərtəbədə
55 otaq; iş saatları B.e.–Cümə 08:00–18:00. Otaqların sahəsi və avadanlıqların iş saatları simulyasiya olunmalıdır.

Simulyasiya (sayğacdan yuxarıya doğru, yeni sensor tələb etmir):
  1. Hər avadanlıq qrupu üçün iş qrafiki — ASHRAE 90.1 ofis qrafikləri məntiqi ilə, amma binanın ÖZ datasından:
     HVAC/AHU yalnız binada insan olanda işləyir (datada 08:00-dan əvvəl əvvəlcədən işə salma görünmür; 18:00–19:00-da
     insan sayı ilə birlikdə azalır); işıqlandırma iş vaxtından kənar ≈5–10%; server 24/7; qazanxana nasosları isitmə
     mövsümündə sutka boyu (gecə azaldılmış rejimdə); soyutma isti saatlarda və soyutma mövsümündə.
  2. Qrafiklərin miqyası iki şərtə birlikdə uyğunlaşdırılır (mənfi olmayan ən kiçik kvadratlar):
     (a) binanın normal saatlıq istehlakı (baza model, anomaliyalar xaric), (b) alt-sayğacların illik payları.
  3. Nəticə: hər saat üçün 6 qrupun simulyasiya olunmuş yükü. Bununla hər tapıntı (i) ehtimal olunan avadanlıq qrupuna,
     (ii) mərtəbə/otaq ölçüsünə və fiziki ekvivalentə (neçə qızdırıcı, neçə kondisioner) çevrilir.

Bu, fərziyyədir: alt-sayğacların yalnız illik cəmi məlumdur. Saatlıq bölgü yoxlama üçün istiqamət verir, ölçmə deyil."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

AREA_M2 = 18600.0
FLOORS = 12
ROOMS_PER_FLOOR = 55
HEATER_KW = 2.0          # tipik fərdi elektrik qızdırıcısı (yağlı radiator / konvektor)
SPLIT_AC_KW = 1.5        # tipik split kondisioner (≈12 000 BTU), elektrik gücü

# kod, ad, 2025 alt-sayğac payı (Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx)
GROUPS = [
    ('cooling', 'Mərkəzi çiller və VRF soyutma', 0.326),
    ('ahu', 'AHU ventilyasiyası və VAV', 0.218),
    ('heating', 'Mərkəzi isitmə: qazanxana və nasoslar', 0.143),
    ('plug', 'Fərdi elektrik qızdırıcıları və rozetkalar', 0.125),
    ('light', 'İşıqlandırma, liftlər və İT avadanlıqları', 0.103),
    ('server', 'Server otağının dəqiq kondisionerləri', 0.085),
]
GROUP_NAME = {g: n for g, n, _ in GROUPS}
SHORT = {'cooling': 'çiller/VRF', 'ahu': 'AHU/VAV', 'heating': 'qazanxana/nasoslar', 'plug': 'qızdırıcı/rozetka',
         'light': 'işıq/lift/İT', 'server': 'server kondisioneri'}
FILE_NAMES = {n: g for g, n, _ in GROUPS}

# tapıntı kodu → ehtimal olunan avadanlıq qrupları (birinci əsasdır)
CODE_GROUPS = {
    'HEATER': ['plug', 'heating'], 'OVERHEAT': ['heating', 'plug'], 'SIMUL_HC': ['cooling', 'heating', 'ahu'],
    'CHILLER_DEGRADE': ['cooling'], 'COOL_SETPOINT': ['cooling'], 'NIGHT_AC': ['cooling', 'ahu'],
    'NIGHT_HEAT': ['plug', 'heating'], 'NIGHT_SCHED': ['light', 'ahu'], 'EARLY_START': ['ahu', 'cooling', 'heating'],
    'WEEKEND': ['ahu', 'light', 'cooling'], 'LOW_OCC': ['light', 'ahu', 'plug'], 'CONSTANT': ['plug', 'server'],
    'CYCLING': ['plug'], 'UNEXPLAINED': [], 'SPIKE': [],
}


@dataclass
class Building:
    area_m2: float = AREA_M2
    floors: int = FLOORS
    rooms_per_floor: int = ROOMS_PER_FLOOR
    shares: dict = field(default_factory=lambda: {g: s for g, _, s in GROUPS})
    shares_source: str = '2025 alt-sayğac payları (standart)'
    sim: pd.DataFrame | None = None          # saatlıq, hər qrup üçün kVt
    fit: dict = field(default_factory=dict)

    @property
    def rooms(self) -> int:
        return self.floors * self.rooms_per_floor

    @property
    def floor_area(self) -> float:
        return self.area_m2 / self.floors

    @property
    def room_area(self) -> float:
        return self.floor_area / self.rooms_per_floor

    def summary(self, annual_kwh: float | None = None) -> dict:
        out = {'sahə_m2': self.area_m2, 'mərtəbə': self.floors, 'otaq_mərtəbədə': self.rooms_per_floor,
               'otaq_cəmi': self.rooms, 'mərtəbə_sahəsi_m2': round(self.floor_area, 1), 'otaq_sahəsi_m2': round(self.room_area, 1)}
        if annual_kwh:
            out['EUI_kVt_saat_m2_il'] = round(annual_kwh / self.area_m2, 1)
        return out


# ----------------------------------------------------------------------------------------------- inputs
def read_area(path: str) -> float | None:
    """Rəsmi Excel faylının başlıq hissəsindən 'Obyektin sahəsi (m²):' dəyərini oxuyur."""
    try:
        raw = pd.read_excel(path, header=None, nrows=9) if not str(path).lower().endswith('.csv') else pd.read_csv(path, header=None, nrows=9)
    except Exception:
        return None
    for _, row in raw.iterrows():
        vals = list(row.values)
        for i, v in enumerate(vals[:-1]):
            if isinstance(v, str) and 'sahəsi' in v.lower():
                try:
                    return float(str(vals[i + 1]).replace(' ', '').replace(',', '.'))
                except ValueError:
                    pass
    return None


def read_shares(path: str) -> dict | None:
    """Avadanlıq faylından payları oxuyur (ad uyğun gəlməyən sətirlər nəzərə alınmır, 'CƏMİ' çıxarılır)."""
    try:
        raw = pd.read_excel(path, header=None)
    except Exception:
        return None
    out = {}
    for _, row in raw.iterrows():
        name = str(row.iloc[0]).strip()
        if name in FILE_NAMES:
            try:
                out[FILE_NAMES[name]] = float(row.iloc[1])
            except (TypeError, ValueError):
                pass
    if len(out) < 4:
        return None
    tot = sum(out.values())
    return {g: v / tot for g, v in out.items()}


# ----------------------------------------------------------------------------------------------- schedules
def schedules(df: pd.DataFrame, th: float = 9.0, tc: float = 22.5) -> pd.DataFrame:
    """Hər qrup üçün iş qrafiki sütunları (miqyassız). df: ts, date, h, temp, occ, work."""
    occ_ref = max(float(df.loc[df.work & df.h.between(8, 17), 'occ'].quantile(0.95)) if (df.work & df.h.between(8, 17)).any() else 1.0, 1.0)
    occf = (df.occ / occ_ref).clip(0, 1.2).values
    work = df.work.values
    h = df.h.values
    T = df.temp.values
    # binada insan olan saatlar: iş günü 08–17 tam; 18–19 insan sayı ilə azalır (datada belədir); qalan saatlar ≈0
    hvac = np.where(work & (h >= 8) & (h <= 17), 1.0, np.where(work & ((h == 18) | (h == 19)), np.minimum(occf / max(occf[(h == 12) & work].mean() if ((h == 12) & work).any() else 1, 1e-6), 1.0), 0.0))
    daily_T = pd.Series(T, index=df.date.values).groupby(level=0).transform('mean').values
    t3 = pd.Series(daily_T).rolling(72, min_periods=1, center=True).mean().values
    heat_season = (t3 < 12.0).astype(float)
    cool_season = (daily_T >= tc - 3).astype(float)
    off = 1 - hvac
    cols = {
        'cooling_temp': hvac * np.maximum(0, T - tc),                 # çiller/VRF: istiyə mütənasib, insan olanda
        'cooling_base': hvac * cool_season,                           # soyutma mövsümündə işləyən nasos/fanlar
        'cooling_eve': work * off * np.maximum(0, T - (tc + 3)),      # iş günü axşam/gecə isti saatlarda qismən (VRF)
        'ahu_on': hvac,                                               # fanlar yalnız iş vaxtı (datada pre-start yoxdur)
        'ahu_off': off,                                               # təcili/tüstü rejimi, kiçik
        'heating_on': heat_season * hvac,                             # qazanxana nasosları iş vaxtı
        'heating_off': heat_season * off,                             # gecə azaldılmış rejim (data icazə verdiyi qədər)
        'plug_heat': hvac * np.maximum(0, th - T),                    # fərdi qızdırıcılar soyuqda, insan olanda
        'plug_sockets': np.minimum(occf, 1.0),                        # rozetkalar insan sayına görə
        'plug_base': np.ones(len(df)),                                # gözləmə rejimi, soyuducular
        'light_occ': np.minimum(occf, 1.0),                           # işıq/lift/İT insan sayına görə
        'light_base': np.ones(len(df)),                               # təhlükəsizlik işığı, şəbəkə/İT (ASHRAE ≈5–10%)
        'server_const': np.ones(len(df)),                             # 24/7
    }
    return pd.DataFrame(cols, index=df.index)


COL_GROUP = {'cooling_temp': 'cooling', 'cooling_base': 'cooling', 'cooling_eve': 'cooling', 'ahu_on': 'ahu', 'ahu_off': 'ahu',
             'heating_on': 'heating', 'heating_off': 'heating', 'plug_heat': 'plug', 'plug_sockets': 'plug', 'plug_base': 'plug',
             'light_occ': 'light', 'light_base': 'light', 'server_const': 'server'}


def _nnls(A, b, it=50):
    """Kiçik ölçülü mənfi olmayan ən kiçik kvadratlar (aktiv çoxluq), scipy tələb etmir."""
    free = np.ones(A.shape[1], bool)
    x = np.zeros(A.shape[1])
    for _ in range(it):
        x[:] = 0
        sol, *_ = np.linalg.lstsq(A[:, free], b, rcond=None)
        x[free] = sol
        neg = free & (x < 0)
        if not neg.any():
            break
        free[np.argmin(np.where(neg, x, np.inf))] = False
    return np.maximum(x, 0)


# Gecə (iş vaxtından kənar) fiziki hədləri: qrupun iş vaxtı maksimumuna nisbətən.
# Yalnız sayğac datası gecə yükünü qruplar arasında ayıra bilmir (hamısı sabitdir), ona görə tipik ofis qrafikləri
# (ASHRAE 90.1 / PNNL prototip ofis məntiqi) ilə bağlanır:
#   işıq/lift/İT: təhlükəsizlik işığı, şəbəkə avadanlığı, lift gözləmə rejimi ≈10%;
#   rozetka yükü: soyuducular, kompüter/printer gözləmə rejimi, daimi qoşulu cihazlar ≈30%;
#   AHU: insan yoxdursa fanlar dayanır — yalnız sanitar/tüstü ventilyasiyası ≈5%.
OFF_RATIO = {('light_base', 'light_occ'): 0.10, ('plug_base', 'plug_sockets'): 0.30, ('ahu_off', 'ahu_on'): 0.05}


def simulate(df: pd.DataFrame, base_kwh: np.ndarray, bld: Building, th: float = 9.0, tc: float = 22.5,
             share_weight: float = 3.0, off_weight: float = 30.0) -> Building:
    """Qrafikləri binanın normal istehlakına (base_kwh), illik paylara və gecə fiziki hədlərinə birlikdə kalibrləyir."""
    S = schedules(df, th, tc)
    cols = list(S.columns)
    A = S.values
    y = np.asarray(base_kwh, float)
    ok = np.isfinite(y)
    A, y_ok = A[ok], y[ok]
    total = y_ok.sum()
    # payların şərtləri: hər qrupun illik cəmi = pay × ümumi
    rows, rhs = [], []
    n = len(y_ok)
    w = share_weight * np.sqrt(n) / max(total, 1e-9) * y_ok.std()
    for g, _, _ in GROUPS:
        r = np.array([A[:, j].sum() if COL_GROUP[c] == g else 0.0 for j, c in enumerate(cols)])
        rows.append(r * w); rhs.append(bld.shares.get(g, 0.0) * total * w)
    # gecə hədləri: β_gecə − nisbət × β_gündüz = 0 (yumşaq şərt, böyük çəki ilə)
    wo = off_weight * np.sqrt(n) * y_ok.std() / max(y_ok.mean(), 1e-9)
    for (lo, hi), ratio in OFF_RATIO.items():
        r = np.zeros(len(cols))
        r[cols.index(lo)] = 1.0
        r[cols.index(hi)] = -ratio
        rows.append(r * wo); rhs.append(0.0)
    beta = _nnls(np.vstack([A, np.array(rows)]), np.concatenate([y_ok, np.array(rhs)]))
    part = pd.DataFrame(S.values * beta, index=df.index, columns=cols)
    sim = pd.DataFrame({g: part[[c for c in cols if COL_GROUP[c] == g]].sum(axis=1) for g, _, _ in GROUPS})
    fitted = sim.sum(axis=1).values
    res = y[ok] - fitted[ok]
    sim_share = sim[ok].sum() / sim[ok].sum().sum()
    bld.sim = sim
    bld.fit = {'cvrmse_pct': float(np.sqrt((res ** 2).mean()) / y_ok.mean() * 100),
               'r2': float(1 - (res ** 2).sum() / ((y_ok - y_ok.mean()) ** 2).sum()),
               'share_sim': {g: float(sim_share[g]) for g, _, _ in GROUPS},
               'share_meter': {g: float(bld.shares.get(g, 0.0)) for g, _, _ in GROUPS},
               'coef': {c: float(b) for c, b in zip(cols, beta)}}
    return bld


def share_table(bld: Building) -> pd.DataFrame:
    f = bld.fit
    return pd.DataFrame({'Avadanlıq qrupu': [GROUP_NAME[g] for g, _, _ in GROUPS],
                         'Alt-sayğac payı, %': [round(f['share_meter'][g] * 100, 1) for g, _, _ in GROUPS],
                         'Simulyasiya payı, %': [round(f['share_sim'][g] * 100, 1) for g, _, _ in GROUPS]})


def typical_profiles(df: pd.DataFrame, bld: Building) -> dict:
    """Orta iş günü və qeyri-iş günü üzrə qrupların saatlıq yükü (qrafik üçün), yay və qış ayrıca."""
    s = bld.sim.copy()
    s['h'] = df.h.values; s['work'] = df.work.values; s['m'] = df.date.dt.month.values
    out = {}
    for name, sel in (('İş günü, iyul', s.work & (s.m == 7)), ('İş günü, yanvar', s.work & (s.m == 1)),
                      ('Qeyri-iş günü, iyul', ~s.work & (s.m == 7))):
        out[name] = s[sel].groupby('h')[[g for g, _, _ in GROUPS]].mean()
    return out


# ----------------------------------------------------------------------------------------------- findings
def explain(row, hourly: pd.DataFrame, bld: Building) -> tuple[str, str]:
    """Tapıntı → (ehtimal olunan avadanlıq qrupu, fiziki izah). hourly: findings._hourly çıxışı (eyni index)."""
    kw = float(row.mean_kw) if np.isfinite(row.mean_kw) else 0.0
    per_floor = kw / bld.floors
    per_room_w = kw * 1000 / bld.rooms
    txt = f"≈{kw:.0f} kVt = mərtəbəyə {per_floor:.1f} kVt, otaq başına {per_room_w:.0f} Vt ({bld.rooms} otaq)"
    groups = list(CODE_GROUPS.get(row.code, []))
    sim = bld.sim
    hours = [int(x) for x in str(row.hours).split(',') if x != '']
    sel = hourly.date.between(row.start, row.end) & hourly.h.isin(hours) & \
        ((hourly.work & bool(row.wd_in)) | (~hourly.work & bool(row.nw_in)))
    if sim is not None and sel.any():
        load = sim.loc[hourly.index[sel]].mean()
        if not groups:        # kataloqda yoxdursa: həmin saatlarda ən böyük aktiv qrup
            groups = [load.idxmax()]
        multi = row.code in ('SIMUL_HC', 'WEEKEND', 'LOW_OCC', 'EARLY_START', 'NIGHT_SCHED')
        ref_groups = groups if multi else groups[:1]
        ref = float(load[ref_groups].sum())
        if ref > 1:
            what = ' + '.join(SHORT[g] for g in ref_groups)
            txt += f"; həmin saatlarda normal {what} ≈{ref:.0f} kVt, artıq onun {kw / ref * 100:.0f}%-i"
    if row.code in ('HEATER', 'NIGHT_HEAT'):
        n = kw / HEATER_KW
        txt += f"; ekvivalent ≈{n:.0f} fərdi qızdırıcı ({HEATER_KW:.0f} kVt) — otaqların ≈{n / bld.rooms * 100:.0f}%-i"
    elif row.code in ('NIGHT_AC', 'COOL_SETPOINT', 'WEEKEND'):
        n = kw / SPLIT_AC_KW
        txt += f"; ekvivalent ≈{n:.0f} split kondisioner ({SPLIT_AC_KW:.1f} kVt)" + \
            (f" — mərtəbəyə ≈{n / bld.floors:.0f}" if n / bld.floors >= 1.5 else '')
    elif row.code in ('CONSTANT', 'CYCLING'):
        txt += f"; server otağı yükü ilə müqayisə: {kw / max(sim['server'].mean(), 1e-6) * 100:.0f}%" if sim is not None else ''
    elif row.code == 'LOW_OCC':
        txt += '; boş mərtəbələrdə işıq/AHU söndürülmür'
    names = ', '.join(GROUP_NAME[g] for g in groups) if groups else '—'
    return names, txt
