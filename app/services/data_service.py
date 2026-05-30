"""
CSV ingestion, validation, and IS/OOS splitting service.
"""
from __future__ import annotations

import io
import math
import numpy as np
import pandas as pd
from typing import Any

from app.core.config import IS_RATIO


def parse_and_validate(raw_bytes: bytes, filename: str) -> dict[str, Any]:
    """
    Parse a CSV from raw bytes, run basic data validation,
    and return a dict with the cleaned DataFrame plus metadata.
    """
    warnings: list[str] = []

    df = None
    last_err = None
    # Try different common encodings in sequence
    for enc in ["utf-8", "utf-16", "utf-8-sig", "latin1"]:
        try:
            df = pd.read_csv(io.BytesIO(raw_bytes), encoding=enc)
            
            # If the CSV parses into a single column, check if it's tab or semicolon delimited
            if df.shape[1] == 1:
                first_col = str(df.columns[0])
                first_val = str(df.iloc[0, 0]) if len(df) > 0 else ""
                if "\t" in first_col or "\t" in first_val:
                    df = pd.read_csv(io.BytesIO(raw_bytes), encoding=enc, sep="\t")
                elif ";" in first_col or ";" in first_val:
                    df = pd.read_csv(io.BytesIO(raw_bytes), encoding=enc, sep=";")
            break
        except (UnicodeDecodeError, ValueError) as exc:
            last_err = exc
            continue

    if df is None:
        raise ValueError(f"Cannot parse '{filename}' as CSV: {last_err}")

    if df.empty:
        raise ValueError(f"File '{filename}' is empty.")

    # Drop fully-empty columns
    before = df.shape[1]
    df.dropna(axis=1, how="all", inplace=True)
    dropped = before - df.shape[1]
    if dropped:
        warnings.append(f"Dropped {dropped} fully-empty column(s).")

    # Coerce numeric columns, fill NaN with column median
    numeric_cols: list[str] = []
    for col in df.columns:
        converted = pd.to_numeric(df[col], errors="coerce")
        nan_count = int(converted.isna().sum())
        if converted.notna().sum() > 0:
            numeric_cols.append(col)
            if nan_count > 0:
                median_val = converted.median()
                converted.fillna(median_val, inplace=True)
                warnings.append(
                    f"Column '{col}': filled {nan_count} NaN(s) with median ({median_val:.4g})."
                )
            df[col] = converted
        else:
            warnings.append(f"Column '{col}' has no numeric data and will be ignored.")

    df = df[numeric_cols].copy()

    if df.empty or not numeric_cols:
        raise ValueError(f"File '{filename}' has no usable numeric columns.")

    # Replace infinities
    df.replace([np.inf, -np.inf], np.nan, inplace=True)
    df.fillna(df.median(numeric_only=True), inplace=True)

    return {
        "filename": filename,
        "df": df,
        "columns": list(df.columns),
        "numeric_columns": numeric_cols,
        "shape": df.shape,
        "warnings": warnings,
    }


def split_is_oos(df: pd.DataFrame, is_ratio: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Sequential split: first is_ratio rows -> In-Sample, rest -> Out-of-Sample.
    Falls back to the IS_RATIO constant if not provided.
    """
    ratio = float(is_ratio) if is_ratio is not None else IS_RATIO
    ratio = max(0.50, min(1.00, ratio))   # UI enforces 50–100%; clamp here as safety net
    n = len(df)
    split_idx = math.ceil(n * ratio)
    is_df = df.iloc[:split_idx].reset_index(drop=True)
    oos_df = df.iloc[split_idx:].reset_index(drop=True)
    return is_df, oos_df


def get_column_stats(df: pd.DataFrame) -> dict[str, dict]:
    """Return min, max, mean, std per column for the UI range inputs."""
    stats: dict[str, dict] = {}
    for col in df.columns:
        s = df[col]
        stats[col] = {
            "min": float(s.min()),
            "max": float(s.max()),
            "mean": float(s.mean()),
            "std": float(s.std()),
        }
    return stats
