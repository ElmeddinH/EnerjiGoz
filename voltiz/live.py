"""F1: canlı sayğac axını — BMS/IoT inteqrasiyasının işlək nümayişi (yalnız stdlib + mövcud paketlər).

Hər yeni saat üçün:
  gözlənilən = mövcud baza modelinin proqnozu (yenidən fit YOX), qalıq = faktiki − gözlənilən;
  onlayn CUSUM (Page, yuxarı tərəf), σ vahidində: z = qalıq/σ, S = max(0, S + z − 0.5), S > 5 → xəbərdarlıq, sonra S = 0
  (= k 0.5σ, h 5σ; σ vahidində toplamaq lazımdır, çünki σ rejimdən rejimə dəyişir — kVt-la toplasaq iş saatının
  yığımı gecə saatının kiçik həddini dərhal keçər).
  σ — baza modelinin TƏMİZ saatlardakı qalıq std-si, rejim üzrə (iş saatı / iş-xarici / qeyri-iş günü): bir qlobal σ
  real 2025 datasında gecələri həddən çox "sakit", iş saatlarını "küylü" edir və yanlış xəbərdarlıq verir (HESABAT F1).
  k = 0.5σ, h = 5σ.
Xəbərdarlıq: vaxt, artıq kVt (CUSUM-un sıfırdan qalxdığı saatlardan bəri orta qalıq), güman edilən tip (fərziyyə),
İnsident (№ ≥ 1000), Telegram (token və abunəçi yoxdursa — cəhd edilmir).
"""
from __future__ import annotations

from datetime import datetime
import math
from typing import Any, Callable

import numpy as np
import pandas as pd

from . import baseline

CUSUM_K_SIGMA = 0.5   # k = 0.5σ — yavaş sürüşmə üçün "icazəli" qalıq (normal küyü udur)
CUSUM_H_SIGMA = 5.0   # h = 5σ — toplanmış artıq bu həddi keçəndə xəbərdarlıq
MAX_ROWS_PER_POST = 1000
LIVE_DEFAULT_HOURS = 72
ALERT_MERGE_HOURS = 36  # eyni tipli xəbərdarlıq həmin tipin son xəbərdarlığından ≤ 36 sim-saat sonra → eyni epizod
                        # (gündəlik təkrarlanan nasazlıq, məs. hər gecə, bir insident olaraq qalır; yeni insident/Telegram yox)
NIGHT_HOURS = (22, 23, 0, 1, 2, 3, 4, 5)
REGIME_LABEL = {"WH": "iş saatı", "WO": "iş günü, iş saatından kənar", "NW": "qeyri-iş günü"}
CUSUM_INFO = {
    "k": "k = 0.5σ — hər saat qalıqdan çıxılan «normal küy» payı; kiçik təsadüfi artımlar toplanmır",
    "h": "h = 5σ — toplanmış artıq (CUSUM, σ vahidində) 5-i keçəndə xəbərdarlıq; sonra CUSUM sıfırlanır",
    "sigma": "σ — baza modelinin təmiz saatlardakı qalıq std-si, rejim üzrə (iş saatı / iş-xarici / qeyri-iş günü)",
}


class LiveError(ValueError):
    """Aydın Azərbaycanca validasiya xətası (HTTP 400)."""


def sigma_by_regime(hourly: pd.DataFrame) -> dict[str, float]:
    """Təmiz saatlarda (is_clean) qalıq std-si, rejim üzrə; rejimdə az saat varsa — ümumi təmiz std."""
    res = (hourly["kwh"] - hourly["base"]).to_numpy(float)
    clean = hourly["is_clean"].to_numpy(bool)
    reg = baseline.assign_regime(hourly)
    overall = float(np.std(res[clean])) if clean.sum() > 1 else float(np.std(res))
    out = {}
    for r in ("WH", "WO", "NW"):
        m = clean & (reg == r)
        out[r] = float(np.std(res[m])) if m.sum() >= 48 else overall
        if not math.isfinite(out[r]) or out[r] <= 0:
            out[r] = max(overall, 1e-6)
    return out


def _num(v: Any, name: str, i: int, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise LiveError(f"Sətir {i}: '{name}' rəqəm olmalıdır (verilib: {v!r})")
    x = float(v)
    if not math.isfinite(x) or x < lo or x > hi:
        raise LiveError(f"Sətir {i}: '{name}' {lo:g}…{hi:g} aralığında olmalıdır (verilib: {v!r})")
    return x


def validate(payload: Any) -> list[dict[str, Any]]:
    """{"ts":"YYYY-MM-DD HH:00","kwh":..,"temp":..,"occ":..,"work":true|false} — tək obyekt və ya massiv."""
    items = payload if isinstance(payload, list) else [payload]
    if not items:
        raise LiveError("Boş massiv — ən azı bir saat göndərin")
    if len(items) > MAX_ROWS_PER_POST:
        raise LiveError(f"Bir sorğuda ən çox {MAX_ROWS_PER_POST} saat (verilib: {len(items)})")
    out = []
    for i, it in enumerate(items, start=1):
        if not isinstance(it, dict):
            raise LiveError(f"Sətir {i}: JSON obyekt olmalıdır")
        miss = [k for k in ("ts", "kwh", "temp", "occ", "work") if k not in it]
        if miss:
            raise LiveError(f"Sətir {i}: sahə yoxdur — {', '.join(miss)}")
        ts_s = it["ts"]
        try:
            if not isinstance(ts_s, str) or len(ts_s) != 16:
                raise ValueError
            ts = datetime.strptime(ts_s, "%Y-%m-%d %H:%M")
            if ts.minute != 0:
                raise ValueError
        except ValueError:
            raise LiveError(f"Sətir {i}: 'ts' formatı \"YYYY-MM-DD HH:00\" olmalıdır (verilib: {ts_s!r})") from None
        if not isinstance(it["work"], bool):
            raise LiveError(f"Sətir {i}: 'work' true və ya false olmalıdır (verilib: {it['work']!r})")
        out.append({"ts": ts, "kwh": _num(it["kwh"], "kwh", i, 0.0, 1e6), "temp": _num(it["temp"], "temp", i, -60.0, 60.0),
                    "occ": _num(it["occ"], "occ", i, 0.0, 1e6), "work": bool(it["work"])})
    for a, b in zip(out, out[1:]):
        if b["ts"] <= a["ts"]:
            raise LiveError(f"Saatlar artan sırada olmalıdır: {b['ts']:%Y-%m-%d %H:00} ≤ {a['ts']:%Y-%m-%d %H:00}")
    return out


KIND_WEEKEND = "qeyri-iş günü yükü — həftəsonu/bayram rejimi? (fərziyyə)"
KIND_NIGHT = "gecə yükü — kondisioner/işıq söndürülmür? (fərziyyə)"
KIND_CODE = {KIND_WEEKEND: "WEEKEND", KIND_NIGHT: "NIGHT"}  # tapıntı kataloqunun kodu (T17-0c: WEEKEND)


def is_non_workday(ts: Any, work: Any) -> bool:
    """Şənbə, bazar və ya bayram (datasetin iş günü bayrağı = yox)."""
    return pd.Timestamp(ts).weekday() >= 5 or not bool(work)


def guess_kind(run: pd.DataFrame, tc: float, th: float) -> str:
    """Güman edilən tip (fərziyyə): artıq kVt·s-in çox hissəsi hansı saatlardadır (saat sayına yox, həcmə görə —
    nasazlıq bitəndən sonra CUSUM-un "quyruğu" bir-iki normal saatda həddi keçəndə tip dəyişməsin).
    T17-0c: xəbərdarlıq saatı (run-un son sətri) şənbə, bazar və ya bayramdırsa — WEEKEND, gecə saatı olsa belə."""
    if run.empty:
        return "naməlum (fərziyyə)"
    last = run.sort_values("ts").iloc[-1]
    if is_non_workday(last["ts"], last["work"]):
        return KIND_WEEKEND
    pos = run[run["resid"] > 0]
    if pos.empty:
        pos = run.assign(resid=1.0)
    w = pos["resid"].astype(float)
    w = w / w.sum()
    if float(w[pos["h"].isin(NIGHT_HOURS)].sum()) > 0.5:
        return KIND_NIGHT
    if float(w[~pos["work"].astype(bool)].sum()) > 0.5:
        return KIND_WEEKEND
    t = float((pos["temp"] * w).sum())
    if t > tc:
        return "soyutma — setpoint və ya səmərəlilik? (fərziyyə)"
    if t < th:
        return "isitmə — setpoint və ya qızdırıcılar? (fərziyyə)"
    return "iş saatı artımı — əlavə avadanlıq? (fərziyyə)"


def process(store: Any, ws_id: str, model: baseline.BaselineModel, sigmas: dict[str, float], rows: list[dict[str, Any]],
            on_alert: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Yeni saatları emal et: proqnoz, qalıq, CUSUM, xəbərdarlıq. rows — validate() nəticəsi (artan sıra)."""
    last = store.live_last(ws_id)
    if last and rows[0]["ts"] <= datetime.strptime(last["ts"], "%Y-%m-%d %H:%M"):
        raise LiveError(f"'ts' son qəbul edilmiş saatdan sonra olmalıdır (son: {last['ts']}); yeni axın üçün ?reset=1")
    df = pd.DataFrame(rows)
    df["h"] = df["ts"].dt.hour
    df["date"] = df["ts"].dt.normalize()
    expected = np.maximum(model.predict(df), 0.0)
    reg = baseline.assign_regime(df)
    wh = model.regimes.get("WH")
    tc, th = (wh.tc, wh.th) if wh else (22.5, 9.0)

    S = float(last["state"]) if last else 0.0
    run_start = last["run_start"] if last else None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out_rows, alerts = [], []
    for i, r in enumerate(rows):
        ts_s = r["ts"].strftime("%Y-%m-%d %H:%M")
        sg = float(sigmas.get(reg[i], max(sigmas.values())))
        resid = float(r["kwh"] - expected[i])
        S_new = max(0.0, S + resid / sg - CUSUM_K_SIGMA)
        if S_new > 0 and S == 0:
            run_start = ts_s
        if S_new == 0:
            run_start = None
        alert = S_new > CUSUM_H_SIGMA
        out_rows.append({"ws_id": ws_id, "ts": ts_s, "kwh": r["kwh"], "temp": r["temp"], "occ": r["occ"], "work": int(r["work"]),
                         "expected": round(float(expected[i]), 3), "resid": round(resid, 3), "sigma": round(sg, 3),
                         "cusum": round(S_new, 3), "state": 0.0 if alert else round(S_new, 3),
                         "run_start": None if alert else run_start, "alert": int(alert), "received_at": now})
        if alert:
            alerts.append({"i": i, "ts": ts_s, "run_start": run_start or ts_s})
            S, run_start = 0.0, None
        else:
            S = S_new
    store.live_insert(out_rows)

    results = []
    for a in alerts:
        hist = pd.DataFrame(store.live_recent(ws_id, 24 * 31))
        hist = hist[(hist["ts"] >= a["run_start"]) & (hist["ts"] <= a["ts"])].copy()
        hist["h"] = pd.to_datetime(hist["ts"]).dt.hour
        kind = guess_kind(hist, tc, th)
        excess_kwh = float(hist["resid"].clip(lower=0).sum())
        prev = next((x for x in store.live_alerts(ws_id, 50) if x["kind"] == kind), None)
        gap_h = ((datetime.strptime(a["ts"], "%Y-%m-%d %H:%M") - datetime.strptime(prev["ts"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
                 if prev else None)
        if prev and prev["kind"] == kind and gap_h is not None and gap_h <= ALERT_MERGE_HOURS:
            # davam edən epizod — yeni insident və Telegram yox, mövcud xəbərdarlıq yenilənir
            merged = store.live_merge_alert(prev["id"], a["ts"], len(hist), excess_kwh)
            merged["merged"] = True
            merged["code"] = KIND_CODE.get(kind, "LIVE")
            results.append(merged)
            continue
        alert = {"ws_id": ws_id, "ts": a["ts"], "run_start": a["run_start"], "run_hours": int(len(hist)),
                 "excess_kw": round(float(hist["resid"].mean()), 1), "excess_kwh": round(excess_kwh, 1), "kind": kind,
                 "incident_no": None, "telegram": "", "repeats": 0, "created_at": now}
        if on_alert:
            alert.update(on_alert(alert))
        alert["id"] = store.live_add_alert({k: v for k, v in alert.items() if k != "id"})
        alert["merged"] = False
        alert["code"] = KIND_CODE.get(kind, "LIVE")
        results.append(alert)
    return {"accepted": len(out_rows), "alerts": results, "last": out_rows[-1]}


def snapshot(store: Any, ws_id: str, hours: int, sigmas: dict[str, float], telegram_configured: bool) -> dict[str, Any]:
    """GET /live: son saatlar, xəbərdarlıqlar, CUSUM parametrləri, "CANLI" (son 2 dəqiqədə data gəlibmi)."""
    rows = store.live_recent(ws_id, hours)
    last_rx = rows[-1]["received_at"] if rows else None
    live_now = False
    if last_rx:
        live_now = (datetime.now() - datetime.strptime(last_rx, "%Y-%m-%d %H:%M:%S")).total_seconds() <= 120
    return {
        "hours": hours,
        "live": live_now,
        "last_received_at": last_rx,
        "t": [r["ts"] for r in rows],
        "actual_kw": [r["kwh"] for r in rows],
        "expected_kw": [r["expected"] for r in rows],
        "resid_kw": [r["resid"] for r in rows],
        "cusum": [r["cusum"] for r in rows],
        "h_sigma": CUSUM_H_SIGMA,
        "alert": [bool(r["alert"]) for r in rows],
        "alerts": store.live_alerts(ws_id),
        "params": {"k_sigma": CUSUM_K_SIGMA, "h_sigma": CUSUM_H_SIGMA,
                   "sigma_kw": {k: round(v, 2) for k, v in sigmas.items()},
                   "sigma_label": REGIME_LABEL, "info": CUSUM_INFO},
        "telegram_configured": telegram_configured,
        "source": "Qaynaq: simulyator — real BMS/sayğac bu endpoint-ə Modbus/BACnet → HTTP gateway ilə qoşulur",
        "prov": {"actual_kw": ["olculub"], "expected_kw": ["model"], "cusum": ["olculub", "model"], "kind": ["ferziyye"]},
    }
