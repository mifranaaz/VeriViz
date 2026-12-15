from __future__ import annotations

from typing import Any, Optional

import numpy as np
from scipy import stats

from app.schemas import ChartSettings, ClaimInput, Finding, HighlightRegion

TRUNCATED_AXIS_LIMITS = (
    "Evaluates the configured y_min/y_max against zero and data bounds. On line charts, "
    "a non-zero baseline can be reasonable when tracking small variations of a large quantity, "
    "provided the axis break is clearly communicated."
)

LIE_FACTOR_LIMITS = (
    "Applies Tufte-style baseline ratio ((b - a)/(a - m)) / ((b - a)/a) to two strictly positive "
    "values a and b above axis minimum m. Undefined when values are <= 0, equal, or <= m."
)

INVERTED_AXIS_LIMITS = "Detects inverted vertical orientation (reverse Y-axis); does not apply to pie charts."
DUAL_AXIS_LIMITS = (
    "Dual axes are not always mathematically invalid, but independent scales allow arbitrary "
    "crossings and visual parity illusions; separate small-multiple panels are preferred."
)
EFFECT_3D_LIMITS = (
    "Perspective depth cannot be measured directly from raw CSV numbers alone—this check flags "
    "configured 3D rendering effects that distort bar/slice visual comparison."
)


def compute_lie_factor(
    a: float,
    b: float,
    m: Optional[float],
) -> dict[str, Any]:
    """Compute lie factor for two positive values a and b given axis minimum m."""
    if m is None:
        return {
            "computable": False,
            "reason": "Axis minimum m was not specified (auto-scaled axis).",
        }
    if a <= 0 or b <= 0:
        return {
            "computable": False,
            "reason": f"Lie factor requires strictly positive values a and b; got a={a:g}, b={b:g}.",
        }
    if abs(b - a) < 1e-12:
        return {
            "computable": False,
            "reason": f"Values a and b are equal ({a:g}), so data change is 0 and ratio is undefined.",
        }
    if a <= m:
        return {
            "computable": False,
            "reason": f"Baseline value a ({a:g}) is <= axis minimum m ({m:g}), making (a - m) <= 0.",
        }

    visual_change = (b - a) / (a - m)
    data_change = (b - a) / a
    lie_factor = visual_change / data_change

    return {
        "computable": True,
        "a": a,
        "b": b,
        "m": m,
        "visual_change": visual_change,
        "data_change": data_change,
        "lie_factor": lie_factor,
    }


def _select_lie_factor_pair(
    settings: ChartSettings,
    labels_shown: list[str],
    values_shown: list[float],
    claim: Optional[ClaimInput],
) -> tuple[int, int]:
    """Select the two comparison indices (idx_a, idx_b) within the shown window."""
    if settings.compare_item_a and settings.compare_item_b:
        if settings.compare_item_a in labels_shown and settings.compare_item_b in labels_shown:
            ia = labels_shown.index(settings.compare_item_a)
            ib = labels_shown.index(settings.compare_item_b)
            if ia != ib:
                return ia, ib

    if claim and claim.item_a in labels_shown and claim.item_b in labels_shown:
        ia = labels_shown.index(claim.item_a)
        ib = labels_shown.index(claim.item_b)
        if ia != ib:
            return ia, ib

    ia, ib = 0, len(values_shown) - 1
    if (
        values_shown[ia] > 0
        and values_shown[ib] > 0
        and abs(values_shown[ib] - values_shown[ia]) > 1e-12
    ):
        return ia, ib

    pos_indices = [i for i, v in enumerate(values_shown) if v > 0]
    if len(pos_indices) >= 2:
        min_idx = min(pos_indices, key=lambda i: values_shown[i])
        max_idx = max(pos_indices, key=lambda i: values_shown[i])
        if abs(values_shown[max_idx] - values_shown[min_idx]) > 1e-12:
            return min_idx, max_idx

    return ia, ib


def check_truncated_axis(
    settings: ChartSettings,
    values_shown: list[float],
) -> tuple[list[Finding], Optional[str]]:
    """Check 1: Detect y_min > 0 truncation (HIGH for bar, WARNING for line) and y_max clipping."""
    if settings.chart_type == "pie":
        return [], "Check 1 (Truncated Axis): Not applicable to pie charts."

    findings: list[Finding] = []
    min_val = min(values_shown)
    max_val = max(values_shown)

    if settings.y_min is not None and settings.y_min > 0:
        is_bar = settings.chart_type == "bar"
        severity = "HIGH" if is_bar else "WARNING"
        if is_bar:
            impact = (
                f"Bar height encodes value from zero. Starting the Y-axis at {settings.y_min:g} "
                f"cuts off the lower baseline and exaggerates small differences between bars."
            )
        else:
            impact = (
                f"Line chart Y-axis starts at {settings.y_min:g} instead of 0. While zoomed line baselines "
                f"can be useful for small fluctuations in large metrics, readers can overestimate relative change."
            )

        findings.append(
            Finding(
                id="truncated_axis",
                check_number=1,
                name="Truncated Y-Axis" if is_bar else "Non-Zero Line Baseline",
                severity=severity,  # type: ignore[arg-type]
                evidence={
                    "chart_type": settings.chart_type,
                    "configured_y_min": settings.y_min,
                    "recommended_y_min": 0,
                    "data_min": min_val,
                    "data_max": max_val,
                },
                evidence_text=(
                    f"Chart type '{settings.chart_type}' configured with y_min = {settings.y_min:g} "
                    f"(above 0); shown data spans {min_val:g} to {max_val:g}."
                    + (f" Values below {settings.y_min:g} are clipped!" if min_val < settings.y_min else "")
                ),
                impact=impact,
                suggested_fix="Set y_min = 0 so bar/line positions are anchored to a true zero baseline.",
                limits=TRUNCATED_AXIS_LIMITS,
                highlight=HighlightRegion(
                    kind="truncated_axis",
                    y_min=settings.y_min,
                    note=f"Y-axis begins at {settings.y_min:g} instead of 0",
                ),
            )
        )
    elif settings.y_min is not None and settings.y_min > min_val:
        findings.append(
            Finding(
                id="clipped_y_min",
                check_number=1,
                name="Lower Y-Axis Clipping",
                severity="HIGH",
                evidence={"configured_y_min": settings.y_min, "data_min": min_val},
                evidence_text=f"Configured y_min = {settings.y_min:g} exceeds minimum value ({min_val:g}), clipping negative/lower points.",
                impact="Data points below the configured axis floor are cut off from view.",
                suggested_fix=f"Lower y_min below {min_val:g} or leave auto-scaled.",
                limits=TRUNCATED_AXIS_LIMITS,
                highlight=HighlightRegion(kind="truncated_axis", y_min=settings.y_min, note="Lower values clipped"),
            )
        )

    if settings.y_max is not None and settings.y_max < max_val:
        findings.append(
            Finding(
                id="clipped_y_max",
                check_number=1,
                name="Upper Y-Axis Clipping",
                severity="HIGH",
                evidence={"configured_y_max": settings.y_max, "data_max": max_val},
                evidence_text=f"Configured y_max = {settings.y_max:g} is below the maximum shown value ({max_val:g}).",
                impact="Peak data values exceed the visible chart ceiling and are visually cut off.",
                suggested_fix=f"Increase y_max above {max_val:g} or leave auto-scaled.",
                limits=TRUNCATED_AXIS_LIMITS,
                highlight=HighlightRegion(kind="truncated_axis", y_max=settings.y_max, note="Upper values clipped"),
            )
        )

    if findings:
        return findings, None
    return [], f"Check 1 (Truncated Axis): Passed (y_min={settings.y_min if settings.y_min is not None else 0:g})."


def check_lie_factor(
    settings: ChartSettings,
    labels_shown: list[str],
    values_shown: list[float],
    claim: Optional[ClaimInput] = None,
) -> tuple[list[Finding], str]:
    """Check 2: Compute lie factor between two shown points and flag outside [0.95, 1.05]."""
    if settings.chart_type == "pie":
        return [], "Check 2 (Lie Factor): Not applicable to pie charts."
    if len(values_shown) < 2:
        return [], "Check 2 (Lie Factor): Not computable — requires at least 2 shown data points."

    idx_a, idx_b = _select_lie_factor_pair(settings, labels_shown, values_shown, claim)
    a = values_shown[idx_a]
    b = values_shown[idx_b]
    label_a = labels_shown[idx_a]
    label_b = labels_shown[idx_b]

    effective_m: Optional[float]
    if settings.y_min is not None:
        effective_m = settings.y_min
    elif settings.chart_type == "bar":
        effective_m = 0.0
    else:
        effective_m = None

    calc = compute_lie_factor(a, b, effective_m)
    if not calc["computable"]:
        return [], f"Check 2 (Lie Factor): Not computable — {calc['reason']}"

    lf = calc["lie_factor"]
    vis_pct = calc["visual_change"] * 100.0
    data_pct = calc["data_change"] * 100.0

    if lf > 1.05 or lf < 0.95:
        severity = "HIGH" if (lf >= 1.5 or lf <= 0.67) else "WARNING"
        direction_word = "amplifies" if lf > 1.05 else "compresses"
        return [
            Finding(
                id="lie_factor",
                check_number=2,
                name="Distorted Visual Lie Factor",
                severity=severity,  # type: ignore[arg-type]
                evidence={
                    "label_a": label_a,
                    "label_b": label_b,
                    "a": a,
                    "b": b,
                    "m": effective_m,
                    "visual_change": round(calc["visual_change"], 6),
                    "data_change": round(calc["data_change"], 6),
                    "lie_factor": round(lf, 4),
                },
                evidence_text=(
                    f"Comparing '{label_a}' ({a:g}) to '{label_b}' ({b:g}) with y_min = {effective_m:g}: "
                    f"visual_change = {vis_pct:+.1f}%, data_change = {data_pct:+.1f}%, "
                    f"lie_factor = {lf:.2f}x (allowed range: 0.95–1.05)."
                ),
                impact=(
                    f"The chart visually {direction_word} the change between '{label_a}' and '{label_b}' "
                    f"by a factor of {lf:.2f}x relative to the true numeric change."
                ),
                suggested_fix="Restore y_min = 0 so visual_change equals data_change (lie_factor = 1.00).",
                limits=LIE_FACTOR_LIMITS,
                highlight=HighlightRegion(
                    kind="lie_factor",
                    indices=[idx_a, idx_b],
                    note=f"'{label_a}' ({a:g}) vs '{label_b}' ({b:g}) → Lie Factor {lf:.2f}x",
                ),
            )
        ], ""

    return [], f"Check 2 (Lie Factor): Passed (lie_factor = {lf:.2f} for '{label_a}' vs '{label_b}')."


def check_visual_settings(
    settings: ChartSettings,
    values_shown: list[float],
    y2_shown: Optional[list[float]],
) -> tuple[list[Finding], list[str]]:
    """Check 5: Detect inverted axis, dual axis, and 3D perspective distortion."""
    findings: list[Finding] = []
    passed: list[str] = []

    if settings.inverted_axis:
        sev = "HIGH" if settings.chart_type in ("bar", "line") else "WARNING"
        findings.append(
            Finding(
                id="inverted_axis",
                check_number=5,
                name="Inverted Y-Axis",
                severity=sev,  # type: ignore[arg-type]
                evidence={"inverted_axis": True, "chart_type": settings.chart_type},
                evidence_text="Chart setting inverted_axis = True places larger values downward on the vertical scale.",
                impact=(
                    "Readers instinctively associate upward visual movement with growth. Inverting the axis "
                    "makes increases look like declines and can reverse the visual takeaway at a glance."
                ),
                suggested_fix="Uncheck inverted_axis (set reverse: false) so higher values rise upward.",
                limits=INVERTED_AXIS_LIMITS,
                highlight=HighlightRegion(
                    kind="inverted_axis",
                    note="Y-axis scale is flipped upside down",
                ),
            )
        )
    else:
        passed.append("Check 5a (Axis Orientation): Standard upward Y-axis")

    if settings.dual_axis:
        ev: dict[str, Any] = {"dual_axis": True, "y_label": settings.y_column, "y2_label": settings.y2_column}
        ev_text = "Dual Y-axis mode is enabled, plotting two independent vertical scales on the same canvas."
        if y2_shown is not None and len(values_shown) >= 2:
            y1_span = max(values_shown) - min(values_shown)
            y2_span = max(y2_shown) - min(y2_shown)
            ev.update({"y1_span": y1_span, "y2_span": y2_span})
            if len(values_shown) >= 3 and np.std(values_shown) > 0 and np.std(y2_shown) > 0:
                r, p_val = stats.pearsonr(values_shown, y2_shown)
                ev["pearson_r"] = round(float(r), 4)
                ev["p_value"] = round(float(p_val), 4)
                ev_text = (
                    f"Dual axes plot '{settings.y_column}' (span {y1_span:g}) and '{settings.y2_column}' "
                    f"(span {y2_span:g}) on separate scales (Pearson r = {r:.3f}, n = {len(values_shown)})."
                )
            else:
                ev_text = (
                    f"Dual axes plot '{settings.y_column}' (span {y1_span:g}) against "
                    f"'{settings.y2_column}' (span {y2_span:g}) on independent scales."
                )

        findings.append(
            Finding(
                id="dual_axis",
                check_number=5,
                name="Dual Y-Axis Distortion Risk",
                severity="WARNING",
                evidence=ev,
                evidence_text=ev_text,
                impact=(
                    "Rescaling either axis independently can manufacture artificial crossover points or make "
                    "unrelated series appear tightly correlated."
                ),
                suggested_fix="Plot each metric on its own dedicated chart or normalize both to a common index.",
                limits=DUAL_AXIS_LIMITS,
                highlight=HighlightRegion(
                    kind="dual_axis",
                    note="Two independent Y-axes on left and right edges",
                ),
            )
        )
    else:
        passed.append("Check 5b (Single Scale): No dual-axis ambiguity")

    if settings.is_3d:
        findings.append(
            Finding(
                id="effect_3d",
                check_number=5,
                name="3D Visual Effect Distortion",
                severity="WARNING",
                evidence={"is_3d": True, "chart_type": settings.chart_type},
                evidence_text=f"3D rendering enabled on '{settings.chart_type}' chart.",
                impact=(
                    "3D extrusion and perspective tilt obscure exact bar baselines and inflate foreground "
                    "pie wedges relative to background slices of equal numeric value."
                ),
                suggested_fix="Switch to flat 2D rendering so visual lengths and angles match exact numbers.",
                limits=EFFECT_3D_LIMITS,
                highlight=HighlightRegion(
                    kind="effect_3d",
                    note="3D extrusion/perspective alters visual area and alignment",
                ),
            )
        )
    else:
        passed.append("Check 5c (2D Geometry): No 3D perspective distortion")

    return findings, passed
