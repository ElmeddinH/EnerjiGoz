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

from .baseline import Baseline

CATALOG = {
    'HEATER': dict(
        title='Fərdi elektrik qızdırıcıları / mərkəzi isitmə çatışmır',
        cause='Soyuq havada artım yalnız insanlar binada olanda var və səhər 09:00-da pik edir — işçilər üşüyür və fərdi qızdırıcı qoşur.',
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
        cause='Soyutma mövsümündə artıq istehlak gündən-günə böyüyür və günün ən isti saatlarında maksimumdur — kompressor eyni soyuğu daha çox enerji ilə verir (kondensator çirklənməsi, freon azalması).',
        action='Texniki xidmət: kondensatorun təmizlənməsi, freon təzyiqinin və kompressorun yoxlanması.',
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
        title='Səbəb müəyyən edilmədi', cause='Forması kataloqdakı heç bir nümunəyə uyğun deyil; hava və insan sayı ilə izah olunmur.',
        action=('Mühəndis yoxlaması: 1) elektrik paneli — yerə sızma cərəyanı, qoruyucu açarın (УЗО/RCD) işləməsi, torpaqlanma; '
                '2) işləməyən, amma qoşulu qalan avadanlıq (nasos, kompressor); 3) son həftədə qoşulan yeni avadanlıq. '
                'Yoxlamadan sonra nəticəni qeyd edin: səbəb tapıldı / tapılmadı.'),
        owner='Baş energetik (elektrik-mexanik mühəndis)', guard='Nəticə jurnala yazılır və kataloqa yeni "barmaq izi" kimi əlavə olunur.',
        lag_days=2),
}


# Causes whose first action is the same physical fix (one operator, one action) share a family:
# acting on the first diagnosis already removes the final cause.
FAMILY = {'HEATER': 'heat_local', 'OVERHEAT': 'heat_plant', 'SIMUL_HC': 'heat_plant',
          'COOL_SETPOINT': 'cool_setpoint', 'CHILLER_DEGRADE': 'cool_service', 'OFFHOURS_RUN': 'schedule', 'UNKNOWN': 'unknown'}
# Escalation rule: if excess is still there ESCALATE_DAYS abnormal days after the first action took effect,
# the alert goes automatically to the next owner (service contractor) without waiting for a new diagnosis.
ESCALATE_DAYS = 2


def features(ep, daily: pd.DataFrame, hourly: pd.DataFrame, bl: Baseline) -> dict:
    t = daily[(daily.seg == ep.seg) & daily.date.isin(ep.days)].sort_values('date')
    m = bl.models['WH']
    T = float(t.temp.mean())
    zone = 'heating' if T < m.th + 2 else ('cooling' if T > m.tc - 1 else 'deadband')
    f = {'temp': T, 'zone': zone, 'excess_kwh': float(t.excess.sum()), 'days': len(t),
         'mean_excess_kw': float(t.excess.sum() / t.hours.sum()), 'z_mean': float(t.z.mean())}
    y = t.excess.values
    f['trend'] = float(np.polyfit(np.arange(len(y)), y, 1)[0] * len(y) / max(np.mean(y), 1)) if len(y) >= 4 else 0.0
    if ep.seg == 'WH':
        cols = [f'r{h}' for h in range(8, 18)]
        prof = t[cols].mean()
        f['morning_ratio'] = float(prof[['r8', 'r9']].mean() / max(prof[cols[2:]].mean(), 1e-6))
        h = hourly[hourly.date.isin(ep.days) & hourly.h.between(8, 17)]
        f['heat_follow'] = float(np.corrcoef(h.groupby('h').res.mean(), h.groupby('h').temp.mean())[0, 1])
    return f


def classify(ep, f: dict) -> str:
    if ep.seg == 'OFF':
        return 'OFFHOURS_RUN'
    if f['zone'] == 'deadband':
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


def severity(excess_kwh: float) -> str:
    return 'kritik' if excess_kwh >= 3000 else ('yüksək' if excess_kwh >= 800 else ('orta' if excess_kwh >= 250 else 'məlumat'))
