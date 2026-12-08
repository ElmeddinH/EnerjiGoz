"""3D Bina Rəqəmsal Əkizi (12x55=660 otaq) və 6-Qrup Avadanlıq Saatlıq Yük Simulyatoru."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .baseline import BaselineModel
from .bina_qur import FLOOR_EQUIP_NODES, MARKER_NODES, YUK_BOLGUSU
from .forensics import ForensicsBundle
from .ingest import BuildingDataset, CANONICAL_EQUIP, EQUIP_LABELS

DISCLAIMER = "Simulyasiya: baş sayğac və illik alt-sayğac paylarına əsasən fiziki iş rejimi modeli (real otaq sayğacı deyil)."


def compute_floor_load(twin_data: dict[str, Any], floors: int) -> dict[str, Any]:
    """3D bina üçün: typical_profiles-in hər saatını mərtəbələrə və avadanlıq markerlərinə böl.

    Yeni əmsal yoxdur (bina_qur.YUK_BOLGUSU): paylanan yüklər mərtəbələr arasında bərabər
    (mərtəbə sahələri eynidir), ahu_vav N mərtəbə qurğusu + 1 mərkəzi AHU arasında bərabər,
    server_ac 1-ci mərtəbəyə, chiller_vrf dama, boiler_pumps zirzəmiyə. Cəm saxlanılır:
    mərtəbələr + markerlər = typical_profiles cəmi.
    """
    n = max(int(floors), 1)
    marker_of = {sys: node for node, (sys, _) in MARKER_NODES.items()}
    profiles_out: dict[str, Any] = {}
    for slug, prof in (twin_data.get("typical_profiles") or {}).items():
        series = {k: [float(x) for x in v["kw"]] for k, v in prof["series"].items()}
        hours = list(prof["hours"])
        per_floor = [{k: [0.0] * len(hours) for k in series} for _ in range(n)]
        markers = {node: [0.0] * len(hours) for node in MARKER_NODES}
        for sys_key, kw in series.items():
            for h, v in enumerate(kw):
                if sys_key in ("lighting_it", "heaters_plugs"):
                    for f in range(n):
                        per_floor[f][sys_key][h] = v / n
                elif sys_key == "ahu_vav":
                    share = v / (n + 1)
                    for f in range(n):
                        per_floor[f][sys_key][h] = share
                    markers["ahu_vav__dam"][h] = share
                elif sys_key == "server_ac":
                    per_floor[0][sys_key][h] = v
                elif sys_key in marker_of:
                    markers[marker_of[sys_key]][h] = v
        profiles_out[slug] = {
            "label": prof.get("label", slug),
            "floors": [
                {
                    "floor": f + 1,
                    "total_kw": [round(sum(per_floor[f][k][h] for k in series), 3) for h in range(len(hours))],
                    "systems": {k: [round(x, 3) for x in per_floor[f][k]] for k in series if any(per_floor[f][k])},
                }
                for f in range(n)
            ],
            "markers": [
                {"id": node, "system": MARKER_NODES[node][0], "location": MARKER_NODES[node][1], "kw": [round(x, 3) for x in kw]}
                for node, kw in markers.items()
            ],
            "total_kw": [round(sum(series[k][h] for k in series), 3) for h in range(len(hours))],
        }
        # 3D-dəki 6 avadanlıq node-unun hər birinə düşən yük (etiketlər üçün; rəqəm UI-da hesablanmır)
        zero = [0.0] * len(hours)
        node_kw = {
            **{node: markers[node] for node in MARKER_NODES},
            "ahu_vav__mertebeler": [sum(per_floor[f]["ahu_vav"][h] for f in range(n)) if "ahu_vav" in series else 0.0 for h in range(len(hours))],
            "lighting_it__qalxanlar": series.get("lighting_it", zero),
            "server_ac__mertebe_01": series.get("server_ac", zero),
        }
        profiles_out[slug]["equipment"] = [
            {"id": node, "system": sys, "location": loc, "kw": [round(x, 3) for x in node_kw[node]]}
            for node, (sys, loc) in {**MARKER_NODES, **FLOOR_EQUIP_NODES}.items()
        ]
        profiles_out[slug]["peak_floor_kw"] = max((max(fl["total_kw"]) for fl in profiles_out[slug]["floors"]), default=0.0)
    return {
        "disclaimer": DISCLAIMER + " Mərtəbə və avadanlıq bölgüsü fərziyyədir (bina.json → ferziyyeler).",
        "floors": n,
        "hours": list(range(24)),
        "rules": YUK_BOLGUSU,
        "profiles": profiles_out,
    }


def simulate_equipment_and_twin(bds: BuildingDataset, model: BaselineModel, bundle: ForensicsBundle) -> dict[str, Any]:
    """Alt-sayğac illik paylarına kalibrlənmiş 6 avadanlıq qrupu simulyasiyası və 3D mərtəbə-zona matrisi."""
    df = bundle.hourly.copy()
    wh_fit = model.regimes.get("WH")
    th = wh_fit.th if wh_fit else 9.0
    tc = wh_fit.tc if wh_fit else 22.5

    occ_norm = df["occ"] / max(float(df["occ"].quantile(0.98)), 1.0)
    is_wh = (df["work"]) & (df["h"].between(8, 17))
    cool_deg = np.maximum(0.0, df["temp"] - tc)
    heat_deg = np.maximum(0.0, th - df["temp"])

    # Fiziki şablon formaları (ilkin normallaşdırılmamış profillər)
    raw_shapes = {
        "server_ac": np.ones(len(df)) * (1.0 + 0.04 * np.maximum(0.0, df["temp"] - 20.0)),
        "lighting_it": 0.18 + 0.82 * occ_norm + 0.12 * is_wh.astype(float),
        "ahu_vav": 0.14 + 0.86 * is_wh.astype(float) * (0.65 + 0.35 * occ_norm),
        "chiller_vrf": (0.04 + 0.96 * is_wh.astype(float)) * (cool_deg + 0.15 * np.maximum(0.0, df["temp"] - 19.5)),
        "boiler_pumps": (0.22 + 0.78 * is_wh.astype(float)) * (heat_deg + 0.12 * np.maximum(0.0, 12.0 - df["temp"])),
        "heaters_plugs": 0.08 + 0.52 * occ_norm + 0.90 * is_wh.astype(float) * np.maximum(0.0, 9.5 - df["temp"]),
    }

    total_normal_kwh = float(df["base"].sum())
    sim_cols: dict[str, np.ndarray] = {}
    for key, _, _ in CANONICAL_EQUIP:
        target_share = float(bds.equip_shares.get(key, 0.1))
        shape = np.maximum(np.asarray(raw_shapes[key], dtype=float), 1e-6)
        scaled = shape * (total_normal_kwh * target_share / float(np.sum(shape)))
        sim_cols[key] = scaled

    sim_total = sum(sim_cols.values())
    # Normal baza ilə korrelyasiya R^2
    y_base = df["base"].to_numpy(float)
    tss = float(np.sum((y_base - np.mean(y_base)) ** 2)) + 1e-9
    rss = float(np.sum((y_base - sim_total) ** 2))
    r2_sim = max(0.0, min(0.99, 1.0 - rss / tss))

    sim_df = pd.DataFrame(sim_cols, index=df.index)
    sim_df["h"] = df["h"].values
    sim_df["work"] = df["work"].values
    sim_df["month"] = df["date"].dt.month.values

    # 3 tipik gün profili (Yay iş günü, Qış iş günü, Qeyri-iş günü)
    profiles: dict[str, dict[str, Any]] = {}
    slices = [
        ("summer_workday", "Yay iş günü (İyul)", (sim_df["work"]) & (sim_df["month"].isin([6, 7, 8]))),
        ("winter_workday", "Qış iş günü (Yanvar)", (sim_df["work"]) & (sim_df["month"].isin([1, 2, 12]))),
        ("non_workday", "Qeyri-iş günü (Həftəsonu)", ~sim_df["work"]),
    ]
    for slug, label, mask in slices:
        sub = sim_df[mask] if mask.any() else sim_df
        grp = sub.groupby("h")[[k for k, _, _ in CANONICAL_EQUIP]].mean().reindex(range(24)).fillna(0.0)
        profiles[slug] = {
            "label": label,
            "hours": list(range(24)),
            "series": {
                k: {"label": EQUIP_LABELS[k], "kw": [round(float(x), 2) for x in grp[k]]}
                for k, _, _ in CANONICAL_EQUIP
            },
        }

    # Avadanlıq üzrə tapıntı israfının aidiyyəti
    waste_by_sys = {k: 0.0 for k, _, _ in CANONICAL_EQUIP}
    for f in bundle.findings:
        if f.code == "SIMUL_HC":
            waste_by_sys["chiller_vrf"] += f.waste_kwh * 0.5
            waste_by_sys["boiler_pumps"] += f.waste_kwh * 0.5
        else:
            waste_by_sys[f.system] = waste_by_sys.get(f.system, 0.0) + f.waste_kwh

    ann_actual = float(df["kwh"].sum())
    equipment_table = []
    for k, lbl, _ in CANONICAL_EQUIP:
        sh = float(bds.equip_shares.get(k, 0.0))
        est_kwh = ann_actual * sh
        w_kwh = waste_by_sys.get(k, 0.0)
        equipment_table.append({
            "system_key": k,
            "label": lbl,
            "annual_kwh": round(est_kwh, 1),
            "share_pct": round(sh * 100.0, 1),
            "attributed_waste_kwh": round(w_kwh, 1),
            "waste_within_group_pct": round(w_kwh / max(est_kwh, 1.0) * 100.0, 1),
        })

    # 3D Bina Rəqəmsal Əkizi (Mərtəbələr x 4 fasad zonası: Şimal, Cənub, Şərq, Qərb / Mərkəz)
    floors = max(int(bds.floors), 1)
    rooms_pf = max(int(bds.rooms_per_floor), 1)
    total_rooms = floors * rooms_pf
    floor_area = bds.area_m2 / floors
    room_area = bds.area_m2 / total_rooms
    eui = ann_actual / max(bds.area_m2, 1.0)

    wings = [
        ("Şimal Fasad", 0, 0),
        ("Cənub Fasad", 1, 0),
        ("Şərq Qanad", 0, 1),
        ("Qərb & Server/Texniki", 1, 1),
    ]
    voxels = []
    # Hər zona üçün həm ümumi simulyasiya intensivliyi, həm də sistem üzrə vurğu yaradırıq
    max_sys_waste = max(max(waste_by_sys.values()), 1.0)
    for fl in range(1, floors + 1):
        top_exposure = 1.0 + 0.22 * (fl / floors)
        north_chill = 1.18 if fl >= floors - 3 else 1.0
        for w_idx, (w_name, gx, gy) in enumerate(wings):
            rooms_in_zone = int(round(rooms_pf / 4.0))
            if fl == 1 and w_idx == 3:
                dom_sys = "server_ac"
                base_w_m2 = (eui * 1.45) / 8.76
                anom_score = 12.0
            elif w_idx == 1:  # Cənub fasad — soyutma yükü yüksək
                dom_sys = "chiller_vrf"
                base_w_m2 = (eui * 1.12 * top_exposure) / 8.76
                anom_score = round(25.0 + 70.0 * (waste_by_sys["chiller_vrf"] / max_sys_waste) * (0.7 + 0.3 * fl / floors), 1)
            elif w_idx == 0:  # Şimal fasad — qızdırıcı və isitmə həssaslığı
                dom_sys = "heaters_plugs" if waste_by_sys["heaters_plugs"] >= waste_by_sys["boiler_pumps"] else "boiler_pumps"
                base_w_m2 = (eui * 0.98 * north_chill) / 8.76
                h_w = waste_by_sys["heaters_plugs"] + waste_by_sys["boiler_pumps"]
                anom_score = round(18.0 + 65.0 * min(1.0, h_w / max_sys_waste) * (0.65 + 0.35 * fl / floors), 1)
            else:
                dom_sys = "ahu_vav"
                base_w_m2 = (eui * 0.92) / 8.76
                anom_score = round(15.0 + 55.0 * min(1.0, (waste_by_sys["ahu_vav"] + waste_by_sys["lighting_it"]) / max_sys_waste), 1)

            voxels.append({
                "floor": fl,
                "wing": w_name,
                "x": gx,
                "y": gy,
                "z": fl,
                "rooms": rooms_in_zone,
                "dominant_system": dom_sys,
                "dominant_label": EQUIP_LABELS[dom_sys],
                "sim_power_w_m2": round(base_w_m2, 1),
                "anomaly_index": min(100.0, max(5.0, anom_score)),
            })

    return {
        "disclaimer": DISCLAIMER,
        "building_meta": {
            "building_name": bds.building_name,
            "area_m2": round(bds.area_m2, 1),
            "floors": floors,
            "rooms_per_floor": rooms_pf,
            "total_rooms": total_rooms,
            "floor_area_m2": round(floor_area, 1),
            "room_area_m2": round(room_area, 1),
            "eui_kwh_m2_yr": round(eui, 2),
            "equip_source": bds.equip_source,
            "calibration_r2": round(r2_sim, 3),
        },
        "equipment_table": equipment_table,
        "typical_profiles": profiles,
        "voxels": voxels,
    }
