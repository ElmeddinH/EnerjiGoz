"""Waste fingerprints: map an episode's shape to a likely cause, an action, an owner and a prevention guard.

Features (all from the meter, weather and people count — no extra sensors):
  segment      working hours only / off-hours (nights, non-working days)
  temp zone    heating (< Th+2), dead-band (between), cooling (> Tc-1), using the building's own balance points
  morning      share of excess in 08-09 vs. the rest of the day (heating warm-up signature)
  heat follow  correlation of hourly excess with hourly temperature inside the day (cooling signature)
  trend        growth of daily excess across the episode (degradation signature)"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .baseline import Baseline, work_hours

CATALOG = {
    'HEATER': dict(
        title='Fərdi elektrik qızdırıcıları / mərkəzi isitmə çatışmır',
        cause='Soyuq havada artım iş saatlarında, insanlar binada olanda yaranır — işçilər üşüyür və fərdi qızdırıcı qoşur.',
        action='Qazanxananın çıxış temperaturunu və problemli mərtəbələrin radiatorlarını yoxlayın; şikayət gələn zonada isitməni bərpa edin.',
        owner='Qazanxana operatoru + mərtəbə məsulları',
        guard='"Üşüyürəm" düyməsi: işçi qızdırıcı qoşmaq əvəzinə botda zonanı bildirir, sistem isitməni həmin zonada düzəldir; ağıllı rozetkalar iş saatından sonra qızdırıcıları kəsir.',
        lag_days=2),
    'SIMUL_HC': dict(
        title='Eyni vaxtda isitmə və soyutma (keçid mövsümü)',
        cause='Hava nə isitmə, nə soyutma tələb etmir (binanın balans nöqtələri arasında), amma iş saatlarında yük 20%+ yüksəkdir — isitmə və soyutma bir-biri ilə "döyüşür".',
        action='İsitmə dövrəsini dayandırın və ya çilleri söndürün; AHU-da qızdırıcı və soyuducu klapanların eyni vaxtda açıq olmadığını yoxlayın.',
        owner='Baş energetik / BMS operatoru',
        guard='Mövsüm keçid qoruyucusu: 3 günlük hava proqnozuna görə isitmə və soyutma eyni anda icazə almır (interlok).',
        lag_days=1),
    'CHILLER_DEGRADE': dict(
        title='Çiller/VRF səmərəliliyi tədricən pisləşir',
        cause='Soyutma mövsümündə artıq istehlak gündən-günə böyüyür və günün ən isti saatlarında maksimumdur — kompressor eyni soyuğu daha çox enerji ilə verir (soyuducu agentin — freonun — sızması, kondensatorun çirklənməsi, ventilyator və ya kompressor pilləsinin nasazlığı).',
        action='Texniki xidmət: kondensatorun təmizlənməsi, soyuducu agentin (freonun) təzyiqinin, kondensator ventilyatorlarının və kompressorun yoxlanması.',
        owner='Soyutma sistemi üzrə xidmət podratçısı',
        guard='Çiller sağlamlıq indeksi: hər isti dərəcəyə düşən kVt·saat izlənir; +10% artımda iş sifarişi avtomatik açılır — itki böyüməmiş.',
        # working days for the service contractor once the job is raised
        lag_days=4),
    'COOL_SETPOINT': dict(
        title='Soyutma setpointi aşağı / əl ilə ötürmə',
        cause='Soyutma mövsümündə iş saatlarında sabit artıq yük; eyni temperaturda bir neçə həftə əvvəl/sonra normal — temperatur tapşırığı aşağı salınıb və ya VRF pultlarında əl ilə dəyişdirilib.',
        action='Mərkəzi setpointi 24 °C-yə qaytarın, VRF pultlarında icazə aralığını məhdudlaşdırın.',
        owner='BMS operatoru',
        guard='Setpoint kilidi: soyutmada ≥24 °C, isitmədə ≤21 °C; dəyişikliklər jurnala düşür.',
        lag_days=1),
    'OVERHEAT': dict(
        title='Həddən artıq / vaxtından əvvəl isitmə',
        cause='Mülayim soyuqda iş saatlarında artım; eyni temperaturlu digər mövsüm günlərində yoxdur — isitmə mövsümü erkən və ya yüksək setpointlə başladılıb.',
        action='İsitmə əyrisini (xarici temperatura görə su temperaturu) və setpointləri yoxlayın.',
        owner='Qazanxana operatoru',
        guard='Mövsüm keçid qoruyucusu + setpoint kilidi.',
        lag_days=1),
    'OFFHOURS_RUN': dict(
        title='Gecə / həftə sonu rejimi işləmir',
        cause='Artım binada 2–20 nəfər olan saatlarda (gecələr, qeyri-iş günləri) — avadanlıq cədvələ görə sönmür.',
        action='BMS cədvəlini yoxlayın: qazanxana nasosları, AHU və işıqlandırma gecə/həftə sonu rejiminə keçməlidir.',
        owner='BMS operatoru',
        guard='Təqvim sinxronizasiyası: rəsmi bayram təqvimi və turniket datası avtomatik gecə rejimini açır.',
        lag_days=1),
    'UNKNOWN': dict(
        title='Naməlum anomaliya', cause='Forması kataloqdakı heç bir nümunəyə uyğun deyil.',
        action='Yerində yoxlama.', owner='Baş energetik', guard='—', lag_days=2),
}


# Causes whose first action is the same physical fix (one operator, one action) share a family:
# acting on the first diagnosis already removes the final cause.
FAMILY = {'HEATER': 'heat_local', 'OVERHEAT': 'heat_plant', 'SIMUL_HC': 'heat_plant',
          'COOL_SETPOINT': 'cool_setpoint', 'CHILLER_DEGRADE': 'cool_service', 'OFFHOURS_RUN': 'schedule', 'UNKNOWN': 'unknown'}
# Escalation rule: if excess is still there ESCALATE_DAYS abnormal days after the first action took effect,
# the alert goes automatically to the next owner (service contractor) without waiting for a new diagnosis.
ESCALATE_DAYS = 2


MORNING_PEAK_RATIO = 1.3     # peak hour excess vs median of the other working hours
# Heating season: a dead-band episode here is the heating plant over-working, not heating fighting cooling, unless
# the building still needed cooling in the PRIOR_DAYS before the episode (then the chillers may still be on).
HEATING_MONTHS = {10, 11, 12, 1, 2, 3}
PRIOR_DAYS = 30


def features(ep, daily: pd.DataFrame, hourly: pd.DataFrame, bl: Baseline) -> dict:
    t = daily[(daily.seg == ep.seg) & daily.date.isin(ep.days)].sort_values('date')
    m = bl.models['WH']
    T = float(t.temp.mean())
    zone = 'heating' if T < m.th + 2 else ('cooling' if T > m.tc - 1 else 'deadband')
    f = {'temp': T, 'zone': zone, 'excess_kwh': float(t.excess.sum()), 'days': len(t),
         'mean_excess_kw': float(t.excess.sum() / t.hours.sum()), 'z_mean': float(t.z.mean())}
    # season context: month of the start and working days in the cooling zone during the previous PRIOR_DAYS days
    prior = daily[(daily.seg == 'WH') & (daily.date < ep.start) & (daily.date >= ep.start - pd.Timedelta(days=PRIOR_DAYS))]
    f['month'] = int(pd.Timestamp(ep.start).month)
    f['prior_cooling_days'] = int((prior.temp > m.tc - 1).sum())
    y = t.excess.values
    f['trend'] = float(np.polyfit(np.arange(len(y)), y, 1)[0] * len(y) / max(np.mean(y), 1)) if len(y) >= 4 else 0.0
    if ep.seg == 'WH':
        wh = work_hours(hourly)
        prof = t[[f'r{h}' for h in wh if f'r{h}' in t.columns]].mean()
        # morning peak: the excess is highest in the first working hours and clearly above the rest of the day
        # (people arrive cold and switch heaters on). Checked here, not assumed in the message text.
        f['peak_hour'] = int(prof.idxmax()[1:]) if prof.notna().any() else -1
        rest = prof.drop(prof.idxmax()).median() if prof.notna().sum() > 1 else np.nan
        f['peak_ratio'] = float(prof.max() / rest) if rest and rest > 0 else float('nan')
        f['morning_peak'] = bool(f['peak_hour'] in wh[:3] and f['peak_ratio'] >= MORNING_PEAK_RATIO)
        h = hourly[hourly.date.isin(ep.days) & hourly.h.isin(wh)]
        f['heat_follow'] = float(np.corrcoef(h.groupby('h').res.mean(), h.groupby('h').temp.mean())[0, 1])
        # same days outside working hours: HVAC/people waste stops at night, an electrical always-on load does not
        o = hourly[hourly.date.isin(ep.days) & ~hourly.h.isin(wh)]
        f['off_kw'] = float(o.res.mean()) if len(o) else 0.0
        f['flat24'] = f['off_kw'] / max(f['mean_excess_kw'], 1e-6)
    return f


def classify(ep, f: dict) -> str:
    if ep.seg == 'OFF':
        return 'OFFHOURS_RUN'
    if f['zone'] == 'deadband':
        # heating season with no cooling demand in the last month: chillers are off, so "simultaneous heating and
        # cooling" is physically impossible; the plant over-heats (same rule as the heating zone)
        if f.get('month') in HEATING_MONTHS and f.get('prior_cooling_days', 1) == 0:
            return 'HEATER' if f['temp'] < 7 else 'OVERHEAT'
        return 'SIMUL_HC'
    if f['zone'] == 'cooling':
        # degradation is a slow, multi-week process: excess keeps growing over >= 10 working days
        if f['days'] >= 10 and f['trend'] > 0.3:
            return 'CHILLER_DEGRADE'
        return 'COOL_SETPOINT'
    if f['zone'] == 'heating':
        # deep cold + occupancy-linked excess -> people plug in heaters; mild cold -> plant over-heats
        return 'HEATER' if f['temp'] < 7 else 'OVERHEAT'
    return 'UNKNOWN'


# When the meter cannot name the cause, the shape of the excess still tells an engineer where to look.
CHECKLISTS = {
    'baseload': dict(
        title='Daimi "gizli" yük (gecə-gündüz eyni)',
        items=['Elektrik paneli: yerə sızma cərəyanı, diferensial qoruyucu açarların (RCD) işləməsi, torpaqlanmanın müqaviməti',
               'İşləməyən, amma şəbəkəyə qoşulu qalan avadanlıq (ehtiyat nasos, kompressor, mühərrik qızdırıcıları): ayrıca açarla ayırın',
               'Son vaxtlar qoşulan daimi yük (server, qızdırıcı, işıqlandırma dövrəsi), əlavə/köhnə sayğaclar',
               'BMS gecə cədvəli: AHU, nasoslar, işıqlandırma həqiqətən sönürmü']),
    'electrical': dict(
        title='Elektrik təsərrüfatı (yük artdıqca artır)',
        items=['Calaqlar, klemmalar, avtomatlar: termal kamera ilə qızma yoxlaması',
               'Kabel kəsiyi qoşulan gücə uyğundurmu; uzun kabel xətləri',
               'Transformatorun yüklənməsi və temperaturu; fazalar arası balans',
               'Gərginlik və cos φ ölçməsi (portativ analizator ilə 1 həftə)']),
    'hvac': dict(
        title='İsitmə/soyutma sistemi (hava ilə dəyişir)',
        items=['Klapanlar və aktuatorlar: bağlı olmalı olan açıq qalırmı',
               'Temperatur sensorlarının kalibrlənməsi, setpointlər',
               'Nasos və ventilyatorların tezlik çeviriciləri, filtrlər']),
    'new_load': dict(
        title='Qəfil yeni yük',
        items=['Epizodun başladığı gün nə dəyişib: yeni avadanlıq, təmir, cədvəl dəyişikliyi',
               'Təmirdən sonra əl rejimində qalan avadanlıq (BMS "manual override")',
               'Kiçik hissə-hissə yoxlama: mərtəbə/panel üzrə ayırıb ölçmək']),
}


def inspection(ep, f: dict, code: str) -> dict | None:
    """Engineer checklist when the cause is unknown or the shape contradicts the fingerprint, else None."""
    flat = ep.seg == 'WH' and f.get('flat24', 0.0) >= 0.6       # waste keeps going at night: not an HVAC/people cause
    if code != 'UNKNOWN' and not flat:
        return None
    if flat or ep.seg == 'OFF':
        area = 'baseload'
    elif abs(f.get('heat_follow', 0.0)) >= 0.6:
        area = 'hvac'
    elif f.get('trend', 0.0) <= 0.1 and f.get('days', 0) >= 3:
        area = 'new_load'
    else:
        area = 'electrical'
    why = ('artıq yük gecə də davam edir, bu, kataloqdakı səbəbə uyğun deyil' if flat
           else 'israfın forması kataloqdakı heç bir səbəbə uyğun gəlmir')
    return dict(area=area, why=why, **CHECKLISTS[area])


def severity(excess_kwh: float) -> str:
    return 'kritik' if excess_kwh >= 3000 else ('yüksək' if excess_kwh >= 800 else ('orta' if excess_kwh >= 250 else 'məlumat'))
