"""T13-4: komanda faylları müqaviləsi — opsional fayllar, oxuyucu + validasiya + aydın xəbərdarlıq.

Fayl yoxdursa və ya boşdursa status "gozlenilir" olur və UI "komanda faylı gözlənilir" yazır: heç nə uydurulmur.
Sxem və nümunələr: docs/KOMANDA_FAYLLARI.md.

  data/norma/cihaz_normalari.csv   sistem_key, gosterici, norma_deyeri, vahid, menbe, qeyd
  data/norma/sensorlar.csv         israf_kodu, sensor, olcdu, yerlesme, texmini_qiymet_azn, menbe
  data/kalibrasiya/ferziyye.json   what-if diapazonları + menbe
  data/tovsiye/katalog.json        kod → {kime, ne_etmeli[], ne_vaxt, nece_yoxlanir, menbe}  (T13-3)
  data/qaz/qaz_parametrleri.json   F3-mini: qaz tarifi, qazanxana səmərəliliyi, kVt·s/m³ + mənbələr (VOLTIZ_QAZ=0 söndürür)
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
from pathlib import Path
from typing import Any

from .forensics import FAULT_CATALOG
from .ingest import CANONICAL_EQUIP

LOG = logging.getLogger("voltiz.komanda")

NORM_FILE = Path("norma") / "cihaz_normalari.csv"
SENSOR_FILE = Path("norma") / "sensorlar.csv"
FERZIYYE_FILE = Path("kalibrasiya") / "ferziyye.json"
KATALOG_FILE = Path("tovsiye") / "katalog.json"
QAZ_FILE = Path("qaz") / "qaz_parametrleri.json"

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
        raw = r.get("norma_deyeri", "")
        val = _num(raw)
        if raw and val is None:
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
        nv = it["norma_deyeri"]  # None → "norma tapılmadı" (T17-1)
        out.append({**it, "sim_value": round(sim, 2) if sim is not None else None,
                    "diff_pct": round(100.0 * (sim - nv) / nv, 1) if sim is not None and nv else None,
                    "prov": {"sim_value": prov, "norma_deyeri": ["norma"], "diff_pct": prov + ["norma"] if prov else []}})
    return out


# T17-2: "Norma ilə müqayisə" — illik kVt·s/m² üzrə. ECON 19-da fan + nasos + idarəetmə bir qrupdur:
# ahu_vav normasını ahu_vav + boiler_pumps cəmi ilə müqayisə edirik. orta_vt_m2 sətirləri illiyə çevrilmir — yalnız mətn.
NORM_GROUPS = [
    {"key": "chiller_vrf", "label": "Soyutma (çiller/VRF)", "systems": ["chiller_vrf"], "note": ""},
    {"key": "ahu_vav", "label": "Ventilyasiya + isitmə nasosları", "systems": ["ahu_vav", "boiler_pumps"],
     "note": "ECON 19-da fan + nasos + idarəetmə birlikdədir — ona görə AHU və isitmə nasoslarının cəmi müqayisə olunur"},
]
NORM_TEXT_ONLY = "orta_vt_m2"


def _norm_level(qeyd: str) -> str:
    q = (qeyd or "").strip().lower()
    if q.startswith("yaxşı"):
        return "yaxşı təcrübə"
    if q.startswith("tipik"):
        return "tipik"
    if q.startswith("normativ"):
        return "normativ maksimum"
    return ""


def norm_panel(norms: dict[str, Any], twin_data: dict[str, Any]) -> dict[str, Any]:
    """Bina üzrə "Norma ilə müqayisə" paneli. Simulyasiya dəyəri = faktiki illik × alt-sayğac payı ÷ sahə (equipment_table)."""
    area = float(twin_data["building_meta"]["area_m2"]) or 1.0
    eq = {r["system_key"]: float(r.get("annual_kwh", 0.0)) for r in twin_data.get("equipment_table", [])}
    items = norms.get("items", [])
    grouped = {s for g in NORM_GROUPS for s in g["systems"]}
    groups = []
    for g in NORM_GROUPS:
        refs = [it for it in items if it["sistem_key"] == g["key"] and it["gosterici"] == "illik_kvts_m2" and it["norma_deyeri"] is not None]
        if not refs:
            continue
        sim = sum(eq.get(s, 0.0) for s in g["systems"]) / area
        refs = sorted(refs, key=lambda it: it["norma_deyeri"])
        typical = max(it["norma_deyeri"] for it in refs)
        groups.append({
            "key": g["key"], "label": g["label"], "systems": g["systems"], "note": g["note"],
            "sim_value": round(sim, 1), "unit": "kVt·s/m²·il",
            "norms": [{"value": it["norma_deyeri"], "level": _norm_level(it["qeyd"]), "menbe": it["menbe"], "qeyd": it["qeyd"]} for it in refs],
            "below_typical": sim <= typical,
            "prov": {"sim_value": ["olculub", "pay", "giris"], "norms": ["norma"]},
        })
    text_only = [{"sistem_key": it["sistem_key"], "value": it["norma_deyeri"], "vahid": it["vahid"], "level": _norm_level(it["qeyd"]),
                  "menbe": it["menbe"], "qeyd": it["qeyd"]}
                 for it in items if it["gosterici"] == NORM_TEXT_ONLY and it["norma_deyeri"] is not None]
    not_found = [{"sistem_key": it["sistem_key"], "gosterici": it["gosterici"], "qeyd": it["qeyd"], "in_group": it["sistem_key"] in grouped}
                 for it in items if it["norma_deyeri"] is None]
    if not groups:
        title = ""
    elif all(g["below_typical"] for g in groups):
        title = "İllik həcm normadan yaxşıdır — israf vaxtdadır (gecə/həftəsonu)"
    else:
        title = "İllik həcm tipik normadan yüksəkdir — sistemlərin özünə baxmaq lazımdır"
    return {"title": title, "groups": groups, "text_only": text_only, "not_found": not_found,
            "note": "Normalar Böyük Britaniya / ABŞ ofisləri üçündür (mənbəyə bax); Bakının isti yayı soyutma yükünü artırır. "
                    "Bizim dəyər — faktiki illik sərfiyyatın alt-sayğac payı ilə bölünməsidir (simulyasiya), m²-yə bölünüb."}


# T17-4: sensor qiyməti — vahid qiymət, quraşdırmasız, AMB məzənnəsi ilə 09.12.2026
SENSOR_PRICE_NOTE = "vahid qiymət, quraşdırmasız, AMB 09.12.2026"
SENSOR_NO_PRICE = "mövcud BMS nöqtəsi"
SENSORS_PER_CARD = 2


def sensors_for(code: str, sensors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**s, "price_text": (f"≈ {s['texmini_qiymet_azn']:.0f} AZN ({SENSOR_PRICE_NOTE})" if s["texmini_qiymet_azn"] is not None
                                 else SENSOR_NO_PRICE)}
            for s in sensors if s["israf_kodu"] == code][:SENSORS_PER_CARD]


# F3-mini: qaz parametrləri (yalnız HEATER kartı üçün). İsitmə nasoslarının elektrik kVt·s-i QAZA ÇEVRİLMİR.
QAZ_KEYS = ("qaz_tarifi_azn_m3", "qaz_kvts_per_m3")


def qaz_enabled() -> bool:
    return os.environ.get("VOLTIZ_QAZ", "1").strip().lower() not in ("0", "false", "no", "yox")


def read_qaz(data_dir: Path) -> dict[str, Any]:
    path = Path(data_dir) / QAZ_FILE
    if not path.exists():
        return {**_status(path, [], []), "values": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except Exception as exc:  # noqa: BLE001
        return {**_status(path, [], [f"{path.name}: JSON oxunmadı ({exc})"]), "status": "xeta", "values": {}}
    warnings: list[str] = []
    vals: dict[str, Any] = {}
    for k in QAZ_KEYS:
        v = _num(data.get(k))
        if v is None or v <= 0:
            warnings.append(f"{path.name}: '{k}' müsbət rəqəm olmalıdır")
        vals[k] = v
    eff = data.get("qazanxana_seb_eff") if isinstance(data.get("qazanxana_seb_eff"), dict) else {}
    vals["eta"] = _num(eff.get("tipik"))
    if vals["eta"] is None or not 0 < vals["eta"] <= 1.1:
        warnings.append(f"{path.name}: 'qazanxana_seb_eff.tipik' 0–1.1 aralığında olmalıdır")
    for k in ("tarif_menbe", "seb_menbe", "kvts_menbe"):
        if not str(data.get(k) or "").strip():
            warnings.append(f"{path.name}: '{k}' boşdur")
    if warnings:
        for w in warnings:
            LOG.warning("komanda faylı: %s", w)
        return {**_status(path, [], warnings), "status": "xeta", "values": {}}
    vals["eta_variants"] = {k: _num(v) for k, v in eff.items()}
    vals["menbe"] = {"tarif": data["tarif_menbe"], "seb": data["seb_menbe"], "kvts": data["kvts_menbe"]}
    if data.get("co2_kq_per_m3") is not None:
        vals["co2_kq_per_m3"] = _num(data.get("co2_kq_per_m3"))
        vals["menbe"]["co2"] = str(data.get("co2_menbe") or "")
    return {**_status(path, list(QAZ_KEYS), []), "values": vals}


def heater_gas(waste_kwh: float, tariff_azn: float, qaz: dict[str, Any]) -> dict[str, Any] | None:
    """F3-mini: fərdi elektrik qızdırıcısının istiliyi ↔ qazanxana istiliyi (fərziyyə).
    Qızdırıcılar söndürülsə otaq yenə qazanxana ilə isidilməlidir: xalis qənaət alt = X·(tarif − qaz_tarifi/(η·kVt·s/m³)), üst = X·tarif."""
    v = qaz.get("values") or {}
    if not v or not tariff_azn:
        return None
    gas_heat = v["qaz_tarifi_azn_m3"] / (v["eta"] * v["qaz_kvts_per_m3"])
    x = float(waste_kwh)
    return {
        "x_kwh": round(x, 1),
        "el_heat_azn_kwh": round(tariff_azn, 3),
        "gas_heat_azn_kwh": round(gas_heat, 4),
        "eta": v["eta"],
        "ratio": round(tariff_azn / gas_heat, 1),
        "net_low_azn": round(x * (tariff_azn - gas_heat), 1),
        "net_high_azn": round(x * tariff_azn, 1),
        "text": (f"Elektrik qızdırıcının istiliyi {tariff_azn:.3f} AZN/kVt·s, qazanxana istiliyi ≈{gas_heat:.3f} "
                 f"(η={v['eta']:.2f}) — {tariff_azn / gas_heat:.1f}× baha"),
        "menbe": v["menbe"],
        "prov": {"net_low_azn": ["olculub", "ferziyye"], "net_high_azn": ["olculub"], "gas_heat_azn_kwh": ["ferziyye"]},
    }


def team_files(data_dir: Path, twin_data: dict[str, Any] | None = None, finding_codes: list[str] | None = None) -> dict[str, Any]:
    norms = read_norms(data_dir)
    sensors = read_sensors(data_dir)
    ferz = read_ferziyye(data_dir)
    kat = read_katalog(data_dir)
    qaz = read_qaz(data_dir)
    codes = set(finding_codes or [])
    return {
        "files": {"cihaz_normalari": {k: v for k, v in norms.items() if k != "items"},
                  "sensorlar": {k: v for k, v in sensors.items() if k != "items"},
                  "ferziyye": {k: v for k, v in ferz.items() if k != "values"},
                  "katalog": {k: v for k, v in kat.items() if k != "items"},
                  "qaz": {k: v for k, v in qaz.items() if k != "values"}},
        "norms": norm_compare(norms, twin_data) if twin_data else [],
        "norm_panel": norm_panel(norms, twin_data) if twin_data else None,
        "sensors": [s for s in sensors["items"] if not codes or s["israf_kodu"] in codes],
        "ferziyye": ferz.get("values", {}),
        "ferziyye_menbe": ferz.get("menbe", ""),
        "gosterici": GOSTERICI,
    }


DEFAULT_CHECK = ("Tədbir tarixini və icraçını İnsident bölməsinə yazın — M&V sayğacın normala qayıtmasını ölçəcək "
                 "(IPMVP Seçim C, bütöv bina sayğacı).")


def owner_and_steps(code: str, fallback_owner: str, fallback_steps: list[str], data_dir: Path,
                    kat: dict[str, Any] | None = None) -> dict[str, Any]:
    """T19-d: məsul və yoxlama siyahısı — konsol (app.js T18) ilə EYNİ qayda: komanda kataloqunda (menbe dolu) varsa
    oradan, yoxdursa insidentin/tapıntının öz dəyəri. Yalnız göstərmə/mesaj qatı: insident datası dəyişmir."""
    kat = kat if kat is not None else read_katalog(data_dir)
    e = kat["items"].get(code) or {}
    team = bool(e.get("menbe"))
    kime = e.get("kime") if team and e.get("kime") else fallback_owner
    steps = list(e.get("ne_etmeli") or []) if team and e.get("ne_etmeli") else list(fallback_steps or [])
    return {"kime": kime, "ne_etmeli": steps, "source": "komanda faylı" if team else "Voltİz kataloqu"}


def recommendation_cards(findings: list[Any], mv_data: dict[str, Any], data_dir: Path) -> dict[str, Any]:
    """T13-3: hər tapıntı üçün işçi kartı. Mətn: data/tovsiye/katalog.json (menbe doludursa), yoxdursa Voltİz kataloqu.
    Gözlənilən qənaət — M&V-nin ehtiyatlı–gözlənilən ssenarisi (episode_breakdown), yeni rəqəm yoxdur."""
    kat = read_katalog(data_dir)
    sensors = read_sensors(data_dir)["items"]
    qaz = read_qaz(data_dir) if qaz_enabled() else {}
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
            "sensors": sensors_for(f.code, sensors),
            "qaz": heater_gas(f.waste_kwh, tariff, qaz) if (f.code == "HEATER" and qaz) else None,
            "saving": None if cons is None else {
                "cons_kwh": cons, "base_kwh": base,
                "cons_azn": round(cons * tariff, 1), "base_azn": round((base or 0.0) * tariff, 1),
            },
            "prov": {"waste_kwh": ["olculub"], "saving": ["olculub", "model"]},
        })
    return {"katalog": {k: v for k, v in kat.items() if k != "items"}, "cards": cards, "qaz_enabled": qaz_enabled(),
            "sensor_price_note": SENSOR_PRICE_NOTE}
