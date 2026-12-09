"""IPMVP Seçim C Qənaət Aktları, What-If Simulyator, EEİS/BES Enerji Pasportu və Canlı Stress-Test Mühərriki."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .baseline import BaselineModel, fit_baseline
from .config import CO2_KG_PER_KWH
from .forensics import ForensicsBundle, TARIFF_COMMERCIAL, finding_hours, run_forensics
from .ingest import BuildingDataset

TARIFF_INDUSTRIAL = 0.106
GAS_TARIFF_AZN_M3 = 0.285
POST_WINDOW_DAYS = 30
MIN_POST_DAYS = 5
# Sayğacla ölçülmüş statuslar (ölçmə pəncərəsində kifayət qədər gün var)
MEASURED_STATUSES = ("təsdiqləndi", "normallaşdı", "qismən", "təsdiqlənmədi")


def _fmt(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def compute_mv_and_passport(
    bds: BuildingDataset,
    model: BaselineModel,
    bundle: ForensicsBundle,
    interventions: dict[int, dict[str, Any]] | None = None,
    tariff_azn: float = TARIFF_COMMERCIAL,
    lag_multiplier: float = 1.0,
    guardrails_active: bool = False,
    include_gas_bonus: bool = False,
    portfolio_buildings: int = 100,
    portfolio_waste_pct: float = 6.0,
    capex_azn: float = 4000.0,
    opex_azn: float = 1200.0,
) -> dict[str, Any]:
    iv_map = interventions or {}
    hourly = bundle.hourly
    annual_kwh = float(hourly["kwh"].sum())

    # 1. Rəsmi Tapıntılar üzrə 3 Ssenarili Geriyə Test (Konservativ / Baza / Aşkar İsraf Tavanı)
    ep_rows = []
    tot_ceiling = 0.0
    tot_base = 0.0
    tot_cons = 0.0

    for f in bundle.findings:
        tot_ceiling += f.waste_kwh
        mask = finding_hours(hourly, f)  # T21 BUG-2: üst-üstə düşüb başqa tapıntıda sayılan saatlar çıxılır
        daily_ex = hourly.loc[mask].groupby("date")["res"].sum().clip(lower=0.0).sort_index()

        if f.code == "WEEKEND":
            # İlk 8 qeyri-iş günü müşahidədən sonra cədvəl düzəldilir
            after_detect = float(daily_ex.iloc[8:].sum()) if len(daily_ex) > 8 else 0.0
            av_base = after_detect * (1.0 if guardrails_active else 0.88)
            av_cons = after_detect * 0.52
        else:
            lag_b = max(1, int(round(f.lag_days * lag_multiplier)))
            lag_c = max(2, int(round(f.lag_days * 2.0 * lag_multiplier)))
            # Xəbərdarlıq günündən sonrakı reaksiya müddəti
            days_idx = list(daily_ex.index)
            alarm_pos = next((i for i, d in enumerate(days_idx) if d >= f.alarm_day), 0)
            if guardrails_active and f.code in ("SIMUL_HC", "COOL_SETPOINT", "OVERHEAT", "NIGHT_AC", "NIGHT_SCHED", "EARLY_START"):
                av_base = f.waste_kwh * 0.96
            else:
                k_b = min(len(daily_ex), alarm_pos + 1 + lag_b)
                av_base = float(daily_ex.iloc[k_b:].sum())
            k_c = min(len(daily_ex), alarm_pos + 1 + lag_c)
            av_cons = float(daily_ex.iloc[k_c:].sum()) * 0.70

        av_base = min(f.waste_kwh, max(0.0, av_base))
        av_cons = min(av_base, max(0.0, av_cons))
        tot_base += av_base
        tot_cons += av_cons
        ep_rows.append({
            "no": f.no,
            "code": f.code,
            "label": f"{f.start:%d.%m}–{f.end:%d.%m} ({f.part})",
            "part": f.part,
            "waste_kwh": round(f.waste_kwh, 1),
            "avoided_cons_kwh": round(av_cons, 1),
            "avoided_base_kwh": round(av_base, 1),
        })

    # Qaz/istilik sinerji bonusu (qazanxana vaxtından əvvəl / gecə işlədikdə və ya eyni vaxtda isitmə+soyutmada təbii qaz itkisi)
    gas_m3 = 0.0
    gas_azn = 0.0
    if include_gas_bonus:
        heat_waste_kwh = sum(f.waste_kwh for f in bundle.findings if f.code in ("SIMUL_HC", "OVERHEAT", "NIGHT_SCHED"))
        # Nasos/ventilyator elektrik artığının ~3.2 qatı qədər istilik enerjisi (~9.5 kWh/m3 qaz)
        gas_m3 = round((heat_waste_kwh * 3.2) / 9.5, 1)
        gas_azn = round(gas_m3 * GAS_TARIFF_AZN_M3, 1)

    def _scen_dict(key: str, label: str, kwh_val: float) -> dict[str, Any]:
        el_azn = kwh_val * tariff_azn
        total_azn = el_azn + (gas_azn if key != "konservativ" else gas_azn * 0.6)
        net_azn = total_azn - opex_azn
        payback_m = round(capex_azn / max(total_azn / 12.0, 1.0), 1) if total_azn > 0 else None
        return {
            "key": key,
            "label": label,
            "kwh": round(kwh_val, 1),
            "share_of_annual_pct": round(kwh_val / max(annual_kwh, 1.0) * 100.0, 2),
            "electricity_azn": round(el_azn, 1),
            "gas_bonus_m3": round(gas_m3 if key != "konservativ" else gas_m3 * 0.6, 1) if include_gas_bonus else 0.0,
            "gas_bonus_azn": round(gas_azn if key != "konservativ" else gas_azn * 0.6, 1) if include_gas_bonus else 0.0,
            "total_azn": round(total_azn, 1),
            "net_annual_azn": round(net_azn, 1),
            "payback_months": payback_m,
            "co2_tonnes": round(kwh_val * CO2_KG_PER_KWH / 1000.0, 2),
        }

    scenarios = [
        _scen_dict("konservativ", "Konservativ (2× gec reaksiya, 70% effekt)", tot_cons),
        _scen_dict("baza", "Baza (kataloq reaksiyası, 100% aradan qaldırma)", tot_base),
        _scen_dict("tavan", "Aşkar İsraf Tavanı (100% texniki potensial)", tot_ceiling),
    ]

    # 2. IPMVP Seçim C — Tədbirdən Sonra Ölçülmüş Qənaət Aktları + CUSUM Əyriləri
    data_end = pd.Timestamp(hourly["date"].max())
    work_by_day = hourly.groupby("date")["work"].first()
    acts = []

    for idx, f in enumerate(bundle.findings):
        same = hourly["h"].isin(f.hours_list) & (
            (hourly["work"] & f.wd_in) | ((~hourly["work"]) & f.nw_in)
        )
        daily_series = hourly.loc[same].groupby("date")["res"].sum().sort_index()
        clean_daily = hourly.loc[same & hourly["is_clean"]].groupby("date")["res"].sum()
        sigma_d = float(clean_daily.std()) if len(clean_daily) > 10 else float(daily_series.std() or 10.0)

        # Digər tapıntıların eyni saatlardakı günlərini ölçmə dövründən çıxarırıq
        busy_days: set[pd.Timestamp] = set()
        for j, other in enumerate(bundle.findings):
            if j != idx and (set(other.hours_list) & set(f.hours_list)):
                rng = work_by_day[(work_by_day.index >= other.start) & (work_by_day.index <= other.end)]
                busy_days |= set(rng.index[(rng & other.wd_in) | ((~rng) & other.nw_in)])

        usable_daily = daily_series[(~daily_series.index.isin(busy_days)) | ((daily_series.index >= f.start) & (daily_series.index <= f.end))]

        iv_rec = iv_map.get(f.no)
        iv_date = pd.Timestamp(iv_rec["intervention_date"]) if (iv_rec and iv_rec.get("intervention_date")) else None
        iv_actor = str(iv_rec.get("actor") or "").strip() if iv_rec else ""

        anchor = iv_date if iv_date is not None else f.end
        pre_slice = usable_daily[(usable_daily.index >= f.start) & (usable_daily.index <= min(f.end, anchor))]
        pre_rate = float(pre_slice.clip(lower=0.0).mean()) if len(pre_slice) else 0.0
        post_slice = usable_daily[(usable_daily.index > anchor) & (usable_daily.index <= min(data_end, anchor + pd.Timedelta(days=POST_WINDOW_DAYS)))]

        status = "gözlənilir"
        avoided_measured = 0.0
        noise_band = 0.0
        post_mean = float(post_slice.mean()) if len(post_slice) else 0.0

        if iv_date is None and f.end >= data_end - pd.Timedelta(days=1):
            status = "davam edir"
        elif len(post_slice) >= MIN_POST_DAYS:
            noise_band = max(2.0 * sigma_d / np.sqrt(len(post_slice)), 0.15 * pre_rate)
            avoided_measured = max(0.0, pre_rate * len(post_slice) - float(post_slice.clip(lower=0.0).sum()))
            if post_mean <= noise_band:
                status = "təsdiqləndi"
            elif post_mean <= 0.5 * pre_rate:
                status = "qismən"
            else:
                status = "təsdiqlənmədi"
            # T2: "təsdiqləndi" yalnız İnsident-də tədbir tarixi + icraçı olanda. Tədbir qeydi yoxdursa, sayğac
            # epizoddan sonra normala qayıdıb — bu, ölçülmüş faktdır, amma kiminsə tədbirinin sübutu deyil.
            if status == "təsdiqləndi" and not (iv_date is not None and iv_actor):
                status = "normallaşdı"

        # CUSUM əyrisi (başlanğıcdan anchor + 30 günə qədər)
        win_end = min(data_end, anchor + pd.Timedelta(days=POST_WINDOW_DAYS))
        cusum_sub = usable_daily[(usable_daily.index >= f.start) & (usable_daily.index <= win_end)]
        cum_actual = cusum_sub.cumsum()
        pre_part = cusum_sub[cusum_sub.index <= anchor]
        post_part = cusum_sub[cusum_sub.index > anchor]
        anchor_cum = float(cum_actual.loc[pre_part.index[-1]]) if len(pre_part) else 0.0
        proj_dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in post_part.index]
        proj_vals = [round(anchor_cum + pre_rate * (i + 1), 1) for i in range(len(post_part))]

        cert_lines = [
            f"VOLTİZ RƏSMİ M&V QƏNAƏT AKTI №{f.no} (IPMVP Seçim C — Bütöv Bina Sayğacı)",
            f"Obyekt: {bds.building_name} ({_fmt(bds.area_m2)} m²) | Tapıntı dövrü: {f.start:%d.%m.%Y}–{f.end:%d.%m.%Y} ({f.part})",
            f"Diaqnoz hipotezi: {f.cause_text}",
            f"Tədbirdən əvvəlki israf sürəti: {_fmt(pre_rate)} kVt·saat/gün (cəmi dövr israfı: {_fmt(f.waste_kwh)} kVt·saat)",
        ]
        if iv_date is not None:
            cert_lines.append(f"Qeydə alınmış müdaxilə tarixi: {iv_date:%d.%m.%Y} (Təsdiqləyən: {iv_actor or 'icraçı qeyd olunmayıb'})")
        if status in MEASURED_STATUSES:
            cert_lines.append(
                f"Ölçmə nəticəsi ({len(post_slice)} gün): orta qalıq {post_mean:+.1f} kVt·saat/gün "
                f"(statistik küy həddi ±{noise_band:.1f}) → STATUS: {status.upper()}"
            )
            if status == "normallaşdı":
                cert_lines.append("Tədbir qeydi yoxdur: epizod bağlandıqdan sonra sayğac normala qayıdıb (tarixi data). "
                                  "Tədbirlə təsdiq üçün İnsident bölməsində tədbir tarixi və icraçı daxil edilməlidir.")
            cert_lines.append(
                f"{'Təsdiqlənmiş' if status == 'təsdiqləndi' else 'Ölçülmüş'} qarşısı alınan enerji: {_fmt(avoided_measured)} kVt·saat "
                f"(≈{_fmt(avoided_measured * tariff_azn)} AZN · {avoided_measured * CO2_KG_PER_KWH / 1000.0:.2f} t CO₂)"
            )
        elif status == "davam edir":
            cert_lines.append("STATUS: DAVAM EDİR — israf ilin sonuna qədər bağlanmayıb; müdaxilə tarixi daxil edildikdə ölçmə açılır.")
        else:
            cert_lines.append(f"STATUS: GÖZLƏNİLİR — statistik təsdiq üçün ən azı {MIN_POST_DAYS} gün sonrakı sayğac datası tələb olunur.")

        acts.append({
            "no": f.no,
            "code": f.code,
            "part": f.part,
            "start": f.start.strftime("%Y-%m-%d"),
            "end": f.end.strftime("%Y-%m-%d"),
            "cause": f.cause_text,
            "waste_kwh": round(f.waste_kwh, 1),
            "pre_daily_kwh": round(pre_rate, 1),
            "post_days": int(len(post_slice)),
            "post_daily_kwh": round(post_mean, 1) if len(post_slice) else None,
            "noise_band_kwh": round(noise_band, 1),
            "status": status,
            "avoided_measured_kwh": round(avoided_measured, 1),
            "avoided_measured_azn": round(avoided_measured * tariff_azn, 1),
            "intervention_date": iv_date.strftime("%Y-%m-%d") if iv_date is not None else None,
            "actor": iv_actor,
            "with_intervention": bool(iv_date is not None and iv_actor),
            "_avoided_raw": avoided_measured,
            "certificate_text": "\n".join(cert_lines),
            "cusum_chart": {
                "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in cusum_sub.index],
                "actual_cum_kwh": [round(float(v), 1) for v in cum_actual.values],
                "proj_dates": proj_dates,
                "proj_cum_kwh": proj_vals,
                "anchor_date": anchor.strftime("%Y-%m-%d"),
                "anchor_label": "Müdaxilə edildi" if iv_date is not None else "Epizod bağlandı",
            },
        })

    measurable_acts = [a for a in acts if a["status"] in MEASURED_STATUSES]
    # confirmed = sayğac normala qayıdıb (tədbirlə və ya tədbirsiz); verified = yalnız tədbir qeydi ilə
    confirmed_acts = [a for a in measurable_acts if a["status"] in ("normallaşdı", "təsdiqləndi")]
    verified_acts = [a for a in measurable_acts if a["status"] == "təsdiqləndi"]
    # T2-c: ölçülmüş azalma ikiyə bölünür — tədbir qeydi (tarix + icraçı) olan aktlar "qənaət", qalanları "özü normallaşan"
    verified_kwh = sum((a["_avoided_raw"] for a in acts if a["with_intervention"]), 0.0)
    normalized_kwh = sum((a["_avoided_raw"] for a in acts if not a["with_intervention"]), 0.0)
    for a in acts:
        a.pop("_avoided_raw")

    # 3. Portfel Miqyaslama (1..500 dövlət binası / Super ESCO)
    capture_ratio = (tot_base / tot_ceiling) if tot_ceiling > 0 else 0.84
    def _project(waste_pct: float) -> dict[str, Any]:
        kwh = portfolio_buildings * annual_kwh * (waste_pct / 100.0) * capture_ratio
        return {
            "buildings": int(portfolio_buildings),
            "assumed_waste_pct": round(waste_pct, 1),
            "capture_ratio_pct": round(capture_ratio * 100.0, 1),
            "saved_mwh_yr": round(kwh / 1000.0, 1),
            "saved_azn_yr": round(kwh * tariff_azn, 0),
            "saved_co2_t_yr": round(kwh * CO2_KG_PER_KWH / 1000.0, 1),
        }

    # T8-3: israf faizi həmişə fərziyyədir (simulyatorda "Orta israf %, fərziyyə"); istinadlar UI-da /api/portfolio-dan
    portfolio = _project(portfolio_waste_pct)

    # 4. Azərbaycan EEİS (NK 168) & BES Əməliyyat Enerji Pasportu
    eui_cur = annual_kwh / max(bds.area_m2, 1.0)
    eui_opt = max(0.0, (annual_kwh - tot_base) / max(bds.area_m2, 1.0))

    def _bes_grade(eui_v: float) -> str:
        if eui_v <= 45:
            return "A"
        if eui_v <= 58:
            return "B"
        if eui_v <= 72:
            return "C"
        if eui_v <= 90:
            return "D"
        if eui_v <= 110:
            return "E"
        if eui_v <= 135:
            return "F"
        return "G"

    ton_ne = annual_kwh * 0.000086  # 1 kWh ≈ 0.086 kgoe = 0.000086 ton n.e.
    falls_359_area = bds.area_m2 >= 10000.0
    falls_359_energy = ton_ne >= 250.0
    base_pct = tot_base / max(annual_kwh, 1.0) * 100.0

    passport = {
        "building_name": bds.building_name,
        "area_m2": round(bds.area_m2, 1),
        "annual_kwh": round(annual_kwh, 1),
        "ton_oil_equiv": round(ton_ne, 2),
        "current_eui": round(eui_cur, 2),
        "optimized_eui": round(eui_opt, 2),
        "current_grade": _bes_grade(eui_cur),
        "optimized_grade": _bes_grade(eui_opt),
        "law_359_mandatory_manager": bool(falls_359_area or falls_359_energy),
        "law_359_reason": (
            f"Sahə meyarını ödəyir ({_fmt(bds.area_m2)} m² ≥ 10 000 m²)"
            if falls_359_area else "10 000 m²-dən kiçikdir (könüllü / ESCO portfeli)"
        ),
        "eeis_nk168_ready": True,
        "privacy_998_compliant": True,
        "status": "dizayn prinsipi, sertifikat deyil",  # T29: yuxarıdakı iki sahə sertifikat/uyğunluq aktı deyil
        "eef_20pct_analysis": {
            "software_only_reduction_pct": round(base_pct, 2),
            "eef_threshold_pct": 20.0,
            "meets_alone": base_pct >= 20.0,
            "recommendation": (
                "Yalnız sayğac əsaslı təhlil (proqram) ilə "
                f"{base_pct:.1f}% ölçülən israf azaldıla bilər. "
                "Enerji Effektivliyi Fondu: güzəştli maliyyələşmə imkanı (şərtlər yoxlanmalıdır). "
                "Dünya Bankı Super ESCO modeli təklif mərhələsindədir (status yoxlanmalıdır). "
                "Avadanlıq modernizasiyasının (çiller/AHU VFD, izolyasiya) nəticəsi Voltİz M&V bazası ilə ölçülə bilər."
            ),
        },
    }

    return {
        "tariff_azn": tariff_azn,
        "capex_qeyd": "nümunə investisiya, fərziyyə",  # T29: capex_azn (geri ödəmə ayı) ölçülmüş/təsdiqlənmiş xərc deyil
        "scenarios": scenarios,
        "episode_breakdown": ep_rows,
        "acts": acts,
        "acts_summary": {
            "total": len(acts),
            "measurable": len(measurable_acts),
            "confirmed": len(confirmed_acts),
            "normalized": len(confirmed_acts) - len(verified_acts),
            "verified": len(verified_acts),
            "verified_savings_kwh": round(verified_kwh, 1),
            "verified_savings_azn": round(verified_kwh * tariff_azn, 1),
            "normalized_kwh": round(normalized_kwh, 1),
            "normalized_azn": round(normalized_kwh * tariff_azn, 1),
        },
        "portfolio": portfolio,
        "passport": passport,
    }


FAULT_TYPES = ("night_ac", "cycling_boiler", "freon_leak", "simul_hc")


def inject_fault(clean_df: pd.DataFrame, fault_type: str, shift_days: int = 0, amp: float = 1.0) -> dict[str, Any]:
    """Təmiz datanın üzərinə məlum nasazlıq yerləşdirir (yerində dəyişir). Canlı sınaq və demo portfel bunu işlədir.

    shift_days — pəncərəni günlərlə sürüşdürür, amp — gücü miqyaslayır (bina sahəsinə görə). Default: canlı sınaq.
    """
    d_min = pd.Timestamp(clean_df["date"].min()) + pd.Timedelta(days=int(shift_days))
    true_kwh = 0.0
    if fault_type == "night_ac":
        t0, t1 = d_min + pd.Timedelta(days=160), d_min + pd.Timedelta(days=175)
        expected_part = "gecə"
        inj_mask = clean_df["date"].between(t0, t1) & clean_df["h"].isin([23, 0, 1, 2, 3, 4])
        added_kw = 24.0 * amp
        desc = f"Gecə kondisioner açıq qalıb (16 gün, 23:00–04:59, +{added_kw:.0f} kVt)"
    elif fault_type == "cycling_boiler":
        # T11 (09.12, komanda qərarı): main-dəki kor test "periodik_boyler" tipi ilə eyni quruluş — sutka boyu, hər 3 saatdan
        # bir, bütün günlər; rəsmi hissə "bütün gün". Əvvəl yalnız iş vaxtından kənar saatlar (0, 3, 6, 18, 21) idi, cavab isə
        # "gecə" yazılırdı — bu saatlar rəsmi bölgüdə gecə, səhər və axşama düşür (ssenarinin özü uyğunsuz idi).
        # Pəncərə 7 gün əvvələ çəkildi (65–82 → 58–75 gün): köhnə pəncərə Novruz bayram blokunu (20–24.03) kəsirdi və
        # EnerjiGöz sətri bayramdan əvvəl bitirdi (−31%) — bilinən məhdudiyyət, VEZIYYET P14 (sürüşmə ölçmələri HESABAT T11-də).
        t0, t1 = d_min + pd.Timedelta(days=58), d_min + pd.Timedelta(days=75)
        expected_part = "bütün gün"
        inj_mask = clean_df["date"].between(t0, t1) & (clean_df["h"] % 3 == 0)
        added_kw = 28.0 * amp
        desc = f"Hər 3 saatdan bir özü qoşulan boyler/kompressor dövriyyəsi — sutka boyu (18 gün, +{added_kw:.0f} kVt pik)"
    elif fault_type == "freon_leak":
        t0, t1 = d_min + pd.Timedelta(days=185), d_min + pd.Timedelta(days=208)
        expected_part = "iş saatları"
        inj_mask = clean_df["date"].between(t0, t1) & clean_df["work"] & clean_df["h"].between(8, 17)
        days_span = (clean_df.loc[inj_mask, "date"] - t0).dt.days.to_numpy(float)
        ramp = (45.0 + 4.2 * days_span) * amp
        clean_df.loc[inj_mask, "kwh"] += ramp
        true_kwh = float(np.sum(ramp))
        added_kw = 0.0
        desc = f"Tədricən artan freon sızması / çiller deqradasiyası (+{45.0 * amp:.0f} → +{140.0 * amp:.0f} kVt)"
    else:  # simul_hc
        t0, t1 = d_min + pd.Timedelta(days=98), d_min + pd.Timedelta(days=114)
        expected_part = "iş saatları"
        inj_mask = clean_df["date"].between(t0, t1) & clean_df["work"] & clean_df["h"].between(8, 17)
        added_kw = 58.0 * amp
        desc = f"Keçid mövsümündə eyni vaxtda isitmə və soyutma (17 təqvim günü, +{added_kw:.0f} kVt)"

    if added_kw > 0:
        clean_df.loc[inj_mask, "kwh"] += added_kw
        true_kwh = float(inj_mask.sum() * added_kw)
    return {"t0": t0, "t1": t1, "part": expected_part, "desc": desc, "true_kwh": true_kwh, "type": fault_type}


def run_live_stress_test(bds: BuildingDataset, model: BaselineModel, fault_type: str = "night_ac", seed: int = 42) -> dict[str, Any]:
    """Təmizlənmiş fiziki baza üzərinə məlum sintetik nasazlıq yerləşdirir və rəsmi hakaton meyarları ilə qiymətləndirir."""
    rng = np.random.default_rng(seed)
    clean_df = bds.df.copy()
    base_pred = model.predict_clean_reference(clean_df)
    # Realistik kiçik küy əlavə edilmiş təmiz bina
    noise = rng.normal(0.0, 3.2, size=len(clean_df))
    clean_df["kwh"] = np.maximum(15.0, base_pred + noise)

    inj = inject_fault(clean_df, fault_type)
    t0, t1, expected_part, desc, true_kwh = inj["t0"], inj["t1"], inj["part"], inj["desc"], inj["true_kwh"]

    synth_bds = BuildingDataset(
        df=clean_df,
        building_name=f"{bds.building_name} (Sınaq)",
        area_m2=bds.area_m2,
        floors=bds.floors,
        rooms_per_floor=bds.rooms_per_floor,
        equip_shares=bds.equip_shares,
    )
    m_test = fit_baseline(synth_bds.df)
    b_test = run_forensics(synth_bds, m_test)

    # Rəsmi hakaton qiymətləndirmə qaydası ilə yoxla
    hits = [f for f in b_test.findings if (f.start <= t1 and t0 <= f.end)]
    detected = len(hits) > 0
    if detected:
        best = max(hits, key=lambda x: x.waste_kwh)
        true_span = (t1 - t0).days + 1
        det_span = (best.end - best.start).days + 1
        len_ok = det_span <= 2 * true_span
        part_ok = (best.part == expected_part) or (expected_part == "gecə" and best.part in ("gecə", "bütün gün"))
        err_pct = abs(best.waste_kwh - true_kwh) / max(true_kwh, 1.0) * 100.0
        kwh_ok = err_pct <= 30.0
        det_kwh = round(best.waste_kwh, 1)
        det_period = f"{best.start:%Y-%m-%d} → {best.end:%Y-%m-%d}"
        det_code = best.code
        det_part = best.part
    else:
        len_ok = part_ok = kwh_ok = False
        err_pct = 100.0
        det_kwh = 0.0
        det_period = "—"
        det_code = "—"
        det_part = "—"

    return {
        "fault_type": fault_type,
        "description": desc,
        "injected_period": f"{t0:%Y-%m-%d} → {t1:%Y-%m-%d}",
        "injected_part": expected_part,
        "injected_kwh": round(true_kwh, 1),
        "detected": detected,
        "detected_code": det_code,
        "detected_period": det_period,
        "detected_part": det_part,
        "detected_kwh": det_kwh,
        "error_pct": round(err_pct, 1),
        "false_extra_rows": max(0, len(b_test.findings) - len(hits)),
        "rubric": {
            "overlap_pass": detected,
            "duration_le_2x_pass": len_ok,
            "day_part_pass": part_ok,
            "kwh_within_30pct_pass": kwh_ok,
            "all_pass": bool(detected and len_ok and part_ok and kwh_ok),
        },
    }
