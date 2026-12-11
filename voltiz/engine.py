"""Aşkarlama mühərriki seçimi və EnerjiGöz adapteri (T11 — P1 Variant C: bir mühərrik, bir rəqəm).

VOLTIZ_ENGINE=enerjigoz (defolt) — tapıntılar `voltiz/engine_eg/` (main-dəki EnerjiGöz mühərrikinin dəyişdirilməmiş kopyası)
                                    ilə tapılır: dövr, günün hissəsi, kVt·s, kod, səbəb, sübut, əminlik main ilə eynidir.
VOLTIZ_ENGINE=voltiz              — Voltİz-in köhnə 6 detektorlu mühərriki (ehtiyat).

Hər iki halda nəticə eyni `ForensicsBundle` sxemindədir (forensics.build_bundle): qrafiklər (gün ərzində profil, hava ilə əlaqə),
M&V aktları və 3D Voltİz baza modeli ilə həmin epizodlar üzərində hesablanır.

Sürət: EnerjiGöz baza modelinin grid axtarışı (`engine_eg.baseline._search`) Voltİz-in proses hovuzunda paralel hesablanır —
hər (Th, Tc) nöqtəsinin itkisi eyni funksiyalarla (`_design`, `_bisquare`) hesablanır, ən yaxşı nöqtə orijinal sıra ilə seçilir.
Kopyalanmış fayllar dəyişdirilmir; əvəzləmə yalnız modul atributudur. VOLTIZ_SERIAL=1 — ardıcıl (orijinal funksiya).
Nəticə diskdə keşlənir (data/model_cache/eg_<açar>.json; açar = data + mühərrik kodu + bina parametrləri); VOLTIZ_MODEL_CACHE=0 söndürür.
"""
from __future__ import annotations

import hashlib
import json
import re
import logging
import os
from concurrent.futures import FIRST_EXCEPTION, wait
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import baseline as vb
from . import forensics
from .engine_eg import SOURCE_COMMIT
from .engine_eg import baseline as eg_baseline
from .engine_eg import building as eg_building
from .engine_eg import findings as eg_findings
from .ingest import BuildingDataset

_LOG = logging.getLogger("voltiz")
ENGINES = ("enerjigoz3", "enerjigoz", "voltiz")
DEFAULT_ENGINE = "enerjigoz"
EG_CACHE_FORMAT = 1
_ROOT = Path(__file__).resolve().parent.parent
EG_CACHE_DIR = _ROOT / "data" / "model_cache"

# Voltİz avadanlıq açarları → EnerjiGöz qrupları (paylar yalnız fiziki izah mətnində istifadə olunur)
_SHARE_MAP = {"chiller_vrf": "cooling", "ahu_vav": "ahu", "boiler_pumps": "heating",
              "heaters_plugs": "plug", "lighting_it": "light", "server_ac": "server"}


def engine_name(override: str | None = None) -> str:
    name = (override or os.environ.get("VOLTIZ_ENGINE", "") or DEFAULT_ENGINE).strip().lower()
    if name not in ENGINES:
        _LOG.warning("engine: naməlum VOLTIZ_ENGINE=%r → %s", name, DEFAULT_ENGINE)
        return DEFAULT_ENGINE
    return name


def engine_info() -> dict[str, Any]:
    return {"active": engine_name(), "choices": list(ENGINES), "enerjigoz_source_commit": SOURCE_COMMIT[:7],
            "v3": {"auto_for": V3_FILE_MARK, "enabled": v3_enabled()}}


# demo-11: EnerjiGöz v3 mühərriki (voltiz/engine_v3/ — İlkinin 11.12 paketi, dəyişdirilmədən kopya).
# Defolt: yalnız münsiflərin v3 dataseti üçün (fayl adında V3_FILE_MARK); A/B binaları köhnə mühərriklə qalır.
# VOLTIZ_ENGINE=enerjigoz3 — bütün binalar v3; VOLTIZ_ENGINE=enerjigoz | voltiz — v3 heç yerdə (geri qaytarma); VOLTIZ_V3=0 — eyni.
V3_FILE_MARK = "ENERGY_AI_HACKATHON_v3"
V3_CACHE_FORMAT = 1
_V3_COLS = ("ts", "date", "h", "kwh", "temp", "occ", "work")


def v3_enabled() -> bool:
    env = os.environ.get("VOLTIZ_ENGINE", "").strip().lower()
    return env not in ("enerjigoz", "voltiz") and os.environ.get("VOLTIZ_V3", "1").strip() != "0"


def use_v3(bds: BuildingDataset, override: str | None = None) -> bool:
    name = (override or os.environ.get("VOLTIZ_ENGINE", "")).strip().lower()
    if name == "enerjigoz3":
        return True
    if name in ("enerjigoz", "voltiz") or not v3_enabled():
        return False
    return V3_FILE_MARK.lower() in (getattr(bds, "source_filename", "") or "").lower()


def _v3_code_hash() -> str:
    h = hashlib.sha256()
    for f in sorted((Path(__file__).resolve().parent / "engine_v3").glob("*.py")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _v3_rows(bds: BuildingDataset) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """v3 körpüsünün sətirləri (VOLTIZ eg_rows formatı) + qənaət ssenariləri; diskdə keşlənir (v3_<açar>.json)."""
    from .engine_v3 import voltiz_bridge
    df = bds.df[list(_V3_COLS)].copy()
    key = None
    if vb.model_cache_enabled():
        h = hashlib.sha256()
        h.update(f"v3|{V3_CACHE_FORMAT}|{bds.building_name}|".encode())
        h.update(_v3_code_hash().encode())
        h.update(pd.util.hash_pandas_object(df, index=False).values.tobytes())
        key = h.hexdigest()[:24]
        fp = EG_CACHE_DIR / f"v3_{key}.json"
        if fp.exists():
            try:
                d = json.loads(fp.read_text(encoding="utf-8"))
                rows = d["rows"]
                for r in rows:
                    for k in ("start", "end", "alarm"):
                        r[k] = pd.Timestamp(r[k])
                return rows, d["summary"]
            except Exception as exc:
                _LOG.warning("engine: v3 keşi oxunmadı (%s)", exc)
    rows, res = voltiz_bridge.rows(df, bds.building_name)
    summary = []
    try:
        for rec in res.summary.to_dict("records"):
            summary.append({k: (v.item() if hasattr(v, "item") else v) for k, v in rec.items()})
    except Exception as exc:
        _LOG.warning("engine: v3 qənaət ssenariləri oxunmadı (%s)", exc)
    if key:
        try:
            EG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            out = [{**r, **{k: pd.Timestamp(r[k]).isoformat() for k in ("start", "end", "alarm")}} for r in rows]
            tmp = EG_CACHE_DIR / f"v3_{key}.tmp"
            tmp.write_text(json.dumps({"rows": out, "summary": summary}, ensure_ascii=False, default=str), encoding="utf-8")
            tmp.replace(EG_CACHE_DIR / f"v3_{key}.json")
        except Exception as exc:
            _LOG.warning("engine: v3 keşi yazılmadı (%s)", exc)
    return rows, summary


def run_forensics_v3(bds: BuildingDataset, model: vb.BaselineModel) -> forensics.ForensicsBundle:
    """EnerjiGöz v3: sətirlər olduğu kimi (tarix, hissə, kVt·s, səbəb, sübut) — Voltİz düzəliş qatları (raw) və T35 işləmir."""
    hourly, aux = forensics.prepare_hourly(bds, model)
    rows, summary = _v3_rows(bds)
    for r in rows:
        if r["code"] not in forensics.FAULT_CATALOG:
            raise KeyError(f"EnerjiGöz v3 kodu Voltİz kataloqunda yoxdur: {r['code']}")
    bundle = forensics.build_bundle([dict(r) for r in rows], hourly, aux, bds, raw=True)
    bundle.engine = "enerjigoz3"
    bundle.engine_cut = None
    bundle.engine_summary = summary
    return bundle


# --- paralel grid axtarışı -------------------------------------------------------------------------
_ORIG_SEARCH = eg_baseline._search


def _eg_scores(h: np.ndarray, occ: np.ndarray, temp: np.ndarray, y: np.ndarray, keep: np.ndarray,
               hours: list, pairs: list[tuple[float, float]]) -> list[float]:
    """İşçi: orijinal `_search`-in bir nöqtə üçün gövdəsi (eyni funksiyalar, eyni sıra)."""
    sub = pd.DataFrame({"h": h, "occ": occ, "temp": temp})
    out = []
    for th, tc in pairs:
        X = eg_baseline._design(sub, hours, th, tc)
        beta, s = eg_baseline._bisquare(X, y, keep.astype(float), it=10)
        r = (y - X @ beta)[keep]
        out.append(np.mean(np.minimum(r ** 2, (4 * s) ** 2)))
    return out


def _search_parallel(sub, hours, y, keep, grid_h, grid_c, best=None):
    pairs = [(th, tc) for th in grid_h for tc in grid_c if not tc <= th]
    pool = None if (vb.serial_forced() or len(pairs) < 8) else vb._get_pool()
    if pool is None:
        return _ORIG_SEARCH(sub, hours, y, keep, grid_h, grid_c, best)
    w = max(1, vb.POOL_STATS.get("workers") or 1)
    size = -(-len(pairs) // w)
    args = (sub.h.values, sub.occ.values, sub.temp.values, y, keep, hours)
    try:
        futs = [pool.submit(_eg_scores, *args, pairs[i:i + size]) for i in range(0, len(pairs), size)]
        done, not_done = wait(futs, timeout=vb._POOL_TIMEOUT_S, return_when=FIRST_EXCEPTION)
        for f in done:
            if f.exception() is not None:
                raise f.exception()
        if not_done:
            raise TimeoutError("EnerjiGöz grid axtarışı vaxtında bitmədi")
        scores: list[float] = []
        for f in futs:
            scores.extend(f.result())
        if len(scores) != len(pairs):
            raise RuntimeError("işçi cavabının uzunluğu uyğun deyil")
    except Exception as exc:  # hovuz pozulsa — ardıcıl (eyni nəticə)
        vb._disable_pool(f"EnerjiGöz: {type(exc).__name__}: {exc}")
        return _ORIG_SEARCH(sub, hours, y, keep, grid_h, grid_c, best)
    for (th, tc), sc in zip(pairs, scores):  # orijinal sıra və müqayisə
        if best is None or sc < best[0]:
            best = (sc, th, tc)
    return best


eg_baseline._search = _search_parallel


# --- keş ---------------------------------------------------------------------------------------------
def _eg_code_sha() -> str:
    h = hashlib.sha256()
    for p in sorted((Path(__file__).parent / "engine_eg").glob("*.py")) + [Path(__file__)]:
        h.update(p.name.encode())
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def _cache_key(df: pd.DataFrame, bld: eg_building.Building) -> str:
    parts = (f"format={EG_CACHE_FORMAT}", f"data={vb._data_sha256(df)}", f"code={_eg_code_sha()}", f"numpy={np.__version__}",
             f"bld={bld.area_m2!r},{bld.floors},{bld.rooms_per_floor},{sorted(bld.shares.items())!r}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _rows_to_json(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = dict(r)
        for k in ("start", "end", "alarm"):
            d[k] = pd.Timestamp(d[k]).isoformat()
        out.append(d)
    return out


def _rows_from_json(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = dict(r)
        for k in ("start", "end", "alarm"):
            d[k] = pd.Timestamp(d[k])
        out.append(d)
    return out


# --- EnerjiGöz cədvəli → Voltİz namizədləri ------------------------------------------------------------
def _eg_building(bds: BuildingDataset) -> eg_building.Building:
    bld = eg_building.Building(area_m2=float(bds.area_m2), floors=int(bds.floors), rooms_per_floor=int(bds.rooms_per_floor))
    shares = {_SHARE_MAP[k]: float(v) for k, v in (bds.equip_shares or {}).items() if k in _SHARE_MAP}
    if len(shares) >= 4:
        tot = sum(shares.values()) or 1.0
        bld.shares = {g: v / tot for g, v in shares.items()}
        bld.shares_source = bds.equip_source
    return bld


def eg_rows(bds: BuildingDataset) -> list[dict[str, Any]]:
    """EnerjiGöz `findings.analyze` → sadə sətirlər (kod, dövr, hissə, saatlar, kVt·s, səbəb, sübut, əminlik, xəbərdarlıq günü)."""
    return eg_rows_cut(bds)[0]


def _eg_cut(df: pd.DataFrame, bld: eg_building.Building) -> dict[str, Any]:
    """T31b: mühərrik > 25 tapıntını sübut balına görə (findings.py: score = S + zmax/2) SƏSSİZ kəsir. Kəsilmə məlumatı
    mühərrikə toxunmadan: analyze max_rows=∞ ilə bir dəfə də işləyir — max_rows yalnız sondakı head(max_rows)-a təsir edir,
    deməli ən yüksək balı olan 25 sətir əsas nəticə ilə eynidir; burada yalnız say və kəsilənlərin kVt·s-i götürülür."""
    tab = eg_findings.analyze(df, bld=bld, max_rows=10 ** 9).table
    n, lim = int(len(tab)), forensics.OFFICIAL_MAX_ROWS
    rest = tab.sort_values("score", ascending=False).iloc[lim:] if n > lim else tab.iloc[0:0]
    return {"cemi": n, "kesildi": int(len(rest)), "kwh": round(float(rest["kwh"].sum()), 1), "qayda": "mühərrikin sübut balı (S + z/2)"}


def eg_rows_cut(bds: BuildingDataset) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """eg_rows + kəsilmə məlumatı (T31b): nəticə < 25 sətirdirsə kəsilmə yoxdur (None); düz 25-dirsə `_eg_cut`."""
    df = bds.df[["ts", "date", "h", "kwh", "temp", "occ", "work"]].copy()
    bld = _eg_building(bds)
    key = None
    if vb.model_cache_enabled():
        key = _cache_key(df, bld)
        p = EG_CACHE_DIR / f"eg_{key}.json"
        if p.exists():
            try:
                payload = json.loads(p.read_text(encoding="utf-8"))
                rows = _rows_from_json(payload["rows"])
                if len(rows) < forensics.OFFICIAL_MAX_ROWS:
                    return rows, None
                if payload.get("cut") is None:
                    payload["cut"] = _eg_cut(df, bld)
                    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                return rows, payload["cut"]
            except Exception as exc:  # pozulmuş keş — yenidən hesabla
                _LOG.warning("engine: EnerjiGöz keşi oxunmadı (%s)", exc)
    fd = eg_findings.analyze(df, bld=bld)
    alarms = {}
    for s in fd.savings.itertuples():
        alarms[(pd.Timestamp(s.start), s.code)] = s.alarm
    rows = []
    for r in fd.table.itertuples():
        hours = [int(x) for x in str(r.hours).split(",") if x != ""]
        al = alarms.get((pd.Timestamp(r.start.date()), r.code))
        rows.append({
            "code": str(r.code),
            "start": pd.Timestamp(r.start),
            "end": pd.Timestamp(r.end),
            "alarm": pd.Timestamp(al) if al is not None else pd.Timestamp(r.start),
            "part": str(r.part),
            "hours": hours,
            "wd_in": bool(r.wd_in),
            "nw_in": bool(r.nw_in),
            "kwh": float(r.kwh),
            "mean_kw": float(r.mean_kw),
            "cause": str(r.cause),
            "evidence": str(r.evidence),
            "confidence": str(r.confidence),
        })
    cut = _eg_cut(df, bld) if len(rows) >= forensics.OFFICIAL_MAX_ROWS else None
    if key is not None:
        try:
            EG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            payload = {"format": EG_CACHE_FORMAT, "source_commit": SOURCE_COMMIT, "rows": _rows_to_json(rows)}
            if cut is not None:
                payload["cut"] = cut
            tmp = EG_CACHE_DIR / f"eg_{key}.tmp"
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            if _rows_from_json(json.loads(tmp.read_text(encoding="utf-8"))["rows"]) == rows:  # geri oxunuş eynidirsə
                tmp.replace(EG_CACHE_DIR / f"eg_{key}.json")
            else:
                tmp.unlink(missing_ok=True)
        except Exception as exc:
            _LOG.warning("engine: EnerjiGöz keşi yazılmadı (%s)", exc)
    return rows, cut


_MEANS_RE = re.compile(r"orta [0-9]+(?:\.[0-9]+)? kVt, iş günü gecəsi [0-9]+(?:\.[0-9]+)? kVt")
_GAP_RE = re.compile(r"həftə-həftə cütlənmiş fərq \+([0-9]+(?:\.[0-9]+)?) kVt")
# M3: mühərrikin «; otaq başına N Vt (M otaq)» əlavəsi (engine_eg/findings.py) şərti 12×55 bina ilə hesablanır —
# otaq sayı verilməyibsə sübutdan çıxır (rəqəmlər dəyişmir; engine_eg-ə toxunulmur)
_ROOM_RE = re.compile(r";\s*otaq başına [0-9]+(?:[.,][0-9]+)? Vt \([0-9]+ otaq\)")


def run_forensics_eg(bds: BuildingDataset, model: vb.BaselineModel) -> forensics.ForensicsBundle:
    hourly, aux = forensics.prepare_hourly(bds, model)
    rows, cut = eg_rows_cut(bds)
    items = []
    for r in rows:
        if r["code"] not in forensics.FAULT_CATALOG:
            raise KeyError(f"EnerjiGöz kodu Voltİz kataloqunda yoxdur: {r['code']}")
        it = dict(r)
        if not getattr(bds, "rooms_given", False):
            it["evidence"] = _ROOM_RE.sub("", it["evidence"])
        if it["code"] == "WEEKEND":
            # T13-0 P1: mətndəki iki orta ilə "fərq" eyni rəqəm deyil — mühərrikin fərqi həftə-həftə cütlənmişdir
            ev = it["evidence"].replace("; fərq +", "; həftə-həftə cütlənmiş fərq +", 1)
            # T14-2 P1: mühərrikin iş günü gecəsi ortası seçimsizdir (engine_eg/detect.py: bütün iş günü gecələri), mətn isə
            # "eyni hava və 2–6 nəfərlə" deyir → iki orta qrafiklə EYNİ seçimdən (forensics.weekend_night_compare) götürülür
            nc = forensics.weekend_night_compare(hourly, it["start"], it["end"])
            if nc:
                ev = _MEANS_RE.sub(f"orta {nc['nonwork_mean_kw']:.1f} kVt, iş günü gecəsi {nc['work_mean_kw']:.1f} kVt", ev, count=1)
            it["evidence"] = ev
        items.append(it)
    items = sorted(items[:forensics.OFFICIAL_MAX_ROWS], key=lambda x: (x["start"], 0 if x["part"] == "qeyri-iş günü" else 1))
    bundle = forensics.build_bundle(items, hourly, aux, bds)
    bundle = forensics.add_chronic_findings(bundle, bds)  # T35: xronik cədvəl israfı — mövcud sətirlərdən sonra
    bundle.engine = "enerjigoz"
    bundle.engine_cut = cut
    for f in bundle.findings:
        nc = (f.hourly_profile or {}).get("night_compare")
        if f.code == "WEEKEND" and nc:
            m = _GAP_RE.search(f.evidence_text)
            nc["engine_gap_kw"] = float(m.group(1)) if m else None
    return bundle
