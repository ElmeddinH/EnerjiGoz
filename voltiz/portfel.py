"""Nazirlik portfel paneli üçün DEMO portfel (T6).

Rəqəm uydurulmur: hər sintetik obyektin nəticəsi Voltİz mühərrikinin tam təhlilindən gəlir
(CSV → ingest → baza modeli → forensika → M&V). Sintetik datanın qurulması:

  1. A binasının (real dataset, Bakı) baza modelindən "təmiz" etalon proqnoz — canlı sınaqdakı üsul
     (`model.predict_clean_reference`, qeyri-iş günləri normal setback rejimi ilə).
  2. Şəhərə görə xarici temperatur sürüşdürülür (Naxçıvan: qışda −2, yayda +2 °C) və proqnoz yeni temperaturla qurulur.
  3. Sahə miqyası (0.4–2.5×) və səmərəlilik əmsalı (0.85–1.25×) yükü miqyaslayır; saatlıq küy əlavə olunur.
  4. Anomaliyalı obyektlərə canlı sınaqdakı nasazlıqlar (`mv_esco.inject_fault`) 1–3 ədəd yerləşdirilir;
     "təmiz" obyektlərə heç nə əlavə edilmir.
  5. Sənaye obyektləri təhlil olunmur: baza modeli istehsal həcmi tələb edir → "qoşulmayıb".

Seed sabitdir — nəticə təkrarlanır. Obyekt adları anonimdir, yalnız real şəhər adı və koordinatı var.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd

from . import baseline, forensics, ingest, mv_esco

SEED = 2025
BADGE = "DEMO PORTFEL — sintetik obyektlər, hər biri Voltİz mühərriki ilə təhlil olunub"
INDUSTRIAL_NOTE = "qoşulmayıb — istehsal datası lazımdır"
BASE_AREA_M2 = 18600.0

# Real şəhər koordinatları (mərkəz, WGS84) və xarici temperatur sürüşməsi, °C (qış, yay; digər aylar — ortası)
CITIES: dict[str, dict[str, Any]] = {
    "Bakı": {"lon": 49.867, "lat": 40.409, "dt": (0.0, 0.0)},
    "Sumqayıt": {"lon": 49.668, "lat": 40.589, "dt": (0.0, 0.0)},
    "Gəncə": {"lon": 46.361, "lat": 40.683, "dt": (-1.5, -1.5)},
    "Mingəçevir": {"lon": 47.059, "lat": 40.764, "dt": (-0.5, -0.5)},
    "Şəki": {"lon": 47.170, "lat": 41.192, "dt": (-3.0, -3.0)},
    "Quba": {"lon": 48.513, "lat": 41.361, "dt": (-3.0, -3.0)},
    "Lənkəran": {"lon": 48.851, "lat": 38.754, "dt": (0.5, 0.5)},
    "Naxçıvan": {"lon": 45.410, "lat": 39.210, "dt": (-2.0, 2.0)},
    "Xankəndi": {"lon": 46.752, "lat": 39.816, "dt": (-3.0, -3.0)},
    "Şuşa": {"lon": 46.750, "lat": 39.760, "dt": (-5.0, -5.0)},
}
# 30 təhlil olunan obyektin şəhərlər üzrə bölgüsü
CITY_PLAN = ["Bakı"] * 7 + ["Sumqayıt"] * 3 + ["Gəncə"] * 4 + ["Mingəçevir"] * 2 + ["Şəki"] * 2 + ["Quba"] * 2 \
    + ["Lənkəran"] * 3 + ["Naxçıvan"] * 3 + ["Xankəndi"] * 2 + ["Şuşa"] * 2
N_CLEAN = 6
INDUSTRIAL_PLAN = ["Sumqayıt", "Sumqayıt", "Gəncə", "Mingəçevir"]
WINTER_MONTHS = (11, 12, 1, 2, 3)
SUMMER_MONTHS = (6, 7, 8, 9)
CONF_WEIGHT = {"yüksək": 1.0, "orta": 0.7, "aşağı": 0.4}


@dataclass
class ObjectSpec:
    obj_id: str
    city: str
    kind: str  # "inzibati bina" | "sənaye obyekti"
    area_m2: float
    lon: float
    lat: float
    efficiency: float = 1.0
    faults: list[dict[str, Any]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.obj_id} · {self.city} · {self.kind} · {_fmt_int(self.area_m2)} m²"


def _fmt_int(x: float) -> str:
    return f"{int(round(x)):,}".replace(",", " ")


def plan_portfolio(seed: int = SEED) -> list[ObjectSpec]:
    """Obyekt siyahısı (sabit seed): 30 inzibati (6-sı təmiz) + 4 sənaye (qoşulmayıb)."""
    rng = np.random.default_rng(seed)
    cities = list(CITY_PLAN)
    rng.shuffle(cities)
    clean_idx = set(rng.choice(len(cities), size=N_CLEAN, replace=False).tolist())
    all_cities = [(c, "inzibati bina") for c in cities] + [(c, "sənaye obyekti") for c in INDUSTRIAL_PLAN]
    numbers = rng.choice(np.arange(1, 100), size=len(all_cities), replace=False)
    specs: list[ObjectSpec] = []
    for i, ((city, kind), num) in enumerate(zip(all_cities, numbers)):
        c = CITIES[city]
        scale = float(rng.uniform(0.4, 2.5))
        area = round(BASE_AREA_M2 * scale / 100.0) * 100.0
        lon = c["lon"] + float(rng.uniform(-0.035, 0.035))
        lat = c["lat"] + float(rng.uniform(-0.025, 0.025))
        spec = ObjectSpec(obj_id=f"Obyekt-{int(num):03d}", city=city, kind=kind, area_m2=area, lon=round(lon, 4), lat=round(lat, 4))
        if kind == "inzibati bina":
            spec.efficiency = round(float(rng.uniform(0.85, 1.25)), 3)
            if i not in clean_idx:
                n_f = int(rng.integers(1, 4))
                for ft in rng.choice(mv_esco.FAULT_TYPES, size=n_f, replace=False):
                    spec.faults.append({
                        "type": str(ft),
                        "shift_days": int(rng.integers(-10, 11)),
                        "amp": round(area / BASE_AREA_M2 * float(rng.uniform(0.7, 1.3)), 3),
                    })
        specs.append(spec)
    specs.sort(key=lambda s: s.obj_id)
    return specs


def temp_shift(dates: pd.Series, city: str) -> np.ndarray:
    winter, summer = CITIES[city]["dt"]
    m = dates.dt.month.to_numpy()
    mid = (winter + summer) / 2.0
    return np.where(np.isin(m, WINTER_MONTHS), winter, np.where(np.isin(m, SUMMER_MONTHS), summer, mid))


def synth_dataframe(spec: ObjectSpec, base_df: pd.DataFrame, base_model: baseline.BaselineModel, rng: np.random.Generator) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    df = base_df.copy()
    df["temp"] = df["temp"] + temp_shift(df["date"], spec.city)
    scale = spec.area_m2 / BASE_AREA_M2
    pred = base_model.predict_clean_reference(df) * scale * spec.efficiency
    df["kwh"] = np.maximum(15.0 * scale, pred + rng.normal(0.0, 3.2 * scale, size=len(df)))
    df["occ"] = np.round(df["occ"] * scale)
    injected = []
    for f in spec.faults:
        inj = mv_esco.inject_fault(df, f["type"], shift_days=f["shift_days"], amp=f["amp"])
        injected.append({"type": f["type"], "start": f"{inj['t0']:%Y-%m-%d}", "end": f"{inj['t1']:%Y-%m-%d}",
                         "part": inj["part"], "true_kwh": round(inj["true_kwh"], 1), "desc": inj["desc"]})
    return df, injected


def write_csv(df: pd.DataFrame, path: Path) -> None:
    out = pd.DataFrame({
        "date": df["date"].dt.strftime("%d.%m.%Y"),
        "hour": df["h"].map(lambda h: f"{int(h):02d}:00"),
        "kwh": df["kwh"].round(3),
        "daytype": np.where(df["work"], "İş günü", "Qeyri-iş günü"),
        "temp": df["temp"].round(2),
        "occ": df["occ"],
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False, encoding="utf-8")


def building_shape(area_m2: float) -> tuple[int, int]:
    scale = area_m2 / BASE_AREA_M2
    floors = int(max(3, min(20, round(12 * scale ** 0.5))))
    rooms = int(max(10, round(660 * scale / floors)))
    return floors, rooms


def summarize(bds: ingest.BuildingDataset, model: baseline.BaselineModel, bundle: forensics.ForensicsBundle) -> dict[str, Any]:
    """Bir obyektin portfel xülasəsi — yalnız mühərrik nəticələrindən."""
    mv = mv_esco.compute_mv_and_passport(bds, model, bundle, interventions={})
    annual = float(bds.df["kwh"].sum())
    waste_kwh = float(sum(f.waste_kwh for f in bundle.findings))
    waste_azn = float(sum(f.waste_azn for f in bundle.findings))
    conf = (sum(f.waste_kwh * CONF_WEIGHT.get(f.confidence, 0.5) for f in bundle.findings) / waste_kwh) if waste_kwh > 0 else 0.0
    scen = {s["key"]: s for s in mv["scenarios"]}
    return {
        "annual_kwh": round(annual, 1),
        "eui_kwh_m2": round(annual / max(bds.area_m2, 1.0), 1),
        "findings_count": len(bundle.findings),
        "waste_kwh": round(waste_kwh, 1),
        "waste_pct": round(100.0 * waste_kwh / annual, 2) if annual > 0 else 0.0,
        "waste_azn": round(waste_azn, 1),
        "confidence": round(conf, 3),
        "priority": round(waste_azn * conf, 1),
        "bes_grade": mv["passport"]["current_grade"],
        "savings_cons_azn": scen["konservativ"]["total_azn"],
        "savings_base_azn": scen["baza"]["total_azn"],
        "acts_normalized": mv["acts_summary"]["normalized"],
        "acts_total": mv["acts_summary"]["total"],
        "ashrae_pass": bool(model.validation.get("overall", {}).get("ashrae_pass")),
        "findings": [{"no": f.no, "code": f.code, "start": f"{f.start:%Y-%m-%d}", "end": f"{f.end:%Y-%m-%d}",
                      "part": f.part, "waste_kwh": round(f.waste_kwh, 1), "waste_azn": round(f.waste_azn, 1),
                      "confidence": f.confidence} for f in bundle.findings],
    }


def analyze_csv(csv: Path, spec: ObjectSpec, cache_dir: Path | None) -> tuple[dict[str, Any], dict[str, Any]]:
    floors, rooms = building_shape(spec.area_m2)
    t0 = time.perf_counter()
    bds = ingest.load_building_dataset(csv, building_name=spec.name, area_m2=spec.area_m2, floors=floors, rooms_per_floor=rooms)
    model, info = baseline.fit_baseline_cached(bds.df, cache_dir)
    bundle = forensics.run_forensics(bds, model)
    res = summarize(bds, model, bundle)
    return res, {"seconds": round(time.perf_counter() - t0, 2), "model_cache": info["cache"], "floors": floors, "rooms_per_floor": rooms}


def build_portfolio(root: Path, out_dir: Path, cache_dir: Path | None, real_objects: list[dict[str, Any]], log=print) -> dict[str, Any]:
    """Bütün portfeli qurur və out_dir/portfel.json yazır. real_objects — A/B üçün hazır xülasələr."""
    base = ingest.load_building_dataset(root / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx")
    base_model, _ = baseline.fit_baseline_cached(base.df, cache_dir)
    specs = plan_portfolio()
    rng = np.random.default_rng(SEED + 1)
    objects: list[dict[str, Any]] = []
    t_all = time.perf_counter()
    for spec in specs:
        item: dict[str, Any] = {
            "id": spec.obj_id, "name": spec.name, "city": spec.city, "kind": spec.kind, "area_m2": spec.area_m2,
            "lon": spec.lon, "lat": spec.lat, "source": "sintetik",
        }
        if spec.kind != "inzibati bina":
            item.update({"connected": False, "note": INDUSTRIAL_NOTE})
            objects.append(item)
            log(f"  {spec.obj_id} {spec.city:<10} sənaye — {INDUSTRIAL_NOTE}")
            continue
        df, injected = synth_dataframe(spec, base.df, base_model, rng)
        csv = out_dir / f"{spec.obj_id.lower()}.csv"
        write_csv(df, csv)
        res, meta = analyze_csv(csv, spec, cache_dir)
        item.update({"connected": True, "csv": csv.name, "efficiency": spec.efficiency, "injected": injected,
                     "clean": not spec.faults, **meta, **res})
        objects.append(item)
        log(f"  {spec.obj_id} {spec.city:<10} {spec.area_m2:>8.0f} m² · yerləşdirilib {len(injected)} · tapılıb {res['findings_count']}"
            f" · israf {res['waste_kwh']:>9.1f} kVt·s ({res['waste_pct']:.2f}%) · {res['bes_grade']} · {meta['seconds']:.1f} san ({meta['model_cache']})")
    objects.extend(real_objects)
    data = {
        "badge": BADGE,
        "seed": SEED,
        "generated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "precompute_seconds": round(time.perf_counter() - t_all, 1),
        "method": __doc__.strip(),
        "conf_weights": CONF_WEIGHT,
        "objects": objects,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "portfel.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data
