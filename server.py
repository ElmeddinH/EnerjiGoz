#!/usr/bin/env python3
"""Voltİz Enterprise — Starlette + Uvicorn REST API və Oflayn Analitik İş Masası Serveri."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import multiprocessing
import os
from pathlib import Path
import threading
import time
import traceback
from typing import Any

import numpy as np
import pandas as pd
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from voltiz import baseline, bina_qur, chat, exporter, forensics, ingest, komanda, live, mv_esco, portfel, storage, tehvil, telegram_gateway, twin, whatsapp_gateway
from voltiz import engine as voltiz_engine

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
BINA_CACHE_DIR = DATA_DIR / "bina_cache"   # parametrik 3D bina keşi (gitignore)
PORTFEL_DIR = DATA_DIR / "portfel"  # DEMO portfel (T6): scripts/portfel_qur.py yazır (gitignore)
MODEL_CACHE_DIR = DATA_DIR / "model_cache"  # baza modeli parametrləri keşi (gitignore; VOLTIZ_MODEL_CACHE=0 söndürür)
_BINA_LOCK = threading.Lock()
# T19-e: tüstü testi / nümayiş serveri ayrı bazada və portda (data/voltiz.db-yə toxunmur). Defolt dəyərlər əvvəlki kimidir.
#   VOLTIZ_DB (SQLite yolu) · VOLTIZ_PORT (8090) · VOLTIZ_LOG_DIR (logs/) · VOLTIZ_UPLOAD_DIR (data/uploads) · VOLTIZ_DEFAULTS=0 (A/B açılmır)
UPLOAD_DIR = Path(os.environ.get("VOLTIZ_UPLOAD_DIR") or (DATA_DIR / "uploads"))
DEFAULTS_ENABLED = os.environ.get("VOLTIZ_DEFAULTS", "1").strip() != "0"
STATIC_DIR = ROOT / "static"
# baseline proses hovuzunun işçisi (spawn) bu modulu yenidən import edir (__mp_main__ kimi):
# orada SQLite, log faylı və bootstrap işə düşməməlidir
_IN_POOL_WORKER = multiprocessing.current_process().name != "MainProcess"
STORE = None if _IN_POOL_WORKER else storage.OperationalStore(Path(os.environ.get("VOLTIZ_DB") or (DATA_DIR / "voltiz.db")))

LOG_DIR = Path(os.environ.get("VOLTIZ_LOG_DIR") or (ROOT / "logs"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Server və brauzer xətaları fayla yazılır ki, Claude Code / mühəndis onları oxuya bilsin (logs/ gitignore-dadır)
LOG = logging.getLogger("voltiz")
if not LOG.handlers and not _IN_POOL_WORKER:
    LOG.setLevel(logging.INFO)
    _fh = RotatingFileHandler(LOG_DIR / "server.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(_fh)
CLIENT_LOG = LOG_DIR / "client_errors.log"

# Yaddaşda təhlil olunmuş iş mühiti keşi (ws_id -> {bds, model, bundle, twin_data})
WORKSPACE_CACHE: dict[str, dict[str, Any]] = {}


DEFAULT_WS_IDS = ("a_binasi_2025", "b_binasi_demo", "munsif_v3")  # demo-11: münsiflərin binası (v3) siyahıda hazır


def _bootstrap_default_workspaces(force: bool = False) -> None:
    if not (DEFAULTS_ENABLED or force):
        return
    defaults = [
        (
            "a_binasi_2025",
            "A binası — İnzibati Mərkəz (2025)",
            DATA_DIR / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx",
            DATA_DIR / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx",
            18600.0, 12, 55,
        ),
        (
            "b_binasi_demo",
            "B binası — Regional Korpus (Sınaq)",
            DATA_DIR / "demo_B_binasi.csv",
            None,
            12400.0, 8, 40,
        ),
        (
            # demo-11: münsiflərin yeni dataseti (10.12.2026); sahə v3 faylından, mərtəbə/otaq təşkilatçının göstərişi ilə
            "munsif_v3",
            "Münsif binası — yeni dataset v3 (2025)",
            ROOT / "enerjigoz_v3" / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx",
            ROOT / "enerjigoz_v3" / "data" / "Avadanliqlar_Uzre_Illik_Istehlak_2025_v3.xlsx",
            27900.0, 12, 55,
        ),
    ]
    for ws_id, name, d_path, eq_path, area, fl, rm in defaults:
        if d_path.exists():
            STORE.upsert_workspace(
                ws_id=ws_id,
                name=name,
                data_path=str(d_path),
                equip_path=str(eq_path) if (eq_path and eq_path.exists()) else None,
                area_m2=area,
                floors=fl,
                rooms_per_floor=rm,
            )


# Təhlilin gedişi (/api/health → "analysis"): ws_id → {stage, step, elapsed_s | seconds | error}
#   stage: queued (növbədə) · running (hesablanır) · ready (hazır) · error (xəta)
ANALYSIS_STATE: dict[str, dict[str, Any]] = {}
_ANALYSIS_STATE_LOCK = threading.Lock()
# Hər iş mühiti üçün bir kilid: eyni datasetə gələn paralel sorğular təhlili bir dəfə gözləyir
_WS_LOCKS: dict[str, threading.Lock] = {}
_WS_LOCKS_GUARD = threading.Lock()


def _ws_lock(ws_id: str) -> threading.Lock:
    with _WS_LOCKS_GUARD:
        return _WS_LOCKS.setdefault(ws_id, threading.Lock())


def _set_stage(ws_id: str, stage: str, step: str | None = None, **extra: Any) -> None:
    with _ANALYSIS_STATE_LOCK:
        prev = ANALYSIS_STATE.get(ws_id, {})
        started = prev.get("_t0") if stage == "running" and prev.get("stage") == "running" else time.perf_counter()
        ANALYSIS_STATE[ws_id] = {"stage": stage, "step": step, "_t0": started, **extra}


def analysis_snapshot() -> dict[str, dict[str, Any]]:
    now = time.perf_counter()
    out = {}
    with _ANALYSIS_STATE_LOCK:
        for ws_id, st in ANALYSIS_STATE.items():
            item = {k: v for k, v in st.items() if not k.startswith("_")}
            if st["stage"] == "running":
                item["elapsed_s"] = round(now - st["_t0"], 1)
            out[ws_id] = item
    return out


def _get_analyzed_workspace(ws_id: str) -> dict[str, Any]:
    ctx = WORKSPACE_CACHE.get(ws_id)
    if ctx is not None:
        return ctx
    with _ws_lock(ws_id):
        ctx = WORKSPACE_CACHE.get(ws_id)  # kilidi gözləyərkən başqa sorğu artıq hesablaya bilər
        if ctx is not None:
            return ctx
        ws_meta = STORE.get_workspace(ws_id)
        if not ws_meta:
            raise KeyError(f"İş mühiti tapılmadı: {ws_id}")
        t0 = time.perf_counter()
        try:
            _set_stage(ws_id, "running", "Data oxunur")
            bp = _bina_params(ws_meta)
            bds = ingest.load_building_dataset(
                ws_meta["data_path"],
                equipment_path=ws_meta.get("equip_path"),
                building_name=ws_meta["name"].split("—")[0].strip(),
                area_m2=bp["area_m2"],
                floors=bp["floors"],
                rooms_per_floor=bp["rooms_per_floor"],
            )
            _set_stage(ws_id, "running", "Baza modeli qurulur")
            model, cache_info = baseline.fit_baseline_cached(bds.df, MODEL_CACHE_DIR)
            _set_stage(ws_id, "running", "İsraf axtarılır")
            bundle = forensics.run_forensics(bds, model)
            _set_stage(ws_id, "running", "Avadanlıq simulyasiyası")
            series = twin.build_series(bds, model, bundle)
            twin_data = twin.simulate_equipment_and_twin(bds, model, bundle, series=series)
            STORE.sync_incidents(ws_id, bundle)
        except Exception as exc:
            _set_stage(ws_id, "error", error=f"{type(exc).__name__}: {exc}")
            raise
        ctx = {"meta": ws_meta, "bds": bds, "model": model, "bundle": bundle, "twin": twin_data, "series": series}
        WORKSPACE_CACHE[ws_id] = ctx
        secs = time.perf_counter() - t0
        _set_stage(ws_id, "ready", seconds=round(secs, 2), model_cache=cache_info["cache"])
        LOG.info("təhlil hazırdır: %s (%.2f san, model keşi: %s)", ws_id, secs, cache_info["cache"])
        return ctx


async def _analyzed(ws_id: str) -> dict[str, Any]:
    """Keşdədirsə dərhal; yoxdursa təhlil ayrı thread-də gedir ki, server başqa sorğulara cavab versin."""
    ctx = WORKSPACE_CACHE.get(ws_id)
    if ctx is not None:
        return ctx
    return await run_in_threadpool(_get_analyzed_workspace, ws_id)


def _prewarm_default_workspaces() -> None:
    """Server açılanda default iş mühitlərini arxa fonda əvvəlcədən təhlil edir (P3 addım 5)."""
    ids = [w["ws_id"] for w in STORE.list_workspaces() if w.get("ws_id") in DEFAULT_WS_IDS]
    for ws_id in ids:
        if ws_id not in WORKSPACE_CACHE:
            _set_stage(ws_id, "queued")

    def run() -> None:
        for ws_id in ids:
            try:
                _get_analyzed_workspace(ws_id)
            except Exception:  # noqa: BLE001
                LOG.error("arxa fon təhlili alınmadı: %s\n%s", ws_id, traceback.format_exc())

    threading.Thread(target=run, name="voltiz-prewarm", daemon=True).start()


async def index_page(request: Request) -> Response:
    return FileResponse(STATIC_DIR / "index.html")


async def api_list_workspaces(request: Request) -> JSONResponse:
    _bootstrap_default_workspaces()
    items = STORE.list_workspaces()
    token = telegram_gateway.load_bot_token(ROOT)
    return JSONResponse({
        "workspaces": items,
        "telegram": {
            "configured": bool(token),
            "masked_token": telegram_gateway.mask_token(token),
            "subscribers": STORE.list_tg_chats(),
        },
    })


async def api_upload_workspace(request: Request) -> JSONResponse:
    form = await request.form()
    up_file = form.get("dataset")
    if up_file is None or not hasattr(up_file, "read"):
        return JSONResponse({"error": "Dataset faylı (.xlsx və ya .csv) seçilməyib."}, status_code=400)
    raw = await up_file.read()
    orig_name = getattr(up_file, "filename", "uploaded.xlsx") or "uploaded.xlsx"
    suffix = Path(orig_name).suffix.lower() or ".xlsx"
    digest = hashlib.sha1(raw).hexdigest()[:10]
    ws_id = f"ws_{digest}"

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    saved_data = UPLOAD_DIR / f"{ws_id}{suffix}"
    saved_data.write_bytes(raw)

    eq_saved = None
    eq_file = form.get("equipment")
    if eq_file is not None and hasattr(eq_file, "read"):
        eq_bytes = await eq_file.read()
        if eq_bytes:
            eq_saved = UPLOAD_DIR / f"{ws_id}_equip.xlsx"
            eq_saved.write_bytes(eq_bytes)

    b_name = str(form.get("name") or Path(orig_name).stem).strip() or ws_id
    # T34: mərtəbə/otaq/sahə — formada boşdursa datasetin metadatasından, o da yoxdursa şərti defolt;
    # hər dəyər yoxlanır və sıxılır (qeyri-rəqəm/mənfi/5000 → 500 xətası və ya donma olmur)
    fmeta = ingest.read_building_meta(saved_data)

    def _pick(key: str):
        v = form.get(key)
        return v if v is not None and str(v).strip() != "" else fmeta.get(key)

    bp = bina_qur.sanitize_params(_pick("area_m2"), _pick("floors"), _pick("rooms_per_floor"), fmeta.get("rooms_total"))
    bina_info = json.dumps({"sertli": bp["sertli"], "qeydler": bp["qeydler"]}, ensure_ascii=False)
    area, floors, rooms = bp["area_m2"], bp["floors"], bp["rooms_per_floor"]

    try:
        STORE.upsert_workspace(ws_id, b_name, str(saved_data), str(eq_saved) if eq_saved else None, area, floors, rooms,
                               bina_info=bina_info)
        with _ws_lock(ws_id):
            WORKSPACE_CACHE.pop(ws_id, None)
        ctx = await _analyzed(ws_id)
        STORE.log_event(ws_id, "workspace_upload", f"Yeni dataset yükləndi: {orig_name} ({len(ctx['bds'].df)} saat)")
    except Exception as exc:
        LOG.exception("Yükləmə xətası: %s", orig_name)
        return JSONResponse({"error": f"Fayl oxunarkən xəta: {exc}"}, status_code=400)

    return JSONResponse({"ws_id": ws_id, "name": b_name, "verdict": ctx["bundle"].verdict,
                         "bina": {"area_m2": area, "floors": floors, "rooms_per_floor": rooms, **json.loads(bina_info)}})


async def api_dashboard(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)

    bds: ingest.BuildingDataset = ctx["bds"]
    model: baseline.BaselineModel = ctx["model"]
    bundle: forensics.ForensicsBundle = ctx["bundle"]
    iv_map = STORE.interventions_map(ws_id)
    mv_data = mv_esco.compute_mv_and_passport(bds, model, bundle, interventions=iv_map)

    h = bundle.hourly
    # Gündəlik aqreqasiya
    d_agg = h.groupby("date").agg(
        actual_kwh=("kwh", "sum"),
        baseline_kwh=("base", "sum"),
        excess_kwh=("res", "sum"),
        mean_temp=("temp", "mean"),
        max_occ=("occ", "max"),
    ).reset_index()

    # Aylıq normal vs israf bölgüsü
    m_df = h.assign(
        month=h["date"].dt.month,
        pos_waste=np.maximum(0.0, h["res"]),
    )
    m_df["normal_part"] = np.maximum(0.0, m_df["kwh"] - m_df["pos_waste"])
    m_agg = m_df.groupby("month", as_index=False)[["normal_part", "pos_waste"]].sum()

    # 24xN istilik xəritəsi (gün x saat qalıq kVt)
    hm_piv = h.pivot_table(index="h", columns="date", values="res", aggfunc="mean").reindex(range(24)).fillna(0.0)
    hm_dates = [pd.Timestamp(c).strftime("%Y-%m-%d") for c in hm_piv.columns]
    hm_z = [[round(float(val), 1) for val in row] for row in hm_piv.to_numpy()]

    # Son 30 gün və ya ən böyük israf pəncərəsi ətrafında saatlıq nümunə + tam saatlıq seriya (sıxılmış massivlərlə sürətli)
    hourly_compact = {
        "ts": [pd.Timestamp(t).strftime("%Y-%m-%d %H:%M") for t in h["ts"]],
        "actual_kw": [round(float(v), 1) for v in h["kwh"]],
        "baseline_kw": [round(float(v), 1) for v in h["base"]],
        "residual_kw": [round(float(v), 1) for v in h["res"]],
        "temp_c": [round(float(v), 1) for v in h["temp"]],
    }

    ann_kwh = float(h["kwh"].sum())
    tot_waste = sum(f.waste_kwh for f in bundle.findings)
    base_scen = next(s for s in mv_data["scenarios"] if s["key"] == "baza")
    cons_scen = next(s for s in mv_data["scenarios"] if s["key"] == "konservativ")
    v3s = {s.get("scenario"): s for s in (getattr(bundle, "engine_summary", None) or [])}
    if "baza" in v3s and "konservativ" in v3s:  # demo-11: EnerjiGöz v3 — qənaət kartı mühərrikin geriyə testindən
        cons_scen = {**cons_scen, "kwh": round(float(v3s["konservativ"]["total_kwh"]), 1),
                     "total_azn": round(float(v3s["konservativ"]["azn"]), 1)}
        base_scen = {**base_scen, "kwh": round(float(v3s["baza"]["total_kwh"]), 1),
                     "total_azn": round(float(v3s["baza"]["azn"]), 1)}

    payload: dict[str, Any] = {
        "ws_id": ws_id,
        "building": {
            "name": bds.building_name,
            "area_m2": bds.area_m2,
            "floors": bds.floors,
            "rooms_per_floor": bds.rooms_per_floor,
            "total_hours": len(h),
            "date_start": pd.Timestamp(h["date"].min()).strftime("%Y-%m-%d"),
            "date_end": pd.Timestamp(h["date"].max()).strftime("%Y-%m-%d"),
            "annual_kwh": round(ann_kwh, 1),
            "eui_kwh_m2": round(ann_kwh / max(bds.area_m2, 1.0), 2),
        },
        "kpis": {
            "verdict": bundle.verdict,
            "findings_count": len(bundle.findings),
            "detected_waste_kwh": round(tot_waste, 1),
            "detected_waste_pct": round(tot_waste / max(ann_kwh, 1.0) * 100.0, 2),
            "detected_waste_azn": round(tot_waste * forensics.TARIFF_COMMERCIAL, 1),
            "conservative_savings_kwh": cons_scen["kwh"],
            "conservative_savings_azn": cons_scen["total_azn"],
            "base_savings_kwh": base_scen["kwh"],
            "base_savings_azn": base_scen["total_azn"],
            "confirmed_acts": mv_data["acts_summary"]["confirmed"],
            "measurable_acts": mv_data["acts_summary"]["measurable"],
            "normalized_acts": mv_data["acts_summary"]["normalized"],
            "verified_acts": mv_data["acts_summary"]["verified"],
            "total_acts": mv_data["acts_summary"]["total"],
            "verified_savings_kwh": mv_data["acts_summary"]["verified_savings_kwh"],
            "verified_savings_azn": mv_data["acts_summary"]["verified_savings_azn"],
            "normalized_kwh": mv_data["acts_summary"]["normalized_kwh"],
            "normalized_azn": mv_data["acts_summary"]["normalized_azn"],
            "bes_current_grade": mv_data["passport"]["current_grade"],
            "bes_optimized_grade": mv_data["passport"]["optimized_grade"],
        },
        "model_validation": model.validation,
        "daily_series": {
            "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in d_agg["date"]],
            "actual_kwh": [round(float(v), 1) for v in d_agg["actual_kwh"]],
            "baseline_kwh": [round(float(v), 1) for v in d_agg["baseline_kwh"]],
            "excess_kwh": [round(float(v), 1) for v in d_agg["excess_kwh"]],
            "temp_c": [round(float(v), 1) for v in d_agg["mean_temp"]],
        },
        "hourly_series": hourly_compact,
        "monthly_breakdown": {
            "months": [int(m) for m in m_agg["month"]],
            "normal_kwh": [round(float(v), 0) for v in m_agg["normal_part"]],
            "waste_kwh": [round(float(v), 0) for v in m_agg["pos_waste"]],
        },
        "heatmap": {
            "dates": hm_dates,
            "hours": list(range(24)),
            "z": hm_z,
        },
        "findings_brief": [
            {
                "no": f.no,
                "code": f.code,
                "start": f.start.strftime("%Y-%m-%d"),
                "end": f.end.strftime("%Y-%m-%d"),
                "part": f.part,
                "waste_kwh": f.waste_kwh,
                "waste_azn": f.waste_azn,
                "severity": f.severity,
                "confidence": f.confidence,
                "cause": f.cause_text,
            }
            for f in bundle.findings
        ],
    }
    # Yalnız xəbərdarlıq olanda: datanın öz məlumatı işlənəndə cavab dəyişmir (A-nın qızıl nüsxəsi)
    if bds.data_warnings:
        payload["data_warnings"] = list(bds.data_warnings)
    return JSONResponse(payload)


async def api_forensics(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    bundle: forensics.ForensicsBundle = ctx["bundle"]

    findings_full = []
    for f in bundle.findings:
        d = asdict(f)
        d["start"] = f.start.strftime("%Y-%m-%d")
        d["end"] = f.end.strftime("%Y-%m-%d")
        d["alarm_day"] = f.alarm_day.strftime("%Y-%m-%d")
        findings_full.append(d)

    return JSONResponse({
        "verdict": bundle.verdict,
        "has_anomalies": bundle.has_anomalies,
        "official_table": bundle.official_dataframe().to_dict(orient="records"),
        "findings": findings_full,
        "cooling_drift": bundle.cooling_drift,
        "offhour_acf": bundle.offhour_acf,
        "night_cusum": bundle.night_cusum,
        "weekend_stats": bundle.weekend_stats,
    })


async def api_twin(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return JSONResponse(ctx["twin"])


def _bina_params(ws_meta: dict[str, Any]) -> dict[str, Any]:
    """DB-dəki sahə/mərtəbə/otaq → yoxlanmış və sıxılmış dəyərlər + şərti/qeydlər (T34).

    Köhnə və ya əl ilə dəyişdirilmiş bazada dəyər nə olursa olsun (0, mənfi, 5000, NULL) server düşmür.
    Yükləmədə yazılmış bina_info (formada/metadatada olmayıb defolt götürülən dəyər) birləşdirilir.
    """
    bp = bina_qur.sanitize_params(ws_meta.get("area_m2"), ws_meta.get("floors"), ws_meta.get("rooms_per_floor"))
    try:
        info = json.loads(ws_meta.get("bina_info") or "{}")
    except (TypeError, ValueError):
        info = {}
    if isinstance(info, dict):
        bp["sertli"] = bool(bp["sertli"] or info.get("sertli"))
        bp["qeydler"] = [str(q) for q in (info.get("qeydler") or [])] + [q for q in bp["qeydler"] if q not in (info.get("qeydler") or [])]
    return bp


def _get_bina(ws_id: str) -> tuple[Path, Path]:
    """Parametrik 3D bina: yalnız STORE-dakı building_meta lazımdır (tam təhlil işə düşmür).

    Keş data/bina_cache/-dədir; açar parametrlərdən və generator versiyasından alınır, ona görə
    yeni yüklənən və ya ölçüsü dəyişən bina ilk sorğuda avtomatik qurulur.
    """
    ws_meta = STORE.get_workspace(ws_id)
    if not ws_meta:
        raise KeyError(f"İş mühiti tapılmadı: {ws_id}")
    name = ws_meta["name"].split("—")[0].strip()
    bp = _bina_params(ws_meta)
    area, floors, rooms = bp["area_m2"], bp["floors"], bp["rooms_per_floor"]
    extra = {"sertli": bp["sertli"], "giris_qeydleri": bp["qeydler"]}
    tag = f"|{json.dumps(extra, ensure_ascii=False, sort_keys=True)}" if (bp["sertli"] or bp["qeydler"]) else ""
    key = hashlib.sha1(f"{bina_qur.GENERATOR_VERSION}|{area}|{floors}|{rooms}|{name}{tag}".encode("utf-8")).hexdigest()[:12]
    glb_path = BINA_CACHE_DIR / f"{ws_id}_{key}.glb"
    json_path = BINA_CACHE_DIR / f"{ws_id}_{key}.json"
    with _BINA_LOCK:
        if not (glb_path.exists() and json_path.exists()):
            BINA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            t0 = time.perf_counter()
            glb, meta = bina_qur.build(area, floors, rooms, name)
            meta["ws_id"] = ws_id
            meta.update(extra)  # «şərti model» etiketi və düzəliş qeydləri (UI göstərir)
            for path, data in ((glb_path, glb), (json_path, json.dumps(meta, ensure_ascii=False).encode("utf-8"))):
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
            LOG.info("3D bina quruldu: %s (%d bayt, %.2f san)", ws_id, len(glb), time.perf_counter() - t0)
    return glb_path, json_path


async def api_model_glb(request: Request) -> Response:
    try:
        glb_path, _ = _get_bina(request.path_params["ws_id"])
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    except Exception as exc:  # noqa: BLE001 — 3D qurulmasa da səhifə işləyir (UI Plotly ehtiyatına keçir)
        LOG.exception("3D bina qurula bilmədi: %s", request.path_params["ws_id"])
        return JSONResponse({"error": f"3D modeli qurula bilmədi: {exc}"}, status_code=500)
    return FileResponse(glb_path, media_type="model/gltf-binary", headers={"Cache-Control": "no-cache"})


async def api_bina_json(request: Request) -> Response:
    try:
        _, json_path = _get_bina(request.path_params["ws_id"])
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    except Exception as exc:  # noqa: BLE001 — 3D qurulmasa da səhifə işləyir (UI Plotly ehtiyatına keçir)
        LOG.exception("3D bina qurula bilmədi: %s", request.path_params["ws_id"])
        return JSONResponse({"error": f"3D modeli qurula bilmədi: {exc}"}, status_code=500)
    return FileResponse(json_path, media_type="application/json", headers={"Cache-Control": "no-cache"})


async def api_floor_load(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return JSONResponse(twin.compute_floor_load(ctx["twin"], ctx["twin"]["building_meta"]["floors"]))


async def api_replay(request: Request) -> JSONResponse:
    """T13-2: "Canlı təkrar" — ?start=YYYY-MM-DD&days=N (N ≤ 31). Kompakt saatlıq massivlər."""
    ws_id = request.path_params["ws_id"]
    q = request.query_params
    try:
        days = int(q.get("days", "14"))
    except ValueError:
        return JSONResponse({"error": "days tam ədəd olmalıdır"}, status_code=400)
    if days < 1 or days > twin.REPLAY_MAX_DAYS:
        return JSONResponse({"error": f"days 1–{twin.REPLAY_MAX_DAYS} aralığında olmalıdır"}, status_code=400)
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    try:
        data = twin.replay(ctx["series"], ctx["twin"]["building_meta"]["floors"], q.get("start"), days)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(data)


async def api_tovsiye(request: Request) -> JSONResponse:
    """T13-3: işçi üçün tövsiyə kartları (data/tovsiye/katalog.json → yoxdursa Voltİz kataloqu) + M&V qənaət diapazonu."""
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    mv_data = mv_esco.compute_mv_and_passport(ctx["bds"], ctx["model"], ctx["bundle"], interventions=STORE.interventions_map(ws_id))
    out = komanda.recommendation_cards(ctx["bundle"].findings, mv_data, DATA_DIR)
    out["telegram_configured"] = bool(telegram_gateway.load_bot_token(ROOT))
    return JSONResponse(out)


async def api_whatif(request: Request) -> JSONResponse:
    """T13-5: setpoint what-if — yalnız baza modelinin proqnozu (yeni fit yox), ASHRAE G14 kartı."""
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    ranges = komanda.read_ferziyye(DATA_DIR).get("values", {})
    out = twin.whatif(ctx["model"], ctx["bundle"].hourly, forensics.TARIFF_COMMERCIAL, ranges)
    out["tariff_azn"] = forensics.TARIFF_COMMERCIAL
    return JSONResponse(out)


async def api_komanda(request: Request) -> JSONResponse:
    """T13-4: komanda fayllarının statusu, norma müqayisəsi, sensor planı, what-if diapazonları."""
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    codes = [f.code for f in ctx["bundle"].findings]
    return JSONResponse(komanda.team_files(DATA_DIR, ctx["twin"], codes))


async def api_incidents(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    incidents = STORE.sync_incidents(ws_id, ctx["bundle"])
    token = telegram_gateway.load_bot_token(ROOT)
    return JSONResponse({
        "incidents": incidents,
        "audit_log": STORE.get_audit_log(ws_id),
        "telegram": {
            "configured": bool(token),
            "masked_token": telegram_gateway.mask_token(token),
            "subscribers": STORE.list_tg_chats(),
        },
    })


async def api_incident_action(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    finding_no = int(request.path_params["finding_no"])
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)

    body = await request.json()
    action = str(body.get("action") or "update")
    token = telegram_gateway.load_bot_token(ROOT)

    if action == "dispatch_telegram":
        f_obj = next((f for f in ctx["bundle"].findings if f.no == finding_no), None)
        if not f_obj:
            return JSONResponse({"error": "Tapıntı mövcud deyil."}, status_code=404)
        # T19-d: məsul və ilk addım kataloqdan — konsolla eyni qayda (komanda.owner_and_steps); insident datası dəyişmir
        os_ = komanda.owner_and_steps(f_obj.code, f_obj.owner, f_obj.checklist, DATA_DIR)
        try:
            res_tg = telegram_gateway.dispatch_incident_telegram(
                token=token or "",
                store=STORE,
                ws_id=ws_id,
                building_name=ctx["bds"].building_name,
                finding_no=f_obj.no,
                period=f"{f_obj.start:%Y-%m-%d} → {f_obj.end:%Y-%m-%d}",
                part=f_obj.part,
                waste_kwh=f_obj.waste_kwh,
                cause=f_obj.cause_text,
                owner=os_["kime"],
                checklist=os_["ne_etmeli"],
            )
            STORE.update_incident(ws_id, finding_no, "dispatched", actor="Analitik (Telegram)")
            return JSONResponse({"ok": True, "telegram_result": res_tg})
        except telegram_gateway.TelegramGatewayError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    status = str(body.get("status") or "open")
    iv_date = body.get("intervention_date")
    actor = str(body.get("actor") or "").strip()  # T2: boş qalır — "tədbirlə təsdiq" üçün real icraçı lazımdır
    notes = body.get("notes")
    chk = body.get("checklist_done")

    updated = STORE.update_incident(
        ws_id=ws_id,
        finding_no=finding_no,
        status=status,
        intervention_date=iv_date,
        actor=actor,
        notes=notes,
        checklist_done=chk,
    )
    if not updated:
        return JSONResponse({"error": "İnsident tapılmadı."}, status_code=404)

    mv_data = mv_esco.compute_mv_and_passport(ctx["bds"], ctx["model"], ctx["bundle"], interventions=STORE.interventions_map(ws_id))
    return JSONResponse({"ok": True, "incident": updated, "acts": mv_data["acts"], "acts_summary": mv_data["acts_summary"]})


# ---------------------------------------------------------------------------------------------- F1: canlı sayğac axını
_LIVE_LOCK = threading.Lock()


def _live_sigmas(ctx: dict[str, Any]) -> dict[str, float]:
    if "live_sigma" not in ctx:
        ctx["live_sigma"] = live.sigma_by_regime(ctx["bundle"].hourly)
    return ctx["live_sigma"]


def _live_on_alert(ws_id: str, ctx: dict[str, Any]):
    """Xəbərdarlıq → İnsident (№ ≥ 1000) → Telegram (token və abunəçi yoxdursa cəhd edilmir)."""
    def handler(a: dict[str, Any]) -> dict[str, Any]:
        title = f"Canlı xəbərdarlıq: {a['kind']}"
        no = STORE.create_live_incident(ws_id, title, f"{a['run_start']} → {a['ts']}", "canlı axın",
                                        a["excess_kwh"], "Növbətçi energetik")
        token = telegram_gateway.load_bot_token(ROOT)
        chats = STORE.list_tg_chats() if token else []
        if not token:
            tg = "Telegram qoşulmayıb"
        elif not chats:
            tg = "Telegram: abunəçi yoxdur"
        else:
            msg = (f"⚡ Voltİz CANLI xəbərdarlıq — {ctx['bds'].building_name} (İnsident №{no})\n"
                   f"Vaxt: {a['ts']} (artım {a['run_start']}-dən, {a['run_hours']} saat)\n"
                   f"Artıq: orta +{a['excess_kw']:.1f} kVt, cəmi {a['excess_kwh']:.0f} kVt·saat\n"
                   f"Güman edilən tip: {a['kind']}")
            sent, errs = 0, []
            for ch in chats:
                try:
                    telegram_gateway.tg_api_call(token, "sendMessage", {"chat_id": ch["chat_id"], "text": msg[:4000]})
                    sent += 1
                except telegram_gateway.TelegramGatewayError as exc:
                    errs.append(str(exc))
            tg = f"Telegram: {sent} alıcıya göndərildi" + (f" ({len(errs)} xəta)" if errs else "")
        return {"incident_no": no, "telegram": tg}
    return handler


async def api_live_post(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "Gövdə JSON deyil. Nümunə: {\"ts\":\"2025-07-01 14:00\",\"kwh\":512.3,\"temp\":34.1,\"occ\":1180,\"work\":true}"},
                            status_code=400)
    try:
        rows = live.validate(payload)
        with _LIVE_LOCK:
            if request.query_params.get("reset") in ("1", "true"):
                STORE.live_reset(ws_id)
            res = live.process(STORE, ws_id, ctx["model"], _live_sigmas(ctx), rows, on_alert=_live_on_alert(ws_id, ctx))
    except live.LiveError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "accepted": res["accepted"], "alerts": res["alerts"],
                         "last": {k: res["last"][k] for k in ("ts", "kwh", "expected", "resid", "cusum", "alert")}})


async def api_live_get(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    try:
        hours = int(request.query_params.get("hours", live.LIVE_DEFAULT_HOURS))
    except ValueError:
        return JSONResponse({"error": "hours tam ədəd olmalıdır (1–744)"}, status_code=400)
    if not 1 <= hours <= 744:
        return JSONResponse({"error": "hours 1–744 aralığında olmalıdır"}, status_code=400)
    return JSONResponse(live.snapshot(STORE, ws_id, hours, _live_sigmas(ctx), bool(telegram_gateway.load_bot_token(ROOT))))


_PORTFEL_CACHE: dict[str, Any] = {"mtime": None, "data": None}


def _load_portfel() -> dict[str, Any] | None:
    path = PORTFEL_DIR / "portfel.json"
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    if _PORTFEL_CACHE["mtime"] != mtime:
        _PORTFEL_CACHE.update(mtime=mtime, data=json.loads(path.read_text(encoding="utf-8")))
    return _PORTFEL_CACHE["data"]


async def api_kor_test(request: Request) -> JSONResponse:
    """T12: kor test kartı — `data/kor_test.json` (scripts/kor_test.py --engine enerjigoz tam qaçışı yazır).
    Fayl yoxdursa və ya başqa mühərrikin nəticəsidirsə — 404 (UI kartı gizlədir; köhnə Voltİz nəticəsi göstərilmir)."""
    p = ROOT / "data" / "kor_test.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return JSONResponse({"error": "Kor test nəticəsi yoxdur"}, status_code=404)
    if data.get("engine") != "enerjigoz":
        return JSONResponse({"error": "Kor test nəticəsi aktiv mühərrikə aid deyil"}, status_code=404)
    keys = ("scenarios", "anomalies", "recall_pct", "kwh30_pct", "fp_per_scenario", "fp_zero", "zero_scenarios",
            "class_pct", "class_n", "weak_recall_pct", "weak_n", "date", "engine")
    return JSONResponse({k: data.get(k) for k in keys})


async def api_portfolio(request: Request) -> JSONResponse:
    """DEMO portfel: əvvəlcədən hesablanmış nəticələr (hər obyekt Voltİz mühərriki ilə təhlil olunub)."""
    data = _load_portfel()
    if data is None:
        return JSONResponse({"ready": False, "badge": portfel.BADGE,
                             "hint": "Portfel hələ hesablanmayıb: python scripts/portfel_qur.py işlət"})
    return JSONResponse({"ready": True, **data})


async def api_portfolio_open(request: Request) -> JSONResponse:
    """Portfel obyektini iş masasında açır: real obyekt → öz iş mühiti; sintetik → CSV-dən iş mühiti (model keşdən)."""
    obj_id = request.path_params["obj_id"]
    data = _load_portfel()
    obj = next((o for o in (data or {}).get("objects", []) if o.get("id") == obj_id), None)
    if obj is None:
        return JSONResponse({"error": "Obyekt tapılmadı."}, status_code=404)
    if not obj.get("connected"):
        return JSONResponse({"error": f"{obj['name']}: {portfel.INDUSTRIAL_NOTE}"}, status_code=400)
    if obj.get("ws_id"):
        if not STORE.get_workspace(obj["ws_id"]):
            _bootstrap_default_workspaces(force=True)
        return JSONResponse({"ws_id": obj["ws_id"]})
    csv = PORTFEL_DIR / str(obj["csv"])
    if not csv.exists():
        return JSONResponse({"error": "Obyektin datası tapılmadı — scripts/portfel_qur.py-ni yenidən işlət."}, status_code=404)
    ws_id = "pf_" + obj_id.lower().replace("-", "_")
    STORE.upsert_workspace(ws_id=ws_id, name=obj["name"], data_path=str(csv), equip_path=None,
                           area_m2=float(obj["area_m2"]), floors=int(obj["floors"]), rooms_per_floor=int(obj["rooms_per_floor"]))
    return JSONResponse({"ws_id": ws_id})


async def api_telegram_sync(request: Request) -> JSONResponse:
    token = telegram_gateway.load_bot_token(ROOT)
    if not token:
        return JSONResponse({"error": "Telegram qoşulmayıb (administrator tokeni təyin etməlidir)."}, status_code=400)
    body = await request.json() if request.headers.get("content-length") else {}
    default_date = str(body.get("default_date") or "2025-05-07")
    try:
        res = telegram_gateway.sync_telegram_updates(token, STORE, default_date)
        return JSONResponse({"ok": True, **res})
    except telegram_gateway.TelegramGatewayError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def api_mv_whatif(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)

    params = {}
    if request.method == "POST":
        params = await request.json()

    mv_data = mv_esco.compute_mv_and_passport(
        bds=ctx["bds"],
        model=ctx["model"],
        bundle=ctx["bundle"],
        interventions=STORE.interventions_map(ws_id),
        tariff_azn=float(params.get("tariff_azn", forensics.TARIFF_COMMERCIAL)),
        lag_multiplier=float(params.get("lag_multiplier", 1.0)),
        guardrails_active=bool(params.get("guardrails_active", False)),
        include_gas_bonus=bool(params.get("include_gas_bonus", False)),
        portfolio_buildings=int(params.get("portfolio_buildings", 100)),
        portfolio_waste_pct=float(params.get("portfolio_waste_pct", 6.0)),
        capex_azn=float(params.get("capex_azn", 4000.0)),
        opex_azn=float(params.get("opex_azn", 1200.0)),
    )
    return JSONResponse(mv_data)


async def api_stresstest(request: Request) -> JSONResponse:
    ws_id = request.path_params["ws_id"]
    try:
        ctx = await _analyzed(ws_id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    body = await request.json()
    fault_type = str(body.get("fault_type") or "night_ac")
    seed = int(body.get("seed") or 42)
    result = mv_esco.run_live_stress_test(ctx["bds"], ctx["model"], fault_type=fault_type, seed=seed)
    STORE.log_event(ws_id, "stress_test", f"Canlı sınaq ({fault_type}): {'PASS' if result['rubric']['all_pass'] else 'CHECK'}")
    return JSONResponse(result)


async def api_export_official(request: Request) -> Response:
    ws_id = request.path_params["ws_id"]
    ctx = await _analyzed(ws_id)
    raw = exporter.build_official_hackathon_xlsx(ctx["bundle"])
    return Response(
        content=raw,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Tapintilar_cedveli_{ws_id}.xlsx"'},
    )


async def api_export_full(request: Request) -> Response:
    ws_id = request.path_params["ws_id"]
    ctx = await _analyzed(ws_id)
    mv_data = mv_esco.compute_mv_and_passport(ctx["bds"], ctx["model"], ctx["bundle"], interventions=STORE.interventions_map(ws_id))
    raw = exporter.build_full_enterprise_xlsx(ctx["bds"], ctx["model"], ctx["bundle"], mv_data)
    return Response(
        content=raw,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="VoltIz_Analitik_Hesabat_{ws_id}.xlsx"'},
    )


async def api_client_log(request: Request) -> JSONResponse:
    """Brauzerdəki JS xətalarını logs/client_errors.log faylına yazır (oflayn, yalnız lokal)."""
    try:
        body = await request.json()
    except Exception:
        body = {"raw": (await request.body())[:2000].decode("utf-8", "replace")}
    if not isinstance(body, dict):
        body = {"raw": str(body)[:2000]}
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    for key in ("type", "message", "source", "line", "col", "stack", "view", "url"):
        if key in body:
            entry[key] = str(body[key])[:4000]
    try:
        if CLIENT_LOG.exists() and CLIENT_LOG.stat().st_size > 1_000_000:
            CLIENT_LOG.replace(LOG_DIR / "client_errors.old.log")
        with CLIENT_LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return JSONResponse({"ok": True})


async def api_health(request: Request) -> JSONResponse:
    try:
        ws_ids = [w.get("ws_id") for w in STORE.list_workspaces()]
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return JSONResponse({
        "ok": True, "workspaces": ws_ids, "cached": sorted(WORKSPACE_CACHE.keys()),
        "analysis": analysis_snapshot(), "pool": dict(baseline.POOL_STATS),
        "engine": voltiz_engine.engine_info(),  # T11: aktiv aşkarlama mühərriki (VOLTIZ_ENGINE)
    })


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    LOG.error("500 %s %s\n%s", request.method, request.url.path, "".join(traceback.format_exception(exc)))
    return JSONResponse({"error": f"Daxili xəta: {type(exc).__name__}: {exc}"}, status_code=500)


routes = [
    Route("/", index_page, methods=["GET"]),
    Route("/api/health", api_health, methods=["GET"]),
    Route("/api/sual", chat.api_sual, methods=["POST"]),  # T33-lite: «Voltİz-dən soruş»
    Route("/api/tehvil", tehvil.api_tehvil, methods=["GET"]),
    Route("/api/mobil/whatsapp", whatsapp_gateway.api_status, methods=["GET"]),  # demo-11: açar qurulubmu (açar göstərilmir)
    Route("/api/mobil/whatsapp", whatsapp_gateway.api_send, methods=["POST"]),  # demo-11: energetikin WhatsApp-ına avtomatik  # demo-11: təhvil cədvəli (audit modulu, yalnız oxu)
    Route("/api/kor-test", api_kor_test, methods=["GET"]),
    Route("/api/client-log", api_client_log, methods=["POST"]),
    Route("/api/workspaces", api_list_workspaces, methods=["GET"]),
    Route("/api/workspaces/upload", api_upload_workspace, methods=["POST"]),
    Route("/api/workspaces/{ws_id}/dashboard", api_dashboard, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/forensics", api_forensics, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/twin", api_twin, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/model.glb", api_model_glb, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/bina.json", api_bina_json, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/floor_load", api_floor_load, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/replay", api_replay, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/tovsiye", api_tovsiye, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/komanda", api_komanda, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/whatif", api_whatif, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/live", api_live_post, methods=["POST"]),
    Route("/api/workspaces/{ws_id}/live", api_live_get, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/incidents", api_incidents, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/incidents/{finding_no:int}/action", api_incident_action, methods=["POST"]),
    Route("/api/workspaces/{ws_id}/mv", api_mv_whatif, methods=["GET", "POST"]),
    Route("/api/workspaces/{ws_id}/stresstest", api_stresstest, methods=["POST"]),
    Route("/api/workspaces/{ws_id}/export/official.xlsx", api_export_official, methods=["GET"]),
    Route("/api/workspaces/{ws_id}/export/full.xlsx", api_export_full, methods=["GET"]),
    Route("/api/telegram/sync", api_telegram_sync, methods=["POST"]),
    Route("/api/portfolio", api_portfolio, methods=["GET"]),
    Route("/api/portfolio/{obj_id}/open", api_portfolio_open, methods=["POST"]),
    Mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static"),
]

app = Starlette(debug=False, routes=routes, exception_handlers={Exception: _unhandled_error})


if __name__ == "__main__":
    _bootstrap_default_workspaces()
    _prewarm_default_workspaces()
    tehvil.eg_warm()  # demo-11: chatbot üçün audit modulunun köməkçisi (arxa planda, ~1 dəq)
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("VOLTIZ_PORT") or 8090), log_level="info")
