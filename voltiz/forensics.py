"""6-Detektorlu Anomaliya Forensikası, Meyl/Kəsişmə İzləyicisi, ACF Periodoqram və Mühəndis Yoxlama Siyahıları."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .baseline import BaselineModel, WORK_HOURS, assign_regime
from .config import CO2_KG_PER_KWH, TARIFF_AZN_PER_KWH  # noqa: F401 — P18: 0.384 kq/kVt·s, mənbə voltiz/config.py-da (geriyə uyğunluq üçün burada da)
from .ingest import BuildingDataset

TARIFF_COMMERCIAL = TARIFF_AZN_PER_KWH  # T31b: config.py (Tarif Şurası 29.12.2024, qeyri-əhali, ƏDV daxil)

FAULT_CATALOG: dict[str, dict[str, Any]] = {
    "CHILLER_DEGRADE": {
        "title": "Çiller/VRF soyutma səmərəliliyi tədricən pisləşir (freon sızması / kondensator çirklənməsi)",
        "owner": "Soyutma sistemi servis podratçısı",
        "lag_days": 4,
        "system": "chiller_vrf",
        "guardrail": "Çiller sağlamlıq indeksi: kVt/°C meyli (b) +10% artdıqda avtomatik servis iş sifarişi açılır.",
        "checklist": [
            "Xarici kondensator batareyalarının toz/çirk tutulmasını yoxlayın və yuyun",
            "Soyuducu konturda freon təzyiqini və superheat/subcooling dəyərlərini ölçün",
            "Kompressor fazaları üzrə cərəyan balansını kleşşi-ampermetrlə yoxlayın",
            "Çiller çıxış/giriş su temperatur fərqini (ΔT) yoxlayın",
        ],
    },
    "COOL_SETPOINT": {
        "title": "Soyutma setpointi aşağı salınıb və ya VRF pultları əl ilə ötürülüb (override)",
        "owner": "BMS operatoru",
        "lag_days": 1,
        "system": "chiller_vrf",
        "guardrail": "Setpoint kilidi: soyutma mövsümündə mərkəzi icazə həddi ≥24 °C, əl ilə dəyişiklik jurnala düşür.",
        "checklist": [
            "BMS-də mərkəzi soyutma setpointini 24 °C standartına qaytarın",
            "Mərtəbə VRF divar pultlarında yerli 18–20 °C override rejimlərini sıfırlayın",
            "Soyutma mövsümünün sonu (payız keçidi) üçün xarici temperatur blokunu aktivləşdirin",
        ],
    },
    "SIMUL_HC": {
        "title": "Keçid mövsümündə eyni vaxtda isitmə və soyutma (sistemlərin toqquşması)",
        "owner": "Baş energetik / BMS operatoru",
        "lag_days": 1,
        "system": "ahu_vav",
        "guardrail": "Mövsüm keçid interloku: 3 günlük hava proqnozuna görə isitmə və soyutma eyni anda icazə almır.",
        "checklist": [
            "AHU qurğularında qızdırıcı və soyuducu su klapanlarının eyni anda açıq (sızma) olmadığını yoxlayın",
            "Xarici temperatur 12–22 °C ölü zonasında qazanxana dövrəsini və ya çilleri dayandırın",
            "Günəş düşən və kölgə fasad zonalarında VRF rejim toqquşmasını yoxlayın",
        ],
    },
    "HEATER": {
        "title": "Soyuq havada fərdi elektrik qızdırıcılarının kütləvi qoşulması (mərkəzi isitmə çatışmır)",
        "owner": "Qazanxana operatoru + mərtəbə məsulları",
        "lag_days": 2,
        "system": "heaters_plugs",
        "guardrail": "«Üşüyürəm» rəqəmsal siqnalı + ağıllı rozetka: işçi qızdırıcı qoşmaq əvəzinə soyuq zonanı bildirir.",
        "checklist": [
            "Qazanxananın çıxış su temperaturunu və dövriyyə nasoslarının təzyiqini yoxlayın",
            "Şimal fasad və yuxarı mərtəbə radiatorlarında hava tıxacını (purging) təmizləyin",
            "Mərtəbə paylayıcı şitlərdə rozetka xətlərinin səhər 08:00–10:00 cərəyan pikini ölçün",
        ],
    },
    "OVERHEAT": {
        "title": "Həddən artıq və ya vaxtından əvvəl mərkəzi isitmə (yüksək setpoint)",
        "owner": "Qazanxana operatoru",
        "lag_days": 1,
        "system": "boiler_pumps",
        "guardrail": "Xarici temperatura bağlı avtomatik isitmə əyrisi + otaq setpoint limiti ≤21 °C.",
        "checklist": [
            "Qazanxana hava kompensasiya əyrisini (outdoor reset curve) yoxlayın",
            "Otaq/zona termostatlarının ≤21 °C həddində olduğunu təsdiqləyin",
            "Mülayim günlərdə (>11 °C) gündüz isitmə kəsimini aktivləşdirin",
        ],
    },
    "WEEKEND": {
        "title": "Qeyri-iş günlərində HVAC və işıqlandırma gecə (setback) rejiminə keçmir",
        "owner": "BMS operatoru",
        "lag_days": 1,
        "system": "ahu_vav",
        "guardrail": "Rəsmi bayram/həftəsonu təqvimi və turniket sayğacı ilə BMS gecə rejiminin avto-sinxronizasiyası.",
        "checklist": [
            "BMS illik təqvimində şənbə-bazar və rəsmi bayram günlərini yoxlayın",
            "Qeyri-iş günlərində AHU ventilyatorlarının, dəhliz işıqlarının və dövriyyə nasoslarının statusunu yoxlayın",
            "Mühafizə postundan kənar mərtəbələrdə boş-bina rejimini aktivləşdirin",
        ],
    },
    "NIGHT_AC": {
        "title": "Gecə saatlarında soyutma / kondisioner avadanlığı söndürülmür",
        "owner": "BMS operatoru / növbətçi mühəndis",
        "lag_days": 1,
        "system": "chiller_vrf",
        "guardrail": "Saat 19:00-dan sonra server otağı xaric bütün VRF/split xətlərinin avtomatik gecə kilidi.",
        "checklist": [
            "İş saatından sonra açıq qalan VRF/split kondisioner zonalarını mərtəbə üzrə yoxlayın",
            "BMS gecə söndürmə taymerinin (after-hours sweep) aktiv olduğunu təsdiqləyin",
            "Server otağı dəqiq kondisionerləri xaricindəki soyutma xətlərini ayırın",
        ],
    },
    "NIGHT_SCHED": {
        "title": "İş vaxtından kənar (gecə/həftəsonu) nasos, AHU və ya işıqlandırma sönmür",
        "owner": "BMS operatoru",
        "lag_days": 1,
        "system": "boiler_pumps",
        "guardrail": "Turniket çıxış siqnalı (<15 nəfər) ilə gecə setback rejiminin məcburi işə düşməsi.",
        "checklist": [
            "Qazanxana dövriyyə nasoslarının və AHU-ların gecə cədvəlini yoxlayın",
            "Gecə növbətçi gəzintisində yanılı qalan işıq və avadanlıq xətlərini qeyd edin",
        ],
    },
    "CYCLING": {
        "title": "Periodik özü qoşulan avadanlıq (boyler, su qızdırıcısı və ya təzyiq itirən kompressor)",
        "owner": "Elektrik-mexanik mühəndisi",
        "lag_days": 2,
        "system": "heaters_plugs",
        "guardrail": "Ağıllı rozetka / kontaktor taymeri ilə qeyri-iş saatlarında boyler və su dispenserlərinin kəsilməsi.",
        "checklist": [
            "Mətbəx boylerləri, su qızdırıcıları və isti su dispenserlərinin gecə termostat dövriyyəsini yoxlayın",
            "Hava/su təzyiq kompressorunda sızma səbəbindən periodik işə düşməni yoxlayın",
            "İş vaxtından kənar avtomatik söndürmə taymeri quraşdırın",
        ],
    },
    "CONSTANT": {
        "title": "Sutka boyu (24/7) izahsız sabit əlavə yük — elektrik sızması və ya daimi qoşulu qurğu",
        "owner": "Baş elektrik mühəndisi",
        "lag_days": 2,
        "system": "lighting_it",
        "guardrail": "Paylayıcı şitlərdə diferensial sızma cərəyanı (RCD/УЗО) monitorinqi və faza balansı auditi.",
        "checklist": [
            "Baş və mərtəbə elektrik panellərində yerə sızma cərəyanını, УЗО/RCD-ni və torpaqlanmanı yoxlayın",
            "İşləməyən, lakin şəbəkədə boşda qoşulu qalan nasos/kompressor/qızdırıcı xətlərini kleşşi-ampermetrlə ölçün",
            "Son günlərdə icazəsiz qoşulmuş 24/7 yükü (server, qızdırıcı, boyler) müəyyən edin",
        ],
    },
    "EARLY_START": {
        "title": "HVAC sisteminin səhər tezdən həddindən artıq erkən işə salınması (05:00–07:59)",
        "owner": "BMS operatoru",
        "lag_days": 1,
        "system": "ahu_vav",
        "guardrail": "Optimal start alqoritmi: sabit 05:00 əvəzinə xarici temperatura görə 30–75 dəq əvvəl işə düşmə.",
        "checklist": [
            "BMS-də AHU, çiller və qazanxananın səhər start saatını 05:00-dan optimal start rejiminə keçirin",
            "Qeyri-iş günlərində səhər pre-conditioning rejimini bloklayın",
        ],
    },
    # T11: EnerjiGöz mühərrikinin Voltİz-də əvvəl olmayan kodları (yoxlama bəndləri EnerjiGöz CHECK kataloqundan)
    "NIGHT_HEAT": {
        "title": "Elektrik qızdırıcıları / isitmə iş vaxtından sonra söndürülmür",
        "owner": "Mərtəbə məsulları / növbətçi mühəndis",
        "lag_days": 1,
        "system": "heaters_plugs",
        "guardrail": "İş vaxtından sonra rozetka xətlərinin avtomatik kəsilməsi (kontaktor taymeri) + isitmə cədvəlinin gecə rejimi.",
        "checklist": [
            "Gecə qoşulu qalan elektrik qızdırıcılarını mərtəbə gəzintisi ilə yoxlayın",
            "İsitmə cədvəlinin gecə (setback) rejimini yoxlayın",
        ],
    },
    "LOW_OCC": {
        "title": "Binada adam az olub, amma istehlak iş günü səviyyəsində qalıb",
        "owner": "BMS operatoru / inzibati-təsərrüfat şöbəsi",
        "lag_days": 1,
        "system": "lighting_it",
        "guardrail": "Turniket datası ilə zona üzrə işıq və HVAC-ın avtomatik azaldılması.",
        "checklist": [
            "Turniket datası ilə mərtəbə/zona üzrə işıq və HVAC-ın avtomatik azaldılmasını yoxlayın",
            "Boş mərtəbələrdə AHU və VRF cədvəlini yoxlayın",
            "Məzuniyyət/tədbir günləri üçün BMS təqvimini yeniləyin",
        ],
    },
    "UNEXPLAINED": {
        "title": "İnsan sayı və temperaturla izah olunmayan artım (əl ilə qoşulmuş avadanlıq və ya idarəetmə xətası)",
        "owner": "Baş elektrik mühəndisi",
        "lag_days": 2,
        "system": "lighting_it",
        "guardrail": "Panel üzrə faza cərəyanı monitorinqi: hansı xəttin artdığı avtomatik göstərilir.",
        "checklist": [
            "Son həftələrdə qoşulan avadanlığı (server, qızdırıcı, emalatxana avadanlığı) müəyyən edin",
            "BMS-də əl ilə ötürmə (override) rejimini yoxlayın",
            "Panellər üzrə faza cərəyanlarını müqayisə edin — hansı xətt artıb",
        ],
    },
    # T35: xronik cədvəl israfı (chronic_schedule_items) — epizod deyil, bütün il hər iş günü eyni saatlarda
    "CHRONIC_SCHED": {
        "title": "HVAC/AHU cədvəli iş saatından əvvəl/sonra işləyir (binada az adam)",
        "owner": "BMS operatoru",
        "lag_days": 1,
        "system": "ahu_vav",
        "guardrail": "BMS cədvəli insan sayına bağlanır: iş saatından kənar AHU/HVAC yalnız binada adam olduqda işləyir.",
        "checklist": [
            "BMS-də AHU/HVAC-ın iş günü start və stop saatlarını yoxlayın (cədvəl iş saatından xeyli geniş ola bilər)",
            "Səhər/axşam saatlarında binada qalan insan sayı ilə AHU rejimini tutuşdurun",
        ],
    },
    "SPIKE": {
        "title": "Qısa müddətli sıçrayış (avadanlığın əl ilə işə salınması, sınaq rejimi və ya sayğac xətası)",
        "owner": "Növbətçi mühəndis",
        "lag_days": 0,
        "system": "lighting_it",
        "guardrail": "Saatlıq sıçrayış həyəcanı: həmin saatda işə salınan avadanlıq jurnalla tutuşdurulur.",
        "checklist": [
            "Həmin saatlarda işə salınan avadanlığı yoxlayın (sınaq, lift/nasos işə düşməsi)",
            "Sayğac xətası ehtimalı — ikinci sayğacla tutuşdurun",
        ],
    },
}


OFFICIAL_MAX_ROWS = 25  # təşkilatçının rəsmi cədvəl limiti


@dataclass
class FindingRecord:
    no: int
    code: str
    start: pd.Timestamp
    end: pd.Timestamp
    alarm_day: pd.Timestamp
    part: str  # gecə / səhər tezdən / iş saatları / axşam / bütün gün / qeyri-iş günü
    hours_list: list[int]
    wd_in: bool
    nw_in: bool
    waste_kwh: float
    waste_azn: float
    mean_excess_kw: float
    w_per_m2: float
    w_per_room: float
    confidence: str
    severity: str
    cause_text: str
    evidence_text: str
    physical_equiv: str
    owner: str
    guardrail: str
    lag_days: int
    system: str
    checklist: list[str]
    hourly_profile: dict[str, Any] = field(default_factory=dict)
    temp_scatter: dict[str, Any] = field(default_factory=dict)
    # T8-1: eyni epizodu tutan başqa detektor(lar) — "əlaqəli səbəb"; onların kVt·s-i bu tapıntıda bir dəfə sayılıb
    related: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ForensicsBundle:
    verdict: str
    has_anomalies: bool
    findings: list[FindingRecord]
    hourly: pd.DataFrame
    cooling_drift: list[dict[str, Any]]
    offhour_acf: list[dict[str, Any]]
    night_cusum: list[dict[str, Any]]
    weekend_stats: dict[str, Any]
    engine: str = "voltiz"  # T11: tapıntıları hansı mühərrik verib (enerjigoz | voltiz)
    # T31b: mühərrik > 25 tapıntı tapıb kəsibsə {cemi, kesildi, kwh, qayda}; kəsilmə yoxdursa None (TESLIM Metod/Xülasə)
    engine_cut: dict[str, Any] | None = None
    # T32: ağlabatanlıq qoruyucularının çıxardığı sətirlər (Q1 data problemi, Q3 qısa sıçrayış) — Dataset keyfiyyəti vərəqi
    quality_removed: list[dict[str, Any]] = field(default_factory=list)
    # demo-11: EnerjiGöz v3 qənaət ssenariləri (scenario, total_kwh, azn, t_co2) — yalnız engine == "enerjigoz3"
    engine_summary: list[dict[str, Any]] | None = None

    def official_dataframe(self) -> pd.DataFrame:
        """Təşkilatçının 7 sütunlu formatı; ≤ OFFICIAL_MAX_ROWS sətir (run_forensics də məhdudlaşdırır — burada qoruyucu)."""
        rows = []
        v3 = self.engine == "enerjigoz3"  # demo-11: v3 sətirləri olduğu kimi — kVt·s yuvarlaqlaşdırılmır, səbəb mühərrikin mətni
        for f in self.findings[:OFFICIAL_MAX_ROWS]:
            if v3:
                rows.append({
                    "№": f.no,
                    "Başlanğıc tarixi": f.start.strftime("%Y-%m-%d"),
                    "Son tarix": f.end.strftime("%Y-%m-%d"),
                    "Günün hissəsi": f.part,
                    "Artıq istehlak, kVt·saat": int(round(f.waste_kwh)),
                    "Ehtimal olunan səbəb": f.cause_text.removesuffix(" (fərziyyə)"),
                    "Sübut (qısa)": f.evidence_text,
                })
                continue
            rows.append({
                "№": f.no,
                "Başlanğıc tarixi": f.start.strftime("%Y-%m-%d"),
                "Son tarix": f.end.strftime("%Y-%m-%d"),
                "Günün hissəsi": f.part,
                "Artıq istehlak, kVt·saat": int(round(f.waste_kwh, -1)) if f.waste_kwh >= 200 else int(round(f.waste_kwh)),
                "Ehtimal olunan səbəb": f.cause_text,
                "Sübut (qısa)": f.evidence_text,
            })
        return pd.DataFrame(rows, columns=[
            "№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi",
            "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)",
        ])


def _fmt_az(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def _compute_cooling_slope_intercept(hourly: pd.DataFrame, model: BaselineModel) -> list[dict[str, Any]]:
    """Soyutma mövsümündə həftəlik kWh_cool = a + b*(T - Tc) sürüşməsini hesablayır."""
    if "WH" not in model.regimes:
        return []
    wh_fit = model.regimes["WH"]
    tc = wh_fit.tc
    sub = hourly[(hourly["work"]) & (hourly["h"].isin(WORK_HOURS)) & (hourly["temp"] > tc - 1.5)].copy()
    if len(sub) < 40:
        return []
    # Saat sabiti + insan yükünü çıxıb xalis soyutma+artıq yükü tapırıq
    h_map = {hr: float(wh_fit.beta[i]) for i, hr in enumerate(wh_fit.hours)}
    occ_b = float(wh_fit.beta[len(wh_fit.hours)])
    sub["cool_load"] = sub["kwh"] - sub["h"].map(h_map).fillna(0.0) - occ_b * sub["occ"]
    sub["cdh"] = np.maximum(0.0, sub["temp"] - tc)
    sub["week"] = sub["date"].dt.to_period("W").apply(lambda p: p.start_time)

    out = []
    b_clean = float(wh_fit.beta[len(wh_fit.hours) + 2])
    for wk, grp in sub.groupby("week"):
        if len(grp) < 18 or float(grp["cdh"].std()) < 0.6:
            continue
        X = np.column_stack([np.ones(len(grp)), grp["cdh"].to_numpy(float)])
        y = grp["cool_load"].to_numpy(float)
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        a_val, b_val = float(beta[0]), float(beta[1])
        mean_res = float((grp["kwh"] - grp["base"]).mean())
        out.append({
            "week": pd.Timestamp(wk).strftime("%Y-%m-%d"),
            "intercept_kw": round(a_val, 2),
            "slope_kw_per_c": round(b_val, 2),
            "baseline_slope_kw_per_c": round(b_clean, 2),
            "mean_excess_kw": round(mean_res, 2),
            "mean_temp_c": round(float(grp["temp"].mean()), 1),
        })
    return out


def _compute_offhour_acf(hourly: pd.DataFrame) -> list[dict[str, Any]]:
    """İş saatı xaricindəki qalıqların dəqiq saat fərqi üzrə 1..12s avtokorrelyasiyasını (illik və 14-günlük pik) hesablayır."""
    is_off = (~hourly["work"] | ~hourly["h"].isin(WORK_HOURS)).to_numpy(bool)
    if int(is_off.sum()) < 72:
        return []
    res_all = (hourly["kwh"] - hourly["base"]).to_numpy(float)
    r_off = np.where(is_off, res_all, np.nan)
    med24 = pd.Series(r_off).rolling(24, center=True, min_periods=4).median().to_numpy()
    d_off = r_off - med24
    valid_vals = d_off[~np.isnan(d_off)]
    if len(valid_vals) < 72:
        return []
    mean_v = float(np.mean(valid_vals))
    d_centered = d_off - mean_v
    n_valid = len(valid_vals)
    conf_95 = round(1.96 / np.sqrt(max(n_valid, 1)), 4)

    n_tot = len(hourly)
    win_h = 14 * 24
    step_h = 48

    out = []
    for lag in range(1, 13):
        a = d_centered[:-lag]
        b = d_centered[lag:]
        m = (~np.isnan(a)) & (~np.isnan(b))
        if int(m.sum()) < 30:
            c_full = 0.0
        else:
            av, bv = a[m], b[m]
            denom = float(np.sqrt(np.sum(av ** 2) * np.sum(bv ** 2))) + 1e-9
            c_full = float(np.sum(av * bv) / denom)

        peak_w = c_full
        for s in range(0, max(1, n_tot - win_h + 1), step_h):
            e = min(n_tot, s + win_h)
            w_res = r_off[s:e]
            w_valid_r = w_res[~np.isnan(w_res)]
            if len(w_valid_r) < 96 or float(np.mean(np.maximum(0.0, w_valid_r))) < 2.2:
                continue
            wa = d_off[s : e - lag]
            wb = d_off[s + lag : e]
            wm = (~np.isnan(wa)) & (~np.isnan(wb))
            if int(wm.sum()) < 60:
                continue
            wav = wa[wm] - float(np.mean(wa[wm]))
            wbv = wb[wm] - float(np.mean(wb[wm]))
            w_den = float(np.sqrt(np.sum(wav ** 2) * np.sum(wbv ** 2))) + 1e-9
            cw = float(np.sum(wav * wbv) / w_den)
            if cw > peak_w:
                peak_w = cw

        out.append({
            "lag_h": lag,
            "acf": round(c_full, 4),
            "peak_window_acf": round(peak_w, 4),
            "threshold_95": conf_95,
        })
    return out


def _compute_night_cusum(hourly: pd.DataFrame, model: BaselineModel) -> list[dict[str, Any]]:
    """Gecə (00:00–05:59) qalıqları üzrə birtərəfli CUSUM seriyasını qaytarır."""
    night = hourly[hourly["h"].between(0, 5)].copy()
    if night.empty:
        return []
    sig = model.regimes.get("WO", next(iter(model.regimes.values()))).sigma_kwh
    daily_n = night.groupby("date").agg(res_kw=("res", "mean"), temp=("temp", "mean")).reset_index()
    k_allow = 0.5 * sig / np.sqrt(6.0)
    s_pos = 0.0
    out = []
    for row in daily_n.itertuples():
        s_pos = max(0.0, s_pos + float(row.res_kw) - k_allow)
        out.append({
            "date": pd.Timestamp(row.date).strftime("%Y-%m-%d"),
            "night_excess_kw": round(float(row.res_kw), 2),
            "cusum_kw": round(s_pos, 2),
            "alarm_limit_kw": round(4.5 * sig / np.sqrt(6.0), 2),
        })
    return out


def _weekend_setback_analysis(hourly: pd.DataFrame, model: BaselineModel) -> dict[str, Any]:
    night_hrs = [0, 1, 2, 3, 4, 5, 6, 7, 20, 21, 22, 23]
    nwn = hourly[(~hourly["work"]) & (hourly["h"].isin(night_hrs))].copy()
    wdn = hourly[(hourly["work"]) & (hourly["h"].isin(night_hrs))].copy()
    if nwn.empty or wdn.empty or "NW" not in model.regimes or "WO" not in model.regimes:
        return {"significant": False, "gap_kw": 0.0, "excess_kwh_year": 0.0, "days": 0, "months_pos": 0, "months_total": 0}

    wo_like = nwn.copy()
    wo_like["work"] = True
    gap_hourly = model.regimes["NW"].predict(nwn) - model.regimes["WO"].predict(wo_like)
    per_day = pd.Series(gap_hourly, index=nwn["date"].values).groupby(level=0).mean() * 24.0
    raw_nw_m = nwn[nwn["h"] <= 4].groupby(nwn["date"].dt.month)["kwh"].mean()
    raw_wd_m = wdn[wdn["h"] <= 4].groupby(wdn["date"].dt.month)["kwh"].mean()
    m_diff = (raw_nw_m - raw_wd_m).dropna()
    m_pos = int((m_diff > 0.5).sum())
    m_tot = int(len(m_diff))
    gap_kw = float(np.mean(gap_hourly))
    total_kwh = float(per_day.clip(lower=0.0).sum())
    nw_04 = float(nwn[nwn["h"] <= 4]["kwh"].mean())
    wd_04 = float(wdn[wdn["h"] <= 4]["kwh"].mean())
    sig = bool(gap_kw >= 2.2 and total_kwh >= 3500.0 and m_tot >= 3 and (m_pos / max(m_tot, 1)) >= 0.75)
    return {
        "significant": sig,
        "gap_kw": round(gap_kw, 2),
        "excess_kwh_year": round(total_kwh, 1),
        "days": int(len(per_day)),
        "months_pos": m_pos,
        "months_total": m_tot,
        "nw_night_kw": round(nw_04, 2),
        "wd_night_kw": round(wd_04, 2),
    }


WEEKEND_NIGHT_HOURS = [0, 1, 2, 3, 4]  # T13-0: EnerjiGöz həftəsonu yoxlaması ilə eyni gecə saatları (00–04)
WEEKEND_OCC_BAND = (2.0, 6.0)  # T13-0: EnerjiGöz sübut mətnindəki "2–6 nəfər" — eyni seçim


def weekend_night_compare(hourly: pd.DataFrame, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None) -> dict[str, Any]:
    """T10-2 / T13-0: WEEKEND sübutu — qeyri-iş günü gecəsi vs iş günü gecəsi, mühərriklə eyni seçimdə:
    gecə 00–04, 2–6 nəfər (insan sayı sütunu yoxdursa — hamısı 0 — süzülmür), temperatur zolağı iki qrupun
    10–90% kvantil aralıqlarının kəsişməsi (datadan). Bu qrafikin "sadə orta fərqi" (mean_diff_kw) mühərrikin
    həftə-həftə cütlənmiş fərqindən (engine_gap_kw, EnerjiGöz mühərriki) ayrı rəqəmdir və ayrıca adla verilir.
    Nəticəyə toxunmur — yalnız qrafik üçündür. start/end — tapıntının dövrü (bir neçə aylıq həftəsonu rejimi üçün)."""
    if start is not None and end is not None:
        hourly = hourly[hourly["date"].between(start, end)]
    night = hourly[hourly["h"].isin(WEEKEND_NIGHT_HOURS)]
    nw, wd = night[~night["work"]], night[night["work"]]
    if nw.empty or wd.empty:
        return {}

    def band(col: str) -> tuple[float, float] | None:
        lo = max(float(nw[col].quantile(0.10)), float(wd[col].quantile(0.10)))
        hi = min(float(nw[col].quantile(0.90)), float(wd[col].quantile(0.90)))
        return (lo, hi) if hi >= lo else None

    tb = band("temp")
    ob = WEEKEND_OCC_BAND if float(night["occ"].abs().sum()) > 0 else None
    sel = pd.Series(True, index=night.index)
    if tb:
        sel &= night["temp"].between(*tb)
    if ob:
        sel &= night["occ"].between(*ob)
    nw_s, wd_s = nw[sel.loc[nw.index]], wd[sel.loc[wd.index]]
    if nw_s.empty or wd_s.empty:
        return {}
    p_nw = nw_s.groupby("h")["kwh"].mean().reindex(WEEKEND_NIGHT_HOURS)
    p_wd = wd_s.groupby("h")["kwh"].mean().reindex(WEEKEND_NIGHT_HOURS)
    diff = p_nw - p_wd
    ok = diff.notna()  # yalnız hər iki qrupda olan saatlar (məs. axşam iş günü insan sayı zolaqdan kənardırsa — düşür)
    if not ok.any():
        return {}
    p_nw, p_wd, diff = p_nw[ok], p_wd[ok], diff[ok]
    r2 = lambda s: [round(float(x), 2) for x in s]  # noqa: E731
    return {
        "hours": [int(h) for h in diff.index],
        "nonwork_kw": r2(p_nw),
        "work_kw": r2(p_wd),
        "diff_kw": r2(diff),
        "mean_diff_kw": round(float(diff.mean()), 2),
        # T14-2: sübut mətnindəki iki orta — bu qrafikin EYNİ seçimi (saat ortalarının ortası; fərqi = mean_diff_kw)
        "nonwork_mean_kw": round(float(p_nw.mean()), 2),
        "work_mean_kw": round(float(p_wd.mean()), 2),
        "engine_gap_kw": None,  # EnerjiGöz mühərriki: engine.run_forensics_eg doldurur
        "temp_band_c": [round(tb[0], 1), round(tb[1], 1)] if tb else None,
        "occ_band": [round(ob[0], 1), round(ob[1], 1)] if ob else None,
        "nonwork_nights": int(nw_s["date"].nunique()),
        "work_nights": int(wd_s["date"].nunique()),
    }


def _build_forensic_charts(hourly: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, wd_in: bool, nw_in: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    mask_type = (hourly["work"] & wd_in) | ((~hourly["work"]) & nw_in)
    ep = hourly[mask_type & hourly["date"].between(start, end)]
    clean = hourly[mask_type & hourly["is_clean"]]
    if clean.empty:
        clean = hourly[mask_type]

    prof_ep = ep.groupby("h").agg(actual=("kwh", "mean"), base=("base", "mean")).reindex(range(24)).fillna(0.0)
    prof_std = clean.groupby("h")["res"].std().reindex(range(24)).fillna(5.0)
    hourly_profile = {
        "hours": list(range(24)),
        "actual_kw": [round(float(x), 2) for x in prof_ep["actual"]],
        "baseline_kw": [round(float(x), 2) for x in prof_ep["base"]],
        "upper_2sigma_kw": [round(float(b + 2.0 * s), 2) for b, s in zip(prof_ep["base"], prof_std)],
    }

    ep_sample = ep[ep["h"].isin(WORK_HOURS if wd_in and not nw_in else range(24))]
    cl_sample = clean[clean["h"].isin(WORK_HOURS if wd_in and not nw_in else range(24))]
    if len(cl_sample) > 350:
        cl_sample = cl_sample.iloc[:: max(1, len(cl_sample) // 350)]
    if len(ep_sample) > 250:
        ep_sample = ep_sample.iloc[:: max(1, len(ep_sample) // 250)]

    temp_scatter = {
        "clean_temp": [round(float(x), 2) for x in cl_sample["temp"]],
        "clean_kwh": [round(float(x), 2) for x in cl_sample["kwh"]],
        "episode_temp": [round(float(x), 2) for x in ep_sample["temp"]],
        "episode_kwh": [round(float(x), 2) for x in ep_sample["kwh"]],
    }
    return hourly_profile, temp_scatter


def _physical_equivalent_text(code: str, mean_kw: float, bds: BuildingDataset) -> str:
    rooms = max(bds.floors * bds.rooms_per_floor, 1)
    w_m2 = mean_kw * 1000.0 / max(bds.area_m2, 1.0)
    w_room = mean_kw * 1000.0 / rooms
    per_floor = mean_kw / max(bds.floors, 1)
    extra = ""
    if code in ("HEATER", "NIGHT_HEAT"):
        units = max(1, int(round(mean_kw / 1.8)))
        extra = f"; fiziki ekvivalent ≈{units} ədəd 1.8 kVt fərdi qızdırıcı"
    elif code in ("COOL_SETPOINT", "NIGHT_AC"):
        units = max(1, int(round(mean_kw / 1.5)))
        extra = f"; fiziki ekvivalent ≈{units} ədəd 1.5 kVt kondisioner xətti"
    return f"Orta artıq +{mean_kw:.1f} kVt (mərtəbəyə {per_floor:.1f} kVt, {w_m2:.1f} Vt/m², otağa {w_room:.0f} Vt){extra}"


def _same_episode(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """T8-1: iki fərqli detektor eyni epizodu tutubmu? Üst-üstə düşən günlər UZUN epizodun >50%-i,
    saatlar kəsişir və gün tipi (iş / qeyri-iş) uyğundur. İllik WEEKEND qısa gecə epizodunu udmur."""
    o0, o1 = max(a["start"], b["start"]), min(a["end"], b["end"])
    if o1 < o0:
        return False
    overlap = (o1 - o0).days + 1
    longest = max((a["end"] - a["start"]).days + 1, (b["end"] - b["start"]).days + 1)
    if overlap <= 0.5 * longest:
        return False
    if not set(a["hours"]) & set(b["hours"]):
        return False
    return bool((a["wd_in"] and b["wd_in"]) or (a["nw_in"] and b["nw_in"]))


def _dedup_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dublikat/üst-üstə düşən sətirləri təmizlə (israfa görə azalan sıra ilə; böyük israflı qalır)."""
    filtered: list[dict[str, Any]] = []
    for c in sorted(candidates, key=lambda x: (-x["kwh"], x["start"])):
        dup = False
        for kept in filtered:
            overlap = (c["start"] <= kept["end"]) and (kept["start"] <= c["end"])
            if overlap and kept["code"] in ("CONSTANT", "CYCLING") and c["code"] in ("NIGHT_SCHED", "NIGHT_AC", "EARLY_START"):
                dup = True
                break
            if overlap and kept["part"] == c["part"] and kept["code"] == c["code"]:
                dup = True
                break
            # T8-1: fərqli kod, eyni epizod → böyük israflı kod qalır (sıralama -kwh), kiçiyi "əlaqəli səbəb", kVt·s bir dəfə
            if overlap and kept["code"] != c["code"] and _same_episode(kept, c):
                kept.setdefault("related", []).append({
                    "code": c["code"], "start": f"{c['start']:%Y-%m-%d}", "end": f"{c['end']:%Y-%m-%d}",
                    "part": c["part"], "kwh": round(float(c["kwh"]), 1), "confidence": c["confidence"],
                })
                dup = True
                break
        if not dup:
            filtered.append(c)
    return filtered


def hour_mask(hourly: pd.DataFrame, start: Any, end: Any, hours: Any, wd_in: bool, nw_in: bool) -> np.ndarray:
    """Dövr (start–end) ∩ saatlar ∩ gün tipi (wd_in / nw_in) — saatlıq sıra üzərində bool maska."""
    in_period = hourly["date"].between(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize())
    in_hours = hourly["h"].isin(list(hours or range(24)))
    in_type = (hourly["work"] & bool(wd_in)) | ((~hourly["work"]) & bool(nw_in))
    return (in_period & in_hours & in_type).to_numpy()


def measured_excess(hourly: pd.DataFrame) -> np.ndarray:
    """Ölçülən artıq saat-saat: max(0, sayğac − baza modeli) (T21 BUG-5). Bir funksiya — üst-üstə düşmə qaydası (T24 BUG-2b),
    Excel maks kVt (teslim.orta_maks_kw) və 3D saat-saat paylanma (twin.finding_waste_series) eyni ölçünü işlədir."""
    return np.clip(hourly["res"].to_numpy(float), 0.0, None)


def _hour_runs(hourly: pd.DataFrame, mask: np.ndarray) -> list[list[Any]]:
    """Bool maska → ardıcıl saat blokları [["YYYY-MM-DDTHH", saat sayı], ...] (related-də yığcam saxlamaq üçün)."""
    ts = pd.to_datetime(hourly["ts"]).to_numpy()[mask]
    runs: list[list[Any]] = []
    prev = None
    for t in ts:
        if prev is not None and t - prev == np.timedelta64(1, "h"):
            runs[-1][1] += 1
        else:
            runs.append([f"{pd.Timestamp(t):%Y-%m-%dT%H}", 1])
        prev = t
    return runs


def _runs_mask(hourly: pd.DataFrame, runs: list[list[Any]]) -> np.ndarray:
    ts = pd.to_datetime(hourly["ts"])
    out = np.zeros(len(hourly), dtype=bool)
    for s, n in runs:
        a = pd.Timestamp(s)
        out |= ((ts >= a) & (ts < a + pd.Timedelta(hours=int(n)))).to_numpy()
    return out


def overlap_excluded(hourly: pd.DataFrame, f: Any) -> np.ndarray:
    """T21 BUG-2 / T24 BUG-2b: tapıntıdan tam çıxılmış (başqa tapıntıda sayılmış) üst-üstə düşən saatlar. `related`-də
    `excluded` — kiçik tapıntının heç nə saxlamadığı saatlar (ölçülən artıq böyüyün payından çox deyil); ölçülən artıq
    çox olan ortaq saatlar kiçiyin maskasında qalır (orada qalan kVt·s ona aiddir). Köhnə sxem (`excluded` yoxdur):
    başqa tapıntının dövr/saat/gün tipi."""
    out = np.zeros(len(hourly), dtype=bool)
    for r in getattr(f, "related", None) or []:
        if not r.get("overlap_hours"):
            continue
        if "excluded" in r:
            out |= _runs_mask(hourly, r["excluded"])
        else:
            out |= hour_mask(hourly, r["start"], r["end"], r.get("hours"), r.get("wd_in", True), r.get("nw_in", True))
    return out


def finding_hours(hourly: pd.DataFrame, f: Any) -> np.ndarray:
    """Tapıntının öz saatları (üst-üstə düşüb başqa tapıntıda sayılan saatlar çıxılmış) — twin, mv_esco, eksport eyni maska."""
    return hour_mask(hourly, f.start, f.end, f.hours_list, f.wd_in, f.nw_in) & ~overlap_excluded(hourly, f)


def overlap_note(f: Any) -> str:
    """Tapıntı sətrinin qeydi (T21 BUG-2): neçə üst-üstə düşən saat və kVt·s çıxılıb, və ya hansı tapıntı bütün saatları ilə
    bu tapıntının içində olduğu üçün ayrıca sayılmayıb. Yoxdursa boş."""
    rel = getattr(f, "related", None) or []

    def who(r: dict[str, Any]) -> str:
        return f"«{FAULT_CATALOG.get(r['code'], {}).get('title', r['code'])}» {pd.Timestamp(r['start']):%d.%m}–{pd.Timestamp(r['end']):%d.%m}"

    parts = []
    ov = [r for r in rel if r.get("overlap_hours")]
    if ov:
        n = sum(int(r["overlap_hours"]) for r in ov)
        k = sum(float(r["overlap_kwh"]) for r in ov)
        kept = sum(float(r.get("kept_kwh", 0.0)) for r in ov)
        txt = f"üst-üstə düşən {n} saat: −{_fmt_az(k)} kVt·s çıxıldı (həmin saatlar {'; '.join(who(r) for r in ov)} tapıntısında sayılıb)"
        if kept >= 0.05:
            txt += f", {_fmt_az(kept)} kVt·s qaldı (ölçülən artıq o tapıntının payından çoxdur; saatın cəmi ölçülən artıqdan çox deyil)"
        parts.append(txt)
    for r in rel:
        if r.get("merged_kwh") is not None:
            parts.append(f"əlaqəli: {FAULT_CATALOG.get(r['code'], {}).get('title', r['code'])}, {_fmt_az(float(r['merged_kwh']))} kVt·s "
                         f"({pd.Timestamp(r['start']):%d.%m}–{pd.Timestamp(r['end']):%d.%m}; saatlarının {r['cover_pct']:.0f}%-i bu tapıntının "
                         "içindədir — fraqment, kVt·s buraya əlavə edildi, ayrıca sətir deyil)")
    for r in rel:
        if r.get("absorbed_hours"):
            parts.append(f"üst-üstə düşən {int(r['absorbed_hours'])} saat bir dəfə sayıldı: {who(r)} ({_fmt_az(float(r['kwh']))} kVt·s) "
                         "bütün saatları ilə bu tapıntının içindədir — ayrıca sətir deyil")
    return "; ".join(parts)


def overlap_total(p_big: Any, p_small: Any, meas: Any) -> np.ndarray:
    """T24 BUG-2b: ortaq saatın yekun kVt·s-i = max(p_big, min(p_big + p_small, M)). İnvariant: p_big ≤ yekun ≤ p_big + p_small;
    yekun > p_big yalnız M > p_big olanda (böyüyün payı heç vaxt azalmır, cəm ölçülən artığı keçmir — p_big özü keçmirsə)."""
    p_big, p_small, meas = (np.asarray(x, dtype=float) for x in (p_big, p_small, meas))
    return np.maximum(p_big, np.minimum(p_big + p_small, meas))


CHRONIC_HOURS = (5, 6, 7, 18, 19, 20, 21, 22)  # T35: yalnız iş günləri, səhər tezdən 05–07 və axşam 18–22
CHRONIC_WORK_HOURS = range(8, 18)  # β üçün iş saatları (= «iş saatları» hissəsi)
CHRONIC_REL = 0.30   # artıq > 30% gözlənilən
CHRONIC_SHARE = 0.50  # iş günlərinin ≥ 50%-ində
CHRONIC_CAUSE = "HVAC/AHU cədvəli iş saatından əvvəl/sonra işləyir (binada az adam)"


def _findings_alloc(hourly: pd.DataFrame, findings: list[Any]) -> np.ndarray:
    """Mövcud tapıntıların saat-saat payı (kVt·s ölçülən artığa mütənasib — _dedup_overlap_hours ilə eyni paylanma)."""
    alloc = np.zeros(len(hourly))
    if not findings:
        return alloc
    meas = measured_excess(hourly)
    for f in findings:
        m = hour_mask(hourly, f.start, f.end, f.hours_list, f.wd_in, f.nw_in)
        w = np.where(m, meas, 0.0)
        if w.sum() <= 0:
            w = m.astype(float)
        if w.sum() > 0:
            alloc += float(f.waste_kwh) * w / w.sum()
    return alloc


def chronic_schedule_items(hourly: pd.DataFrame, findings: list[Any] | None = None) -> list[dict[str, Any]]:
    """T35: xronik cədvəl israfı. Yalnız iş günləri, saatlar 05–07 və 18–22:
        gözlənilən(h) = həmin günün gecə bazası (00–04 median) + β·insan(h);
        β = iş saatlarında (yük − gecə bazası) / insan — medianı;
        artıq(h, gün) = max(0, faktiki − gözlənilən).
    Saat h iş günlərinin ≥ 50%-ində artıq > 30% gözlənilən olarsa → xronik. Ardıcıl xronik saatlar bir sətir
    (səhər tezdən / axşam); dövr = artığın (> 30% gözlənilən) olduğu ilk–son iş günü; kVt·s = Σ artıq.
    `findings` (mövcud epizod sətirləri) eyni saatları tutursa onların payı çıxılır — kVt·s ikiqat sayılmır.
    İnsan sayı yoxdursa (hamısı 0) β təyin olunmur → boş siyahı."""
    need = {"ts", "date", "h", "kwh", "occ", "work"}
    if hourly.empty or not need.issubset(hourly.columns):
        return []
    df = hourly[["date", "h", "kwh", "occ", "work"]].copy()
    df["i"] = np.arange(len(df))
    wdf = df[df["work"].astype(bool) & df["kwh"].notna()]
    if wdf.empty:
        return []
    night = wdf[wdf["h"].between(0, 4)].groupby("date")["kwh"].median()
    wdf = wdf[wdf["date"].isin(night.index)].copy()
    wdf["nb"] = wdf["date"].map(night)
    wh = wdf[wdf["h"].isin(list(CHRONIC_WORK_HOURS)) & (wdf["occ"] > 0)]
    if len(wh) < 50:
        return []
    beta = float(((wh["kwh"] - wh["nb"]) / wh["occ"]).median())
    if not np.isfinite(beta) or beta <= 0:
        return []
    alloc = _findings_alloc(hourly, findings or [])
    sub = wdf[wdf["h"].isin(list(CHRONIC_HOURS))].copy()
    sub["exp"] = sub["nb"] + beta * sub["occ"].clip(lower=0)
    sub["ex"] = (sub["kwh"] - sub["exp"]).clip(lower=0.0)
    sub["flag"] = (sub["exp"] > 0) & (sub["ex"] > CHRONIC_REL * sub["exp"])
    n_days = sub.groupby("h")["date"].nunique()
    share = sub.groupby("h")["flag"].sum() / n_days
    chronic = sorted(int(h) for h, p in share.items() if p >= CHRONIC_SHARE)
    runs: list[list[int]] = []
    for h in chronic:
        if runs and h == runs[-1][-1] + 1:
            runs[-1].append(h)
        else:
            runs.append([h])
    items: list[dict[str, Any]] = []
    for run in runs:
        part = "səhər tezdən" if run[0] <= 7 else "axşam"
        s = sub[sub["h"].isin(run)]
        fl = s[s["flag"]]
        if fl.empty:
            continue
        start, end = pd.Timestamp(fl["date"].min()), pd.Timestamp(fl["date"].max())
        s = s[s["date"].between(start, end)]
        net = np.clip(s["ex"].to_numpy(float) - alloc[s["i"].to_numpy()], 0.0, None)
        kwh = float(net.sum())
        if kwh <= 0:
            continue
        ev = []
        for h in run:
            sh = s[s["h"] == h]
            ev.append(f"{h:02d}:00-da orta {sh['kwh'].mean():.1f} kVt, insan {sh['occ'].mean():.0f}; "
                      f"gözlənilən {sh['exp'].mean():.1f} kVt; iş günlərinin {share[h] * 100:.0f}%-i")
        ded = float(s["ex"].sum()) - kwh
        if ded >= 0.5:
            ev.append(f"mövcud tapıntılarla ortaq saatların {ded:,.0f} kVt·s-i çıxılıb".replace(",", " "))
        items.append({
            "code": "CHRONIC_SCHED", "start": start, "end": end, "alarm": start, "part": part, "hours": list(run),
            "wd_in": True, "nw_in": False, "kwh": kwh, "mean_kw": kwh / max(len(s), 1),
            "cause": CHRONIC_CAUSE, "evidence": "; ".join(ev), "confidence": "orta",
        })
    return items


def add_chronic_findings(bundle: "ForensicsBundle", bds: BuildingDataset) -> "ForensicsBundle":
    """T35: xronik sətirlər mövcud tapıntılardan SONRA əlavə olunur — mövcud sətirlər (№, kVt·s) dəyişmir.
    Xronik sətir yoxdursa bundle olduğu kimi qaytarılır (A/B nəticəsi bit-bit eyni)."""
    items = chronic_schedule_items(bundle.hourly, bundle.findings)
    if not items:
        return bundle
    extra = build_bundle(items, bundle.hourly, {"cooling_drift": bundle.cooling_drift, "offhour_acf": bundle.offhour_acf,
                                                "night_cusum": bundle.night_cusum, "weekend_stats": bundle.weekend_stats}, bds)
    records = list(bundle.findings)
    for r in extra.findings:
        r.no = len(records) + 1
        records.append(r)
    tot_waste = sum(r.waste_kwh for r in records)
    pct = tot_waste / max(float(bundle.hourly["kwh"].sum()), 1.0) * 100.0
    bundle.findings = records
    bundle.has_anomalies = True
    bundle.verdict = (f"{len(records)} əsaslandırılmış israf halı aşkarlandı: cəmi ≈{_fmt_az(tot_waste)} kVt·saat "
                      f"(illik sərfiyyatın {pct:.1f}%-i, ≈{_fmt_az(tot_waste * TARIFF_COMMERCIAL)} AZN).")
    return bundle


def _dedup_overlap_hours(items: list[dict[str, Any]], hourly: pd.DataFrame) -> list[dict[str, Any]]:
    """T21 BUG-2: fərqli tapıntılar eyni saatları tuta bilər (məs. 24/7 dövri yük «bütün gün» + «iş saatları» həddən artıq
    isitmə) — kVt·s iki dəfə sayılırdı. Mühərrikə toxunmadan, cəmləmə qatında: hər saat BİR tapıntıya aid edilir.

    Qayda (P13 kimi): kVt·s-i böyük olan tapıntı saatı saxlayır. Pay = tapıntının kVt·s-i saatlara ölçülmüş artığa
    (measured_excess) mütənasib paylananda həmin saata düşən hissə (3D «saat-saat təkrar» ilə eyni paylanma).

    T24 BUG-2b: ortaq saatda kiçiyin payı tam atılmır — saatın cəmi ölçülən artıqla məhdudlaşır. Saat h-də p_big = artıq
    sayılmış pay (əvvəlki tapıntılar), p_small = kiçiyin payı, M = max(0, sayğac − baza):
        yekun = max(p_big, min(p_big + p_small, M));  böyükdə p_big qalır, kiçiyə yekun − p_big.
    Yəni p_big ≤ yekun ≤ p_big + p_small; kiçik yalnız M > p_big olan saatda pay saxlayır (ölçülən artıq böyüyün payından
    çoxdur — o artıq kiminsə israfıdır). Kiçiyin cəmi 0-dırsa ayrıca sətir olmur — böyüyün «əlaqəli səbəbi» (P13).
    Üst-üstə düşmə yoxdursa (A, B) heç nə dəyişmir."""
    if len(items) < 2 or hourly.empty:
        return items
    meas = measured_excess(hourly)
    masks = [hour_mask(hourly, it["start"], it["end"], it["hours"], it["wd_in"], it["nw_in"]) for it in items]
    claimed = np.zeros(len(hourly), dtype=bool)
    owner = np.full(len(hourly), -1)
    alloc = np.zeros(len(hourly))  # saat üzrə artıq sayılmış kVt·s (p_big)
    drop: set[int] = set()
    for i in sorted(range(len(items)), key=lambda k: (-float(items[k]["kwh"]), items[k]["start"])):
        it, m = items[i], masks[i]
        w = np.where(m, meas, 0.0)
        if w.sum() <= 0:
            w = m.astype(float)
        share = float(it["kwh"]) * w / w.sum()
        ov = m & claimed
        if ov.any():
            yekun = overlap_total(alloc, share, meas)
            kept = np.where(ov, yekun - alloc, 0.0)  # kiçiyin ortaq saatda saxladığı (≥ 0, ≤ share)
            own = share * (m & ~ov) + kept
            total = float(own.sum())
            if total < 0.05:  # cəmi 0 → böyüyün əlaqəli səbəbi, ayrıca sətir yox
                j = int(pd.Series(owner[ov]).mode().iloc[0])
                items[j].setdefault("related", []).append({
                    "code": it["code"], "start": f"{it['start']:%Y-%m-%d}", "end": f"{it['end']:%Y-%m-%d}",
                    "part": it["part"], "kwh": round(float(it["kwh"]), 1), "confidence": it["confidence"],
                    "absorbed_hours": int(m.sum()),
                })
                drop.add(i)
                continue
            rel = list(it.get("related", []))
            for j in sorted({int(x) for x in owner[ov]}):
                ovj = ov & (owner == j)
                o = items[j]
                rel.append({"code": o["code"], "start": f"{o['start']:%Y-%m-%d}", "end": f"{o['end']:%Y-%m-%d}", "part": o["part"],
                            "hours": list(o["hours"]), "wd_in": bool(o["wd_in"]), "nw_in": bool(o["nw_in"]),
                            "overlap_hours": int(ovj.sum()), "overlap_kwh": round(float((share - kept)[ovj].sum()), 1),
                            "kept_kwh": round(float(kept[ovj].sum()), 1),
                            "excluded": _hour_runs(hourly, ovj & (kept <= 1e-9))})
            items[i] = {**it, "kwh": total, "related": rel}
            alloc += own
        else:
            alloc += share
        owner[m & ~claimed] = i
        claimed |= m
    return [it for k, it in enumerate(items) if k not in drop]


# ----------------------------------------------------------------------------------------------- T23: imza qaydası
# Prinsip: spesifik səbəb imza tələb edir; imza yoxdursa — UNEXPLAINED («izahsız artım»). Tip mühərrikdə seçilir
# (engine_eg/findings.py `_cause`, dəyişdirilmir); bu qat ondan sonra, cəmləmə qatında (build_bundle) BİR dəfə işləyir —
# UI, rəsmi cədvəl, Excel, M&V, Telegram eyni FindingRecord-u oxuyur. Aşkarlama, pəncərə, saatlar, kVt·s dəyişmir.
#   SIMUL_HC: mühərrik onu yalnız temperatur zonası ilə seçir (findings.py `_cause`, zone == 'deadband'). İsitmə+soyutma
#     imzası = artıq hava ilə dəyişir. |r(artıq, temperatur)| < 0.20 VƏ gündən-günə CV < 0.06 VƏ saat üzrə CV < 0.06
#     («qutu» — hər gün, hər saat eyni artıq) → imza yoxdur → UNEXPLAINED, əminlik «orta».
#   CYCLING: imza = mühərrikin öz ACF ölçüsü > 0.15 (`_periodicity`); mühərrik CYCLING-i yalnız bu şərtlə seçir, yəni CYCLING
#     sətrində imza həmişə var — ayrıca şaxə ölü kod olardı, əlavə edilmir (T23 D11 diaqnozu, HESABAT).
SIG_TEMP_R = 0.20
SIG_CV_DAY = 0.06
SIG_CV_HOUR = 0.06
SIG_MIN_DAYS = 5          # CV üçün ən az gün (az gündə CV mənasızdır — qayda işləmir)
SIG_NOTE_PREFIX = "tip imza qaydası: "
UNEXPLAINED_CAUSE = ("İnsan sayı və temperaturla izah olunmayan sabit artım: iş saatlarında əl ilə qoşulmuş "
                     "əlavə avadanlıq və ya idarəetmə xətası")  # engine_eg/findings.py `_cause` UNEXPLAINED mətni ilə eyni


def signature_stats(hourly: pd.DataFrame, mask: np.ndarray) -> dict[str, float] | None:
    """Tapıntının saatlarında Voltİz baza modelinin artığı (res): r(artıq, temperatur) saatlıq, gündən-günə CV (gündəlik cəm),
    saat üzrə CV (saatın orta artığı). Hesablanmırsa None."""
    w = hourly.loc[mask, ["date", "h", "res", "temp"]]
    if w.empty:
        return None
    daily = w.groupby("date")["res"].sum()
    prof = w.groupby("h")["res"].mean()
    if len(daily) < 2 or daily.mean() <= 0 or prof.mean() <= 0 or w["res"].std() == 0 or w["temp"].std() == 0:
        return None
    return {"r": float(np.corrcoef(w["res"], w["temp"])[0, 1]), "cv_day": float(daily.std() / daily.mean()),
            "cv_hour": float(prof.std() / prof.mean()) if len(prof) > 1 else 0.0, "days": int(len(daily))}


def _apply_signature_rules(items: list[dict[str, Any]], hourly: pd.DataFrame) -> list[dict[str, Any]]:
    """T23: imzasız spesifik tip → UNEXPLAINED (yuxarıdakı qayda). Maska = tapıntının öz saatları (üst-üstə düşənlər çıxılmış,
    finding_hours ilə eyni). Dəyişən: code, cause, confidence, evidence (qeyd + rəqəmlər); qalan hər şey eynidir."""
    out = []
    for it in items:
        if it["code"] == "SIMUL_HC":
            f = type("F", (), {"start": it["start"], "end": it["end"], "hours_list": it["hours"], "wd_in": it["wd_in"],
                               "nw_in": it["nw_in"], "related": it.get("related", [])})()
            st = signature_stats(hourly, finding_hours(hourly, f))
            if st and st["days"] >= SIG_MIN_DAYS and abs(st["r"]) < SIG_TEMP_R \
                    and st["cv_day"] < SIG_CV_DAY and st["cv_hour"] < SIG_CV_HOUR:
                note = (f"{SIG_NOTE_PREFIX}isitmə+soyutma imzası yoxdur (r={st['r']:.2f}, CV={st['cv_day']:.2f}/{st['cv_hour']:.2f}, "
                        f"hədd |r| < {SIG_TEMP_R}, CV < {SIG_CV_DAY}/{SIG_CV_HOUR}) — tip «izahsız artım», "
                        f"mühərrikin ilkin tipi «{FAULT_CATALOG['SIMUL_HC']['title']}»")
                it = {**it, "code": "UNEXPLAINED", "cause": UNEXPLAINED_CAUSE, "confidence": "orta",
                      "evidence": f"{it['evidence']}; {note}"}
        out.append(it)
    return out


# T27: fraqment — böyük tapıntının SAATLARI içində qalan kiçik sətir ayrıca sətir olmur (D14: 07-07 «qısa sıçrayış» 64 kVt·s
# çiller pəncərəsinin içində; d15: 62 kVt·s COOL_SETPOINT dövri yükün saatlarında). Cəmləmə qatında, imza qaydasından sonra
# (S-in tipi yekundur) BİR dəfə: UI, rəsmi cədvəl, Excel eyni FindingRecord-u oxuyur. Aşkarlama, hədd, pəncərə dəyişmir; Σ kVt·s
# dəyişmir (S-in kVt·s-i B-yə əlavə olunur). Örtük — dedup-dan ƏVVƏLKİ maska (hour_mask: dövr ∩ saatlar ∩ gün tipi), tarix
# pəncərəsinin kəsişməsi deyil: A №1 WEEKEND il boyudur, amma yalnız qeyri-iş günləridir — iş saatı tapıntılarını udmur.
FRAG_COVER = 0.80   # S-in saatlarının ≥ 80%-i B-nin saatlarıdır
FRAG_RATIO = 0.10   # kVt·s(S) < 10% × kVt·s(B)


def frag_compatible(s: dict[str, Any], b: dict[str, Any]) -> bool:
    """T32 Q2: fraqment yalnız EYNİ səbəb etiketi (kod) + eyni gün tipi (wd_in/nw_in) + üst-üstə düşən saat zolağı ilə
    birləşir. Fərqli səbəb → ayrı sətir (kVt·s itmir — öz sətrində qalır)."""
    if str(s.get("code")) != str(b.get("code")):
        return False
    if (bool(s.get("wd_in")), bool(s.get("nw_in"))) != (bool(b.get("wd_in")), bool(b.get("nw_in"))):
        return False
    hs = set(int(h) for h in (s.get("hours") or range(24)))
    hb = set(int(h) for h in (b.get("hours") or range(24)))
    return bool(hs & hb)


def _merge_fragments(items: list[dict[str, Any]], hourly: pd.DataFrame) -> list[dict[str, Any]]:
    """T27: kiçik S → böyük B (yuxarıdakı qayda). Kiçikdən başlayır; bir neçə B uyğundursa örtüyü ən böyük olan (bərabərdə kVt·s-i
    böyük). B-də dəyişən: kwh (+S), related (+{merged_kwh, cover_pct}); S sətri silinir (№ build_bundle-da yenidən ardıcıl)."""
    if len(items) < 2 or hourly.empty:
        return items
    items = [dict(x) for x in items]
    masks = [hour_mask(hourly, it["start"], it["end"], it["hours"], it["wd_in"], it["nw_in"]) for it in items]
    drop: set[int] = set()
    for s in sorted(range(len(items)), key=lambda k: (float(items[k]["kwh"]), items[k]["start"])):
        n_s = int(masks[s].sum())
        if n_s == 0:
            continue
        best = None
        for b in range(len(items)):
            if b == s or b in drop or float(items[s]["kwh"]) >= FRAG_RATIO * float(items[b]["kwh"]):
                continue
            if not frag_compatible(items[s], items[b]):  # T32 Q2
                continue
            cover = float((masks[s] & masks[b]).sum()) / n_s
            if cover >= FRAG_COVER and (best is None or (cover, float(items[b]["kwh"])) > (best[1], float(items[best[0]]["kwh"]))):
                best = (b, cover)
        if best is None:
            continue
        b, cover = best
        S = items[s]
        rel = list(items[b].get("related", []))
        rel.append({"code": S["code"], "start": f"{S['start']:%Y-%m-%d}", "end": f"{S['end']:%Y-%m-%d}", "part": S["part"],
                    "kwh": round(float(S["kwh"]), 1), "confidence": S["confidence"],
                    "merged_kwh": round(float(S["kwh"]), 1), "cover_pct": round(100.0 * cover, 1)})
        rel += [r for r in S.get("related", []) if not r.get("overlap_hours")]  # S-in öz əlaqəli səbəbləri itmir
        items[b] = {**items[b], "kwh": float(items[b]["kwh"]) + float(S["kwh"]), "related": rel}
        drop.add(s)
    return [it for k, it in enumerate(items) if k not in drop]


# ----------------------------------------------------------------------------------------------- T32: ağlabatanlıq qoruyucuları
# Mühərrikin tapdığı sətir fiziki cəhətdən ağlasığmazdırsa (sayğac/format xətası) — tapıntı deyil, data problemidir.
# Cəmləmə qatında (build_bundle) BİR dəfə: UI, rəsmi cədvəl, Excel, Qənaət eyni siyahını oxuyur. Aşkarlama və model dəyişmir.
# Hədlər SABİTDİR (tapşırıq T32) — tənzimlənmir.
DP_BASE_LE0_FRAC = 0.10    # (a) pəncərədə baza ≤ 0 saatların payı ≥ 10%
DP_TOTAL_FRAC = 0.15       # (b) sətrin artığı > datasetin ümumi sərfiyyatının 15%-i
DP_WEEK_FRAC = 1.00        # (c) hər hansı təqvim həftəsində artıq > həmin həftənin bazasının 100%-i
DATA_PROBLEM_LABEL = "data problemi (ehtimal sayğac/format xətası)"


def _item_share(hourly: pd.DataFrame, it: dict[str, Any], mask: np.ndarray) -> np.ndarray:
    """Sətrin kVt·s-i maskanın saatlarına ölçülən artığa mütənasib (dedup / 3D ilə eyni paylanma)."""
    w = np.where(mask, measured_excess(hourly), 0.0)
    if w.sum() <= 0:
        w = mask.astype(float)
    return float(it["kwh"]) * w / max(float(w.sum()), 1e-12)


def data_problem_reasons(it: dict[str, Any], hourly: pd.DataFrame) -> list[str]:
    """T32 Q1: sətir data problemidirsə səbəblər (rəqəmlə), əks halda boş siyahı."""
    mask = hour_mask(hourly, it["start"], it["end"], it["hours"], it["wd_in"], it["nw_in"])
    n = int(mask.sum())
    out: list[str] = []
    base = hourly["base"].to_numpy(float)
    if n:
        frac = float((base[mask] <= 0).sum()) / n
        if frac >= DP_BASE_LE0_FRAC:
            out.append(f"pəncərədə baza ≤ 0 olan saatlar {frac:.0%} (hədd {DP_BASE_LE0_FRAC:.0%})")
    total = float(hourly["kwh"].sum())
    kwh = float(it["kwh"])
    if total > 0 and kwh > DP_TOTAL_FRAC * total:
        out.append(f"artıq {_fmt_az(kwh)} kVt·s = ümumi sərfiyyatın {kwh / total:.1%}-i (hədd {DP_TOTAL_FRAC:.0%})")
    if n:
        share = _item_share(hourly, it, mask)
        wk = (hourly["date"] - pd.to_timedelta(hourly["date"].dt.day_of_week, unit="D")).to_numpy()
        df = pd.DataFrame({"wk": wk, "base": base, "share": share})
        g = df.groupby("wk").agg(base=("base", "sum"), share=("share", "sum"))
        g = g[g["share"] > 0]
        bad = g[g["share"] > DP_WEEK_FRAC * g["base"]]
        if len(bad):
            w0 = bad.index[0]
            r = bad.iloc[0]
            out.append(f"{pd.Timestamp(w0):%d.%m.%Y} həftəsində artıq {_fmt_az(float(r['share']))} kVt·s > həftənin bazası "
                       f"{_fmt_az(float(r['base']))} kVt·s (hədd {DP_WEEK_FRAC:.0%})")
    return out


def _removed_entry(it: dict[str, Any], kind: str, reasons: list[str]) -> dict[str, Any]:
    return {"kind": kind, "code": it["code"], "start": pd.Timestamp(it["start"]), "end": pd.Timestamp(it["end"]), "part": it["part"],
            "kwh": round(float(it["kwh"]), 1), "reasons": list(reasons)}


def _apply_data_problem(items: list[dict[str, Any]], hourly: pd.DataFrame, removed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """T32 Q1: data problemi olan sətirlər tapıntılardan çıxır (removed-ə yazılır)."""
    if hourly.empty or "base" not in hourly:
        return items
    out = []
    for it in items:
        why = data_problem_reasons(it, hourly)
        if why:
            removed.append(_removed_entry(it, "data_problemi", why))
        else:
            out.append(it)
    return out


SPIKE_DAY_FRAC = 0.25      # Q3: ≤ 1 günlük sətir yalnız artıq ≥ orta gündəlik sərfiyyatın 25%-i olduqda qalır
SPIKE_REPEAT_MIN = 3       # Q3: eyni gün tipi + saat zolağında ≥ 3 bir günlük sıçrayış → bir «təkrarlanan qısa sıçrayış» sətri
REPEAT_SPIKE_CAUSE = "Təkrarlanan qısa sıçrayış"


def _one_day(it: dict[str, Any]) -> bool:
    return pd.Timestamp(it["end"]).normalize() <= pd.Timestamp(it["start"]).normalize()


def _apply_short_spikes(items: list[dict[str, Any]], hourly: pd.DataFrame, removed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """T32 Q3: müddəti ≤ 1 gün olan sətirlər. Eyni gün tipi (wd_in/nw_in) + saat zolağı (günün hissəsi) üzrə ≥ 3 sətir →
    bir «təkrarlanan qısa sıçrayış» sətri (dövr ilk–son, kVt·s cəm, saatlar birləşməsi; hədddən asılı deyil). Qalan bir günlük
    sətir yalnız artıq ≥ 25% × orta gündəlik sərfiyyat olduqda qalır, əks halda removed («qısa sıçrayışlar (hədddən aşağı)»)."""
    if hourly.empty:
        return items
    n_days = max(int(hourly["date"].nunique()), 1)
    thr = SPIKE_DAY_FRAC * float(hourly["kwh"].sum()) / n_days
    groups: dict[tuple, list[int]] = {}
    for k, it in enumerate(items):
        if _one_day(it):
            groups.setdefault((bool(it["wd_in"]), bool(it["nw_in"]), str(it["part"])), []).append(k)
    merged_into: dict[int, int] = {}
    new_items: dict[int, dict[str, Any]] = {}
    for key, idx in groups.items():
        if len(idx) < SPIKE_REPEAT_MIN:
            continue
        grp = sorted((items[k] for k in idx), key=lambda x: x["start"])
        kwh = float(sum(float(x["kwh"]) for x in grp))
        days = ", ".join(f"{pd.Timestamp(x['start']):%d.%m}" for x in grp)
        codes = sorted({str(x["code"]) for x in grp})
        rel = []
        for x in grp:
            rel += [r for r in x.get("related", []) if not r.get("overlap_hours")]
        first = idx[0] if items[idx[0]]["start"] == grp[0]["start"] else min(idx, key=lambda k: items[k]["start"])
        new_items[first] = {
            **grp[0], "code": codes[0] if len(codes) == 1 else "SPIKE",
            "start": grp[0]["start"], "end": grp[-1]["end"], "alarm": grp[0].get("alarm", grp[0]["start"]),
            "hours": sorted({int(h) for x in grp for h in (x.get("hours") or range(24))}),
            "kwh": kwh, "mean_kw": float(np.mean([float(x.get("mean_kw", 0.0)) for x in grp])),
            "cause": f"{REPEAT_SPIKE_CAUSE}: {len(grp)} gün ({days})",
            "evidence": f"{REPEAT_SPIKE_CAUSE} — {len(grp)} bir günlük sıçrayış eyni gün tipi və saat zolağında ({key[2]}): {days}; "
                        f"Σ {_fmt_az(kwh)} kVt·s (sətirlərin cəmi)",
            "confidence": "orta", "related": rel,
        }
        for k in idx:
            merged_into[k] = first
    out = []
    for k, it in enumerate(items):
        if k in merged_into:
            if merged_into[k] == k:
                out.append(new_items[k])
            continue
        if _one_day(it) and float(it["kwh"]) < thr:
            removed.append(_removed_entry(it, "qisa_sicrayis", [f"hədd: orta gündəlik sərfiyyatın {SPIKE_DAY_FRAC:.0%}-i = {_fmt_az(thr)} kVt·s"]))
            continue
        out.append(it)
    return out


# T24: alternativ tip — əminlik BİR qatda (əvvəl yalnız teslim eksportunda idi, T22-5 → UI «yüksək» ↔ Excel «aşağı»).
# Tip mühərrikdə seçilir və dəyişmir. CONSTANT ↔ CYCLING: mühərrikin öz periodiklik ölçüsü (`_periodicity`, ACF) həddə
# yaxındırsa əminlik «aşağı», sübuta «tip qəti deyil — alternativ: …» qeydi. UI, rəsmi cədvəl (Sübut) və Excel eyni
# FindingRecord-u oxuyur. Aşkarlama, pəncərə, kVt·s dəyişmir.
CYCLING_ACF = 0.15        # engine_eg/findings.py `_cause`: bütün gün + dövr ≥ 2 saat + ACF > 0.15 → CYCLING, əks halda CONSTANT
CYCLING_ACF_NEAR = 0.075  # |ACF − 0.15| < bu → iki tip yaxındır (hədd yarısı qədər)
ALT_PAIR = {"CONSTANT": "CYCLING", "CYCLING": "CONSTANT"}
ALT_NOTE_PREFIX = "tip qəti deyil — alternativ: "


def alternativ_tip(hourly: pd.DataFrame, code: str, start: Any, end: Any) -> str | None:
    """Mühərrikin seçdiyi tipə yaxın ikinci namizəd (kod) və ya None. CONSTANT ↔ CYCLING: mühərrikin öz periodiklik ölçüsü
    (gecikmə 2/3/4/6 saat, Voltİz baza modelinin qalığı ilə) həddə yaxındır."""
    if code not in ALT_PAIR:
        return None
    from .engine_eg import findings as eg_findings
    try:
        _, acf = eg_findings._periodicity(hourly, pd.Timestamp(start), pd.Timestamp(end))
    except Exception:  # köməkçi qeyddir — alınmasa, sətir dəyişmir
        return None
    return ALT_PAIR[code] if abs(acf - CYCLING_ACF) < CYCLING_ACF_NEAR else None


def _apply_alternative_type(items: list[dict[str, Any]], hourly: pd.DataFrame) -> list[dict[str, Any]]:
    """T24: qonşu tip yaxındırsa — confidence «aşağı» + sübut qeydi. Dəyişən yalnız confidence və evidence."""
    out = []
    for it in items:
        alt = alternativ_tip(hourly, it["code"], it["start"], it["end"])
        if alt:
            it = {**it, "confidence": "aşağı",
                  "evidence": f"{it['evidence']}; {ALT_NOTE_PREFIX}{FAULT_CATALOG.get(alt, {}).get('title', alt)}"}
        out.append(it)
    return out


def alternative_code(f: Any) -> str | None:
    """FindingRecord-un alternativ tipi (sübutdakı T24 qeydindən) və ya None — Excel İzah UI ilə eyni qərarı göstərir."""
    return ALT_PAIR.get(getattr(f, "code", "")) if ALT_NOTE_PREFIX in (getattr(f, "evidence_text", "") or "") else None


def signature_note(f: Any) -> str:
    """Tapıntının imza qaydası qeydi (sübut mətnindən; yoxdursa boş) — Excel İzah sütunu UI ilə eyni mətni göstərir."""
    ev = getattr(f, "evidence_text", "") or ""
    i = ev.find(SIG_NOTE_PREFIX)
    return ev[i + len(SIG_NOTE_PREFIX):].split("; ")[0] if i >= 0 else ""


def run_forensics(bds: BuildingDataset, model: BaselineModel, engine: str | None = None) -> ForensicsBundle:
    """Aşkarlama mühərriki (T11): VOLTIZ_ENGINE=enerjigoz (defolt) | voltiz. Hər ikisi eyni ForensicsBundle sxemini verir;
    qrafiklər, M&V və 3D Voltİz baza modeli ilə hesablanır."""
    from . import engine as _engine
    if _engine.use_v3(bds, engine):  # demo-11: münsif v3 dataseti → EnerjiGöz v3 mühərriki
        return _engine.run_forensics_v3(bds, model)
    if _engine.engine_name(engine) in ("enerjigoz", "enerjigoz3"):
        return _engine.run_forensics_eg(bds, model)
    return _run_forensics_voltiz(bds, model)


def prepare_hourly(bds: BuildingDataset, model: BaselineModel) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Voltİz baza modelinin saatlıq qalıqları + köməkçi diaqnostika (soyutma meyli, ACF, CUSUM, həftəsonu statistikası)."""
    hourly = bds.df.copy()
    hourly["reg"] = assign_regime(hourly)
    hourly["base"] = model.predict(hourly)
    hourly["res"] = hourly["kwh"] - hourly["base"]
    sig_map = {k: v.sigma_kwh for k, v in model.regimes.items()}
    hourly["sigma"] = hourly["reg"].map(sig_map).fillna(float(hourly["res"].std() or 5.0))
    clean_mask = np.zeros(len(hourly), dtype=bool)
    for rk, ex in model.excluded_days.items():
        clean_mask |= (hourly["reg"].values == rk) & (~hourly["date"].isin(ex).values)
    hourly["is_clean"] = clean_mask

    cooling_drift = _compute_cooling_slope_intercept(hourly, model)
    offhour_acf = _compute_offhour_acf(hourly)
    night_cusum = _compute_night_cusum(hourly, model)
    wk_stats = _weekend_setback_analysis(hourly, model)
    aux = {"cooling_drift": cooling_drift, "offhour_acf": offhour_acf, "night_cusum": night_cusum, "weekend_stats": wk_stats}
    return hourly, aux


def _run_forensics_voltiz(bds: BuildingDataset, model: BaselineModel) -> ForensicsBundle:
    """Voltİz-in öz 6 detektorlu mühərriki (VOLTIZ_ENGINE=voltiz — ehtiyat)."""
    hourly, aux = prepare_hourly(bds, model)
    offhour_acf = aux["offhour_acf"]
    wk_stats = aux["weekend_stats"]

    candidates: list[dict[str, Any]] = []
    wh_fit = model.regimes.get("WH")
    th_wh = wh_fit.th if wh_fit else 9.0
    tc_wh = wh_fit.tc if wh_fit else 22.5

    # 1. İş saatları (WH) epizod blokları — arada >=2 normal iş günü olduqda avtomatik bölünür
    wh = hourly[hourly["reg"] == "WH"]
    if not wh.empty:
        wh_d = wh.groupby("date").agg(
            actual=("kwh", "sum"),
            base=("base", "sum"),
            excess=("res", "sum"),
            temp=("temp", "mean"),
            occ=("occ", "mean"),
            hrs=("h", "size"),
            sigma=("sigma", "first"),
        ).reset_index().sort_values("date").reset_index(drop=True)
        wh_d["z"] = wh_d["excess"] / (wh_d["sigma"] * np.sqrt(wh_d["hrs"]))

        blocks: list[tuple[int, int, int]] = []
        cur_start: int | None = None
        alarm_i: int = 0
        last_good: int = 0
        quiet = 0
        for i, row in wh_d.iterrows():
            z = float(row.z)
            prev_z = float(wh_d["z"].iloc[i - 1]) if i > 0 else 0.0
            if cur_start is None:
                if z >= 3.8 or (z >= 2.45 and prev_z >= 2.45):
                    cur_start = (i - 1) if (z < 3.8 and prev_z >= 2.45 and i > 0) else i
                    alarm_i = i
                    last_good = i
                    quiet = 0
            else:
                if z >= 1.45:
                    last_good = i
                    quiet = 0
                else:
                    quiet += 1
                    if quiet >= 2:
                        blocks.append((cur_start, last_good, alarm_i))
                        cur_start = None
        if cur_start is not None:
            blocks.append((cur_start, last_good, alarm_i))

        for i0, i1, ia in blocks:
            seg_days = wh_d.iloc[i0: i1 + 1]
            pos_kwh = float(seg_days["excess"].clip(lower=0.0).sum())
            n_days = len(seg_days)
            if pos_kwh < 1200.0 or (n_days == 1 and float(seg_days["z"].max()) < 5.2):
                continue
            d_start = pd.Timestamp(seg_days["date"].iloc[0])
            d_end = pd.Timestamp(seg_days["date"].iloc[-1])
            d_alarm = pd.Timestamp(wh_d["date"].iloc[ia])
            mean_t = float(seg_days["temp"].mean())
            total_hrs = int(seg_days["hrs"].sum())
            mean_kw = pos_kwh / max(total_hrs, 1)
            pct_over = pos_kwh / max(float(seg_days["base"].sum()), 1.0) * 100.0

            y_seq = seg_days["excess"].to_numpy(float)
            trend = float(np.polyfit(np.arange(len(y_seq)), y_seq, 1)[0] * len(y_seq) / max(np.mean(y_seq), 1.0)) if len(y_seq) >= 5 else 0.0

            if mean_t > tc_wh - 1.0:
                code = "CHILLER_DEGRADE" if (n_days >= 10 and trend > 0.30) else "COOL_SETPOINT"
            elif mean_t < th_wh + 2.0:
                code = "HEATER" if mean_t < 7.2 else "OVERHEAT"
            else:
                code = "SIMUL_HC"

            ev = (
                f"{n_days} iş günü ({mean_t:.1f} °C orta temp.): baza {_fmt_az(seg_days['base'].sum())} → "
                f"faktiki {_fmt_az(seg_days['actual'].sum())} kVt·saat (+{pct_over:.0f}%, orta +{mean_kw:.1f} kVt, "
                f"z_max={seg_days['z'].max():.1f})"
            )
            if code == "CHILLER_DEGRADE":
                k_edge = max(2, len(y_seq) // 3)
                e_start = float(np.mean(y_seq[:k_edge]))
                e_end = float(np.mean(y_seq[-k_edge:]))
                ev += f"; orta gündəlik artıq {_fmt_az(e_start)} → {_fmt_az(e_end)} kVt·saat artan meyl"
            candidates.append({
                "code": code,
                "start": d_start,
                "end": d_end,
                "alarm": d_alarm,
                "part": "iş saatları",
                "hours": list(WORK_HOURS),
                "wd_in": True,
                "nw_in": False,
                "kwh": pos_kwh,
                "mean_kw": mean_kw,
                "evidence": ev,
                "confidence": "yüksək" if float(seg_days["z"].max()) >= 6.0 else "orta",
            })

    # 2. Gecə / Səhər tezdən / Sutka boyu (24/7) davamlı iş-xarici bloklar (CUSUM + günlük ardıcıllıq)
    wo = hourly[hourly["reg"] != "WH"]
    if not wo.empty:
        # Gecə saatları (23, 0..4) və səhər erkən start (5..7)
        for sub_name, sub_hrs, min_kwh, z_thr in [
            ("gecə", [23, 0, 1, 2, 3, 4], 900.0, 2.8),
            ("səhər tezdən", [5, 6, 7], 850.0, 3.2),
        ]:
            part_df = hourly[hourly["h"].isin(sub_hrs) & (hourly["work"] if sub_name == "səhər tezdən" else True)]
            if part_df.empty:
                continue
            gd = part_df.groupby("date").agg(
                actual=("kwh", "sum"), base=("base", "sum"), excess=("res", "sum"),
                temp=("temp", "mean"), hrs=("h", "size"), sigma=("sigma", "mean"),
            ).reset_index().sort_values("date").reset_index(drop=True)
            gd["z"] = gd["excess"] / (gd["sigma"] * np.sqrt(gd["hrs"]))

            c0 = None
            lg = 0
            q = 0
            for idx, r in gd.iterrows():
                if c0 is None:
                    if float(r.z) >= z_thr and idx + 1 < len(gd) and float(gd["z"].iloc[idx + 1]) >= z_thr * 0.8:
                        c0 = idx
                        lg = idx
                        q = 0
                else:
                    if float(r.z) >= 1.5:
                        lg = idx
                        q = 0
                    else:
                        q += 1
                        if q >= 2:
                            seg = gd.iloc[c0: lg + 1]
                            pk = float(seg["excess"].clip(lower=0.0).sum())
                            if len(seg) >= 4 and pk >= min_kwh:
                                mt = float(seg["temp"].mean())
                                mk = pk / max(int(seg["hrs"].sum()), 1)
                                cd = "EARLY_START" if sub_name == "səhər tezdən" else ("NIGHT_AC" if mt > 21.0 else "NIGHT_SCHED")
                                # Əgər eyni tarixdə həm gündüz, həm gecə oxşar sabit yük varsa -> CONSTANT (bütün gün)
                                d0_s, d1_s = pd.Timestamp(seg["date"].iloc[0]), pd.Timestamp(seg["date"].iloc[-1])
                                wh_overlap = hourly[(hourly["reg"] == "WH") & hourly["date"].between(d0_s, d1_s)]
                                wh_kw = float(wh_overlap["res"].mean()) if len(wh_overlap) else 0.0
                                if sub_name == "gecə" and 0.55 <= (wh_kw / max(mk, 0.1)) <= 1.65 and mk >= 2.2:
                                    all_sub = hourly[hourly["date"].between(d0_s, d1_s)]
                                    pk_all = float(all_sub["res"].clip(lower=0.0).sum())
                                    mk_all = pk_all / max(len(all_sub), 1)
                                    candidates.append({
                                        "code": "CONSTANT",
                                        "start": d0_s,
                                        "end": d1_s,
                                        "alarm": d0_s + pd.Timedelta(days=1),
                                        "part": "bütün gün",
                                        "hours": list(range(24)),
                                        "wd_in": True,
                                        "nw_in": True,
                                        "kwh": pk_all,
                                        "mean_kw": mk_all,
                                        "evidence": f"{len(seg)} gün sutka boyu (24/7) sabit +{mk_all:.1f} kVt yük (havadan və insan sayından asılı deyil)",
                                        "confidence": "yüksək",
                                    })
                                else:
                                    candidates.append({
                                        "code": cd,
                                        "start": d0_s,
                                        "end": d1_s,
                                        "alarm": d0_s + pd.Timedelta(days=1),
                                        "part": sub_name,
                                        "hours": sub_hrs,
                                        "wd_in": True,
                                        "nw_in": sub_name != "səhər tezdən",
                                        "kwh": pk,
                                        "mean_kw": mk,
                                        "evidence": f"{len(seg)} gün ({sub_name}) orta +{mk:.1f} kVt normadan artıq sərfiyyat ({mt:.1f} °C)",
                                        "confidence": "yüksək" if pk >= 1500 else "orta",
                                    })
                            c0 = None
            if c0 is not None:
                seg = gd.iloc[c0: lg + 1]
                pk = float(seg["excess"].clip(lower=0.0).sum())
                if len(seg) >= 4 and pk >= min_kwh:
                    d0_s, d1_s = pd.Timestamp(seg["date"].iloc[0]), pd.Timestamp(seg["date"].iloc[-1])
                    mt = float(seg["temp"].mean())
                    mk = pk / max(int(seg["hrs"].sum()), 1)
                    cd = "EARLY_START" if sub_name == "səhər tezdən" else ("NIGHT_AC" if mt > 21.0 else "NIGHT_SCHED")
                    candidates.append({
                        "code": cd,
                        "start": d0_s,
                        "end": d1_s,
                        "alarm": d0_s + pd.Timedelta(days=1),
                        "part": sub_name,
                        "hours": sub_hrs,
                        "wd_in": True,
                        "nw_in": sub_name != "səhər tezdən",
                        "kwh": pk,
                        "mean_kw": mk,
                        "evidence": f"{len(seg)} gün ({sub_name}) orta +{mk:.1f} kVt normadan artıq sərfiyyat ({mt:.1f} °C)",
                        "confidence": "orta",
                    })

    # 3. Periodik dövriyyə detektoru (ACF lag 2..8h — boyler / çaydan / kompressor)
    if offhour_acf:
        lag1_peak = next((x["peak_window_acf"] for x in offhour_acf if x["lag_h"] == 1), 0.0)
        lags_2_8 = [x for x in offhour_acf if 2 <= x["lag_h"] <= 8]
        best_lag = max(lags_2_8, key=lambda x: x["peak_window_acf"]) if lags_2_8 else None
        if (
            best_lag
            and best_lag["peak_window_acf"] >= 0.42
            and best_lag["peak_window_acf"] >= lag1_peak + 0.18
        ):
            L = int(best_lag["lag_h"])
            off_sub = hourly[~hourly["h"].isin(WORK_HOURS)].copy()
            off_sub["pos_res"] = off_sub["res"].clip(lower=0.0)
            by_d = off_sub.groupby("date").agg(
                osc=("res", "std"),
                ex=("pos_res", "sum"),
                hrs=("h", "size"),
            ).reset_index().sort_values("date").reset_index(drop=True)
            by_d["osc"] = by_d["osc"].fillna(0.0)
            med_osc = max(float(by_d["osc"].median()), 2.0)
            flag_cyc = (by_d["osc"] > med_osc * 1.45) & (by_d["ex"] > 35.0)

            # Ən güclü ardıcıl dövri blok tapılır (1 sakit gün boşluğuna icazə ilə)
            c0 = None
            lg = 0
            q = 0
            cyc_blocks: list[tuple[int, int]] = []
            for idx_d, is_f in enumerate(flag_cyc.tolist()):
                if c0 is None:
                    if is_f:
                        c0 = idx_d
                        lg = idx_d
                        q = 0
                else:
                    if is_f:
                        lg = idx_d
                        q = 0
                    else:
                        q += 1
                        if q >= 2:
                            cyc_blocks.append((c0, lg))
                            c0 = None
            if c0 is not None:
                cyc_blocks.append((c0, lg))

            for b0, b1 in cyc_blocks:
                seg_c = by_d.iloc[b0 : b1 + 1]
                if len(seg_c) < 4:
                    continue
                d0_c, d1_c = pd.Timestamp(seg_c["date"].iloc[0]), pd.Timestamp(seg_c["date"].iloc[-1])
                span_df = off_sub[off_sub["date"].between(d0_c, d1_c)]
                cyc_kwh = float(span_df.groupby("date")["res"].sum().clip(lower=0.0).sum())
                if cyc_kwh >= 500.0:
                    mk_c = cyc_kwh / max(len(span_df), 1)
                    candidates.append({
                        "code": "CYCLING",
                        "start": d0_c,
                        "end": d1_c,
                        "alarm": d0_c + pd.Timedelta(days=2),
                        "part": "gecə",
                        "hours": [0, 1, 2, 3, 4, 5, 6, 7, 18, 19, 20, 21, 22, 23],
                        "wd_in": True,
                        "nw_in": True,
                        "kwh": cyc_kwh,
                        "mean_kw": mk_c,
                        "evidence": (
                            f"ACF periodoqramında hər {L} saatdan bir təkrarlanan pik "
                            f"(pik ACF={best_lag['peak_window_acf']:.2f}); cəmi +{_fmt_az(cyc_kwh)} kVt·saat"
                        ),
                        "confidence": "yüksək",
                    })

    # 4. Xroniki Qeyri-iş günü (həftə sonu / bayram) baza yükü fərqi
    if wk_stats["significant"]:
        d_min = pd.Timestamp(hourly["date"].min())
        d_max = pd.Timestamp(hourly["date"].max())
        candidates.append({
            "code": "WEEKEND",
            "start": d_min,
            "end": d_max,
            "alarm": d_min + pd.Timedelta(days=21),
            "part": "qeyri-iş günü",
            "hours": list(range(24)),
            "wd_in": False,
            "nw_in": True,
            "kwh": float(wk_stats["excess_kwh_year"]),
            "mean_kw": float(wk_stats["gap_kw"]),
            "evidence": (
                f"Eyni 2–6 nəfər və temperaturda qeyri-iş gecəsi {wk_stats['nw_night_kw']:.1f} kVt vs iş günü gecəsi "
                f"{wk_stats['wd_night_kw']:.1f} kVt (+{wk_stats['gap_kw']:.1f} kVt × {wk_stats['days']} gün; "
                f"{wk_stats['months_total']} ayın {wk_stats['months_pos']}-də müsbət)"
            ),
            "confidence": "orta",
        })

    # Dublikat/üst-üstə düşən kiçik gecə sətirlərini təmizlə (məs. CONSTANT və ya CYCLING varsa eyni dövrdəki NIGHT_SCHED silinir)
    filtered = _dedup_candidates(candidates)

    # Xronoloji sırala və <= 25 sətirlə məhdudlaşdır (T31b: kəsilmə məlumatı bundle.engine_cut-da)
    cut = ({"cemi": len(filtered), "kesildi": len(filtered) - OFFICIAL_MAX_ROWS,
            "kwh": round(float(sum(float(x["kwh"]) for x in filtered[OFFICIAL_MAX_ROWS:])), 1), "qayda": "namizəd sırası"}
           if len(filtered) > OFFICIAL_MAX_ROWS else None)
    filtered = sorted(filtered[:OFFICIAL_MAX_ROWS], key=lambda x: (x["start"], 0 if x["part"] == "qeyri-iş günü" else 1))
    bundle = build_bundle(filtered, hourly, aux, bds)
    bundle.engine_cut = cut
    return bundle


def build_bundle(filtered: list[dict[str, Any]], hourly: pd.DataFrame, aux: dict[str, Any], bds: BuildingDataset,
                 raw: bool = False) -> ForensicsBundle:
    """Namizəd siyahısı (sıralanmış, ≤25) → FindingRecord-lar + hökm. Namizəddə istəyə bağlı açarlar:
    cause (hazır səbəb mətni, kataloq başlığı əvəzinə), checklist."""
    cooling_drift, offhour_acf = aux["cooling_drift"], aux["offhour_acf"]
    night_cusum, wk_stats = aux["night_cusum"], aux["weekend_stats"]
    if not filtered:
        return ForensicsBundle(
            verdict="Əhəmiyyətli enerji israfı aşkarlanmadı — bina normal fiziki baza küyü daxilində işləyir.",
            has_anomalies=False,
            findings=[],
            hourly=hourly,
            cooling_drift=cooling_drift,
            offhour_acf=offhour_acf,
            night_cusum=night_cusum,
            weekend_stats=wk_stats,
        )

    removed: list[dict[str, Any]] = []
    if not raw:  # demo-11: raw=True (EnerjiGöz v3) — sətirlər mühərrikdən olduğu kimi, düzəliş qatları işləmir
        filtered = _dedup_overlap_hours([dict(x) for x in filtered], hourly)  # T21 BUG-2: hər saat bir dəfə
        filtered = _apply_signature_rules(filtered, hourly)  # T23: imzasız spesifik tip → UNEXPLAINED
        filtered = _merge_fragments(filtered, hourly)  # T27: böyüyün saatları içində kiçik fraqment → B-yə, Σ dəyişmir
        filtered = _apply_data_problem(filtered, hourly, removed)  # T32 Q1: data problemi → tapıntı deyil
        filtered = _apply_short_spikes(filtered, hourly, removed)  # T32 Q3: bir günlük sıçrayışlar (hədd / təkrarlanan)
        filtered = _apply_data_problem(filtered, hourly, removed)  # Q1 birləşmiş «təkrarlanan» sətirlərə də
    if not filtered:  # hamısı çıxdı — «anomaliya yoxdur» bundle-ı, çıxarılanlar Dataset keyfiyyəti üçün saxlanır
        empty = build_bundle([], hourly, aux, bds)
        empty.quality_removed = removed
        return empty
    if not raw:
        filtered = _apply_alternative_type(filtered, hourly)  # T24: qonşu tip yaxın → əminlik «aşağı» (bir qat)
    records: list[FindingRecord] = []
    rooms_total = max(bds.floors * bds.rooms_per_floor, 1)
    for idx, item in enumerate(filtered, start=1):
        cat = FAULT_CATALOG[item["code"]]
        hp, ts_sc = _build_forensic_charts(hourly, item["start"], item["end"], item["wd_in"], item["nw_in"])
        if item["code"] == "WEEKEND":
            hp["night_compare"] = weekend_night_compare(hourly, item["start"], item["end"])
        phys_eq = _physical_equivalent_text(item["code"], item["mean_kw"], bds)
        sev = "kritik" if item["kwh"] >= 4500 else ("yüksək" if item["kwh"] >= 1500 else "orta")
        records.append(FindingRecord(
            no=idx,
            code=item["code"],
            start=item["start"],
            end=item["end"],
            alarm_day=item["alarm"],
            part=item["part"],
            hours_list=item["hours"],
            wd_in=item["wd_in"],
            nw_in=item["nw_in"],
            waste_kwh=round(float(item["kwh"]), 1),
            waste_azn=round(float(item["kwh"]) * TARIFF_COMMERCIAL, 1),
            mean_excess_kw=round(float(item["mean_kw"]), 2),
            w_per_m2=round(float(item["mean_kw"]) * 1000.0 / max(bds.area_m2, 1.0), 2),
            w_per_room=round(float(item["mean_kw"]) * 1000.0 / rooms_total, 1),
            confidence=item["confidence"],
            severity=sev,
            cause_text=f"{item.get('cause') or cat['title']} (fərziyyə)",
            evidence_text=item["evidence"],
            physical_equiv=phys_eq,
            owner=cat["owner"],
            guardrail=cat["guardrail"],
            lag_days=int(cat["lag_days"]),
            system=cat["system"],
            checklist=list(item.get("checklist") or cat["checklist"]),
            hourly_profile=hp,
            temp_scatter=ts_sc,
            related=list(item.get("related", [])),
        ))

    for r in records:  # T21 BUG-2: çıxılmış üst-üstə düşən saatlar sübutda (rəsmi cədvəl, UI) görünür
        note = overlap_note(r)
        if note:
            r.evidence_text = f"{r.evidence_text}; {note}"
    tot_waste = sum(r.waste_kwh for r in records)
    ann_kwh = float(hourly["kwh"].sum())
    pct = tot_waste / max(ann_kwh, 1.0) * 100.0
    verdict = (
        f"{len(records)} əsaslandırılmış israf halı aşkarlandı: cəmi ≈{_fmt_az(tot_waste)} kVt·saat "
        f"(illik sərfiyyatın {pct:.1f}%-i, ≈{_fmt_az(tot_waste * TARIFF_COMMERCIAL)} AZN)."
    )
    return ForensicsBundle(
        verdict=verdict,
        has_anomalies=True,
        findings=records,
        hourly=hourly,
        cooling_drift=cooling_drift,
        offhour_acf=offhour_acf,
        night_cusum=night_cusum,
        weekend_stats=wk_stats,
        quality_removed=removed,
    )
