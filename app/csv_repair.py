from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import io
import math
import re
from typing import Any, Optional
import uuid

import numpy as np
import pandas as pd

from app.csv_handler import (
    DatasetValidationError,
    StoredDataset,
    build_stored_dataset,
    dataset_to_preview,
    parse_csv_bytes,
    parse_tabular_upload,
)
from app.repair_pdf import build_repair_correction_pdf
from app.repair_storage import repair_storage
from app.schemas import (
    RepairChangeLogEntry,
    RepairIssueSummary,
    RepairOutputFiles,
    RepairResult,
    RepairReviewItem,
    RepairValidationMetrics,
)

_MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-", "--", "?"}
_CURRENCY_SPACE_RE = re.compile(r"^[\s$€£¥]*([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*%?[\s]*$")
_PCT_KEYWORDS = ("%", "percent", "pct", "share", "rate")
_NON_NEGATIVE_KEYWORDS = (
    "sales",
    "revenue",
    "price",
    "cost",
    "amount",
    "units",
    "count",
    "qty",
    "quantity",
    "age",
    "users",
    "visitors",
    "population",
    "duration",
)
_DATE_CLEAN_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%m",
)
_DATE_LIKE_RE = re.compile(
    r"(?:\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s,-]+\d{1,4})",
    re.IGNORECASE,
)


def _is_missing_cell(raw: str) -> bool:
    return raw.strip().lower() in _MISSING_TOKENS


def _parse_flexible_date(raw: str) -> Optional[str]:
    """Strictly parse diverse date representations to canonical YYYY-MM-DD, returning None on invalid dates."""
    s = " ".join(raw.strip().split())
    if not s or not _DATE_LIKE_RE.search(s):
        return None
    for fmt in _DATE_CLEAN_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    # Fallback via pandas strictly checking month/day bounds (rejects 2025-02-30)
    try:
        ts = pd.to_datetime(s, errors="raise")
        if pd.notna(ts):
            return ts.strftime("%Y-%m-%d")
    except Exception:
        return None
    return None


def _parse_formatted_number(raw: str) -> tuple[bool, Optional[float], bool, bool]:
    """
    Parse numbers including optional currency ($/€/£), commas, whitespace, and trailing %.
    Returns (ok, value, had_percent, had_formatting_noise).
    """
    orig = raw
    s = raw.strip()
    if not s or _is_missing_cell(s):
        return False, None, False, False

    had_pct = s.endswith("%")
    core = s[:-1].strip() if had_pct else s
    has_currency = any(sym in core for sym in ("$", "€", "£", "¥"))
    core_no_cur = re.sub(r"[$€£¥\s]", "", core)
    has_commas = "," in core_no_cur
    core_clean = core_no_cur.replace(",", "")

    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?", core_clean):
        return False, None, had_pct, False

    try:
        val = float(core_clean)
    except ValueError:
        return False, None, had_pct, False
    if not math.isfinite(val):
        return False, None, had_pct, False

    formatting_noise = has_currency or has_commas or (orig != orig.strip()) or (" " in core)
    return True, val, had_pct, formatting_noise


def _format_clean_num(val: float, as_percent: bool, prefer_int: bool = False) -> str:
    if prefer_int and abs(val - round(val)) < 1e-9:
        num_str = str(int(round(val)))
    else:
        rounded = round(val, 4)
        num_str = str(int(rounded)) if abs(rounded - round(rounded)) < 1e-9 else f"{rounded:g}"
    return f"{num_str}%" if as_percent else num_str


def _infer_column_roles(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    roles: dict[str, dict[str, Any]] = {}
    for col in df.columns:
        vals = [str(v) for v in df[col].tolist()]
        non_miss = [v.strip() for v in vals if not _is_missing_cell(v)]
        total_nm = len(non_miss)
        if total_nm == 0:
            roles[col] = {"role": "empty", "is_pct": False, "prefer_int": False, "non_neg_domain": False}
            continue

        num_ok = 0
        pct_hits = 0
        int_hits = 0
        non_neg_hits = 0
        date_ok = 0

        for v in non_miss:
            ok, num, had_pct, _ = _parse_formatted_number(v)
            if ok and num is not None:
                num_ok += 1
                if had_pct:
                    pct_hits += 1
                if abs(num - round(num)) < 1e-9:
                    int_hits += 1
                if num >= 0:
                    non_neg_hits += 1
            elif _parse_flexible_date(v) is not None:
                date_ok += 1

        col_low = col.lower()
        date_kw = any(k in col_low for k in ("date", "time", "day", "month", "year"))
        pct_kw = any(k in col_low for k in _PCT_KEYWORDS)
        non_neg_kw = any(k in col_low for k in _NON_NEGATIVE_KEYWORDS)

        if date_ok / total_nm >= 0.55 or (date_kw and date_ok >= 1 and num_ok == 0):
            roles[col] = {"role": "date", "is_pct": False, "prefer_int": False, "non_neg_domain": False}
        elif num_ok / total_nm >= 0.55:
            is_pct = (pct_hits / max(num_ok, 1) >= 0.4) or pct_kw
            non_neg_domain = is_pct or non_neg_kw or (non_neg_hits / max(num_ok, 1) >= 0.85)
            prefer_int = (int_hits == num_ok) and not is_pct
            roles[col] = {
                "role": "numeric",
                "is_pct": is_pct,
                "prefer_int": prefer_int,
                "non_neg_domain": non_neg_domain,
            }
        else:
            roles[col] = {"role": "categorical", "is_pct": False, "prefer_int": False, "non_neg_domain": False}

    return roles


def _measure_metrics(
    df: pd.DataFrame,
    roles: dict[str, dict[str, Any]],
    allowed_ranges: Optional[dict[str, tuple[Optional[float], Optional[float]]]] = None,
    reopen_verified: bool = True,
) -> RepairValidationMetrics:
    missing_values = 0
    invalid_types = 0
    invalid_dates = 0
    inconsistent_cats = 0
    invalid_pcts = 0
    neg_flags = 0
    extreme_outliers = 0
    out_of_range = 0
    formatting_issues = 0

    for col in df.columns:
        info = roles[col]
        role = info["role"]
        col_vals = [str(v) for v in df[col].tolist()]

        for raw in col_vals:
            if _is_missing_cell(raw):
                missing_values += 1
                continue
            if raw != raw.strip() or "  " in raw.strip():
                formatting_issues += 1

        if role == "date":
            seen_formats = set()
            for raw in col_vals:
                if _is_missing_cell(raw):
                    continue
                iso = _parse_flexible_date(raw)
                if iso is None:
                    invalid_dates += 1
                elif raw.strip() != iso:
                    formatting_issues += 1
                    seen_formats.add("non_iso")
                else:
                    seen_formats.add("iso")

        elif role == "numeric":
            nums: list[float] = []
            for raw in col_vals:
                if _is_missing_cell(raw):
                    continue
                ok, val, _, fmt_noise = _parse_formatted_number(raw)
                if not ok or val is None:
                    invalid_types += 1
                    continue
                if fmt_noise:
                    formatting_issues += 1
                nums.append(val)
                if info["is_pct"] and (val < 0 or val > 100):
                    invalid_pcts += 1
                if info["non_neg_domain"] and val < 0:
                    neg_flags += 1
                if allowed_ranges and col in allowed_ranges:
                    lo, hi = allowed_ranges[col]
                    if (lo is not None and val < lo) or (hi is not None and val > hi):
                        out_of_range += 1

            # Robust extreme outlier detection via MAD + IQR
            if len(nums) >= 6:
                arr = np.asarray(nums, dtype=float)
                med = float(np.median(arr))
                mad = float(np.median(np.abs(arr - med)))
                q1, q3 = np.percentile(arr, [25, 75])
                iqr = float(q3 - q1)
                for v in nums:
                    if info["non_neg_domain"] and v < 0:
                        continue
                    if info["is_pct"] and (v < 0 or v > 100):
                        continue
                    mod_z = (0.6745 * abs(v - med) / mad) if mad > 1e-12 else 0.0
                    iqr_out = iqr > 1e-12 and (v < q1 - 3.0 * iqr or v > q3 + 3.0 * iqr)
                    if mod_z > 3.5 or iqr_out:
                        extreme_outliers += 1

        elif role == "categorical":
            groups: dict[str, set[str]] = defaultdict(set)
            for raw in col_vals:
                if _is_missing_cell(raw):
                    continue
                cleaned = " ".join(raw.strip().split())
                groups[cleaned.casefold()].add(cleaned)
            for variants in groups.values():
                if len(variants) > 1:
                    inconsistent_cats += len(variants) - 1

    # Duplicate check after stripping whitespace
    norm_df = df.copy()
    for c in norm_df.columns:
        norm_df[c] = norm_df[c].astype(str).str.strip()
    duplicate_rows = int(norm_df.duplicated(keep="first").sum())

    return RepairValidationMetrics(
        missing_values=missing_values,
        duplicate_rows=duplicate_rows,
        invalid_data_types=invalid_types,
        invalid_dates=invalid_dates,
        inconsistent_categories=inconsistent_cats,
        invalid_percentages=invalid_pcts,
        negative_value_flags=neg_flags,
        extreme_outliers=extreme_outliers,
        out_of_range_values=out_of_range,
        formatting_inconsistencies=formatting_issues,
        reopen_verified=reopen_verified,
    )


def _compute_quality_score(m: RepairValidationMetrics, total_cells: int, total_rows: int) -> float:
    if total_cells <= 0 or total_rows <= 0:
        return 0.0
    weighted_penalties = (
        m.missing_values * 4.0
        + m.duplicate_rows * 5.0
        + m.invalid_data_types * 7.0
        + m.invalid_dates * 7.0
        + m.inconsistent_categories * 2.5
        + m.formatting_inconsistencies * 1.5
        + m.invalid_percentages * 5.0
        + m.negative_value_flags * 5.0
        + m.extreme_outliers * 4.0
        + m.out_of_range_values * 5.0
    )
    penalty_pct = (weighted_penalties / max(total_rows, 1)) * 12.0
    return round(max(5.0, min(100.0, 100.0 - penalty_pct)), 1)


def _rows_to_csv_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def repair_csv_bytes(
    raw_bytes: bytes,
    filename: str = "upload.csv",
    allowed_ranges: Optional[dict[str, tuple[Optional[float], Optional[float]]]] = None,
) -> tuple[RepairResult, StoredDataset]:
    """
    Execute the complete AI Automatic CSV Correction & File Generation pipeline:
    detect errors, safely transform valid cells, isolate uncertain/corrupted rows,
    re-validate the generated CSV, save all 4 outputs to secure temp storage, and
    return (RepairResult, StoredDataset for active workbench integration).
    """
    headers, raw_rows, _, _, _ = parse_tabular_upload(raw_bytes, filename=filename)
    orig_df = pd.DataFrame(raw_rows, columns=headers, dtype=str)
    orig_row_count = len(orig_df)
    col_count = len(headers)
    roles = _infer_column_roles(orig_df)

    val_before = _measure_metrics(orig_df, roles, allowed_ranges=allowed_ranges)
    quality_before = _compute_quality_score(val_before, orig_row_count * col_count, orig_row_count)

    change_log: list[RepairChangeLogEntry] = []
    review_items: list[RepairReviewItem] = []
    issue_tracker: dict[tuple[str, str], dict[str, Any]] = {}

    def track_issue(category: str, col_name: str, detected: int = 0, fixed: int = 0, review: int = 0, desc: str = "") -> None:
        key = (category, col_name)
        if key not in issue_tracker:
            issue_tracker[key] = {
                "detected": 0,
                "fixed": 0,
                "review": 0,
                "desc": desc,
            }
        issue_tracker[key]["detected"] += detected
        issue_tracker[key]["fixed"] += fixed
        issue_tracker[key]["review"] += review
        if desc:
            issue_tracker[key]["desc"] = desc

    # Canonical category mapping per categorical column
    cat_canon_map: dict[str, dict[str, str]] = {}
    for col in headers:
        if roles[col]["role"] == "categorical":
            counts_by_fold: dict[str, Counter] = defaultdict(Counter)
            for raw in orig_df[col].tolist():
                if _is_missing_cell(str(raw)):
                    continue
                cleaned = " ".join(str(raw).strip().split())
                counts_by_fold[cleaned.casefold()][cleaned] += 1
            cmap: dict[str, str] = {}
            for folded, ctr in counts_by_fold.items():
                # Prefer most common non-all-uppercase/non-all-lowercase form when tied
                best = sorted(
                    ctr.items(),
                    key=lambda kv: (kv[1], 1 if not kv[0].isupper() and not kv[0].islower() else 0),
                    reverse=True,
                )[0][0]
                if best.islower() or best.isupper():
                    best = best.title()
                cmap[folded] = best
            cat_canon_map[col] = cmap

    # Pass A: Formatting, Dates, Categories & Unrecoverable Type Isolation
    work_rows: list[dict[str, Any]] = []
    isolated_row_indices: set[int] = set()

    for idx in range(orig_row_count):
        orig_row_num = idx + 1
        row_dict: dict[str, str] = {}
        orig_snapshot = {col: str(orig_df.iloc[idx][col]) for col in headers}
        row_unrecoverable_reasons: list[tuple[str, str, str, str]] = []  # (col, category, val, reason)

        for col in headers:
            raw = str(orig_df.iloc[idx][col])
            info = roles[col]
            role = info["role"]

            if _is_missing_cell(raw):
                row_dict[col] = ""
                continue

            trimmed = " ".join(raw.strip().split())
            if role == "date":
                iso = _parse_flexible_date(trimmed)
                if iso is None:
                    row_unrecoverable_reasons.append(
                        (col, "Invalid Date", raw, f"Value '{raw}' cannot be parsed as a valid calendar date.")
                    )
                    row_dict[col] = raw
                else:
                    if raw != iso:
                        change_log.append(
                            RepairChangeLogEntry(
                                row_id=str(orig_row_num),
                                column_name=col,
                                original_value=raw,
                                new_value=iso,
                                issue_category="Date Standardization",
                                correction_method="iso_8601_date_format",
                                reason="Standardized diverse date formatting into canonical YYYY-MM-DD.",
                            )
                        )
                        track_issue("Date Standardization", col, detected=1, fixed=1, desc="Normalized date strings to ISO YYYY-MM-DD.")
                    row_dict[col] = iso

            elif role == "numeric":
                ok, val, _, fmt_noise = _parse_formatted_number(raw)
                if not ok or val is None:
                    row_unrecoverable_reasons.append(
                        (col, "Invalid Data Type", raw, f"Non-numeric text '{raw}' in numeric column '{col}'.")
                    )
                    row_dict[col] = raw
                else:
                    clean_str = _format_clean_num(val, as_percent=info["is_pct"], prefer_int=info["prefer_int"])
                    if fmt_noise or (raw.strip() != clean_str and (info["is_pct"] or "$" in raw or "," in raw or raw != raw.strip())):
                        change_log.append(
                            RepairChangeLogEntry(
                                row_id=str(orig_row_num),
                                column_name=col,
                                original_value=raw,
                                new_value=clean_str,
                                issue_category="Formatting Inconsistency",
                                correction_method="numeric_format_normalization",
                                reason="Removed currency symbols, thousands commas, or extra whitespace.",
                            )
                        )
                        track_issue("Formatting Inconsistency", col, detected=1, fixed=1, desc="Standardized numeric formatting (currency/commas/whitespace).")
                    row_dict[col] = clean_str

            elif role == "categorical":
                canon = cat_canon_map[col].get(trimmed.casefold(), trimmed)
                if raw != canon:
                    is_case_diff = trimmed != canon
                    cat_name = "Inconsistent Category" if is_case_diff else "Formatting Inconsistency"
                    method = "canonical_case_standardization" if is_case_diff else "whitespace_trim"
                    change_log.append(
                        RepairChangeLogEntry(
                            row_id=str(orig_row_num),
                            column_name=col,
                            original_value=raw,
                            new_value=canon,
                            issue_category=cat_name,
                            correction_method=method,
                            reason="Standardized category casing and surrounding whitespace.",
                        )
                    )
                    track_issue(cat_name, col, detected=1, fixed=1, desc="Standardized inconsistent category casing/whitespace.")
                row_dict[col] = canon
            else:
                if raw != trimmed:
                    change_log.append(
                        RepairChangeLogEntry(
                            row_id=str(orig_row_num),
                            column_name=col,
                            original_value=raw,
                            new_value=trimmed,
                            issue_category="Formatting Inconsistency",
                            correction_method="whitespace_trim",
                            reason="Normalized extra whitespace.",
                        )
                    )
                    track_issue("Formatting Inconsistency", col, detected=1, fixed=1, desc="Trimmed surrounding whitespace.")
                row_dict[col] = trimmed

        if row_unrecoverable_reasons:
            isolated_row_indices.add(orig_row_num)
            for col, cat, val, reason in row_unrecoverable_reasons:
                review_items.append(
                    RepairReviewItem(
                        original_row=orig_row_num,
                        column_name=col,
                        issue_category=cat,
                        flagged_value=val,
                        review_reason=reason,
                        suggested_action="Correct or confirm value in source CSV before re-merging row.",
                        isolated_from_cleaned=True,
                        row_snapshot=orig_snapshot,
                    )
                )
                change_log.append(
                    RepairChangeLogEntry(
                        row_id=str(orig_row_num),
                        column_name=col,
                        original_value=val,
                        new_value="[ISOLATED TO review_required.csv]",
                        issue_category=cat,
                        correction_method="isolate_for_review",
                        reason=reason,
                    )
                )
                track_issue(cat, col, detected=1, review=1, desc=f"Isolated unrecoverable {cat.lower()} record(s) for review.")
        else:
            work_rows.append({"orig_row": orig_row_num, "snapshot": orig_snapshot, "data": row_dict})

    # Pass B: Exact Duplicate Removal (after formatting/date/category normalization)
    dedup_rows: list[dict[str, Any]] = []
    seen_tuples: dict[tuple[str, ...], int] = {}
    for entry in work_rows:
        row_tuple = tuple(entry["data"][col] for col in headers)
        if row_tuple in seen_tuples:
            first_seen = seen_tuples[row_tuple]
            change_log.append(
                RepairChangeLogEntry(
                    row_id=str(entry["orig_row"]),
                    column_name="(entire row)",
                    original_value=" | ".join(row_tuple),
                    new_value="[REMOVED EXACT DUPLICATE]",
                    issue_category="Duplicate Record",
                    correction_method="exact_deduplication",
                    reason=f"Exact match of normalized row {first_seen}.",
                )
            )
            track_issue("Duplicate Record", "(entire row)", detected=1, fixed=1, desc="Removed verified exact duplicate row(s).")
        else:
            seen_tuples[row_tuple] = entry["orig_row"]
            dedup_rows.append(entry)

    # Pass C: Statistically Justified Missing Value Imputation vs Isolation
    # Check non-numeric missing values first (cannot invent dates/categories)
    post_missing_rows: list[dict[str, Any]] = []
    for entry in dedup_rows:
        orig_row_num = entry["orig_row"]
        missing_non_num = [
            col
            for col in headers
            if entry["data"][col] == "" and roles[col]["role"] in ("date", "categorical")
        ]
        if missing_non_num:
            for col in missing_non_num:
                reason = f"Missing {roles[col]['role']} value cannot be safely imputed without inventing data."
                review_items.append(
                    RepairReviewItem(
                        original_row=orig_row_num,
                        column_name=col,
                        issue_category="Missing Value",
                        flagged_value="",
                        review_reason=reason,
                        suggested_action="Supply the missing category/date from source records.",
                        isolated_from_cleaned=True,
                        row_snapshot=entry["snapshot"],
                    )
                )
                change_log.append(
                    RepairChangeLogEntry(
                        row_id=str(orig_row_num),
                        column_name=col,
                        original_value="",
                        new_value="[ISOLATED TO review_required.csv]",
                        issue_category="Missing Value",
                        correction_method="isolate_for_review",
                        reason=reason,
                    )
                )
                track_issue("Missing Value", col, detected=1, review=1, desc="Isolated missing categorical/date cell(s) for review.")
        else:
            post_missing_rows.append(entry)

    # Numeric missing value imputation where justified (<= 25% missing and >= 4 valid points)
    date_cols = [c for c in headers if roles[c]["role"] == "date"]
    has_ordered_seq = bool(date_cols)
    rows_to_drop_for_missing: set[int] = set()

    for col in headers:
        info = roles[col]
        if info["role"] != "numeric":
            continue
        parsed_col: list[Optional[float]] = []
        missing_indices: list[int] = []
        for r_i, entry in enumerate(post_missing_rows):
            cell = entry["data"][col]
            if cell == "":
                parsed_col.append(None)
                missing_indices.append(r_i)
            else:
                _, val, _, _ = _parse_formatted_number(cell)
                parsed_col.append(val)

        if not missing_indices:
            continue

        valid_vals = [v for v in parsed_col if v is not None]
        miss_ratio = len(missing_indices) / max(len(post_missing_rows), 1)

        if len(valid_vals) < 4 or miss_ratio > 0.25:
            for r_i in missing_indices:
                entry = post_missing_rows[r_i]
                rows_to_drop_for_missing.add(r_i)
                reason = (
                    f"Missing numeric value in '{col}' cannot be safely imputed "
                    f"(valid={len(valid_vals)}, missing={len(missing_indices)}/{len(post_missing_rows)})."
                )
                review_items.append(
                    RepairReviewItem(
                        original_row=entry["orig_row"],
                        column_name=col,
                        issue_category="Missing Value",
                        flagged_value="",
                        review_reason=reason,
                        suggested_action="Provide verified numeric value before re-including row.",
                        isolated_from_cleaned=True,
                        row_snapshot=entry["snapshot"],
                    )
                )
                change_log.append(
                    RepairChangeLogEntry(
                        row_id=str(entry["orig_row"]),
                        column_name=col,
                        original_value="",
                        new_value="[ISOLATED TO review_required.csv]",
                        issue_category="Missing Value",
                        correction_method="isolate_for_review",
                        reason=reason,
                    )
                )
                track_issue("Missing Value", col, detected=1, review=1, desc="Isolated numeric missing value(s) exceeding safe imputation thresholds.")
            continue

        col_median = float(np.median(np.asarray(valid_vals, dtype=float)))
        for r_i in missing_indices:
            entry = post_missing_rows[r_i]
            prev_val = next((parsed_col[j] for j in range(r_i - 1, -1, -1) if parsed_col[j] is not None), None)
            next_val = next((parsed_col[j] for j in range(r_i + 1, len(parsed_col)) if parsed_col[j] is not None), None)

            if has_ordered_seq and prev_val is not None and next_val is not None:
                imputed_val = (prev_val + next_val) / 2.0
                method = "linear_interpolation"
                reason = f"Interpolated midpoint between adjacent ordered values ({prev_val:g} and {next_val:g})."
            else:
                imputed_val = col_median
                method = "median_imputation"
                reason = f"Imputed robust column median ({col_median:g}) across {len(valid_vals)} valid observations."

            clean_str = _format_clean_num(imputed_val, as_percent=info["is_pct"], prefer_int=False)
            entry["data"][col] = clean_str
            parsed_col[r_i] = imputed_val
            change_log.append(
                RepairChangeLogEntry(
                    row_id=str(entry["orig_row"]),
                    column_name=col,
                    original_value="",
                    new_value=clean_str,
                    issue_category="Missing Value",
                    correction_method=method,
                    reason=reason,
                )
            )
            track_issue("Missing Value", col, detected=1, fixed=1, desc="Statistically imputed numeric missing value(s).")

    cleaned_entries = [
        entry for r_i, entry in enumerate(post_missing_rows) if r_i not in rows_to_drop_for_missing
    ]

    # Pass D: Flag Uncertain Values (Invalid %, Negatives, Out-of-Range, Extreme Outliers) for Human Review
    for col in headers:
        info = roles[col]
        if info["role"] != "numeric":
            continue

        col_nums: list[tuple[int, float, dict[str, Any]]] = []
        for r_i, entry in enumerate(cleaned_entries):
            _, val, _, _ = _parse_formatted_number(entry["data"][col])
            if val is not None:
                col_nums.append((r_i, val, entry))

        flagged_indices_for_col: set[int] = set()
        for r_i, val, entry in col_nums:
            if info["is_pct"] and (val < 0 or val > 100):
                flagged_indices_for_col.add(r_i)
                review_items.append(
                    RepairReviewItem(
                        original_row=entry["orig_row"],
                        column_name=col,
                        issue_category="Invalid Percentage",
                        flagged_value=entry["data"][col],
                        review_reason=f"Percentage value {entry['data'][col]} falls outside valid 0%–100% bounds (retained in cleaned CSV without arbitrary scaling).",
                        suggested_action="Verify whether value is a data-entry typo (e.g. 14.5% vs 145%) or an index/growth ratio.",
                        isolated_from_cleaned=False,
                        row_snapshot=entry["snapshot"],
                    )
                )
                track_issue("Invalid Percentage", col, detected=1, review=1, desc="Flagged percentage outside 0%–100% for human review.")
            elif info["non_neg_domain"] and val < 0:
                flagged_indices_for_col.add(r_i)
                review_items.append(
                    RepairReviewItem(
                        original_row=entry["orig_row"],
                        column_name=col,
                        issue_category="Negative Value",
                        flagged_value=entry["data"][col],
                        review_reason=f"Negative value {entry['data'][col]} in predominantly positive metric '{col}' (retained pending verification).",
                        suggested_action="Confirm whether negative value represents a refund/adjustment or a sign error.",
                        isolated_from_cleaned=False,
                        row_snapshot=entry["snapshot"],
                    )
                )
                track_issue("Negative Value", col, detected=1, review=1, desc="Flagged unexpected negative value(s) for review.")

            if allowed_ranges and col in allowed_ranges:
                lo, hi = allowed_ranges[col]
                if (lo is not None and val < lo) or (hi is not None and val > hi):
                    flagged_indices_for_col.add(r_i)
                    review_items.append(
                        RepairReviewItem(
                            original_row=entry["orig_row"],
                            column_name=col,
                            issue_category="Out-of-Range Value",
                            flagged_value=entry["data"][col],
                            review_reason=f"Value {val:g} violates allowed range [{lo}, {hi}].",
                            suggested_action="Verify measurement scale or correct value.",
                            isolated_from_cleaned=False,
                            row_snapshot=entry["snapshot"],
                        )
                    )
                    track_issue("Out-of-Range Value", col, detected=1, review=1, desc="Flagged value(s) outside allowed bounds.")

        # Extreme outlier detection (excluding already flagged invalid % / negatives)
        pure_nums = [val for r_i, val, _ in col_nums if r_i not in flagged_indices_for_col]
        if len(pure_nums) >= 6:
            arr = np.asarray(pure_nums, dtype=float)
            med = float(np.median(arr))
            mad = float(np.median(np.abs(arr - med)))
            q1, q3 = np.percentile(arr, [25, 75])
            iqr = float(q3 - q1)
            for r_i, val, entry in col_nums:
                if r_i in flagged_indices_for_col:
                    continue
                mod_z = (0.6745 * abs(val - med) / mad) if mad > 1e-12 else 0.0
                iqr_out = iqr > 1e-12 and (val < q1 - 3.0 * iqr or val > q3 + 3.0 * iqr)
                if mod_z > 3.5 or iqr_out:
                    review_items.append(
                        RepairReviewItem(
                            original_row=entry["orig_row"],
                            column_name=col,
                            issue_category="Extreme Outlier",
                            flagged_value=entry["data"][col],
                            review_reason=f"Extreme statistical outlier (median={med:g}, IQR={iqr:g}, mod-Z={mod_z:.2f}); retained without altering real data.",
                            suggested_action="Confirm whether this spike is a genuine event or a decimal/unit typo.",
                            isolated_from_cleaned=False,
                            row_snapshot=entry["snapshot"],
                        )
                    )
                    track_issue("Extreme Outlier", col, detected=1, review=1, desc="Flagged extreme statistical outlier(s) for confirmation.")

    cleaned_rows_matrix = [[entry["data"][col] for col in headers] for entry in cleaned_entries]
    if not cleaned_rows_matrix:
        raise DatasetValidationError(
            "No valid rows remained after isolating unrecoverable errors; manual review of source CSV is required.",
            status_code=400,
        )

    # Pass E: Write & Re-Validate Generated Cleaned CSV
    cleaned_csv_bytes = _rows_to_csv_bytes(headers, cleaned_rows_matrix)
    reopened_headers, reopened_rows = parse_csv_bytes(cleaned_csv_bytes, filename="veriviz_cleaned_dataset.csv")
    cleaned_dataset_id = uuid.uuid4().hex[:12]
    cleaned_ds = build_stored_dataset(
        dataset_id=cleaned_dataset_id,
        filename="veriviz_cleaned_dataset.csv",
        headers=reopened_headers,
        rows=reopened_rows,
        source="csv",
    )

    reopened_df = pd.DataFrame(reopened_rows, columns=reopened_headers, dtype=str)
    val_after = _measure_metrics(reopened_df, roles, allowed_ranges=allowed_ranges, reopen_verified=True)
    quality_after = _compute_quality_score(val_after, len(reopened_rows) * col_count, len(reopened_rows))

    # Build Change Log CSV bytes
    change_headers = [
        "Row_ID",
        "Column_Name",
        "Original_Value",
        "New_Value",
        "Issue_Category",
        "Correction_Method",
        "Reason",
    ]
    change_rows = [
        [c.row_id, c.column_name, c.original_value, c.new_value, c.issue_category, c.correction_method, c.reason]
        for c in change_log
    ]
    change_log_bytes = _rows_to_csv_bytes(change_headers, change_rows)

    # Build Review Required CSV bytes (when unresolved items exist)
    review_csv_bytes: Optional[bytes] = None
    if review_items:
        rev_headers = ["Original_Row", "Column_Name", "Issue_Category", "Flagged_Value", "Isolated_From_Cleaned", "Review_Reason", "Suggested_Action"] + headers
        rev_rows = [
            [
                str(r.original_row),
                r.column_name,
                r.issue_category,
                r.flagged_value,
                "YES" if r.isolated_from_cleaned else "NO",
                r.review_reason,
                r.suggested_action,
            ]
            + [r.row_snapshot.get(h, "") for h in headers]
            for r in review_items
        ]
        review_csv_bytes = _rows_to_csv_bytes(rev_headers, rev_rows)

    issue_summaries = [
        RepairIssueSummary(
            category=cat,
            column_name=col,
            detected_count=meta["detected"],
            auto_fixed_count=meta["fixed"],
            review_required_count=meta["review"],
            description=meta["desc"],
        )
        for (cat, col), meta in issue_tracker.items()
    ]

    repair_id = uuid.uuid4().hex[:12]
    created_at = datetime.now(timezone.utc).isoformat()
    quality_method = (
        "Starts at 100; subtracts weighted issue density across missing cells, duplicates, invalid types/dates, "
        "category/format noise, and unresolved review flags. Remaining review flags prevent an artificial 100% score."
    )
    limitations = [
        "Automated repairs only apply deterministic formatting, case standardization, ISO date normalization, exact deduplication, and bounded numeric imputation.",
        "Extreme statistical outliers, negative values, and out-of-range percentages are never arbitrarily overwritten; they are preserved for human confirmation in veriviz_review_required.csv.",
        "Unparseable text in numeric columns, invalid calendar dates, and missing non-numeric keys are isolated rather than fabricated.",
        "Automated data quality scoring measures structural/statistical hygiene, not real-world ground truth.",
    ]

    pdf_bytes = build_repair_correction_pdf(
        original_filename=filename,
        repair_id=repair_id,
        created_at=created_at,
        original_records=orig_row_count,
        corrected_records=len(reopened_rows),
        column_count=col_count,
        quality_before=quality_before,
        quality_after=quality_after,
        quality_method=quality_method,
        val_before=val_before,
        val_after=val_after,
        issue_summaries=issue_summaries,
        change_log=change_log,
        review_items=review_items,
        limitations=limitations,
    )

    repair_storage.save_job_files(
        repair_id=repair_id,
        original_filename=filename,
        original_bytes=raw_bytes,
        cleaned_csv_bytes=cleaned_csv_bytes,
        change_log_bytes=change_log_bytes,
        correction_report_pdf_bytes=pdf_bytes,
        review_required_bytes=review_csv_bytes,
    )

    fixed_count = sum(1 for c in change_log if c.correction_method != "isolate_for_review")
    review_count = len(review_items)
    detected_total = sum(s.detected_count for s in issue_summaries)

    files = RepairOutputFiles(
        cleaned_csv_filename="veriviz_cleaned_dataset.csv",
        cleaned_csv_url=f"/api/repair/{repair_id}/download/cleaned_csv",
        correction_report_filename="veriviz_correction_report.pdf",
        correction_report_url=f"/api/repair/{repair_id}/download/correction_report_pdf",
        change_log_filename="veriviz_change_log.csv",
        change_log_url=f"/api/repair/{repair_id}/download/change_log_csv",
        review_required_filename="veriviz_review_required.csv" if review_csv_bytes else None,
        review_required_url=f"/api/repair/{repair_id}/download/review_required_csv" if review_csv_bytes else None,
    )

    result = RepairResult(
        repair_id=repair_id,
        original_filename=filename,
        cleaned_dataset_id=cleaned_dataset_id,
        created_at=created_at,
        status_message=(
            f"Cleaned {orig_row_count} original records into {len(reopened_rows)} validated records "
            f"({fixed_count} auto-fixed, {review_count} flagged/isolated for review)."
        ),
        original_record_count=orig_row_count,
        corrected_record_count=len(reopened_rows),
        column_count=col_count,
        headers=reopened_headers,
        issues_detected_count=detected_total,
        issues_auto_fixed_count=fixed_count,
        issues_requiring_review_count=review_count,
        data_quality_before=quality_before,
        data_quality_after=quality_after,
        quality_scoring_method=quality_method,
        validation_before=val_before,
        validation_after=val_after,
        issue_summaries=issue_summaries,
        change_log=change_log,
        review_items=review_items,
        cleaned_preview_rows=reopened_rows[:50],
        cleaned_dataset_preview=dataset_to_preview(cleaned_ds),
        files=files,
        limitations=limitations,
    )
    return result, cleaned_ds
