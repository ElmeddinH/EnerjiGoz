"""Özünü təmizləyən 3-rejimli fiziki dəyişmə-nöqtəli baza modeli (ASHRAE Guideline 14 & IPMVP)."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import FIRST_EXCEPTION, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
import hashlib
import itertools
import json
import logging
import multiprocessing as mp
from multiprocessing import shared_memory
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

import numpy as np
import pandas as pd

WORK_HOURS = list(range(8, 18))
_LOG = logging.getLogger("voltiz")


def assign_regime(df: pd.DataFrame) -> np.ndarray:
    return np.where(~df["work"].values, "NW", np.where(df["h"].isin(WORK_HOURS), "WH", "WO"))


def _design_matrix(sub: pd.DataFrame, hours: list[int], th: float, tc: float) -> np.ndarray:
    h_vals = sub["h"].values
    cols = [(h_vals == hr).astype(float) for hr in hours]
    cols.append(sub["occ"].values.astype(float))
    cols.append(np.maximum(0.0, th - sub["temp"].values))
    cols.append(np.maximum(0.0, sub["temp"].values - tc))
    return np.column_stack(cols)


class _Design:
    """Rejimin dizayn matrisi: saat göstəriciləri və occ sütunları bir dəfə qurulur.

    matrix(th, tc) _design_matrix ilə bit-bit eyni massivi qaytarır (eyni dəyərlər, eyni sütun
    sırası, C-sırası); grid search-də hər nöqtədə yalnız iki temperatur sütunu yenidən hesablanır.
    """

    def __init__(self, sub: pd.DataFrame, hours: list[int]) -> None:
        h_vals = sub["h"].values
        cols = [(h_vals == hr).astype(float) for hr in hours]
        cols.append(sub["occ"].values.astype(float))
        self.base = np.column_stack(cols)
        self.temp = sub["temp"].values
        self.n_fixed = len(cols)

    @classmethod
    def from_arrays(cls, base: np.ndarray, temp: np.ndarray) -> "_Design":
        obj = cls.__new__(cls)
        obj.base = base
        obj.temp = temp
        obj.n_fixed = base.shape[1]
        return obj

    def matrix(self, th: float, tc: float) -> np.ndarray:
        X = np.empty((self.base.shape[0], self.n_fixed + 2), dtype=float)
        X[:, : self.n_fixed] = self.base
        X[:, self.n_fixed] = np.maximum(0.0, th - self.temp)
        X[:, self.n_fixed + 1] = np.maximum(0.0, self.temp - tc)
        return X


def _grid_loss(design: _Design, y: np.ndarray, keep_f: np.ndarray, keep: np.ndarray, th: float, tc: float) -> float:
    """Bir (Th, Tc) nöqtəsinin itkisi. Ardıcıl və paralel yol eyni funksiyanı işlədir."""
    X = design.matrix(th, tc)
    beta, sc = _irls_bisquare(X, y, keep_f, n_iter=10)
    r = (y - X @ beta)[keep]
    return float(np.mean(np.minimum(r ** 2, (4.0 * sc) ** 2))) if len(r) else 1e18


# ---------------------------------------------------------------------------------------------
# Proses hovuzu (P3 addım 1). Grid search nöqtələri bir-birindən asılı deyil → ayrı proseslərdə
# hesablanır, nəticə ardıcıl yolla bit-bit eynidir (eyni funksiya, eyni float64 massivlər, işçidə
# BLAS 1 iş axını; azaldılma əsas prosesdə orijinal sıra ilə). Hovuz bir dəfə, lazım olanda açılır.
# Rejim datası işçiyə paylaşılan yaddaşla BİR DƏFƏ gedir; tapşırıqda yalnız rejim açarı və (Th, Tc).
# Xəta / 60 san timeout → ardıcıl rejim + WARNING. VOLTIZ_SERIAL=1 paralelliyi söndürür.
# ---------------------------------------------------------------------------------------------
_POOL_TIMEOUT_S = 60.0
_THREAD_ENV = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
_POOL_LOCK = threading.Lock()
_STATS_LOCK = threading.Lock()
_POOL: ProcessPoolExecutor | None = None
_POOL_DISABLED: str | None = None  # hovuz bir dəfə sınıbsa, proses ömrü boyu ardıcıl rejim
_SHM_SEQ = itertools.count(1)
POOL_STATS: dict[str, Any] = {
    "workers": 0, "startup_s": None, "worker_pids": 0,
    "batches": 0, "points": 0, "fallbacks": 0, "last_error": None,
}


def pool_workers() -> int:
    return max(0, min(8, (os.cpu_count() or 1) - 2))


def serial_forced() -> bool:
    return os.environ.get("VOLTIZ_SERIAL", "").strip().lower() in ("1", "true", "yes")


def _in_worker_process() -> bool:
    return mp.current_process().name != "MainProcess"


# --- işçi tərəfi -------------------------------------------------------------------------------
_W_CACHE: "OrderedDict[tuple, tuple]" = OrderedDict()
_W_CACHE_MAX = 4


def _worker_init() -> None:
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C əsas prosesə aiddir; hovuzu o bağlayır


def _worker_probe(_i: int) -> dict[str, Any]:
    """İsinmə tapşırığı: prosesi açdırır və 1c/1f şərtlərini qaytarır (əsas proses yoxlayır)."""
    import numpy  # noqa: F401  (artıq yüklənib; BLAS bu mühitlə açılıb)
    mains = {}
    for name in ("__mp_main__", "server"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "STORE"):
            mains[name] = getattr(mod, "STORE") is None
    return {
        "pid": os.getpid(),
        "env": {k: os.environ.get(k) for k in _THREAD_ENV},
        "store_none": mains,
        "log_handlers": len(logging.getLogger("voltiz").handlers),
    }


def _worker_arrays(key: tuple) -> tuple:
    hit = _W_CACHE.get(key)
    if hit is not None:
        _W_CACHE.move_to_end(key)
        return hit
    name, _seq, n, n_fixed = key
    try:
        shm = shared_memory.SharedMemory(name=name, create=False, track=False)  # Python ≥ 3.13
    except TypeError:
        shm = shared_memory.SharedMemory(name=name, create=False)
    try:
        view = np.ndarray((n * (n_fixed + 3),), dtype=np.float64, buffer=shm.buf)
        flat = view.copy()  # öz nüsxəmiz: paylaşılan blok dərhal bağlanır, işçi onu tutub saxlamır
        del view
    finally:
        shm.close()
    o = n * n_fixed
    base = flat[:o].reshape(n, n_fixed)
    temp, y, keep_f = flat[o:o + n], flat[o + n:o + 2 * n], flat[o + 2 * n:o + 3 * n]
    entry = (_Design.from_arrays(base, temp), y, keep_f, keep_f != 0.0)
    _W_CACHE[key] = entry
    while len(_W_CACHE) > _W_CACHE_MAX:
        _W_CACHE.popitem(last=False)
    return entry


def _worker_losses(key: tuple, pairs: list[tuple[float, float]]) -> list[float]:
    design, y, keep_f, keep = _worker_arrays(key)
    return [_grid_loss(design, y, keep_f, keep, th, tc) for th, tc in pairs]


# --- əsas proses tərəfi -----------------------------------------------------------------------
def _kill_pool(pool: ProcessPoolExecutor) -> None:
    procs = list(getattr(pool, "_processes", {}).values())  # asılmış işçini də dayandırmaq üçün
    try:
        pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        pass
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass


def _disable_pool(reason: str) -> None:
    global _POOL, _POOL_DISABLED
    with _POOL_LOCK:
        pool, _POOL = _POOL, None
        _POOL_DISABLED = reason
    with _STATS_LOCK:
        POOL_STATS["fallbacks"] += 1
        POOL_STATS["last_error"] = reason
    _LOG.warning("baseline: proses hovuzu dayandırıldı, ardıcıl rejimə keçildi (%s)", reason)
    if pool is not None:
        _kill_pool(pool)


def _get_pool() -> ProcessPoolExecutor | None:
    global _POOL, _POOL_DISABLED
    if _POOL is not None:
        return _POOL
    if _POOL_DISABLED is not None or _in_worker_process() or pool_workers() < 2:
        return None
    with _POOL_LOCK:
        if _POOL is not None or _POOL_DISABLED is not None:
            return _POOL
        w = pool_workers()
        t0 = time.perf_counter()
        pool = None
        saved = {k: os.environ.get(k) for k in _THREAD_ENV}
        try:
            # 1c: işçi numpy-ni import etməzdən ƏVVƏL mühitdə 1 iş axını olmalıdır → spawn anında ötürülür.
            # Əsas prosesin öz BLAS-ı artıq açılıb, ona təsir etmir; dəyərlər dərhal bərpa olunur.
            for k in _THREAD_ENV:
                os.environ[k] = "1"
            pool = ProcessPoolExecutor(max_workers=w, mp_context=mp.get_context("spawn"), initializer=_worker_init)
            probes = [pool.submit(_worker_probe, i) for i in range(w)]  # spawn-da hər submit bir proses açır
        except Exception as exc:
            probes = []
            err: Exception | None = exc
        else:
            err = None
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        try:
            if err is not None:
                raise err
            done, not_done = wait(probes, timeout=_POOL_TIMEOUT_S)
            if not_done:
                raise TimeoutError(f"işçilər {_POOL_TIMEOUT_S:.0f} san ərzində açılmadı")
            infos = [f.result() for f in probes]
            for info in infos:
                if any(v != "1" for v in info["env"].values()):
                    raise RuntimeError(f"işçidə BLAS iş axını 1 deyil: {info['env']}")
                if info["log_handlers"] or not all(info["store_none"].values()):
                    raise RuntimeError(f"işçidə server yan təsirləri işə düşüb: {info}")
        except Exception as exc:
            reason = f"hovuz açılmadı: {type(exc).__name__}: {exc}"
            _POOL_DISABLED = reason
            with _STATS_LOCK:
                POOL_STATS["fallbacks"] += 1
                POOL_STATS["last_error"] = reason
            _LOG.warning("baseline: %s → ardıcıl rejim", reason)
            if pool is not None:
                _kill_pool(pool)
            return None
        startup = time.perf_counter() - t0
        with _STATS_LOCK:
            POOL_STATS.update(workers=w, startup_s=round(startup, 2), worker_pids=len({i["pid"] for i in infos}))
        _LOG.info("baseline: proses hovuzu açıldı — %d işçi, %.2f san", w, startup)
        _POOL = pool
        return pool


class _SharedRegime:
    """Rejimin datası (sabit sütunlar, temp, y, keep) bir paylaşılan float64 blokunda."""

    def __init__(self, design: _Design, y: np.ndarray, keep_f: np.ndarray) -> None:
        n, n_fixed = design.base.shape
        self.shm = shared_memory.SharedMemory(create=True, size=n * (n_fixed + 3) * 8)
        try:
            buf = np.ndarray((n * (n_fixed + 3),), dtype=np.float64, buffer=self.shm.buf)
            o = n * n_fixed
            buf[:o] = design.base.reshape(-1)
            buf[o:o + n] = design.temp
            buf[o + n:o + 2 * n] = y
            buf[o + 2 * n:o + 3 * n] = keep_f
            del buf
        except BaseException:
            self.close()
            raise
        self.key = (self.shm.name, next(_SHM_SEQ), n, n_fixed)

    def close(self) -> None:
        try:
            self.shm.close()
            self.shm.unlink()
        except Exception:
            pass


def _parallel_losses(key: tuple, pairs: list[tuple[float, float]]) -> list[float] | None:
    pool = _get_pool()
    if pool is None:
        return None
    w = max(1, POOL_STATS["workers"])
    size = -(-len(pairs) // w)
    chunks = [pairs[i:i + size] for i in range(0, len(pairs), size)]
    try:
        futs = [pool.submit(_worker_losses, key, ch) for ch in chunks]
        done, not_done = wait(futs, timeout=_POOL_TIMEOUT_S, return_when=FIRST_EXCEPTION)
        for f in done:
            if f.exception() is not None:
                raise f.exception()
        if not_done:
            raise TimeoutError(f"{_POOL_TIMEOUT_S:.0f} san timeout")
        out: list[float] = []
        for f in futs:
            out.extend(f.result())
        if len(out) != len(pairs):
            raise RuntimeError("işçi cavabının uzunluğu uyğun deyil")
    except Exception as exc:
        _disable_pool(f"{type(exc).__name__}: {exc}")
        return None
    with _STATS_LOCK:
        POOL_STATS["batches"] += 1
        POOL_STATS["points"] += len(pairs)
    return out


def _irls_bisquare(X: np.ndarray, y: np.ndarray, mask_w: np.ndarray | None = None, n_iter: int = 35, c: float = 4.685) -> tuple[np.ndarray, float]:
    base_w = np.ones(len(y), dtype=float) if mask_w is None else mask_w.astype(float)
    w = base_w.copy()
    beta = np.zeros(X.shape[1], dtype=float)
    scale = 1.0
    for _ in range(n_iter):
        sw = np.sqrt(np.maximum(w, 0.0))
        beta, *_ = np.linalg.lstsq(X * sw[:, None], y * sw, rcond=None)
        res = y - X @ beta
        active = res[base_w > 0]
        scale = float(np.median(np.abs(active)) / 0.6745 + 1e-9) if len(active) else 1.0
        u = res / (c * scale)
        w = base_w * np.where(np.abs(u) < 1.0, (1.0 - u ** 2) ** 2, 0.0)
    return beta, scale


@dataclass
class RegimeFit:
    regime: str
    hours: list[int]
    th: float
    tc: float
    beta: np.ndarray
    sigma_kwh: float

    def predict(self, sub: pd.DataFrame) -> np.ndarray:
        X = _design_matrix(sub, self.hours, self.th, self.tc)
        pred = X @ self.beta
        unseen = ~np.isin(sub["h"].values, np.asarray(self.hours))
        if unseen.any() and len(self.hours):
            pred[unseen] += float(np.mean(self.beta[:len(self.hours)]))
        return pred

    @property
    def coefficients(self) -> dict[str, float]:
        n = len(self.hours)
        return {
            "occ_kw_per_person": round(float(self.beta[n]), 4),
            "heat_kw_per_c": round(float(self.beta[n + 1]), 3),
            "cool_kw_per_c": round(float(self.beta[n + 2]), 3),
            "Th_c": round(float(self.th), 2),
            "Tc_c": round(float(self.tc), 2),
            "sigma_kwh": round(float(self.sigma_kwh), 3),
        }


@dataclass
class BaselineModel:
    regimes: dict[str, RegimeFit] = field(default_factory=dict)
    excluded_days: dict[str, set[pd.Timestamp]] = field(default_factory=dict)
    clean_days: set[pd.Timestamp] = field(default_factory=set)
    validation: dict[str, dict[str, Any]] = field(default_factory=dict)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        reg = assign_regime(df)
        out = np.full(len(df), np.nan, dtype=float)
        for r_key, model in self.regimes.items():
            sel = reg == r_key
            if sel.any():
                out[sel] = model.predict(df.loc[sel])
        if np.isnan(out).any():
            out = np.nan_to_num(out, nan=float(df["kwh"].median()))
        return out

    def predict_clean_reference(self, df: pd.DataFrame) -> np.ndarray:
        """Qeyri-iş günlərini də normal iş-xarici (WO) setback rejimi ilə proqnozlaşdıraraq xroniki həftəsonu qüsursuz etalon qaytarır."""
        reg = assign_regime(df)
        out = np.full(len(df), np.nan, dtype=float)
        wh_m = self.regimes.get("WH")
        wo_m = self.regimes.get("WO") or self.regimes.get("NW")
        if wh_m is not None:
            sel_wh = reg == "WH"
            if sel_wh.any():
                out[sel_wh] = wh_m.predict(df.loc[sel_wh])
        if wo_m is not None:
            sel_off = reg != "WH"
            if sel_off.any():
                out[sel_off] = wo_m.predict(df.loc[sel_off])
        if np.isnan(out).any():
            out = np.nan_to_num(out, nan=float(df["kwh"].median()))
        return out


def _grid_search_regime(sub: pd.DataFrame, keep: np.ndarray, grid_h: np.ndarray, grid_c: np.ndarray, regime_name: str, parallel: bool = False) -> RegimeFit:
    hours = sorted(sub["h"].unique().tolist())
    y = sub["kwh"].to_numpy(float)
    keep_f = keep.astype(float)
    design = _Design(sub, hours)
    # (Th, Tc) → itki: incə şəbəkə kobud şəbəkədə hesablanmış nöqtələri təkrar hesablamır
    losses: dict[tuple[float, float], float] = {}
    shared: _SharedRegime | None = None

    def ensure(pairs: list[tuple[float, float]]) -> None:
        nonlocal shared
        missing = [p for p in pairs if p not in losses]
        if not missing:
            return
        if parallel and len(missing) > 1:
            vals = None
            try:
                if shared is None:
                    shared = _SharedRegime(design, y, keep_f)
                vals = _parallel_losses(shared.key, missing)
            except Exception as exc:  # paylaşılan yaddaş yaradıla bilmədi → bu axtarış ardıcıl gedir
                _LOG.warning("baseline: paralel hesab alınmadı, ardıcıl davam edilir (%s: %s)", type(exc).__name__, exc)
            if vals is not None:
                losses.update(zip(missing, vals))
                return
        for th, tc in missing:
            losses[(th, tc)] = _grid_loss(design, y, keep_f, keep, th, tc)

    def search(gh: np.ndarray, gc: np.ndarray, current_best=None):
        pairs = [(float(th), float(tc)) for th in gh for tc in gc if not tc <= th + 1.0]
        ensure(pairs)
        # azaldılma həmişə əsas prosesdə, orijinal sıra və eyni "<" müqayisəsi ilə
        best = current_best
        for th, tc in pairs:
            loss = losses[(th, tc)]
            if best is None or loss < best[0]:
                best = (loss, th, tc)
        return best

    try:
        step_h = grid_h[::4] if len(grid_h) > 8 else grid_h
        gc_coarse = grid_c[::4] if len(grid_c) > 8 else grid_c
        best = search(step_h, gc_coarse)
        _, th0, tc0 = best
        fine_h = np.arange(th0 - 2.0, th0 + 2.01, 0.5)
        fine_c = np.arange(tc0 - 2.0, tc0 + 2.01, 0.5)
        _, th_f, tc_f = search(fine_h, fine_c, best)
    finally:
        if shared is not None:
            shared.close()
    X_final = design.matrix(th_f, tc_f)
    beta_f, sigma_f = _irls_bisquare(X_final, y, keep_f, n_iter=35)
    return RegimeFit(regime=regime_name, hours=hours, th=th_f, tc=tc_f, beta=beta_f, sigma_kwh=sigma_f)


def _compute_metrics(actual: np.ndarray, pred: np.ndarray) -> dict[str, Any]:
    if len(actual) == 0:
        return {"cvrmse_pct": 0.0, "nmbe_pct": 0.0, "r2": 0.0, "hours": 0, "ashrae_pass": True}
    res = actual - pred
    mean_y = float(np.mean(actual))
    cvrmse = float(np.sqrt(np.mean(res ** 2)) / max(mean_y, 1e-9) * 100.0)
    nmbe = float(np.mean(res) / max(mean_y, 1e-9) * 100.0)
    tss = float(np.sum((actual - mean_y) ** 2))
    r2 = float(1.0 - np.sum(res ** 2) / max(tss, 1e-9))
    return {
        "cvrmse_pct": round(cvrmse, 2),
        "nmbe_pct": round(nmbe, 3),
        "r2": round(r2, 4),
        "hours": int(len(actual)),
        "ashrae_pass": bool(cvrmse <= 30.0 and abs(nmbe) <= 10.0),
    }


def fit_baseline(df: pd.DataFrame, max_iter: int = 6, z_cut: float = 3.0, pad_days: int = 1, parallel: bool | None = None) -> BaselineModel:
    """parallel=None: VOLTIZ_SERIAL=1 deyilsə proses hovuzu; True/False: məcburi (testlər üçün). Nəticə hər iki halda bit-bit eynidir."""
    use_pool = (not serial_forced()) if parallel is None else bool(parallel)
    use_pool = use_pool and pool_workers() >= 2 and not _in_worker_process()
    work_df = df.copy()
    work_df["reg"] = assign_regime(work_df)
    grids = {
        "WH": (np.arange(6.0, 18.0, 0.5), np.arange(12.0, 27.0, 0.5)),
        "WO": (np.arange(2.0, 20.0, 1.0), np.arange(14.0, 31.0, 1.0)),
        "NW": (np.arange(2.0, 20.0, 1.0), np.arange(14.0, 31.0, 1.0)),
    }
    excluded: dict[str, set[pd.Timestamp]] = {k: set() for k in grids}
    model = BaselineModel()
    # Eyni rejim + eyni saxlanan saatlar → eyni fit (dış döngüdə sabitləşmiş rejim təkrar hesablanmır)
    fit_memo: dict[tuple[str, bytes], RegimeFit] = {}

    for _ in range(max_iter):
        changed = False
        for r_key in ("WH", "WO", "NW"):
            sub = work_df[work_df["reg"] == r_key]
            if len(sub) < 48:
                continue
            keep = ~sub["date"].isin(excluded[r_key]).to_numpy()
            if keep.sum() < 36:
                keep = np.ones(len(sub), dtype=bool)
            memo_key = (r_key, keep.tobytes())
            fit_r = fit_memo.get(memo_key)
            if fit_r is None:
                fit_r = _grid_search_regime(sub, keep, grids[r_key][0], grids[r_key][1], r_key, parallel=use_pool)
                fit_memo[memo_key] = fit_r
            model.regimes[r_key] = fit_r

            res = sub["kwh"].to_numpy(float) - fit_r.predict(sub)
            grp = pd.Series(res, index=sub["date"].values).groupby(level=0)
            daily_z = grp.sum() / (fit_r.sigma_kwh * np.sqrt(grp.size()))
            day_list = list(daily_z.index)
            flagged: set[pd.Timestamp] = set()
            for idx, d_val in enumerate(day_list):
                if abs(float(daily_z.iloc[idx])) > z_cut:
                    for j in range(max(0, idx - pad_days), min(len(day_list), idx + pad_days + 1)):
                        flagged.add(pd.Timestamp(day_list[j]))
            if flagged != excluded[r_key]:
                excluded[r_key] = flagged
                changed = True
        if not changed:
            break

    model.excluded_days = excluded
    all_excl = set().union(*excluded.values()) if excluded else set()
    model.clean_days = set(pd.Timestamp(d) for d in work_df["date"].unique()) - all_excl

    pred_all = model.predict(work_df)
    clean_mask = np.zeros(len(work_df), dtype=bool)
    for r_key, r_fit in model.regimes.items():
        r_clean = (work_df["reg"].values == r_key) & (~work_df["date"].isin(excluded[r_key]).values)
        clean_mask |= r_clean
        model.validation[r_key] = {
            **_compute_metrics(work_df.loc[r_clean, "kwh"].to_numpy(float), pred_all[r_clean]),
            "coefficients": r_fit.coefficients,
            "excluded_days": len(excluded[r_key]),
        }

    model.validation["overall"] = {
        **_compute_metrics(work_df.loc[clean_mask, "kwh"].to_numpy(float), pred_all[clean_mask]),
        "normal_days": len(model.clean_days),
        "excluded_days": len(all_excl),
    }
    return model


# ---------------------------------------------------------------------------------------------
# Disk keşi (P3 addım 6): baza modeli parametrləri data/model_cache/<açar>.json.
# Açar = saatlıq datanın sha256-sı + baseline.py-ın sha256-sı (+ numpy versiyası, fit parametrləri):
# data və ya model kodu dəyişəndə köhnə keş avtomatik istifadə olunmur. VOLTIZ_MODEL_CACHE=0 söndürür.
# Format JSON-dur (pickle yox): float-lar float.hex, beta xam bayt, günlərin set sırası saxlanılır.
# Yazmazdan əvvəl geri oxunuş orijinalla bit-bit müqayisə olunur; uyğun gəlmirsə keş yazılmır.
# ---------------------------------------------------------------------------------------------
MODEL_CACHE_FORMAT = 1


def model_cache_enabled() -> bool:
    return os.environ.get("VOLTIZ_MODEL_CACHE", "1").strip().lower() not in ("0", "false", "no")


def _data_sha256(df: pd.DataFrame) -> str:
    h = hashlib.sha256()
    h.update(repr([(str(c), str(df[c].dtype)) for c in df.columns]).encode())
    h.update(repr((type(df.index).__name__, len(df))).encode())
    h.update(np.ascontiguousarray(df.index.to_numpy()).tobytes() if df.index.dtype != object else repr(list(df.index)).encode())
    for c in df.columns:
        col = df[c]
        if col.dtype == object:
            h.update(json.dumps([str(v) for v in col.tolist()]).encode())
        else:
            h.update(np.ascontiguousarray(col.to_numpy()).tobytes())
    return h.hexdigest()


def _code_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def model_cache_key(df: pd.DataFrame, max_iter: int = 6, z_cut: float = 3.0, pad_days: int = 1) -> str:
    parts = (f"format={MODEL_CACHE_FORMAT}", f"data={_data_sha256(df)}", f"code={_code_sha256()}",
             f"numpy={np.__version__}", f"max_iter={max_iter}", f"z_cut={float(z_cut).hex()}", f"pad_days={pad_days}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _ts_out(ts: pd.Timestamp) -> list[str]:
    return [ts.isoformat(), ts.unit]


def _ts_in(item: list[str]) -> pd.Timestamp:
    return pd.Timestamp(item[0]).as_unit(item[1])


def _model_to_json(model: BaselineModel) -> dict[str, Any]:
    return {
        "format": MODEL_CACHE_FORMAT,
        "regimes": [
            {
                "key": k, "regime": r.regime, "hours": [int(x) for x in r.hours],
                "th": float(r.th).hex(), "tc": float(r.tc).hex(), "sigma_kwh": float(r.sigma_kwh).hex(),
                "beta": np.ascontiguousarray(r.beta, dtype="<f8").tobytes().hex(), "beta_len": int(r.beta.shape[0]),
            }
            for k, r in model.regimes.items()
        ],
        "excluded_days": [[k, [_ts_out(d) for d in sorted(v)]] for k, v in model.excluded_days.items()],
        "clean_days": [_ts_out(d) for d in sorted(model.clean_days)],
        "validation": model.validation,
    }


def _model_from_json(data: dict[str, Any]) -> BaselineModel:
    if data.get("format") != MODEL_CACHE_FORMAT:
        raise ValueError(f"keş formatı uyğun deyil: {data.get('format')}")
    model = BaselineModel()
    for r in data["regimes"]:
        beta = np.frombuffer(bytes.fromhex(r["beta"]), dtype="<f8").astype(np.float64)
        if beta.shape[0] != r["beta_len"]:
            raise ValueError("beta uzunluğu uyğun deyil")
        model.regimes[r["key"]] = RegimeFit(
            regime=r["regime"], hours=list(r["hours"]), th=float.fromhex(r["th"]), tc=float.fromhex(r["tc"]),
            beta=beta, sigma_kwh=float.fromhex(r["sigma_kwh"]),
        )
    model.excluded_days = {k: {_ts_in(d) for d in v} for k, v in data["excluded_days"]}
    model.clean_days = {_ts_in(d) for d in data["clean_days"]}
    model.validation = data["validation"]
    return model


def _models_identical(a: BaselineModel, b: BaselineModel) -> bool:
    """Bit-bit və tip səviyyəsində eynilik. Gün set-ləri element üzrə müqayisə olunur: onlar yalnız
    isin()/len()/set müqayisəsində işlənir, dolaşma sırası heç bir nəticəyə təsir etmir."""
    if list(a.regimes) != list(b.regimes):
        return False
    for k in a.regimes:
        ra, rb = a.regimes[k], b.regimes[k]
        if (ra.regime, ra.hours, type(ra.th), type(ra.tc), type(ra.sigma_kwh)) != (rb.regime, rb.hours, type(rb.th), type(rb.tc), type(rb.sigma_kwh)):
            return False
        if any(type(x) is not type(y) for x, y in zip(ra.hours, rb.hours)):
            return False
        if (float(ra.th).hex(), float(ra.tc).hex(), float(ra.sigma_kwh).hex()) != (float(rb.th).hex(), float(rb.tc).hex(), float(rb.sigma_kwh).hex()):
            return False
        if ra.beta.dtype != rb.beta.dtype or ra.beta.shape != rb.beta.shape or ra.beta.tobytes() != rb.beta.tobytes():
            return False

    def days(seq) -> list:
        return sorted((d.value, d.unit, type(d).__name__) for d in seq)

    if list(a.excluded_days) != list(b.excluded_days):
        return False
    if any(days(a.excluded_days[k]) != days(b.excluded_days[k]) for k in a.excluded_days):
        return False
    if days(a.clean_days) != days(b.clean_days):
        return False
    return a.validation == b.validation and repr(a.validation) == repr(b.validation)


def fit_baseline_cached(df: pd.DataFrame, cache_dir: str | Path | None, max_iter: int = 6, z_cut: float = 3.0,
                        pad_days: int = 1) -> tuple[BaselineModel, dict[str, Any]]:
    """fit_baseline + disk keşi. Qaytarır: (model, {"cache": "hit" | "miss" | "off", ...})."""
    if cache_dir is None or not model_cache_enabled():
        return fit_baseline(df, max_iter=max_iter, z_cut=z_cut, pad_days=pad_days), {"cache": "off"}
    key = model_cache_key(df, max_iter=max_iter, z_cut=z_cut, pad_days=pad_days)
    path = Path(cache_dir) / f"{key}.json"
    if path.exists():
        try:
            model = _model_from_json(json.loads(path.read_text(encoding="utf-8")))
            return model, {"cache": "hit", "key": key[:12]}
        except Exception as exc:  # zədəli keş → yenidən hesablanır və üstünə yazılır
            _LOG.warning("baseline: model keşi oxunmadı (%s): %s: %s", path.name, type(exc).__name__, exc)
    model = fit_baseline(df, max_iter=max_iter, z_cut=z_cut, pad_days=pad_days)
    info: dict[str, Any] = {"cache": "miss", "key": key[:12]}
    try:
        text = json.dumps(_model_to_json(model), ensure_ascii=False)
        if not _models_identical(model, _model_from_json(json.loads(text))):
            _LOG.warning("baseline: model keşi geri oxunuşda eyni deyil, yazılmadı (%s)", key[:12])
            info["cache"] = "skip"
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
    except Exception as exc:  # noqa: BLE001  keş yazılmasa da nəticə düzgündür
        _LOG.warning("baseline: model keşi yazılmadı: %s: %s", type(exc).__name__, exc)
        info["cache"] = "skip"
    return model, info
