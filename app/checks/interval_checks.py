from __future__ import annotations

import calendar
from typing import Optional

import numpy as np
import pandas as pd

from app.csv_handler import try_parse_date, try_parse_number
from app.schemas import ChartSettings, Finding, HighlightRegion

INTERVAL_CHECK_LIMITS = (
    "Checks numeric or date-formatted X-axis labels for irregular gaps when plotted on equal "
    "categorical steps. Regular monthly, quarterly, and annual calendar spacing are recognized as even."
)


def _is_regular_calendar_spacing(dates: list[pd.Timestamp]) -> bool:
    """Return True if dates advance by a uniform number of calendar months (monthly/quarterly/yearly)."""
    if len(dates) < 3:
        return True
    month_indices = [d.year * 12 + d.month for d in dates]
    month_diffs = [month_indices[i + 1] - month_indices[i] for i in range(len(month_indices) - 1)]
    first_step = month_diffs[0]
    if first_step <= 0 or any(step != first_step for step in month_diffs):
        return False

    # Same day of month OR all end-of-month
    days = [d.day for d in dates]
    all_eom = all(d.day == calendar.monthrange(d.year, d.month)[1] for d in dates)
    if all_eom or len(set(days)) == 1:
        return True
    return False


def analyze_x_axis_scale(labels: list[str]) -> dict:
    """
    Determine whether labels are numeric, dates, or categorical, and provide numeric coordinates
    plus interval gap diagnostics.
    """
    if len(labels) < 3:
        return {"kind": "short", "coords": None, "uneven": False}

    # Try pure numeric X labels (exclude % labels)
    num_parsed = [try_parse_number(lbl) for lbl in labels]
    if all(ok and not had_pct for ok, _, had_pct in num_parsed):
        coords = [float(val) for _, val, _ in num_parsed if val is not None]
        diffs = np.diff(coords)
        if np.all(diffs > 0) or np.all(diffs < 0):
            abs_diffs = np.abs(diffs)
            min_gap = float(np.min(abs_diffs))
            max_gap = float(np.max(abs_diffs))
            rel_spread = (max_gap - min_gap) / max_gap if max_gap > 0 else 0.0
            ratio = (max_gap / min_gap) if min_gap > 0 else float("inf")
            return {
                "kind": "numeric",
                "coords": coords,
                "diffs": [round(float(d), 4) for d in abs_diffs],
                "min_gap": min_gap,
                "max_gap": max_gap,
                "ratio": ratio,
                "uneven": rel_spread > 0.05,
                "non_monotonic": False,
                "unit": "units",
            }
        return {
            "kind": "numeric",
            "coords": coords,
            "uneven": False,
            "non_monotonic": True,
            "unit": "units",
        }

    # Try date X labels
    date_parsed = [try_parse_date(lbl) for lbl in labels]
    if all(dt is not None for dt in date_parsed):
        dates = [dt for dt in date_parsed if dt is not None]
        epoch_days = [(dt - dates[0]).total_seconds() / 86400.0 for dt in dates]
        diffs = np.diff(epoch_days)
        if np.all(diffs > 0):
            if _is_regular_calendar_spacing(dates):
                return {
                    "kind": "date",
                    "coords": epoch_days,
                    "origin_iso": dates[0].strftime("%Y-%m-%d"),
                    "uneven": False,
                    "non_monotonic": False,
                    "calendar_regular": True,
                    "unit": "days",
                }
            min_gap = float(np.min(diffs))
            max_gap = float(np.max(diffs))
            rel_spread = (max_gap - min_gap) / max_gap if max_gap > 0 else 0.0
            ratio = (max_gap / min_gap) if min_gap > 0 else float("inf")
            return {
                "kind": "date",
                "coords": epoch_days,
                "origin_iso": dates[0].strftime("%Y-%m-%d"),
                "diffs": [round(float(d), 2) for d in diffs],
                "min_gap": min_gap,
                "max_gap": max_gap,
                "ratio": ratio,
                "uneven": rel_spread > 0.10,
                "non_monotonic": False,
                "calendar_regular": False,
                "unit": "days",
            }
        return {
            "kind": "date",
            "coords": epoch_days,
            "uneven": False,
            "non_monotonic": True,
            "unit": "days",
        }

    return {"kind": "category", "coords": None, "uneven": False}


def check_uneven_intervals(
    settings: ChartSettings,
    labels_shown: list[str],
) -> tuple[list[Finding], Optional[str], dict]:
    """Check 4: Detect unevenly spaced numeric or date labels drawn at equal spacing."""
    diag = analyze_x_axis_scale(labels_shown)

    if settings.chart_type == "pie":
        return [], "Check 4 (Uneven Intervals): Not applicable to pie charts.", diag

    if diag["kind"] == "short":
        return [], "Check 4 (Uneven Intervals): Needs at least 3 shown points to evaluate spacing.", diag

    if diag["kind"] == "category":
        return [], "Check 4 (Uneven Intervals): Not applicable — X-axis labels are categorical.", diag

    if diag.get("non_monotonic"):
        return [
            Finding(
                id="non_monotonic_x",
                check_number=4,
                name="Out-of-Order or Duplicate X-Axis Sequence",
                severity="WARNING",
                evidence={"kind": diag["kind"], "labels": labels_shown[:10]},
                evidence_text=f"{diag['kind'].title()} labels on the X-axis are not strictly ordered.",
                impact="Unsorted or repeated X-axis values distort visual trend direction and slope.",
                suggested_fix="Sort rows chronologically/numerically before plotting.",
                limits=INTERVAL_CHECK_LIMITS,
                highlight=HighlightRegion(kind="uneven_intervals", note="Non-monotonic X-axis order"),
            )
        ], None, diag

    if diag.get("uneven"):
        ratio = diag["ratio"]
        severity = "HIGH" if ratio >= 2.0 else "WARNING"
        unit = diag["unit"]
        return [
            Finding(
                id="uneven_intervals",
                check_number=4,
                name="Uneven X-Axis Intervals Drawn Evenly",
                severity=severity,  # type: ignore[arg-type]
                evidence={
                    "kind": diag["kind"],
                    "gaps": diag["diffs"][:12],
                    "min_gap": round(diag["min_gap"], 2),
                    "max_gap": round(diag["max_gap"], 2),
                    "gap_ratio": round(ratio, 2),
                    "unit": unit,
                },
                evidence_text=(
                    f"Consecutive {diag['kind']} steps vary from {diag['min_gap']:g} to {diag['max_gap']:g} {unit} "
                    f"(ratio {ratio:.2f}x; gaps = {diag['diffs'][:8]}), yet categorical plotting spaces every point equally."
                ),
                impact=(
                    "Drawing unequal time or numeric intervals at equal horizontal widths artificially flattens "
                    "rapid changes or compresses slow periods, distorting perceived rates of change."
                ),
                suggested_fix="Plot the X-axis on a proportional continuous scale rather than evenly spaced categories.",
                limits=INTERVAL_CHECK_LIMITS,
                highlight=HighlightRegion(
                    kind="uneven_intervals",
                    note=f"Horizontal spacing hides {diag['min_gap']:g}–{diag['max_gap']:g} {unit} gap differences",
                ),
            )
        ], None, diag

    return [], f"Check 4 (Uneven Intervals): Passed (evenly spaced {diag['kind']} axis).", diag
