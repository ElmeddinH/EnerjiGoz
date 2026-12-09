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


def simulate_columns(bds: BuildingDataset, model: BaselineModel, df: pd.DataFrame, return_info: bool = False) -> Any:
    """6 avadanlıq qrupunun saatlıq GÖZLƏNİLƏN yükü (kVt): fiziki şablon forması × alt-sayğac illik payı,
    sonra HƏR SAAT yenidən miqyaslanır ki, Σ sistemlər = həmin saatın baza modeli (normal yük) — T13-0 P0.

    Yeni sabit/əmsal yoxdur: saat əmsalı = baza(saat) ÷ Σ şablon(saat). T14-5: sonra IPF (rake_columns) illik
    payları alt-sayğac paylarına (≤ 0.5 faiz bəndi) yaxınlaşdırır, saatlar baza modelinə bərabər qalır;
    qalan fərq "illik pay uyğunluğu" kimi göstərilir (share_fit).
    İsraf ayrıca qatdır (tapıntılardan): Σ sim + israf ≈ faktiki. Bu, twin-in "sim" sütunlarıdır; replay da bunu işlədir.
    """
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
        sim_cols[key] = shape * (total_normal_kwh * target_share / float(np.sum(shape)))
    # Saatlıq uzlaşma: Σ sistemlər = baza modeli (mənfi proqnoz 0 sayılır)
    base_h = np.maximum(df["base"].to_numpy(float), 0.0)
    tot_h = sum(sim_cols.values())
    k = np.divide(base_h, tot_h, out=np.zeros_like(base_h), where=tot_h > 0)
    cols = {key: v * k for key, v in sim_cols.items()}
    # T14-5: IPF/raking — növbə ilə sistemlər → illik alt-sayğac payı, saatlar → baza modeli (son addım saatlardır)
    cols, info = rake_columns(cols, base_h, {key: float(bds.equip_shares.get(key, 0.1)) for key in cols})
    if return_info:
        return cols, info
    return cols


IPF_MAX_ITER = 50
IPF_SHARE_TOL_PP = 0.5   # hər sistemin illik payı alt-sayğac payından ≤ 0.5 faiz bəndi
IPF_HOUR_TOL = 0.005     # hər saat |Σ sim − baza| ≤ 0.5%


def rake_columns(cols: dict[str, np.ndarray], base_h: np.ndarray, shares: dict[str, float]) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """IPF (iterative proportional fitting): sistem sütunları illik paya, sonra saat sətirləri baza modelinə.

    Yeni sabit yoxdur — hədəflər alt-sayğac payları və baza modelidir. Yığılmasa (≤ IPF_MAX_ITER) son vəziyyət
    qaytarılır, `converged=False` (saatlar həmişə dəqiqdir, pay sapması share_fit-də görünür).
    """
    keys = list(cols)
    S = np.vstack([cols[k] for k in keys]).T.astype(float)
    sh = np.array([max(shares.get(k, 0.0), 0.0) for k in keys])
    sh_pct = sh / sh.sum() * 100.0 if sh.sum() > 0 else np.zeros_like(sh)
    target = sh_pct / 100.0 * float(base_h.sum())
    ok = base_h > 0

    def errors(M: np.ndarray) -> tuple[float, float]:
        col = M.sum(0)
        pp = float(np.abs(col / max(float(col.sum()), 1e-9) * 100.0 - sh_pct).max())
        r = M.sum(1)
        he = float((np.abs(r[ok] - base_h[ok]) / base_h[ok]).max()) if ok.any() else 0.0
        return pp, he

    pp0, _ = errors(S)
    it, pp, he = 0, pp0, 0.0
    while it < IPF_MAX_ITER and pp > IPF_SHARE_TOL_PP:
        it += 1
        col = S.sum(0)
        S *= np.divide(target, col, out=np.ones_like(target), where=col > 0)
        r = S.sum(1)
        S *= np.divide(base_h, r, out=np.zeros_like(base_h), where=r > 0)[:, None]
        pp, he = errors(S)
    pp, he = errors(S)
    info = {"method": "IPF: sistemlər → illik alt-sayğac payı, saatlar → baza modeli", "iterations": it,
            "share_max_pp_before": round(pp0, 2), "share_max_pp": round(pp, 3), "hour_max_err_pct": round(he * 100.0, 4),
            "converged": bool(pp <= IPF_SHARE_TOL_PP and he <= IPF_HOUR_TOL),
            "limits": {"share_pp": IPF_SHARE_TOL_PP, "hour_pct": IPF_HOUR_TOL * 100.0, "max_iter": IPF_MAX_ITER}}
    return {k: S[:, i].copy() for i, k in enumerate(keys)}, info


def share_fit(bds: BuildingDataset, sim_cols: dict[str, np.ndarray]) -> list[dict[str, Any]]:
    """İllik pay uyğunluğu: simulyasiyanın illik payı vs alt-sayğac payı (faiz bəndi və nisbi %)."""
    tot = float(sum(float(v.sum()) for v in sim_cols.values())) or 1.0
    out = []
    for key, lbl, _ in CANONICAL_EQUIP:
        sub_sh = float(bds.equip_shares.get(key, 0.0)) * 100.0
        sim_sh = float(sim_cols[key].sum()) / tot * 100.0
        out.append({"system": key, "label": lbl, "submeter_share_pct": round(sub_sh, 2), "sim_share_pct": round(sim_sh, 2),
                    "diff_pp": round(sim_sh - sub_sh, 2), "diff_rel_pct": round(100.0 * (sim_sh - sub_sh) / sub_sh, 1) if sub_sh > 0 else None,
                    "prov": {"submeter_share_pct": ["pay"], "sim_share_pct": ["model", "pay"], "diff_pp": ["model", "pay"], "diff_rel_pct": ["model", "pay"]}})
    return out


# ---------------------------------------------------------------------------
# T13: şəffaflıq qatı — israf tapıntılardan, bölgü compute_floor_load qaydaları ilə, hər dəyərin mənşəyi
# ---------------------------------------------------------------------------
PROVENANCE = {
    "olculub": {"label": "ölçülüb", "text": "baş sayğac (faktiki); israf = faktiki − baza modeli"},
    "model": {"label": "model", "text": "baza modeli (temperatur, iş günü, saat) — gözlənilən istehlak"},
    "pay": {"label": "pay", "text": "illik alt-sayğac payı — avadanlıq qrupunun ildəki faizi"},
    "ferziyye": {"label": "fərziyyə", "text": "bölgü fərziyyəsi: mərtəbə/avadanlıq yeri, səbəb → sistem (bina.json, səbəb kataloqu)"},
    "norma": {"label": "norma", "text": "komanda faylı (data/norma/), mənbə ilə"},
    "giris": {"label": "giriş", "text": "bina məlumatı (sahə, mərtəbə, otaq) — yükləmə zamanı daxil edilib"},
}
# SIMUL_HC: isitmə və soyutma eyni anda — israf iki sistemə yarı-yarı (fərziyyə)
FINDING_SYSTEM_SPLIT = {"SIMUL_HC": {"chiller_vrf": 0.5, "boiler_pumps": 0.5}}
# 3D-də mərtəbələrdəki avadanlıq node-ları mərtəbələrlə üst-üstə düşür (cəmə ikinci dəfə girmir)
GROUP_NODES = {
    "ahu_vav__mertebeler": ("ahu_vav", "floors"),
    "lighting_it__qalxanlar": ("lighting_it", "floors"),
    "server_ac__mertebe_01": ("server_ac", "floors"),
}


def floor_node(f: int) -> str:
    return f"mertebe_{f:02d}"


def node_shares(sys_key: str, floors: int) -> list[tuple[str, float]]:
    """Sistemin yükünün node-lara payı — compute_floor_load ilə EYNİ qaydalar (bina_qur.YUK_BOLGUSU). Paylar cəmi = 1."""
    n = max(int(floors), 1)
    if sys_key in ("lighting_it", "heaters_plugs"):
        return [(floor_node(f), 1.0 / n) for f in range(1, n + 1)]
    if sys_key == "ahu_vav":
        return [(floor_node(f), 1.0 / (n + 1)) for f in range(1, n + 1)] + [("ahu_vav__dam", 1.0 / (n + 1))]
    if sys_key == "server_ac":
        return [(floor_node(1), 1.0)]
    marker_of = {sys: node for node, (sys, _) in MARKER_NODES.items()}
    if sys_key in marker_of:
        return [(marker_of[sys_key], 1.0)]
    return []


def finding_system_shares(f: Any) -> dict[str, float]:
    return dict(FINDING_SYSTEM_SPLIT.get(f.code) or {f.system: 1.0})


def finding_mask(hourly: pd.DataFrame, f: Any) -> np.ndarray:
    """Tapıntının saatları: dövr (start–end) ∩ saatlar (hours_list) ∩ gün tipi (wd_in / nw_in)."""
    in_period = hourly["date"].between(pd.Timestamp(f.start).normalize(), pd.Timestamp(f.end).normalize())
    in_hours = hourly["h"].isin(list(f.hours_list or range(24)))
    in_type = (hourly["work"] & bool(f.wd_in)) | ((~hourly["work"]) & bool(f.nw_in))
    m = (in_period & in_hours & in_type).to_numpy()
    if not m.any():  # qoruyucu: gün tipi/saat uyğun gəlmirsə — yalnız dövr
        m = in_period.to_numpy()
    return m


def finding_waste_series(hourly: pd.DataFrame, f: Any) -> np.ndarray:
    """Tapıntının kVt·s-i saatlara: ölçülmüş artığa (faktiki − model, ≥0) mütənasib; artıq yoxdursa bərabər.

    Cəm dəqiq olaraq f.waste_kwh-dir (orta = mean_excess_kw-a yaxın) — yeni rəqəm yaranmır, yalnız zamanda paylanır.
    """
    m = finding_mask(hourly, f)
    w = np.where(m, np.clip(hourly["res"].to_numpy(float), 0.0, None), 0.0)
    if w.sum() <= 0:
        w = m.astype(float)
    return float(f.waste_kwh) * w / w.sum()


def build_series(bds: BuildingDataset, model: BaselineModel, bundle: ForensicsBundle) -> dict[str, Any]:
    """Saatlıq sıralar (keşlənə bilər): gözlənilən sistem yükü (sim), tapıntı israfı, sistem üzrə israf."""
    hourly = bundle.hourly
    sim = simulate_columns(bds, model, hourly)
    per_finding = []
    waste_sys = {k: np.zeros(len(hourly)) for k, _, _ in CANONICAL_EQUIP}
    for f in bundle.findings:
        s = finding_waste_series(hourly, f)
        shares = finding_system_shares(f)
        for sys_key, sh in shares.items():
            waste_sys.setdefault(sys_key, np.zeros(len(hourly)))
            waste_sys[sys_key] = waste_sys[sys_key] + s * sh
        per_finding.append({"f": f, "series": s, "shares": shares})
    return {"hourly": hourly, "sim": sim, "waste_sys": waste_sys, "per_finding": per_finding}


def _sum_node(arrays: dict[str, np.ndarray], node: str, floors: int) -> float:
    return float(sum(float(arr.sum()) * sh for sys_key, arr in arrays.items() for nd, sh in node_shares(sys_key, floors) if nd == node))


def build_waste_map(series: dict[str, Any], floors: int, norms: dict[str, Any] | None = None) -> dict[str, Any]:
    """3D-dəki hər mərtəbə/avadanlıq üçün: gözlənilən kVt·s, israf kVt·s, indeks %, tapıntı töhfələri və mənşə zənciri."""
    n = max(int(floors), 1)
    sim, waste_sys, per_finding = series["sim"], series["waste_sys"], series["per_finding"]
    exp_sys = {k: float(v.sum()) for k, v in sim.items()}
    node_ids = [floor_node(f) for f in range(1, n + 1)] + list(MARKER_NODES)

    def contributions(node: str, group: str | None = None) -> list[dict[str, Any]]:
        out = []
        for pf in per_finding:
            f, total = pf["f"], float(pf["series"].sum())
            for sys_key, sys_sh in pf["shares"].items():
                if group is not None:
                    if sys_key != group:
                        continue
                    node_sh = sum(sh for nd, sh in node_shares(sys_key, n) if nd.startswith("mertebe_"))
                else:
                    node_sh = sum(sh for nd, sh in node_shares(sys_key, n) if nd == node)
                if node_sh <= 0:
                    continue
                out.append({
                    "no": f.no, "code": f.code, "system": sys_key,
                    "finding_kwh": round(total, 1), "system_share": round(sys_sh, 4), "node_share": round(node_sh, 6),
                    "kwh": round(total * sys_sh * node_sh, 2),
                    "prov": {"finding_kwh": ["olculub"], "system_share": ["ferziyye"], "node_share": ["ferziyye"], "kwh": ["olculub", "ferziyye"]},
                })
        return out

    def expected_parts(node: str, group: str | None = None) -> list[dict[str, Any]]:
        out = []
        for sys_key, kwh in exp_sys.items():
            if group is not None:
                if sys_key != group:
                    continue
                sh = sum(s for nd, s in node_shares(sys_key, n) if nd.startswith("mertebe_"))
            else:
                sh = sum(s for nd, s in node_shares(sys_key, n) if nd == node)
            if sh > 0:
                out.append({"system": sys_key, "system_kwh": round(kwh, 1), "node_share": round(sh, 6), "kwh": round(kwh * sh, 1),
                            "prov": {"system_kwh": ["model", "pay"], "node_share": ["ferziyye"], "kwh": ["model", "pay", "ferziyye"]}})
        return out

    def node_obj(node: str, kind: str, in_sum: bool, group: str | None = None) -> dict[str, Any]:
        contrib = contributions(node, group)
        exp_p = expected_parts(node, group)
        w = sum(c["kwh"] for c in contrib)
        e = sum(p["kwh"] for p in exp_p)
        obj: dict[str, Any] = {
            "id": node, "kind": kind, "in_sum": in_sum,
            "expected_kwh": round(e, 1), "waste_kwh": round(w, 1),
            "index_pct": round(100.0 * w / e, 2) if e > 0 else 0.0,
            "contributions": contrib, "expected_parts": exp_p,
            "prov": {"expected_kwh": ["model", "pay", "ferziyye"], "waste_kwh": ["olculub", "ferziyye"], "index_pct": ["olculub", "model", "pay", "ferziyye"]},
        }
        if kind == "floor":
            obj["floor"] = int(node.split("_")[1])
        else:
            sys_key, loc = (MARKER_NODES.get(node) or FLOOR_EQUIP_NODES.get(node))
            obj["system"], obj["location"] = sys_key, loc
        return obj

    nodes = [node_obj(nd, "floor" if nd.startswith("mertebe_") else "equipment", True) for nd in node_ids]
    nodes += [node_obj(nd, "equipment", False, group=sys_key) for nd, (sys_key, _) in GROUP_NODES.items()]

    total_findings = float(sum(float(pf["f"].waste_kwh) for pf in per_finding))
    total_nodes = float(sum(_sum_node(waste_sys, nd, n) for nd in node_ids))
    systems = []
    for k, lbl, _ in CANONICAL_EQUIP:
        row: dict[str, Any] = {
            "system": k, "label": lbl,
            "expected_kwh": round(exp_sys.get(k, 0.0), 1), "waste_kwh": round(float(waste_sys.get(k, np.zeros(1)).sum()), 1),
            "peak_expected_kw": round(float(sim[k].max()), 2) if k in sim else 0.0,
            "nodes": [nd for nd, _ in node_shares(k, n)],
            "prov": {"expected_kwh": ["model", "pay"], "waste_kwh": ["olculub", "ferziyye"], "peak_expected_kw": ["model", "pay"]},
        }
        row["index_pct"] = round(100.0 * row["waste_kwh"] / row["expected_kwh"], 2) if row["expected_kwh"] > 0 else 0.0
        row["prov"]["index_pct"] = ["olculub", "model", "pay", "ferziyye"]
        if norms:
            row["norms"] = norms.get(k, [])
        systems.append(row)
    return {
        "method": ("İsraf yalnız tapıntılardan gəlir: hər tapıntının kVt·s-i (faktiki − baza modeli) öz saatlarına ölçülmüş artığa "
                   "mütənasib paylanır, sistemə (səbəb kataloqu; SIMUL_HC 50/50 soyutma/isitmə), oradan mərtəbə/avadanlığa "
                   "3D yük bölgüsü qaydaları ilə. İndeks = israf ÷ gözlənilən (baza modeli × alt-sayğac payı), %. Tapıntı yoxdursa 0."),
        "rules": YUK_BOLGUSU,
        "provenance": PROVENANCE,
        "room_level": "Otaq səviyyəsi göstərilmir — bunun üçün otaq/zona sensorları lazımdır.",
        "total_findings_kwh": round(total_findings, 1),
        "total_nodes_kwh": round(total_nodes, 1),
        "nodes": nodes,
        "systems": systems,
    }


MODEL_BIAS_WARN_PCT = 5.0  # T14-1: |meyl| > 5% → UI-da kəhrəba nişan (yalnız göstərilir, model dəyişmir)


def simulate_equipment_and_twin(bds: BuildingDataset, model: BaselineModel, bundle: ForensicsBundle,
                                series: dict[str, Any] | None = None, norms: dict[str, Any] | None = None) -> dict[str, Any]:
    """Alt-sayğac illik paylarına kalibrlənmiş 6 avadanlıq qrupu simulyasiyası və 3D mərtəbə-zona matrisi."""
    df = bundle.hourly.copy()
    sim_cols, rake_info = simulate_columns(bds, model, df, return_info=True)

    # T13-0: R² artıq mənasızdır (saatlıq uzlaşmaya görə Σ sim = baza) → illik pay uyğunluğu
    fit_rows = share_fit(bds, sim_cols)

    sim_df = pd.DataFrame(sim_cols, index=df.index)
    sim_df["h"] = df["h"].values
    sim_df["work"] = df["work"].values
    sim_df["month"] = df["date"].dt.month.values

    # 3 tipik gün profili (Yay iş günü, Qış iş günü, Qeyri-iş günü)
    profiles: dict[str, dict[str, Any]] = {}
    slices = [
        ("summer_workday", "Yay iş günü (iyun–avqust)", (sim_df["work"]) & (sim_df["month"].isin([6, 7, 8]))),
        ("winter_workday", "Qış iş günü (dekabr–fevral)", (sim_df["work"]) & (sim_df["month"].isin([1, 2, 12]))),
        ("non_workday", "Qeyri-iş günü (həftəsonu və bayram)", ~sim_df["work"]),
    ]
    for slug, label, mask in slices:
        sub = sim_df[mask] if mask.any() else sim_df
        grp = sub.groupby("h")[[k for k, _, _ in CANONICAL_EQUIP]].mean().reindex(range(24)).fillna(0.0)
        # T14-1 (P15): model meyli — baza modeli ortası ÷ sayğac ortası − 1, eyni gün tipi və saat üzrə
        dsub = df[mask.values] if mask.any() else df
        meter_h = dsub.groupby("h")["kwh"].mean().reindex(range(24))
        base_h = dsub.groupby("h")["base"].mean().reindex(range(24))
        bias = (base_h / meter_h - 1.0) * 100.0
        profiles[slug] = {
            "label": label,
            "hours": list(range(24)),
            "series": {
                k: {"label": EQUIP_LABELS[k], "kw": [round(float(x), 2) for x in grp[k]]}
                for k, _, _ in CANONICAL_EQUIP
            },
            "prov": {"kw": ["model", "pay"]},
            "model_bias": {
                "meter_kw": [None if pd.isna(x) else round(float(x), 2) for x in meter_h],
                "base_kw": [None if pd.isna(x) else round(float(x), 2) for x in base_h],
                "bias_pct": [None if (pd.isna(x) or not np.isfinite(x)) else round(float(x), 2) for x in bias],
                "warn_abs_pct": MODEL_BIAS_WARN_PCT,
                "text": "baza modeli ortası ÷ sayğac ortası − 1 (eyni gün tipi və saat)",
                "prov": ["model", "olculub"],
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
            "prov": {"annual_kwh": ["olculub", "pay"], "share_pct": ["pay"], "attributed_waste_kwh": ["olculub", "ferziyye"],
                     "waste_within_group_pct": ["olculub", "pay", "ferziyye"]},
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
    # T13-1: anomaliya indeksi artıq sabitlərlə qurulmur — tapıntıların israfı, 3D bölgü qaydaları ilə (build_waste_map)
    if series is None:
        series = build_series(bds, model, bundle)
    waste_map = build_waste_map(series, floors, norms)
    floor_index = {nd["floor"]: nd["index_pct"] for nd in waste_map["nodes"] if nd["kind"] == "floor"}
    voxels = []
    for fl in range(1, floors + 1):
        top_exposure = 1.0 + 0.22 * (fl / floors)
        north_chill = 1.18 if fl >= floors - 3 else 1.0
        for w_idx, (w_name, gx, gy) in enumerate(wings):
            rooms_in_zone = int(round(rooms_pf / 4.0))
            if fl == 1 and w_idx == 3:
                dom_sys = "server_ac"
                base_w_m2 = (eui * 1.45) / 8.76
            elif w_idx == 1:  # Cənub fasad — soyutma yükü yüksək
                dom_sys = "chiller_vrf"
                base_w_m2 = (eui * 1.12 * top_exposure) / 8.76
            elif w_idx == 0:  # Şimal fasad — qızdırıcı və isitmə həssaslığı
                dom_sys = "heaters_plugs" if waste_by_sys["heaters_plugs"] >= waste_by_sys["boiler_pumps"] else "boiler_pumps"
                base_w_m2 = (eui * 0.98 * north_chill) / 8.76
            else:
                dom_sys = "ahu_vav"
                base_w_m2 = (eui * 0.92) / 8.76
            anom_score = float(floor_index.get(fl, 0.0))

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
                "anomaly_index": round(anom_score, 2),
                "index_basis": "mərtəbə: israf ÷ gözlənilən (%); qanadlar üzrə bölgü üçün məlumat yoxdur — mərtəbənin bütün qanadları eynidir",
                "prov": {"rooms": ["ferziyye"], "dominant_system": ["ferziyye"], "sim_power_w_m2": ["olculub", "ferziyye"],
                         "anomaly_index": ["olculub", "model", "pay", "ferziyye"]},
            })

    return {
        "disclaimer": DISCLAIMER,
        "provenance": PROVENANCE,
        "waste_map": waste_map,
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
            "share_fit": fit_rows,
            "share_fit_max_abs_pp": round(max(abs(r["diff_pp"]) for r in fit_rows), 2),
            "share_rake": rake_info,
            "prov": {"building_name": ["giris"], "area_m2": ["giris"], "floors": ["giris"], "rooms_per_floor": ["giris"],
                     "total_rooms": ["giris"], "floor_area_m2": ["giris", "ferziyye"], "room_area_m2": ["giris", "ferziyye"],
                     "eui_kwh_m2_yr": ["olculub", "giris"], "equip_source": ["pay"], "share_fit_max_abs_pp": ["model", "pay"]},
        },
        "equipment_table": equipment_table,
        "typical_profiles": profiles,
        "voxels": voxels,
    }


# ---------------------------------------------------------------------------
# T13-2: "Canlı təkrar" — 2025 sayğac datasını saat-saat təkrar oynadan simulyasiya
# ---------------------------------------------------------------------------
REPLAY_MAX_DAYS = 31
# Hadisə lentində sistemin 3D-dəki yeri (heaters_plugs bütün mərtəbələrə paylanıb — ayrıca node yoxdur)
SYSTEM_NODE = {"chiller_vrf": "chiller_vrf__dam", "boiler_pumps": "boiler_pumps__zirzemi", "ahu_vav": "ahu_vav__mertebeler",
               "lighting_it": "lighting_it__qalxanlar", "server_ac": "server_ac__mertebe_01", "heaters_plugs": None}


def _r(a: np.ndarray, nd: int = 2) -> list[float]:
    return [round(float(x), nd) for x in a]


def replay(series: dict[str, Any], floors: int, start: str | None, days: int) -> dict[str, Any]:
    """Pəncərə [start, start+days) üçün saatlıq: faktiki, model, israf (ümumi/sistem), mərtəbə və avadanlıq yükü, aktiv tapıntılar.

    Mərtəbə/avadanlıq yükü = gözlənilən (sim) + israf, hər ikisi node_shares (compute_floor_load qaydaları) ilə.
    ValueError — yanlış tarix və ya days ∉ [1, 31].
    """
    days = int(days)
    if days < 1 or days > REPLAY_MAX_DAYS:
        raise ValueError(f"days 1–{REPLAY_MAX_DAYS} aralığında olmalıdır (verilib: {days})")
    hourly = series["hourly"]
    n = max(int(floors), 1)
    if start:
        try:
            t0 = pd.Timestamp(start).normalize()
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"start tarixi oxunmadı: {start} (YYYY-MM-DD)") from exc
    else:
        t0 = pd.Timestamp(hourly["date"].min()).normalize()
    t1 = t0 + pd.Timedelta(days=days)
    m = ((hourly["ts"] >= t0) & (hourly["ts"] < t1)).to_numpy()
    if not m.any():
        raise ValueError(f"Bu pəncərədə data yoxdur: {t0:%Y-%m-%d} (+{days} gün)")
    idx = np.flatnonzero(m)
    hw = hourly.iloc[idx]
    sim = {k: v[idx] for k, v in series["sim"].items()}
    wsys = {k: v[idx] for k, v in series["waste_sys"].items()}

    node_ids = [floor_node(f) for f in range(1, n + 1)] + list(MARKER_NODES)
    exp_node = {nd: np.zeros(len(idx)) for nd in node_ids}
    waste_node = {nd: np.zeros(len(idx)) for nd in node_ids}
    for sys_key in set(sim) | set(wsys):
        for nd, sh in node_shares(sys_key, n):
            if sys_key in sim:
                exp_node[nd] += sim[sys_key] * sh
            if sys_key in wsys:
                waste_node[nd] += wsys[sys_key] * sh
    group = {}
    for gid, (sys_key, _) in GROUP_NODES.items():
        fsh = sum(sh for nd, sh in node_shares(sys_key, n) if nd.startswith("mertebe_"))
        group[gid] = (sim.get(sys_key, np.zeros(len(idx))) * fsh, wsys.get(sys_key, np.zeros(len(idx))) * fsh)

    active: list[list[int]] = [[] for _ in idx]
    events: list[dict[str, Any]] = []
    findings = []
    for pf in series["per_finding"]:
        f = pf["f"]
        s = pf["series"][idx]
        on = np.flatnonzero(s > 0)
        if not len(on):
            continue
        for i in on:
            active[i].append(f.no)
        findings.append({"no": f.no, "code": f.code, "systems": list(pf["shares"]), "start": f"{f.start:%Y-%m-%d}", "end": f"{f.end:%Y-%m-%d}"})
        main_sys = max(pf["shares"], key=pf["shares"].get)
        exp_main = sim.get(main_sys, np.zeros(len(idx)))

        def pct_at(i: int) -> float | None:
            e = float(exp_main[i])
            return round(100.0 * float(s[i]) * pf["shares"][main_sys] / e, 1) if e > 0.5 else None

        days_on = pd.Series(on).groupby(hw["date"].to_numpy()[on]).agg(list)
        # T14-4: "başladı"/"son gün" yalnız tapıntının start/end tarixi pəncərənin içindədirsə; əks halda pəncərədə ilk/son görünmə
        starts_in = t0 <= pd.Timestamp(f.start).normalize() < t1
        ends_in = t0 <= pd.Timestamp(f.end).normalize() < t1
        for k, (d, hrs) in enumerate(days_on.items()):
            # gündə bir hadisə: israfın ən böyük olduğu saat
            i_max = max(hrs, key=lambda i: float(s[i]))
            if k == 0:
                kind = "start" if starts_in else "first_seen"
            elif k == len(days_on) - 1:
                kind = "end" if ends_in else "last_seen"
            else:
                kind = "peak"
            i_ev = hrs[0] if kind in ("start", "first_seen") else (hrs[-1] if kind in ("end", "last_seen") else i_max)
            events.append({"i": int(i_ev), "no": f.no, "code": f.code, "system": main_sys, "node": SYSTEM_NODE.get(main_sys),
                           "kind": kind, "waste_kw": round(float(s[i_ev]), 1), "pct_vs_expected": pct_at(int(i_ev)),
                           "prov": {"waste_kw": ["olculub", "ferziyye"], "pct_vs_expected": ["olculub", "model", "pay", "ferziyye"]}})
    events.sort(key=lambda e: (e["i"], e["no"]))

    floor_tot = np.array([exp_node[floor_node(f)] + waste_node[floor_node(f)] for f in range(1, n + 1)])
    eq_ids = list(MARKER_NODES) + list(GROUP_NODES)
    eq_tot = {nd: (exp_node[nd] + waste_node[nd]) if nd in exp_node else (group[nd][0] + group[nd][1]) for nd in eq_ids}
    return {
        "start": f"{t0:%Y-%m-%d}", "days": days, "hours": int(len(idx)),
        "t": [f"{ts:%Y-%m-%d %H}" for ts in hw["ts"]],
        "actual_kw": _r(hw["kwh"].to_numpy(float)),
        "model_kw": _r(hw["base"].to_numpy(float)),
        "excess_kw": _r(hw["res"].to_numpy(float)),
        "waste_kw": _r(sum(wsys.values())),
        "waste_by_system": {k: _r(v) for k, v in wsys.items() if v.any()},
        "floors": [{"floor": f, "id": floor_node(f), "kw": _r(floor_tot[f - 1]), "waste_kw": _r(waste_node[floor_node(f)])} for f in range(1, n + 1)],
        "equipment": [{"id": nd, "system": (MARKER_NODES.get(nd) or FLOOR_EQUIP_NODES.get(nd))[0],
                       "location": (MARKER_NODES.get(nd) or FLOOR_EQUIP_NODES.get(nd))[1], "in_sum": nd in MARKER_NODES,
                       "kw": _r(eq_tot[nd]), "waste_kw": _r(waste_node[nd] if nd in waste_node else group[nd][1])} for nd in eq_ids],
        "floor_peak_kw": round(float(floor_tot.max()), 2) if floor_tot.size else 0.0,
        "active": active,
        "findings": findings,
        "events": events,
        "prov": {"actual_kw": ["olculub"], "model_kw": ["model"], "excess_kw": ["olculub", "model"], "waste_kw": ["olculub", "ferziyye"],
                 "waste_by_system": ["olculub", "ferziyye"], "floors.kw": ["model", "pay", "olculub", "ferziyye"],
                 "equipment.kw": ["model", "pay", "olculub", "ferziyye"], "events": ["olculub", "model", "pay", "ferziyye"]},
        "banner": ("SİMULYASİYA — 2025 sayğac datasını saat-saat təkrar oynadır. Mərtəbə/avadanlıq bölgüsü fərziyyədir; "
                   "real vaxtda otaq səviyyəsi üçün sensorlar lazımdır."),
    }


# ---------------------------------------------------------------------------
# T13-5: what-if (yalnız model proqnozu — yeni fit yox) və ASHRAE G14 kartı
# ---------------------------------------------------------------------------
WHATIF_STEPS = (-2.0, -1.0, 1.0, 2.0)  # UI ssenari addımları, °C (ferziyye.json diapazonu varsa onun min/max-ı əlavə olunur)
G14_HOURLY = {"cvrmse_pct_max": 30.0, "nmbe_pct_abs_max": 10.0}  # baseline.py-dəki ashrae_pass meyarı ilə eyni


def whatif(model: BaselineModel, hourly: pd.DataFrame, tariff_azn: float, ranges: dict[str, Any] | None = None) -> dict[str, Any]:
    """Setpoint dəyişikliyi → baza modelinin illik proqnozu nə qədər dəyişir (ΔkVt·s).

    Fərziyyə: binanın balans nöqtəsi setpoint ilə 1:1 sürüşür (soyutma +1 °C → Tc +1 °C; isitmə −1 °C → Th −1 °C).
    Əmsallar (β) eyni qalır — yeni fit yoxdur. Nəticə model proqnozudur, ölçülməyib.
    """
    import dataclasses

    base = float(np.sum(model.predict(hourly)))

    def total(dtc: float = 0.0, dth: float = 0.0) -> float:
        regs = {k: dataclasses.replace(r, tc=r.tc + dtc, th=r.th + dth) for k, r in model.regimes.items()}
        return float(np.sum(dataclasses.replace(model, regimes=regs).predict(hourly)))

    ranges = ranges or {}
    out = []
    for key, label, kw in (("soyutma_setpoint_c", "Soyutma setpointi", "dtc"), ("isitme_setpoint_c", "İsitmə setpointi", "dth")):
        steps = set(WHATIF_STEPS)
        rg = ranges.get(key)
        if rg:
            steps |= {float(rg["min"]), float(rg["max"])}
        for d in sorted(s for s in steps if s != 0):
            new = total(**{kw: d})
            out.append({"parametr": key, "label": label, "delta_c": d, "from_team_file": bool(rg and d in (rg["min"], rg["max"])),
                        "delta_kwh": round(new - base, 0), "delta_azn": round((new - base) * tariff_azn, 0),
                        "delta_pct": round(100.0 * (new - base) / base, 2) if base else 0.0,
                        "prov": {"delta_kwh": ["model", "ferziyye"], "delta_azn": ["model", "ferziyye"], "delta_pct": ["model", "ferziyye"]}})
    return {
        "base_kwh": round(base, 0),
        "rows": out,
        "note": "Model proqnozu, ölçülməyib. Fərziyyə: balans nöqtəsi setpoint ilə 1:1 sürüşür; əmsallar dəyişmir (yeni fit yoxdur).",
        "schedule_note": "İş qrafiki (±saat) üçün proqnoz verilmir: baza modelində iş saatları rejim sərhədidir, onu sürüşdürmək yeni fit tələb edir.",
        "coefficients": {k: {"Th_c": round(r.th, 2), "Tc_c": round(r.tc, 2)} for k, r in model.regimes.items()},
        "g14": {"limits": G14_HOURLY, "regimes": model.validation, "prov": ["model"]},
        "prov": {"base_kwh": ["model"]},
    }
