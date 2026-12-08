#!/usr/bin/env python3
"""DEMO portfeli BİR DƏFƏ əvvəlcədən hesablayır → data/portfel/ (gitignore). Metodika: voltiz/portfel.py.

  .venv\\Scripts\\python scripts/portfel_qur.py

30 sintetik inzibati obyekt (6-sı təmiz) tam pipeline-dan keçir, 4 sənaye obyekti "qoşulmayıb" kimi qeyd olunur,
A və B real datasetləri də eyni mühərriklə xülasə olunur. Seed sabitdir; model keşi data/model_cache/-dədir,
ona görə portfeldən obyekt açanda təhlil keşdən gəlir.
"""
from __future__ import annotations

from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import baseline, forensics, ingest, portfel  # noqa: E402

OUT = ROOT / "data" / "portfel"
CACHE = ROOT / "data" / "model_cache"


def _real(ws_id: str, label: str, path: Path, equip: Path | None, area: float, floors: int, rooms: int,
          city: str | None, lon: float | None, lat: float | None, note: str) -> dict:
    t0 = time.perf_counter()
    bds = ingest.load_building_dataset(path, equipment_path=equip, building_name=label, area_m2=area, floors=floors, rooms_per_floor=rooms)
    model, info = baseline.fit_baseline_cached(bds.df, CACHE)
    bundle = forensics.run_forensics(bds, model)
    res = portfel.summarize(bds, model, bundle)
    return {"id": label, "name": f"{label} · real dataset", "city": city, "kind": "inzibati bina", "area_m2": area,
            "lon": lon, "lat": lat, "source": "real", "ws_id": ws_id, "connected": True, "clean": None, "injected": [],
            "location_note": note, "seconds": round(time.perf_counter() - t0, 2), "model_cache": info["cache"], **res}


def main() -> int:
    t0 = time.perf_counter()
    data_dir = ROOT / "data"
    bk = portfel.CITIES["Bakı"]
    real = [
        _real("a_binasi_2025", "A binası", data_dir / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx",
              data_dir / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx", 18600.0, 12, 55,
              "Bakı", bk["lon"], bk["lat"], "Datada şəhər göstərilib (Bakı), dəqiq ünvan yoxdur — şəhər mərkəzində"),
        _real("b_binasi_demo", "B binası", data_dir / "demo_B_binasi.csv", None, 12400.0, 8, 40,
              None, None, None, "Datada ünvan yoxdur — xəritədə göstərilmir"),
    ]
    data = portfel.build_portfolio(ROOT, OUT, CACHE, real)
    objs = data["objects"]
    conn = [o for o in objs if o.get("connected")]
    print(f"Portfel yazıldı: {len(objs)} obyekt ({len(conn)} təhlil olunub) → {OUT.relative_to(ROOT)}\\portfel.json · "
          f"precompute {data['precompute_seconds']} san · cəmi {time.perf_counter() - t0:.1f} san")
    return 0


if __name__ == "__main__":
    sys.exit(main())
