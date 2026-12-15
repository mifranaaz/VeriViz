from __future__ import annotations

from typing import Optional

import numpy as np
from scipy import stats

from app.schemas import ChartSettings, Finding, HighlightRegion

WINDOW_CHECK_LIMITS = (
    "Compares ordinary least squares (OLS) linear trend slope across the shown rows versus all rows "
    "in the dataset. Assumes linear trends are an informative baseline; seasonal cycles may need "
    "multi-year alignment."
)


def _direction_label(slope: float, eps: float = 1e-9) -> str:
    if slope > eps:
        return "increasing"
    if slope < -eps:
        return "decreasing"
    return "flat"


def check_chosen_window(
    settings: ChartSettings,
    labels_all: list[str],
    values_all: list[float],
    first_row: int,
    last_row: int,
    x_diag_all: dict,
) -> tuple[list[Finding], Optional[str], Optional[list[float]]]:
    """
    Check 6: Compare linear trend of shown window against full dataset.
    Flags if direction differs or slope differs by more than 2x.
    """
    total_rows = len(values_all)
    is_full = first_row == 1 and last_row == total_rows

    if is_full:
        return [], f"Check 6 (Chosen Window): Passed (all {total_rows} of {total_rows} rows shown).", None

    if settings.chart_type == "pie":
        return [
            Finding(
                id="chosen_window",
                check_number=6,
                name="Partial Row Window on Pie Chart",
                severity="HIGH",
                evidence={
                    "first_row": first_row,
                    "last_row": last_row,
                    "total_rows": total_rows,
                },
                evidence_text=f"Pie chart displays only rows {first_row}–{last_row} out of {total_rows} rows.",
                impact="Filtering out categories changes the denominator and inflates remaining slice shares.",
                suggested_fix=f"Include all rows 1–{total_rows} or explicitly group excluded rows into 'Other'.",
                limits=WINDOW_CHECK_LIMITS,
                highlight=HighlightRegion(kind="chosen_window", note="Subset of categories omitted"),
            )
        ], None, None

    start_idx = first_row - 1
    end_idx = last_row
    shown_vals = values_all[start_idx:end_idx]
    shown_count = len(shown_vals)

    if shown_count < 2:
        return [
            Finding(
                id="chosen_window",
                check_number=6,
                name="Narrow Row Window Hides Overall Trend",
                severity="WARNING",
                evidence={"first_row": first_row, "last_row": last_row, "total_rows": total_rows},
                evidence_text=f"Only {shown_count} row shown (rows {first_row}–{last_row} of {total_rows}); cannot verify trend within window.",
                impact="Showing a single point conceals the surrounding trajectory across the full dataset.",
                suggested_fix=f"Show all {total_rows} rows (rows 1–{total_rows}) to reveal complete context.",
                limits=WINDOW_CHECK_LIMITS,
                highlight=HighlightRegion(kind="chosen_window", note="Single-row slice omits trend"),
            )
        ], None, None

    # Use consistent X coordinates across full and shown sets
    if x_diag_all.get("coords") and not x_diag_all.get("non_monotonic"):
        x_all = [float(c) for c in x_diag_all["coords"]]
        x_unit = f"per {x_diag_all.get('unit', 'unit')}"
    else:
        x_all = [float(i) for i in range(total_rows)]
        x_unit = "per row"

    x_shown = x_all[start_idx:end_idx]

    if np.std(x_all) < 1e-12 or np.std(x_shown) < 1e-12:
        return [], "Check 6 (Chosen Window): X coordinates have zero variance; trend cannot be compared.", None

    res_all = stats.linregress(x_all, values_all)
    res_shown = stats.linregress(x_shown, shown_vals)

    slope_all = float(res_all.slope)
    intercept_all = float(res_all.intercept)
    r_all = float(res_all.rvalue) if not np.isnan(res_all.rvalue) else 0.0

    slope_shown = float(res_shown.slope)
    r_shown = float(res_shown.rvalue) if not np.isnan(res_shown.rvalue) else 0.0

    dir_all = _direction_label(slope_all)
    dir_shown = _direction_label(slope_shown)
    direction_differs = dir_all != dir_shown

    eps = 1e-9
    abs_all = abs(slope_all)
    abs_shown = abs(slope_shown)
    if abs_all > eps and abs_shown > eps:
        slope_ratio = max(abs_shown, abs_all) / min(abs_shown, abs_all)
        slope_differs_gt_2x = slope_ratio > 2.0
    elif abs_all <= eps and abs_shown <= eps:
        slope_ratio = 1.0
        slope_differs_gt_2x = False
    else:
        slope_ratio = float("inf")
        slope_differs_gt_2x = True

    trendline_all = [round(slope_all * x + intercept_all, 4) for x in x_all]

    if direction_differs or slope_differs_gt_2x:
        severity = "HIGH" if (direction_differs or slope_ratio > 3.0) else "WARNING"
        reasons = []
        if direction_differs:
            reasons.append(f"trend direction reverses ({dir_shown} in window vs {dir_all} overall)")
        if slope_differs_gt_2x:
            ratio_str = f"{slope_ratio:.2f}x" if slope_ratio != float("inf") else ">2x (flat vs trending)"
            reasons.append(f"slope magnitude differs by {ratio_str} (> 2.0x limit)")

        return [
            Finding(
                id="chosen_window",
                check_number=6,
                name="Cherry-Picked Time/Row Window",
                severity=severity,  # type: ignore[arg-type]
                evidence={
                    "first_row": first_row,
                    "last_row": last_row,
                    "shown_rows": shown_count,
                    "total_rows": total_rows,
                    "slope_shown": round(slope_shown, 6),
                    "slope_all": round(slope_all, 6),
                    "direction_shown": dir_shown,
                    "direction_all": dir_all,
                    "slope_ratio": round(slope_ratio, 4) if slope_ratio != float("inf") else None,
                    "r_shown": round(r_shown, 4),
                    "r_all": round(r_all, 4),
                    "x_unit": x_unit,
                },
                evidence_text=(
                    f"Rows {first_row}–{last_row} ({labels_all[start_idx]} to {labels_all[end_idx - 1]}) "
                    f"have linear slope {slope_shown:+.4f} {x_unit} ({dir_shown}, r={r_shown:.2f}), whereas "
                    f"all {total_rows} rows have slope {slope_all:+.4f} {x_unit} ({dir_all}, r={r_all:.2f}): "
                    + " and ".join(reasons)
                    + "."
                ),
                impact=(
                    "Selecting a favorable sub-window hides the broader trajectory and creates a misleading "
                    "impression of sustained growth or decline."
                ),
                suggested_fix=f"Expand the plotted window to all {total_rows} rows (1–{total_rows}) and show the full-dataset trend.",
                limits=WINDOW_CHECK_LIMITS,
                highlight=HighlightRegion(
                    kind="chosen_window",
                    note=f"Window rows {first_row}–{last_row} differ from full-dataset trend ({dir_all})",
                ),
            )
        ], None, trendline_all

    return [], (
        f"Check 6 (Chosen Window): Passed (rows {first_row}–{last_row} slope {slope_shown:+.3f} aligns with "
        f"overall slope {slope_all:+.3f}, ratio {slope_ratio:.2f}x <= 2.0x)."
    ), trendline_all
