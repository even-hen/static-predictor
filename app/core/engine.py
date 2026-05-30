"""
High-performance brute-force search engine.

Design principles:
  1. All row-level filtering uses NumPy vectorized boolean masks — NEVER .iterrows().
  2. DataFrame is converted to C-contiguous ndarray ONCE before search loops.
  3. Combinations are chunked and dispatched to ProcessPoolExecutor (bypasses GIL).
  4. Worker initializer pattern: array is sent ONCE per worker process, not per chunk.
  5. Per-column boolean masks are pre-computed as 2D matrices before the search loop.
  6. Each worker chunk is isolated; crashes never abort the full run.
"""
from __future__ import annotations

import heapq
import itertools
import math
import multiprocessing
import traceback
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import dataclass

import numpy as np
from scipy import stats as scipy_stats
from sklearn.linear_model import LinearRegression
from sklearn.metrics import r2_score

from app.core.config import (
    MIN_ROWS_PER_RULE, TOP_K_RULES,
    METRIC_MEAN, METRIC_WIN_RATE, METRIC_R2, METRIC_TSTAT,
    BOUND_NONE, BOUND_BOTH,
    DEFAULT_WORKERS,
)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ColumnSpec:
    name: str
    col_idx: int
    range_min: float
    range_max: float
    step: float = 0.2


# ---------------------------------------------------------------------------
# Worker-process global state (populated once per worker via initializer)
# ---------------------------------------------------------------------------

_W_DATA         = None   # np.ndarray: is_data (shape: n_rows × n_cols)
_W_TARGET_IDX   = None   # int
_W_METRIC       = None   # str
_W_TARGET_MIN   = None   # float
_W_COL_MASKS    = None   # list[np.ndarray]: shape (n_candidates, n_rows) per column
_W_COL_SPECS    = None   # list[dict]
_W_MIN_ROWS     = None   # int
_W_TARGET_MIN_PCT = None # float


def _worker_init(data, target_col_idx, metric, target_min, col_masks_list, col_specs_raw, min_rows, target_min_pct):
    """Called once per worker process. Stores shared state in module-level globals.
    This eliminates the need to pickle the large data array on every submit() call."""
    global _W_DATA, _W_TARGET_IDX, _W_METRIC, _W_TARGET_MIN, _W_COL_MASKS, _W_COL_SPECS, _W_MIN_ROWS, _W_TARGET_MIN_PCT
    _W_DATA       = data
    _W_TARGET_IDX = target_col_idx
    _W_METRIC     = metric
    _W_TARGET_MIN = target_min
    _W_COL_MASKS  = col_masks_list   # list of (n_cands × n_rows) bool arrays
    _W_COL_SPECS  = col_specs_raw
    _W_MIN_ROWS   = min_rows
    _W_TARGET_MIN_PCT = target_min_pct


# ---------------------------------------------------------------------------
# Metric computation (vectorized)
# ---------------------------------------------------------------------------

def _compute_metric(target_vals: np.ndarray, metric: str, target_min: float, min_rows: int = MIN_ROWS_PER_RULE):
    n = len(target_vals)
    if n < min_rows:
        return None, None, None, None, None, None

    mean_t = float(np.mean(target_vals))
    win_r  = float(np.mean(target_vals >= target_min))

    if n > 1:
        t_val, p_val = scipy_stats.ttest_1samp(target_vals, target_min)
        t_val, p_val = float(t_val), float(p_val)
    else:
        t_val = p_val = None

    if n >= 2:
        x = np.arange(n, dtype=np.float64).reshape(-1, 1)
        lr = LinearRegression().fit(x, target_vals)
        r2_val = float(r2_score(target_vals, lr.predict(x)))
    else:
        r2_val = None

    score_map = {
        METRIC_MEAN:     mean_t,
        METRIC_WIN_RATE: win_r,
        METRIC_R2:       r2_val if r2_val is not None else -math.inf,
        METRIC_TSTAT:    t_val  if t_val  is not None else -math.inf,
    }
    return score_map.get(metric, mean_t), mean_t, win_r, r2_val, t_val, p_val


# ---------------------------------------------------------------------------
# Search space generation
# ---------------------------------------------------------------------------

HARDCODED_THRESHOLDS = [0.25, 0.5, 0.75, 1.0, 1.25, 1.50, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0, 3.5, 4.0]

def _generate_thresholds(col_spec: ColumnSpec) -> list[float]:
    return HARDCODED_THRESHOLDS


def _build_col_candidates(col_spec: ColumnSpec) -> list[dict]:
    """Return all (mode, lower, upper) dicts for one column — full intervals only."""
    thresholds = _generate_thresholds(col_spec)
    if len(thresholds) < 2:
        val  = thresholds[0]
        step = col_spec.step if col_spec.step > 0 else 0.2
        return [{"mode": BOUND_BOTH, "lower": val, "upper": val + step}]
    return [
        {"mode": BOUND_BOTH, "lower": lo, "upper": hi}
        for lo, hi in itertools.combinations(thresholds, 2)
    ]


def _precompute_col_masks(data: np.ndarray, candidates: list[dict], col_idx: int, range_max: float) -> np.ndarray:
    """Pre-compute a (n_candidates × n_rows) boolean matrix for one column.
    Each row i is the mask for candidates[i]."""
    col = data[:, col_idx]
    n_rows = len(col)
    masks = np.empty((len(candidates), n_rows), dtype=bool)
    for i, cand in enumerate(candidates):
        mode = cand["mode"]
        if mode == BOUND_BOTH:
            # If upper is equal to range_max, consider it as no upper limit
            if math.isclose(cand["upper"], range_max, rel_tol=1e-9, abs_tol=1e-9):
                masks[i] = (col >= cand["lower"])
            else:
                masks[i] = (col >= cand["lower"]) & (col < cand["upper"])
        else:
            masks[i] = True   # BOUND_NONE placeholder — not used in current mode
    return masks


# ---------------------------------------------------------------------------
# Worker function (runs in child process — NO large array arguments)
# ---------------------------------------------------------------------------

def _worker_evaluate_chunk(combo_index_chunk):
    """Evaluate a list of (col0_cand_idx, col1_cand_idx, ...) index tuples.
    All data is in module-level globals set by _worker_init."""
    data       = _W_DATA
    target_idx = _W_TARGET_IDX
    metric     = _W_METRIC
    target_min = _W_TARGET_MIN
    col_masks  = _W_COL_MASKS
    col_specs  = _W_COL_SPECS
    min_rows   = _W_MIN_ROWS
    target_min_pct = _W_TARGET_MIN_PCT
    n_rows     = len(data)

    results = []
    for cand_indices in combo_index_chunk:
        try:
            # Build combined mask using pre-computed per-column mask matrices
            mask = np.ones(n_rows, dtype=bool)
            for col_i, cand_i in enumerate(cand_indices):
                mask &= col_masks[col_i][cand_i]

            n_filtered = int(mask.sum())
            if n_filtered < min_rows:
                continue

            target_vals = data[mask, target_idx]
            
            # Enforce target minimum percentage constraint
            win_r = float(np.mean(target_vals >= target_min))
            if win_r < target_min_pct:
                continue

            score = _fast_score(target_vals, metric, target_min, min_rows)
            if score is None or not math.isfinite(score):
                continue

            conditions = []
            for col_i, cand_i in enumerate(cand_indices):
                cs   = col_specs[col_i]
                cand = cs["candidates"][cand_i]
                if math.isclose(cand["upper"], cs["range_max"], rel_tol=1e-9, abs_tol=1e-9):
                    conditions.append({
                        "column": cs["name"],
                        "mode":   "lower",
                        "lower":  cand["lower"],
                        "upper":  None,
                    })
                else:
                    conditions.append({
                        "column": cs["name"],
                        "mode":   cand["mode"],
                        "lower":  cand["lower"],
                        "upper":  cand["upper"],
                    })

            results.append({"score": score, "n_rows": n_filtered, "conditions": conditions})
        except Exception:
            traceback.print_exc()

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:TOP_K_RULES]


def _fast_score(target_vals: np.ndarray, metric: str, target_min: float, min_rows: int = MIN_ROWS_PER_RULE):
    """Inline fast score — pure NumPy, no SciPy/sklearn. Returns None on failure."""
    n = len(target_vals)
    if n < min_rows:
        return None

    if metric == METRIC_MEAN:
        return float(np.mean(target_vals))

    if metric == METRIC_WIN_RATE:
        return float(np.mean(target_vals >= target_min))

    if metric == METRIC_TSTAT:
        mean_v = np.mean(target_vals)
        std_v  = np.std(target_vals, ddof=1)
        if std_v > 1e-9:
            return float((mean_v - target_min) / (std_v / math.sqrt(n)))
        return None

    if metric == METRIC_R2:
        mean_y = np.mean(target_vals)
        var_y  = np.var(target_vals, ddof=0)
        if var_y < 1e-9:
            return None
        idx    = np.arange(n, dtype=np.float64)
        mean_x = (n - 1.0) / 2.0
        var_x  = (n * n - 1.0) / 12.0
        cov_xy = np.mean(idx * target_vals) - mean_x * mean_y
        return float((cov_xy * cov_xy) / (var_x * var_y))

    return float(np.mean(target_vals))


# ---------------------------------------------------------------------------
# Helper to rebuild mask from stored conditions
# ---------------------------------------------------------------------------

def _rebuild_mask(data: np.ndarray, conditions: list[dict], col_names: list[str]) -> np.ndarray:
    mask = np.ones(len(data), dtype=bool)
    for cond in conditions:
        col_idx = col_names.index(cond["column"])
        col     = data[:, col_idx]
        mode    = cond["mode"]
        if mode == "lower":   mask &= col >= cond["lower"]
        elif mode == "upper": mask &= col <  cond["upper"]
        elif mode == "both":  mask &= (col >= cond["lower"]) & (col < cond["upper"])
    return mask


# ---------------------------------------------------------------------------
# Public search API
# ---------------------------------------------------------------------------

def run_brute_force(
    is_data: np.ndarray,
    oos_data: np.ndarray,
    col_names: list[str],
    target_col_idx: int,
    col_specs: list[ColumnSpec],
    metric: str,
    target_min: float,
    n_workers: int = DEFAULT_WORKERS,
    progress_callback=None,
    min_rows: int = MIN_ROWS_PER_RULE,
    target_min_pct: float = 0.5,
) -> list[dict]:

    # Baseline win rates
    is_target_all  = is_data[:, target_col_idx]
    oos_target_all = oos_data[:, target_col_idx]
    baseline_is_wr  = float(np.mean(is_target_all  >= target_min)) if len(is_target_all)  > 0 else 0.0
    baseline_oos_wr = float(np.mean(oos_target_all >= target_min)) if len(oos_target_all) > 0 else 0.0

    # Guard: exclude target column from feature specs
    col_specs = [cs for cs in col_specs if cs.col_idx != target_col_idx]

    # ── Pre-compute per-column candidates and boolean mask matrices ──────────
    per_col_candidates: list[list[dict]] = []
    col_masks_list:     list[np.ndarray] = []
    col_specs_raw:      list[dict]       = []

    for cs in col_specs:
        cands = _build_col_candidates(cs)
        range_max = 21.0
        masks = _precompute_col_masks(is_data, cands, cs.col_idx, range_max)
        per_col_candidates.append(cands)
        col_masks_list.append(masks)
        col_specs_raw.append({
            "name":       cs.name,
            "col_idx":    cs.col_idx,
            "candidates": cands,
            "range_max":  range_max,
        })

    # Total combinations = product of candidate counts per column
    total_combos = 1
    for cands in per_col_candidates:
        total_combos *= len(cands)

    if progress_callback:
        progress_callback(0.0, f"Total combinations to evaluate: {total_combos:,}")

    # ── Generate combo index tuples (cheap ints, not dicts) ─────────────────
    index_ranges = [range(len(c)) for c in per_col_candidates]
    combo_generator = itertools.product(*index_ranges)

    chunk_size = max(500, min(50_000, math.ceil(total_combos / (n_workers * 40))))
    n_chunks   = math.ceil(total_combos / chunk_size)

    def get_chunks():
        while True:
            chunk = list(itertools.islice(combo_generator, chunk_size))
            if not chunk:
                break
            yield chunk

    chunks_iterator = get_chunks()

    # Use a min-heap to maintain top results efficiently
    top_heap:    list[tuple] = []   # (score, counter, result_dict)
    heap_counter = 0
    completed    = 0

    ctx = multiprocessing.get_context("spawn")

    with ProcessPoolExecutor(
        max_workers=n_workers,
        mp_context=ctx,
        initializer=_worker_init,
        initargs=(is_data, target_col_idx, metric, target_min, col_masks_list, col_specs_raw, min_rows, target_min_pct),
    ) as executor:
        futures = {}

        # Prefill queue
        for _ in range(n_workers * 3):
            try:
                chunk = next(chunks_iterator)
                fut = executor.submit(_worker_evaluate_chunk, chunk)
                futures[fut] = len(chunk)
            except StopIteration:
                break

        combos_done = 0
        while futures:
            done, _ = wait(futures.keys(), return_when=FIRST_COMPLETED)

            for fut in done:
                completed  += 1
                chunk_len   = futures.pop(fut)
                combos_done += chunk_len

                try:
                    for r in fut.result(timeout=300):
                        score = r["score"]
                        if math.isfinite(score):
                            heapq.heappush(top_heap, (score, heap_counter, r))
                            heap_counter += 1
                            # Keep heap bounded: pop smallest when oversized
                            if len(top_heap) > TOP_K_RULES * 4:
                                heapq.heappop(top_heap)
                except Exception:
                    traceback.print_exc()

                if progress_callback:
                    pct = min(85.0, (completed / max(1, n_chunks)) * 85.0)
                    progress_callback(pct, f"IS search: {combos_done:,}/{total_combos:,} combinations")

                # Pull next chunk
                try:
                    next_chunk = next(chunks_iterator)
                    new_fut = executor.submit(_worker_evaluate_chunk, next_chunk)
                    futures[new_fut] = len(next_chunk)
                except StopIteration:
                    pass

    # Extract top-K from heap (largest scores first)
    top_results = sorted(
        [item[2] for item in top_heap],
        key=lambda r: r["score"],
        reverse=True,
    )[:TOP_K_RULES]

    # ── Enrich In-Sample metrics for top rules (full SciPy/sklearn precision) ──
    enriched_results = []
    for rule in top_results:
        try:
            is_mask   = _rebuild_mask(is_data, rule["conditions"], col_names)
            is_target = is_data[is_mask, target_col_idx]

            score, mean_t, win_r, r2_v, t_v, p_v = _compute_metric(
                is_target, metric, target_min, min_rows=1)

            rule["mean_target"]          = mean_t
            rule["win_rate"]             = win_r
            rule["r2"]                   = r2_v
            rule["t_stat"]               = t_v
            rule["p_value"]              = p_v
            # Truncate to 300 — only used for chart rendering
            rule["is_target_values"]     = is_target[:300].tolist()
            rule["baseline_is_win_rate"] = baseline_is_wr
            rule["baseline_oos_win_rate"]= baseline_oos_wr
            enriched_results.append(rule)
        except Exception:
            traceback.print_exc()

    top_results = enriched_results

    if progress_callback:
        progress_callback(85.0, f"IS complete. Verifying top {len(top_results)} rules on OOS data…")

    # ── OOS evaluation ───────────────────────────────────────────────────────
    for i, rule in enumerate(top_results):
        try:
            mask    = _rebuild_mask(oos_data, rule["conditions"], col_names)
            n_oos   = int(mask.sum())
            oos_tgt = oos_data[mask, target_col_idx]

            if n_oos >= 1:
                oos_score, oos_mean, oos_wr, oos_r2, oos_t, oos_p = _compute_metric(
                    oos_tgt, metric, target_min, min_rows=1)
            else:
                oos_score = oos_mean = oos_wr = oos_r2 = oos_t = oos_p = None

            rule["oos"] = {
                "score":        oos_score,
                "n_rows":       n_oos,
                "mean_target":  oos_mean,
                "win_rate":     oos_wr,
                "r2":           oos_r2,
                "t_stat":       oos_t,
                "p_value":      oos_p,
                # Truncate to 300 — only used for chart rendering
                "target_values": oos_tgt[:300].tolist() if n_oos > 0 else [],
            }
        except Exception:
            traceback.print_exc()
            rule["oos"] = {}

        if progress_callback:
            pct = 85.0 + ((i + 1) / len(top_results)) * 14.0
            progress_callback(pct, f"OOS verification: rule {i+1}/{len(top_results)}")

    if progress_callback:
        progress_callback(100.0, "Search complete!")

    # Sanitize None-friendly values (no recursive tree rebuild needed —
    # None is already JSON-serializable as null)
    return top_results
