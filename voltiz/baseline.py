"""Özünü təmizləyən 3-rejimli fiziki dəyişmə-nöqtəli baza modeli (ASHRAE Guideline 14 & IPMVP)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

WORK_HOURS = list(range(8, 18))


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

    def matrix(self, th: float, tc: float) -> np.ndarray:
        X = np.empty((self.base.shape[0], self.n_fixed + 2), dtype=float)
        X[:, : self.n_fixed] = self.base
        X[:, self.n_fixed] = np.maximum(0.0, th - self.temp)
        X[:, self.n_fixed + 1] = np.maximum(0.0, self.temp - tc)
        return X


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


def _grid_search_regime(sub: pd.DataFrame, keep: np.ndarray, grid_h: np.ndarray, grid_c: np.ndarray, regime_name: str) -> RegimeFit:
    hours = sorted(sub["h"].unique().tolist())
    y = sub["kwh"].to_numpy(float)
    keep_f = keep.astype(float)
    design = _Design(sub, hours)
    # (Th, Tc) → itki: incə şəbəkə kobud şəbəkədə hesablanmış nöqtələri təkrar hesablamır
    losses: dict[tuple[float, float], float] = {}

    def loss_at(th: float, tc: float) -> float:
        key = (th, tc)
        if key not in losses:
            X = design.matrix(th, tc)
            beta, sc = _irls_bisquare(X, y, keep_f, n_iter=10)
            r = (y - X @ beta)[keep]
            losses[key] = float(np.mean(np.minimum(r ** 2, (4.0 * sc) ** 2))) if len(r) else 1e18
        return losses[key]

    def search(gh: np.ndarray, gc: np.ndarray, current_best=None):
        best = current_best
        for th in gh:
            for tc in gc:
                if tc <= th + 1.0:
                    continue
                loss = loss_at(float(th), float(tc))
                if best is None or loss < best[0]:
                    best = (loss, float(th), float(tc))
        return best

    step_h = gh_coarse = grid_h[::4] if len(grid_h) > 8 else grid_h
    gc_coarse = grid_c[::4] if len(grid_c) > 8 else grid_c
    best = search(step_h, gc_coarse)
    _, th0, tc0 = best
    fine_h = np.arange(th0 - 2.0, th0 + 2.01, 0.5)
    fine_c = np.arange(tc0 - 2.0, tc0 + 2.01, 0.5)
    _, th_f, tc_f = search(fine_h, fine_c, best)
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


def fit_baseline(df: pd.DataFrame, max_iter: int = 6, z_cut: float = 3.0, pad_days: int = 1) -> BaselineModel:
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
                fit_r = _grid_search_regime(sub, keep, grids[r_key][0], grids[r_key][1], r_key)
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
