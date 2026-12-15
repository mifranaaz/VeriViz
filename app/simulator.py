from __future__ import annotations

import numpy as np
from scipy import stats

from app.checks.axis_checks import compute_lie_factor
from app.checks.runner import resolve_window_bounds
from app.csv_handler import (
    DatasetValidationError,
    StoredDataset,
    extract_label_series,
    extract_numeric_series,
)
from app.schemas import ChartRenderPayload, SimulationRequest, SimulationResponse


def _compute_slope(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    xs = list(range(len(values)))
    if np.std(xs) < 1e-12:
        return None
    res = stats.linregress(xs, values)
    return round(float(res.slope), 4)


def run_truth_simulation(dataset: StoredDataset, req: SimulationRequest) -> SimulationResponse:
    """
    Truth Simulator: recompute visual presentation metrics when adjusting axis bounds,
    tick intervals, baseline mode, orientation, aspect ratio, or plotted data range
    without altering underlying dataset values.
    """
    settings = req.settings
    labels_all = extract_label_series(dataset, settings.x_column)
    values_all, _ = extract_numeric_series(dataset, settings.y_column)
    y2_all = None
    if settings.y2_column and settings.dual_axis:
        y2_all, _ = extract_numeric_series(dataset, settings.y2_column)

    total_rows = len(values_all)
    orig_first, orig_last = resolve_window_bounds(settings, total_rows)
    orig_labels = labels_all[orig_first - 1 : orig_last]
    orig_values = values_all[orig_first - 1 : orig_last]
    orig_y2 = y2_all[orig_first - 1 : orig_last] if y2_all is not None else None

    sim_first = req.sim_first_row if req.sim_first_row is not None else orig_first
    sim_last = req.sim_last_row if req.sim_last_row is not None else orig_last
    if sim_first < 1 or sim_first > total_rows:
        raise DatasetValidationError(
            f"Simulated first row ({sim_first}) must be between 1 and {total_rows}.",
            status_code=400,
        )
    if sim_last < sim_first or sim_last > total_rows:
        raise DatasetValidationError(
            f"Simulated last row ({sim_last}) must be between {sim_first} and {total_rows}.",
            status_code=400,
        )

    sim_labels = labels_all[sim_first - 1 : sim_last]
    sim_values = values_all[sim_first - 1 : sim_last]
    sim_y2 = y2_all[sim_first - 1 : sim_last] if y2_all is not None else None

    if req.sim_step_size is not None and req.sim_step_size <= 0:
        raise DatasetValidationError("Simulation axis interval (step size) must be strictly positive.", status_code=400)
    if req.sim_aspect_ratio < 0.4 or req.sim_aspect_ratio > 4.0:
        raise DatasetValidationError("Simulation aspect ratio must be between 0.4 and 4.0.", status_code=400)

    min_v = min(sim_values)
    max_v = max(sim_values)
    orig_min_v = min(orig_values)
    orig_max_v = max(orig_values)

    orig_y_min = (
        settings.y_min
        if settings.y_min is not None
        else (0.0 if (settings.chart_type == "bar" and orig_min_v >= 0) else orig_min_v)
    )
    orig_y_max = settings.y_max if settings.y_max is not None else orig_max_v
    if orig_y_max <= orig_y_min:
        orig_y_max = orig_y_min + 1.0

    sim_y_min = 0.0 if req.sim_baseline_zero else (req.sim_y_min if req.sim_y_min is not None else orig_y_min)
    sim_y_max = req.sim_y_max if req.sim_y_max is not None else max(orig_y_max, max_v)
    if sim_y_min >= sim_y_max:
        raise DatasetValidationError(
            f"Simulated Y-axis minimum ({sim_y_min:g}) must be strictly less than maximum ({sim_y_max:g}).",
            status_code=400,
        )

    orig_span = round(orig_y_max - orig_y_min, 4)
    sim_span = round(sim_y_max - sim_y_min, 4)

    orig_ratio = None
    if orig_min_v > orig_y_min and orig_max_v > orig_min_v:
        orig_ratio = round((orig_max_v - orig_y_min) / (orig_min_v - orig_y_min), 2)

    sim_ratio = None
    if min_v > sim_y_min and max_v > min_v:
        sim_ratio = round((max_v - sim_y_min) / (min_v - sim_y_min), 2)

    sim_lf = None
    lf_note = "Not computable (requires positive distinct values above simulated baseline)."
    if settings.chart_type != "pie" and len(sim_values) >= 2:
        pos = [v for v in sim_values if v > 0]
        if len(pos) >= 2:
            a, b = min(pos), max(pos)
            calc = compute_lie_factor(a, b, sim_y_min)
            if calc["computable"]:
                sim_lf = round(float(calc["lie_factor"]), 3)
                lf_note = (
                    f"Comparing {a:g} vs {b:g} with simulated baseline {sim_y_min:g}: "
                    f"Lie Factor = {sim_lf:.2f}x (1.00x = exact proportion)."
                )
            else:
                lf_note = calc["reason"]

    sim_slope = _compute_slope(sim_values)
    full_slope = _compute_slope(values_all)

    changes: list[str] = []
    if abs(sim_y_min - orig_y_min) > 1e-6:
        changes.append(f"Y-axis baseline moved from {orig_y_min:g} to {sim_y_min:g}")
    if abs(sim_y_max - orig_y_max) > 1e-6:
        changes.append(f"Y-axis ceiling adjusted from {orig_y_max:g} to {sim_y_max:g}")
    if sim_first != orig_first or sim_last != orig_last:
        changes.append(f"Data range changed from rows {orig_first}–{orig_last} to rows {sim_first}–{sim_last}")
    if req.sim_step_size is not None:
        changes.append(f"Tick interval set to {req.sim_step_size:g}")
    if abs(req.sim_aspect_ratio - 1.8) > 0.05:
        changes.append(f"Chart proportions set to {req.sim_aspect_ratio:.2f}:1")
    if req.sim_inverted != settings.inverted_axis:
        changes.append("Inverted axis toggled" if req.sim_inverted else "Restored upward Y-axis")
    if not changes:
        changes.append("Matches original visual settings")

    impact_parts = []
    if sim_ratio is not None and orig_ratio is not None and abs(sim_ratio - orig_ratio) > 0.05:
        impact_parts.append(
            f"The visual height/position ratio between peak ({max_v:g}) and low ({min_v:g}) shifts from {orig_ratio:.2f}x to {sim_ratio:.2f}x."
        )
    elif sim_span != orig_span:
        pct_span = ((sim_span - orig_span) / orig_span) * 100.0 if orig_span else 0.0
        impact_parts.append(
            f"Changing the Y-axis span from {orig_span:g} to {sim_span:g} ({pct_span:+.1f}%) alters apparent trend steepness."
        )
    if sim_slope is not None and full_slope is not None and (sim_first != 1 or sim_last != total_rows):
        if (sim_slope > 0) != (full_slope > 0) and abs(full_slope) > 1e-9:
            impact_parts.append(
                f"Rows {sim_first}–{sim_last} reverse the full-dataset trend (window slope {sim_slope:+.2f} vs overall {full_slope:+.2f})."
            )
        else:
            impact_parts.append(
                f"Window slope is {sim_slope:+.2f}/step compared to full-dataset slope {full_slope:+.2f}/step."
            )
    if req.sim_aspect_ratio < 1.3:
        impact_parts.append("Narrower proportions steepen visual slopes.")
    elif req.sim_aspect_ratio > 2.3:
        impact_parts.append("Wider proportions flatten visual slopes.")
    if sim_lf is not None:
        impact_parts.append(lf_note)
    if not impact_parts:
        impact_parts.append("Adjust Y-min, Y-max, scale intervals, proportions, or data range to see visual impact.")

    original_chart = ChartRenderPayload(
        chart_type=settings.chart_type,
        labels=orig_labels,
        x_scale_type="category",
        values=orig_values,
        y2_values=orig_y2,
        y_label=settings.y_column,
        y2_label=settings.y2_column if settings.dual_axis else None,
        y_min=settings.y_min,
        y_max=settings.y_max,
        begin_at_zero=settings.y_min is None and settings.chart_type == "bar",
        inverted_axis=settings.inverted_axis,
        dual_axis=settings.dual_axis,
        is_3d=settings.is_3d,
    )

    simulated_chart = ChartRenderPayload(
        chart_type=settings.chart_type,
        labels=sim_labels,
        x_scale_type="category",
        values=sim_values,
        y2_values=sim_y2,
        y_label=settings.y_column,
        y2_label=settings.y2_column if settings.dual_axis else None,
        y_min=sim_y_min,
        y_max=sim_y_max,
        begin_at_zero=sim_y_min <= 0,
        inverted_axis=req.sim_inverted,
        dual_axis=settings.dual_axis,
        is_3d=False,
    )

    return SimulationResponse(
        original_chart=original_chart,
        simulated_chart=simulated_chart,
        original_span=orig_span,
        simulated_span=sim_span,
        original_visual_ratio=orig_ratio,
        simulated_visual_ratio=sim_ratio,
        simulated_lie_factor=sim_lf,
        lie_factor_note=lf_note,
        aspect_ratio=req.sim_aspect_ratio,
        step_size=req.sim_step_size,
        sim_first_row=sim_first,
        sim_last_row=sim_last,
        total_rows=total_rows,
        simulated_slope=sim_slope,
        full_dataset_slope=full_slope,
        visual_impact_summary=" ".join(impact_parts),
        changes_from_original=changes,
    )
