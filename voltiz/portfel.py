"""Nazirlik portfel paneli üçün DEMO portfel (T6).

Rəqəm uydurulmur: hər sintetik obyektin nəticəsi Voltİz mühərrikinin tam təhlilindən gəlir
(CSV → ingest → baza modeli → forensika → M&V). Sintetik datanın qurulması:

  1. A binasının (real dataset, Bakı) baza modelindən "təmiz" etalon proqnoz — canlı sınaqdakı üsul
     (`model.predict_clean_reference`, qeyri-iş günləri normal setback rejimi ilə).
  2. Şəhərə görə xarici temperatur sürüşdürülür (Naxçıvan: qışda −2, yayda +2 °C) və proqnoz yeni temperaturla qurulur.
  3. Sahə miqyası (0.4–2.5×) və səmərəlilik əmsalı (0.85–1.25×) yükü miqyaslayır. Küy (T8): A-nın baza modelinin
     təmiz günlərdəki (modeldən çıxarılmamış) saatlıq qalıqlarından 7 günlük blok bootstrap — iş və qeyri-iş günləri
     ayrı hovuzdan, mövsümə uyğun (±45 gün), sahə × səmərəlilik ilə miqyaslanır. Beləliklə sintetik obyektin model
     xətası (CV) real binaya yaxındır; əvvəlki ağ küy (σ = 3.2 kVt) datanı qeyri-real dərəcədə təmiz edirdi.
  4. Anomaliyalı obyektlərə canlı sınaqdakı nasazlıqlar (`mv_esco.inject_fault`) 1–3 ədəd yerləşdirilir;
     "təmiz" obyektlərə heç nə əlavə edilmir.
  5. Sənaye obyektləri təhlil olunmur: baza modeli istehsal həcmi tələb edir → "qoşulmayıb".

Seed sabitdir (hər obyektin öz RNG-si: SEED + nömrə) — nəticə təkrarlanır. Obyekt adları anonimdir, yalnız real şəhər adı və koordinatı var.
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
BLOCK_DAYS = 7
SEASON_WINDOW_DAYS = 45
SCATTER_MAX_DEG = 0.08  # T8-4: eyni şəhərdəki obyektlər mərkəz ətrafında səpələnir (dəqiq ünvan yoxdur)
LOCATION_NOTE = "Şəhər mərkəzi ətrafında göstərilib — dəqiq ünvan yoxdur"
GEO_PATH = Path(__file__).resolve().parent.parent / "static" / "vendor" / "geo" / "azerbaijan.geojson"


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


def _inside(x: float, y: float, ring: list) -> bool:
    c = False
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _border_polys() -> list:
    if not GEO_PATH.exists():
        return []
    geo = json.loads(GEO_PATH.read_text(encoding="utf-8"))
    polys = []
    for ft in geo["features"]:
        g = ft["geometry"]
        polys += g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return polys


def _on_land(lon: float, lat: float, polys: list) -> bool:
    return not polys or any(_inside(lon, lat, p[0]) and not any(_inside(lon, lat, h) for h in p[1:]) for p in polys)


def scatter_positions(specs: list[ObjectSpec]) -> None:
    """T8-4: deterministik səpələmə — hər şəhərdə obyektlər (nömrə sırası ilə) günəbaxan spiralı üzrə, radius ≤ 0.08°,
    başlanğıc bucaq şəhərə görə sabit (seed). Mərkəzin özü boş qalır (real obyekt üçün). Nöqtə sərhəddən kənara
    (dənizə) düşsə radius addım-addım kiçilir. Uzunluq dərəcəsi cos(enlik) ilə düzəldilir."""
    polys = _border_polys()
    golden = np.pi * (3.0 - np.sqrt(5.0))
    for city in sorted({s.city for s in specs}):
        group = sorted((s for s in specs if s.city == city), key=lambda s: s.obj_id)
        c = CITIES[city]
        phase = float(np.random.default_rng([SEED, sorted(CITIES).index(city)]).uniform(0, 2 * np.pi))
        n = len(group)
        for i, s in enumerate(group):
            r = SCATTER_MAX_DEG * np.sqrt((i + 1) / n)
            a = phase + i * golden
            for _ in range(12):
                lon = c["lon"] + r * np.cos(a) / np.cos(np.radians(c["lat"]))
                lat = c["lat"] + r * np.sin(a)
                if _on_land(lon, lat, polys):
                    break
                r *= 0.75
            else:
                lon, lat = c["lon"], c["lat"]
            s.lon, s.lat = round(float(lon), 4), round(float(lat), 4)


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
    scatter_positions(specs)  # RNG çəkilişləri yuxarıda olduğu kimi qalır → sahə/nasazlıqlar dəyişmir
    return specs


def temp_shift(dates: pd.Series, city: str) -> np.ndarray:
    winter, summer = CITIES[city]["dt"]
    m = dates.dt.month.to_numpy()
    mid = (winter + summer) / 2.0
    return np.where(np.isin(m, WINTER_MONTHS), winter, np.where(np.isin(m, SUMMER_MONTHS), summer, mid))


def object_rng(spec: ObjectSpec) -> np.random.Generator:
    """Hər obyektin öz sabit RNG-si — bir obyekti ayrıca (testdə) eyni datası ilə qurmaq olur."""
    return np.random.default_rng([SEED + 1, int(spec.obj_id[-3:])])


ResidualPools = dict[bool, list[tuple[pd.Timestamp, np.ndarray]]]


def residual_pool(base_df: pd.DataFrame, base_model: baseline.BaselineModel) -> ResidualPools:
    """A-nın baza modelinin saatlıq qalıqları (faktiki − model), yalnız modeldən çıxarılmamış (təmiz) günlər;
    iş günü / qeyri-iş günü ayrı, tarix sırası ilə (blok daxilində ardıcıllıq saxlanılır)."""
    res = base_df["kwh"].to_numpy(dtype=float) - base_model.predict(base_df)
    excluded = {pd.Timestamp(d).normalize() for days in base_model.excluded_days.values() for d in days}
    piv = pd.DataFrame({"date": base_df["date"].to_numpy(), "h": base_df["h"].to_numpy(), "res": res}).pivot(index="date", columns="h", values="res")
    work = base_df.groupby("date")["work"].first()
    pools: ResidualPools = {True: [], False: []}
    for d, row in piv.iterrows():
        ts = pd.Timestamp(d).normalize()
        if ts in excluded or row.isna().any():
            continue
        pools[bool(work.loc[d])].append((ts, row.to_numpy(dtype=float)))
    return pools


def bootstrap_noise(df: pd.DataFrame, pools: ResidualPools, rng: np.random.Generator) -> np.ndarray:
    """7 günlük blok bootstrap: hər blok üçün hər gün tipində mövsümə uyğun (±45 gün) təsadüfi başlanğıc,
    blok daxilində həmin tipin təmiz günləri ardıcıl götürülür. Nəticə df sətirlərinə uyğun saatlıq massivdir."""
    dates = [pd.Timestamp(d) for d in sorted(df["date"].unique())]
    work = df.groupby("date")["work"].first()
    doy = {typ: np.array([d.dayofyear for d, _ in pools[typ]]) for typ in pools}
    by_day: dict[pd.Timestamp, np.ndarray] = {}
    for b0 in range(0, len(dates), BLOCK_DAYS):
        block = dates[b0:b0 + BLOCK_DAYS]
        t = block[0].dayofyear
        start: dict[bool, int] = {}
        for typ, pool in pools.items():
            if not pool:
                continue
            dist = np.abs(doy[typ] - t)
            cand = np.flatnonzero(np.minimum(dist, 365 - dist) <= SEASON_WINDOW_DAYS)
            start[typ] = int(rng.choice(cand)) if len(cand) else int(rng.integers(len(pool)))
        k = {True: 0, False: 0}
        for d in block:
            typ = bool(work.loc[d])
            pool = pools[typ] or pools[not typ]
            s = start.get(typ, start.get(not typ, 0))
            by_day[d] = pool[(s + k[typ]) % len(pool)][1]
            k[typ] += 1
    day_idx = {d: i for i, d in enumerate(dates)}
    mat = np.vstack([by_day[d] for d in dates])
    rows = np.array([day_idx[pd.Timestamp(d)] for d in df["date"].to_numpy()])
    return mat[rows, df["h"].to_numpy(dtype=int)]


def synth_dataframe(spec: ObjectSpec, base_df: pd.DataFrame, base_model: baseline.BaselineModel, rng: np.random.Generator,
                    pools: ResidualPools | None = None) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    df = base_df.copy()
    df["temp"] = df["temp"] + temp_shift(df["date"], spec.city)
    scale = spec.area_m2 / BASE_AREA_M2
    pred = base_model.predict_clean_reference(df) * scale * spec.efficiency
    if pools is None:
        pools = residual_pool(base_df, base_model)
    noise = bootstrap_noise(df, pools, rng) * scale * spec.efficiency
    df["kwh"] = np.maximum(15.0 * scale, pred + noise)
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
        # T8: model xətası — CV(RMSE) iş saatlarında (WH) və bütün saatlarda; əminlik formulasına daxil deyil
        "cv_wh_pct": model.validation.get("WH", {}).get("cvrmse_pct"),
        "cv_all_pct": model.validation.get("overall", {}).get("cvrmse_pct"),
        "findings": [{"no": f.no, "code": f.code, "start": f"{f.start:%Y-%m-%d}", "end": f"{f.end:%Y-%m-%d}",
                      "part": f.part, "waste_kwh": round(f.waste_kwh, 1), "waste_azn": round(f.waste_azn, 1),
                      "confidence": f.confidence, "related": [r["code"] for r in f.related]} for f in bundle.findings],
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
    pools = residual_pool(base.df, base_model)
    log(f"  qalıq hovuzu (A, təmiz günlər): iş günü {len(pools[True])}, qeyri-iş {len(pools[False])}")
    objects: list[dict[str, Any]] = []
    t_all = time.perf_counter()
    for spec in specs:
        item: dict[str, Any] = {
            "id": spec.obj_id, "name": spec.name, "city": spec.city, "kind": spec.kind, "area_m2": spec.area_m2,
            "lon": spec.lon, "lat": spec.lat, "source": "sintetik", "location_note": LOCATION_NOTE,
        }
        if spec.kind != "inzibati bina":
            item.update({"connected": False, "note": INDUSTRIAL_NOTE})
            objects.append(item)
            log(f"  {spec.obj_id} {spec.city:<10} sənaye — {INDUSTRIAL_NOTE}")
            continue
        df, injected = synth_dataframe(spec, base.df, base_model, object_rng(spec), pools)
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
