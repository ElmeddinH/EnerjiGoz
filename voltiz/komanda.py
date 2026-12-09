"""T13-4: komanda faylları müqaviləsi — opsional fayllar, oxuyucu + validasiya + aydın xəbərdarlıq.

Fayl yoxdursa və ya boşdursa status "gozlenilir" olur və UI "komanda faylı gözlənilir" yazır: heç nə uydurulmur.
Sxem və nümunələr: docs/KOMANDA_FAYLLARI.md.

  data/norma/cihaz_normalari.csv   sistem_key, gosterici, norma_deyeri, vahid, menbe, qeyd
  data/norma/sensorlar.csv         israf_kodu, sensor, olcdu, yerlesme, texmini_qiymet_azn, menbe
  data/kalibrasiya/ferziyye.json   what-if diapazonları + menbe
  data/tovsiye/katalog.json        kod → {kime, ne_etmeli[], ne_vaxt, nece_yoxlanir, menbe}  (T13-3)
"""
from __future__ import annotations

import csv
import io
import json
import logging
from pathlib import Path
from typing import Any

from .forensics import FAULT_CATALOG
from .ingest import CANONICAL_EQUIP

LOG = logging.getLogger("voltiz.komanda")

NORM_FILE = Path("norma") / "cihaz_normalari.csv"
SENSOR_FILE = Path("norma") / "sensorlar.csv"
FERZIYYE_FILE = Path("kalibrasiya") / "ferziyye.json"
KATALOG_FILE = Path("tovsiye") / "katalog.json"

NORM_COLS = ["sistem_key", "gosterici", "norma_deyeri", "vahid", "menbe", "qeyd"]
SENSOR_COLS = ["israf_kodu", "sensor", "olcdu", "yerlesme", "texmini_qiymet_azn", "menbe"]
SYSTEM_KEYS = [k for k, _, _ in CANONICAL_EQUIP]
# Simulyasiyanın hesablaya bildiyi göstəricilər (norma ilə müqayisə yalnız bunlar üçün)
GOSTERICI = {
    "illik_kvts": "illik istehlak, kVt·s (faktiki × alt-sayğac payı)",
    "illik_kvts_m2": "illik istehlak / sahə, kVt·s/m²",
    "orta_vt_m2": "orta güc sıxlığı, Vt/m² (illik ÷ 8760 saat ÷ sahə)",
    "pik_kvt": "gözlənilən pik güc, kVt (baza modeli × pay)",
}
FERZIYYE_KEYS = {
    "soyutma_setpoint_c": "soyutma setpointi dəyişikliyi, ±°C",
    "isitme_setpoint_c": "isitmə setpointi dəyişikliyi, ±°C",
    "is_qrafiki_saat": "iş qrafiki dəyişikliyi, ±saat",
}


def _num(x: Any) -> float | None:
    s = str(x if x is not None else "").strip().replace(" ", "").replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _read_csv(path: Path, cols: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    raw = path.read_text(encoding="utf-8-sig")
    first = raw.splitlines()[0] if raw.strip() else ""
    delim = ";" if first.count(";") > first.count(",") else ("\t" if "\t" in first else ",")
    reader = csv.DictReader(io.StringIO(raw), delimiter=delim)
    header = [str(h or "").strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in cols if c not in header]
    if missing:
        return [], [f"{path.name}: sütun(lar) yoxdur: {', '.join(missing)} (gözlənilən: {', '.join(cols)})"]
    rows = []
    for r in reader:
        row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in r.items()}
        if any(row.get(c) for c in cols):
            rows.append(row)
    return rows, []


def _status(path: Path, rows: list[Any], warnings: list[str], rejected: int = 0) -> dict[str, Any]:
    if not path.exists():
        st = "gozlenilir"
    elif not rows:
        st = "xeta" if (warnings or rejected) else "gozlenilir"
    else:
        st = "oxundu"
    return {"file": "data/" + "/".join(path.parts[-2:]), "status": st, "rows": len(rows), "rejected": rejected, "warnings": warnings}


def read_norms(data_dir: Path) -> dict[str, Any]:
    path = Path(data_dir) / NORM_FILE
    if not path.exists():
        return {**_status(path, [], []), "items": []}
    try:
        rows, warnings = _read_csv(path, NORM_COLS)
    except Exception as exc:  # noqa: BLE001 — fayl oxunmursa da server çökmür
        return {**_status(path, [], [f"{path.name}: oxunmadı ({exc})"]), "status": "xeta", "items": []}
    items, rejected = [], 0
    for i, r in enumerate(rows, start=2):
        if not r.get("menbe"):
            warnings.append(f"{path.name} sətir {i}: 'menbe' boşdur — sətir rədd edildi")
            rejected += 1
            continue
        if r.get("sistem_key") not in SYSTEM_KEYS:
            warnings.append(f"{path.name} sətir {i}: sistem_key '{r.get('sistem_key')}' tanınmır ({', '.join(SYSTEM_KEYS)}) — rədd edildi")
            rejected += 1
            continue
        val = _num(r.get("norma_deyeri"))
        if val is None:
            warnings.append(f"{path.name} sətir {i}: norma_deyeri rəqəm deyil — rədd edildi")
            rejected += 1
            continue
        g = r.get("gosterici", "")
        if g not in GOSTERICI:
            warnings.append(f"{path.name} sətir {i}: göstərici '{g}' simulyasiyada hesablanmır ({', '.join(GOSTERICI)}) — müqayisəsiz göstərilir")
        items.append({"sistem_key": r["sistem_key"], "gosterici": g, "norma_deyeri": val, "vahid": r.get("vahid", ""),
                      "menbe": r["menbe"], "qeyd": r.get("qeyd", "")})
    for w in warnings:
        LOG.warning("komanda faylı: %s", w)
    return {**_status(path, items, warnings, rejected), "items": items}


def read_sensors(data_dir: Path) -> dict[str, Any]:
    path = Path(data_dir) / SENSOR_FILE
    if not path.exists():
        return {**_status(path, [], []), "items": []}
    try:
        rows, warnings = _read_csv(path, SENSOR_COLS)
    except Exception as exc:  # noqa: BLE001
        return {**_status(path, [], [f"{path.name}: oxunmadı ({exc})"]), "status": "xeta", "items": []}
    items, rejected = [], 0
    for i, r in enumerate(rows, start=2):
        if not r.get("menbe"):
            warnings.append(f"{path.name} sətir {i}: 'menbe' boşdur — sətir rədd edildi")
            rejected += 1
            continue
        if not r.get("israf_kodu") or not r.get("sensor"):
            warnings.append(f"{path.name} sətir {i}: israf_kodu və sensor məcburidir — rədd edildi")
            rejected += 1
            continue
        if r["israf_kodu"] not in FAULT_CATALOG:
            warnings.append(f"{path.name} sətir {i}: israf_kodu '{r['israf_kodu']}' kataloqda yoxdur — yenə göstərilir")
        price = _num(r.get("texmini_qiymet_azn"))
        if r.get("texmini_qiymet_azn") and price is None:
            warnings.append(f"{path.name} sətir {i}: texmini_qiymet_azn rəqəm deyil — qiymətsiz göstərilir")
        items.append({"israf_kodu": r["israf_kodu"], "sensor": r["sensor"], "olcdu": r.get("olcdu", ""), "yerlesme": r.get("yerlesme", ""),
                      "texmini_qiymet_azn": price, "menbe": r["menbe"]})
    for w in warnings:
        LOG.warning("komanda faylı: %s", w)
    return {**_status(path, items, warnings, rejected), "items": items}


def read_ferziyye(data_dir: Path) -> dict[str, Any]:
    path = Path(data_dir) / FERZIYYE_FILE
    if not path.exists():
        return {**_status(path, [], []), "values": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except Exception as exc:  # noqa: BLE001
        return {**_status(path, [], [f"{path.name}: JSON oxunmadı ({exc})"]), "status": "xeta", "values": {}}
    warnings: list[str] = []
    values: dict[str, Any] = {}
    if not isinstance(data, dict):
        return {**_status(path, [], [f"{path.name}: obyekt ({{...}}) gözlənilir"]), "status": "xeta", "values": {}}
    menbe = str(data.get("menbe") or "").strip()
    for k in FERZIYYE_KEYS:
        v = data.get(k)
        if v in (None, "", {}):
            continue
        lo, hi = (_num(v.get("min")), _num(v.get("max"))) if isinstance(v, dict) else (None, None)
        if lo is None or hi is None or lo > hi:
            warnings.append(f"{path.name}: '{k}' üçün {{\"min\": .., \"max\": ..}} gözlənilir — nəzərə alınmadı")
            continue
        values[k] = {"min": lo, "max": hi}
    if values and not menbe:
        warnings.append(f"{path.name}: 'menbe' boşdur — diapazonlar istifadə olunmur")
        values = {}
    for w in warnings:
        LOG.warning("komanda faylı: %s", w)
    return {**_status(path, list(values), warnings), "values": values, "menbe": menbe}


def read_katalog(data_dir: Path) -> dict[str, Any]:
    path = Path(data_dir) / KATALOG_FILE
    if not path.exists():
        return {**_status(path, [], []), "items": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except Exception as exc:  # noqa: BLE001
        return {**_status(path, [], [f"{path.name}: JSON oxunmadı ({exc})"]), "status": "xeta", "items": {}}
    items, warnings = {}, []
    for code, e in (data.items() if isinstance(data, dict) else []):
        if code.startswith("_"):
            continue
        if not isinstance(e, dict):
            warnings.append(f"{path.name}: '{code}' obyekt deyil — nəzərə alınmadı")
            continue
        todo = e.get("ne_etmeli") or []
        if not isinstance(todo, list):
            warnings.append(f"{path.name}: '{code}.ne_etmeli' siyahı olmalıdır — nəzərə alınmadı")
            todo = []
        items[code] = {"kime": str(e.get("kime") or "").strip(), "ne_etmeli": [str(x).strip() for x in todo if str(x).strip()],
                       "ne_vaxt": str(e.get("ne_vaxt") or "").strip(), "nece_yoxlanir": str(e.get("nece_yoxlanir") or "").strip(),
                       "menbe": str(e.get("menbe") or "").strip()}
    st = _status(path, list(items), warnings)
    if items and not any(e["menbe"] for e in items.values()):
        st["status"] = "sablon"  # mətnlər Voltİz kataloqundan köçürülüb, mənbə hələ yazılmayıb
    return {**st, "items": items}


def norm_compare(norms: dict[str, Any], twin_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Normanı simulyasiyanın eyni göstəricisi ilə müqayisə: "Simulyasiya: X · Norma: Y (mənbə) · Fərq: Z%"."""
    area = float(twin_data["building_meta"]["area_m2"]) or 1.0
    eq = {r["system_key"]: r for r in twin_data.get("equipment_table", [])}
    peaks = {s["system"]: s.get("peak_expected_kw") for s in (twin_data.get("waste_map") or {}).get("systems", [])}
    out = []
    for it in norms.get("items", []):
        k, g = it["sistem_key"], it["gosterici"]
        ann = float(eq.get(k, {}).get("annual_kwh", 0.0))
        sim, prov = {
            "illik_kvts": (ann, ["olculub", "pay"]),
            "illik_kvts_m2": (ann / area, ["olculub", "pay", "giris"]),
            "orta_vt_m2": (ann * 1000.0 / 8760.0 / area, ["olculub", "pay", "giris"]),
            "pik_kvt": (peaks.get(k), ["model", "pay"]),
        }.get(g, (None, []))
        nv = it["norma_deyeri"]
        out.append({**it, "sim_value": round(sim, 2) if sim is not None else None,
                    "diff_pct": round(100.0 * (sim - nv) / nv, 1) if sim is not None and nv else None,
                    "prov": {"sim_value": prov, "norma_deyeri": ["norma"], "diff_pct": prov + ["norma"] if prov else []}})
    return out


def team_files(data_dir: Path, twin_data: dict[str, Any] | None = None, finding_codes: list[str] | None = None) -> dict[str, Any]:
    norms = read_norms(data_dir)
    sensors = read_sensors(data_dir)
    ferz = read_ferziyye(data_dir)
    kat = read_katalog(data_dir)
    codes = set(finding_codes or [])
    return {
        "files": {"cihaz_normalari": {k: v for k, v in norms.items() if k != "items"},
                  "sensorlar": {k: v for k, v in sensors.items() if k != "items"},
                  "ferziyye": {k: v for k, v in ferz.items() if k != "values"},
                  "katalog": {k: v for k, v in kat.items() if k != "items"}},
        "norms": norm_compare(norms, twin_data) if twin_data else [],
        "sensors": [s for s in sensors["items"] if not codes or s["israf_kodu"] in codes],
        "ferziyye": ferz.get("values", {}),
        "ferziyye_menbe": ferz.get("menbe", ""),
        "gosterici": GOSTERICI,
    }


DEFAULT_CHECK = ("Tədbir tarixini və icraçını İnsident bölməsinə yazın — M&V sayğacın normala qayıtmasını ölçəcək "
                 "(IPMVP Seçim C, bütöv bina sayğacı).")


def recommendation_cards(findings: list[Any], mv_data: dict[str, Any], data_dir: Path) -> dict[str, Any]:
    """T13-3: hər tapıntı üçün işçi kartı. Mətn: data/tovsiye/katalog.json (menbe doludursa), yoxdursa Voltİz kataloqu.
    Gözlənilən qənaət — M&V-nin ehtiyatlı–gözlənilən ssenarisi (episode_breakdown), yeni rəqəm yoxdur."""
    kat = read_katalog(data_dir)
    tariff = float(mv_data.get("tariff_azn") or 0.0)
    ep = {r["no"]: r for r in mv_data.get("episode_breakdown", [])}
    cards = []
    for f in findings:
        cat = FAULT_CATALOG.get(f.code, {})
        e = kat["items"].get(f.code) or {}
        team = bool(e.get("menbe"))
        src = "komanda faylı" if team else ("şablon (mənbə gözlənilir)" if e else "Voltİz kataloqu")

        def pick(key: str, fallback: Any) -> tuple[Any, str]:
            v = e.get(key)
            return (v, src) if v else (fallback, "Voltİz kataloqu")

        kime, kime_src = pick("kime", f.owner or cat.get("owner", ""))
        todo, todo_src = pick("ne_etmeli", list(f.checklist or cat.get("checklist", [])))
        lag = int(cat.get("lag_days", f.lag_days or 0))
        when, when_src = pick("ne_vaxt", f"Xəbərdarlıqdan sonra {lag} gün ərzində (kataloqdakı reaksiya müddəti)" if lag else "")
        check, check_src = pick("nece_yoxlanir", DEFAULT_CHECK)
        r = ep.get(f.no, {})
        cons, base = r.get("avoided_cons_kwh"), r.get("avoided_base_kwh")
        cards.append({
            "no": f.no, "code": f.code, "kime": kime, "ne_etmeli": todo, "ne_vaxt": when, "nece_yoxlanir": check,
            "qoruyucu_qayda": cat.get("guardrail", f.guardrail), "menbe": e.get("menbe", ""),
            "source": {"kime": kime_src, "ne_etmeli": todo_src, "ne_vaxt": when_src, "nece_yoxlanir": check_src},
            "waste_kwh": round(float(f.waste_kwh), 1),
            "saving": None if cons is None else {
                "cons_kwh": cons, "base_kwh": base,
                "cons_azn": round(cons * tariff, 1), "base_azn": round((base or 0.0) * tariff, 1),
            },
            "prov": {"waste_kwh": ["olculub"], "saving": ["olculub", "model"]},
        })
    return {"katalog": {k: v for k, v in kat.items() if k != "items"}, "cards": cards}
