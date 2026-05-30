"""
Application configuration and constants.
"""
import multiprocessing
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Engine constants
# ---------------------------------------------------------------------------
MIN_ROWS_PER_RULE: int = 100          # Skip rule if filtered rows < this
IS_RATIO: float = 0.80               # In-Sample split ratio
STEP_SIZE: float = 0.2               # Brute-force raw value step
TOP_K_RULES: int = 10                # Top K rules to report per file
DEFAULT_WORKERS: int = 10
MAX_WORKERS: int = multiprocessing.cpu_count()

# ---------------------------------------------------------------------------
# Metric names
# ---------------------------------------------------------------------------
METRIC_MEAN: str = "mean_target"
METRIC_WIN_RATE: str = "win_rate"
METRIC_R2: str = "r2"
METRIC_TSTAT: str = "t_stat"

ALL_METRICS = [
    {"id": METRIC_MEAN,     "label": "Mean Target Value"},
    {"id": METRIC_WIN_RATE, "label": "Win Rate (Target ≥ Min)"},
    {"id": METRIC_R2,       "label": "R² (Regression Fit)"},
    {"id": METRIC_TSTAT,    "label": "T-Statistic (Statistical Significance)"},
]

# ---------------------------------------------------------------------------
# Bound mode identifiers  (per-column brute-force mode)
# ---------------------------------------------------------------------------
BOUND_NONE: str = "none"    # No filter on this column
BOUND_LOWER: str = "lower"  # Feature >= lower_limit
BOUND_UPPER: str = "upper"  # Feature <  upper_limit
BOUND_BOTH: str = "both"    # lower_limit <= Feature < upper_limit

ALL_BOUND_MODES = [BOUND_NONE, BOUND_LOWER, BOUND_UPPER, BOUND_BOTH]
