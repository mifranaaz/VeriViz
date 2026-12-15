from __future__ import annotations

from collections import defaultdict
import math
from typing import Any, Optional

import numpy as np
from scipy import stats

from app.csv_handler import (
    StoredDataset,
    extract_numeric_series_allowing_missing,
    try_parse_date,
    try_parse_number,
)
from app.schemas import ChartRecommendationItem, RecommendationsResponse


def _is_year_like(values: list[str]) -> bool:
    parsed = []
    for v in values:
        ok, num, had_pct = try_parse_number(v)
        if not ok or had_pct or num is None or not num.is_integer():
            return False
        parsed.append(int(num))
    if len(parsed) < 3:
        return False
    return all(1800 <= y <= 2100 for y in parsed) and (
        all(parsed[i] < parsed[i + 1] for i in range(len(parsed) - 1))
    )


def _why_better(rec_type: str, current_type: Optional[str]) -> str:
    cur = (current_type or "bar").lower()
    if rec_type == cur:
        return f"Matches the current '{cur}' choice, provided baseline 0 and proportional scales are preserved."
    reasons = {
        "line": f"Better than '{cur}' for ordered sequences because continuous line slope highlights direction and inflection points without cluttering categories.",
        "area": f"Better than '{cur}' when emphasizing cumulative volume above zero across consecutive time steps.",
        "bar": f"Better than '{cur}' (especially pie charts) because humans judge aligned bar lengths far more accurately than slice angles or areas.",
        "scatter": f"Better than '{cur}' when relating two continuous variables because it reveals correlation, clusters, and outliers without binning or aggregation.",
        "histogram": f"Better than '{cur}' for inspecting distribution shape, skewness, and concentration across numeric bins.",
        "box": f"Better than '{cur}' because it exposes median, quartiles (IQR), and extremes rather than hiding dispersion behind a single summary bar.",
        "heatmap": f"Better than '{cur}' for 2D categorical matrices or multi-metric correlation grids where bars would require dozens of panels.",
        "donut": f"Better than a basic pie chart by freeing central label space while limiting comparison to <= 6 positive shares.",
    }
    return reasons.get(rec_type, f"More aligned with the underlying variable types than '{cur}'.")


def generate_chart_recommendations(
    dataset: StoredDataset,
    current_chart_type: Optional[str] = None,
) -> RecommendationsResponse:
    """Analyze dataset structure and column types to recommend suitable visualizations."""
    headers = dataset.headers
    rows = dataset.rows
    row_count = len(rows)

    col_data: dict[str, list[str]] = {
        h: [row[idx] if idx < len(row) else "" for row in rows]
        for idx, h in enumerate(headers)
    }

    numeric_cols: list[str] = []
    date_cols: list[str] = []
    categorical_cols: list[str] = []
    numeric_parsed: dict[str, list[Optional[float]]] = {}
    numeric_valid: dict[str, list[float]] = {}

    for prof in dataset.columns:
        name = prof.name
        if prof.inferred_type == "numeric":
            ext = extract_numeric_series_allowing_missing(dataset, name)
            if len(ext["valid_values"]) >= 2:
                numeric_cols.append(name)
                numeric_parsed[name] = ext["aligned_values"]
                numeric_valid[name] = ext["valid_values"]
        elif prof.inferred_type == "date":
            date_cols.append(name)
        elif prof.inferred_type in ("text", "mixed"):
            categorical_cols.append(name)

    # Check if any numeric column is actually an ordered year sequence
    ordered_year_cols = [c for c in numeric_cols if _is_year_like(col_data[c])]
    pure_numeric_cols = [c for c in numeric_cols if c not in ordered_year_cols]
    if not pure_numeric_cols and numeric_cols:
        pure_numeric_cols = list(numeric_cols)

    recommendations: list[ChartRecommendationItem] = []
    unsuitable_notes: list[str] = []

    primary_y = pure_numeric_cols[0] if pure_numeric_cols else (numeric_cols[0] if numeric_cols else None)
    time_x = date_cols[0] if date_cols else (ordered_year_cols[0] if ordered_year_cols else None)
    cat_x = categorical_cols[0] if categorical_cols else None

    # Fallback X if dataset only has numeric columns
    any_x = time_x or cat_x or (headers[0] if headers else None)

    # 1. Line Chart & Area Chart (when time/ordered sequence exists)
    if time_x and primary_y and time_x != primary_y:
        paired = [
            (lbl, val)
            for lbl, val in zip(col_data[time_x], numeric_parsed[primary_y])
            if lbl != "" and val is not None
        ]
        if len(paired) >= 3:
            labels_l = [p[0] for p in paired]
            vals_l = [p[1] for p in paired]
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_line",
                    chart_type="line",
                    title=f"{primary_y} Over {time_x}",
                    recommended=True,
                    suitability_score=95,
                    reason=f"'{time_x}' is an ordered temporal sequence ({len(paired)} points), making a line chart ideal for showing trend direction and rate of change.",
                    x_column=time_x,
                    y_column=primary_y,
                    fields_used=[time_x, primary_y],
                    insight_revealed="Reveals trajectory, turning points, and overall slope across consecutive periods.",
                    limitations_to_avoid="Use proportional horizontal spacing if dates are unevenly spaced; avoid cherry-picking sub-windows.",
                    chart_spec={
                        "chart_type": "line",
                        "labels": labels_l,
                        "values": vals_l,
                        "x_label": time_x,
                        "y_label": primary_y,
                    },
                )
            )
            if all(v >= 0 for v in vals_l):
                recommendations.append(
                    ChartRecommendationItem(
                        id="rec_area",
                        chart_type="area",
                        title=f"Cumulative Volume: {primary_y} vs {time_x}",
                        recommended=True,
                        suitability_score=80,
                        reason=f"Non-negative time-ordered values in '{primary_y}' support an area chart emphasizing cumulative magnitude over '{time_x}'.",
                        x_column=time_x,
                        y_column=primary_y,
                        fields_used=[time_x, primary_y],
                        insight_revealed="Highlights overall volume and baseline distance across time.",
                        limitations_to_avoid="Area charts must anchor the Y-axis at 0; truncated baselines distort shaded area.",
                        chart_spec={
                            "chart_type": "area",
                            "labels": labels_l,
                            "values": vals_l,
                            "x_label": time_x,
                            "y_label": primary_y,
                        },
                    )
                )
    else:
        unsuitable_notes.append("Line & Area charts were not prioritized because no clear date or ordered year column was detected.")

    # 2. Bar Chart (categorical or low-cardinality discrete X + numeric Y)
    bar_x = cat_x or (any_x if any_x != primary_y else None)
    if bar_x and primary_y:
        grouped: dict[str, list[float]] = defaultdict(list)
        for lbl, val in zip(col_data[bar_x], numeric_parsed[primary_y]):
            if lbl != "" and val is not None:
                grouped[lbl].append(val)
        if 2 <= len(grouped) <= 25:
            b_labels = list(grouped.keys())
            b_vals = [round(sum(vs) / len(vs), 4) if len(vs) > 1 else vs[0] for vs in grouped.values()]
            agg_note = " (mean per category)" if any(len(vs) > 1 for vs in grouped.values()) else ""
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_bar",
                    chart_type="bar",
                    title=f"{primary_y} by {bar_x}{agg_note}",
                    recommended=True,
                    suitability_score=92 if cat_x else 84,
                    reason=f"'{bar_x}' has {len(b_labels)} discrete categories compared across numeric '{primary_y}'. Bar length from zero gives accurate magnitude comparison.",
                    x_column=bar_x,
                    y_column=primary_y,
                    fields_used=[bar_x, primary_y],
                    insight_revealed="Directly compares category sizes, rankings, and gaps between discrete items.",
                    limitations_to_avoid="Always keep bar Y-axis baseline at 0 so bar lengths reflect true ratios.",
                    chart_spec={
                        "chart_type": "bar",
                        "labels": b_labels,
                        "values": b_vals,
                        "x_label": bar_x,
                        "y_label": primary_y,
                    },
                )
            )

    # 3. Scatter Plot (>= 2 numeric columns with >= 5 paired points)
    if len(pure_numeric_cols) >= 2:
        best_pair = None
        best_abs_r = -1.0
        best_r = 0.0
        best_pts: list[dict[str, Any]] = []

        for i in range(len(pure_numeric_cols)):
            for j in range(i + 1, len(pure_numeric_cols)):
                cx, cy = pure_numeric_cols[i], pure_numeric_cols[j]
                pts = []
                for idx, (vx, vy) in enumerate(zip(numeric_parsed[cx], numeric_parsed[cy])):
                    if vx is not None and vy is not None:
                        lbl = col_data[any_x][idx] if any_x else f"Row {idx + 1}"
                        pts.append({"x": vx, "y": vy, "label": lbl})
                if len(pts) >= 5:
                    xs_arr = [p["x"] for p in pts]
                    ys_arr = [p["y"] for p in pts]
                    if np.std(xs_arr) > 0 and np.std(ys_arr) > 0:
                        r, _ = stats.pearsonr(xs_arr, ys_arr)
                        r_val = float(r)
                    else:
                        r_val = 0.0
                    if abs(r_val) > best_abs_r:
                        best_abs_r = abs(r_val)
                        best_r = r_val
                        best_pair = (cx, cy)
                        best_pts = pts

        if best_pair is not None:
            cx, cy = best_pair
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_scatter",
                    chart_type="scatter",
                    title=f"{cy} vs {cx} (r = {best_r:.2f})",
                    recommended=True,
                    suitability_score=90 if len(best_pts) >= 10 else 78,
                    reason=f"Two continuous numeric columns ('{cx}' and '{cy}', {len(best_pts)} pairs) allow direct correlation and outlier inspection (Pearson r = {best_r:.2f}).",
                    x_column=cx,
                    y_column=cy,
                    fields_used=[cx, cy],
                    insight_revealed="Reveals linear/non-linear relationships, clusters, and bivariate outliers without aggregating rows.",
                    limitations_to_avoid="Correlation visible in a scatter plot does not establish causation alone.",
                    chart_spec={
                        "chart_type": "scatter",
                        "points": best_pts[:500],
                        "x_label": cx,
                        "y_label": cy,
                        "pearson_r": round(best_r, 4),
                    },
                )
            )
    else:
        unsuitable_notes.append("Scatter plot was not recommended because fewer than 2 continuous numeric columns exist.")

    # 4. Histogram (numeric column with n >= 8)
    hist_col = pure_numeric_cols[0] if pure_numeric_cols else primary_y
    if hist_col and len(numeric_valid.get(hist_col, [])) >= 8:
        vals_h = np.asarray(numeric_valid[hist_col], dtype=float)
        if np.std(vals_h) > 0:
            bin_count = min(12, max(4, int(math.ceil(math.log2(len(vals_h)) + 1))))
            counts, edges = np.histogram(vals_h, bins=bin_count)
            bin_labels = [f"{edges[k]:.2g}–{edges[k + 1]:.2g}" for k in range(len(counts))]
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_histogram",
                    chart_type="histogram",
                    title=f"Distribution of {hist_col}",
                    recommended=True,
                    suitability_score=82,
                    reason=f"With {len(vals_h)} numeric observations in '{hist_col}', a histogram reveals distribution shape, skew, and concentration across {len(counts)} bins.",
                    x_column=hist_col,
                    y_column="Frequency",
                    fields_used=[hist_col],
                    insight_revealed="Exposes skewness, multimodality, and sparse tail values hidden by averages.",
                    limitations_to_avoid="Bin width choices affect visual smoothness; avoid comparing histograms with mismatched bin intervals.",
                    chart_spec={
                        "chart_type": "histogram",
                        "labels": bin_labels,
                        "values": [int(c) for c in counts],
                        "x_label": hist_col,
                        "y_label": "Count",
                    },
                )
            )

    # 5. Box Plot (numeric distribution, grouped if low-cardinality category exists)
    if hist_col and len(numeric_valid.get(hist_col, [])) >= 5:
        groups_box: list[dict[str, Any]] = []
        used_fields = [hist_col]
        if cat_x and cat_x != hist_col:
            grouped_vals: dict[str, list[float]] = defaultdict(list)
            for lbl, val in zip(col_data[cat_x], numeric_parsed[hist_col]):
                if lbl != "" and val is not None:
                    grouped_vals[lbl].append(val)
            valid_groups = {k: v for k, v in grouped_vals.items() if len(v) >= 3}
            if 2 <= len(valid_groups) <= 8:
                used_fields = [cat_x, hist_col]
                for gname, gvals in valid_groups.items():
                    arr = np.asarray(gvals, dtype=float)
                    q1, med, q3 = np.percentile(arr, [25, 50, 75])
                    groups_box.append(
                        {
                            "label": gname,
                            "min": round(float(np.min(arr)), 4),
                            "q1": round(float(q1), 4),
                            "median": round(float(med), 4),
                            "q3": round(float(q3), 4),
                            "max": round(float(np.max(arr)), 4),
                            "n": len(arr),
                        }
                    )
        if not groups_box:
            arr = np.asarray(numeric_valid[hist_col], dtype=float)
            q1, med, q3 = np.percentile(arr, [25, 50, 75])
            groups_box.append(
                {
                    "label": hist_col,
                    "min": round(float(np.min(arr)), 4),
                    "q1": round(float(q1), 4),
                    "median": round(float(med), 4),
                    "q3": round(float(q3), 4),
                    "max": round(float(np.max(arr)), 4),
                    "n": len(arr),
                }
            )
        recommendations.append(
            ChartRecommendationItem(
                id="rec_box",
                chart_type="box",
                title=f"Quartile Spread: {hist_col}" + (f" by {cat_x}" if len(used_fields) == 2 else ""),
                recommended=True,
                suitability_score=76,
                reason=f"Summarizes median, interquartile range (IQR), and min–max spread of '{hist_col}' without hiding variability behind a single bar.",
                x_column=used_fields[0] if len(used_fields) == 2 else None,
                y_column=hist_col,
                fields_used=used_fields,
                insight_revealed="Shows median, middle 50% dispersion, skew asymmetry, and extreme endpoints.",
                limitations_to_avoid="Box plots hide sample size and bimodality; annotate n alongside each box.",
                chart_spec={
                    "chart_type": "box",
                    "groups": groups_box,
                    "y_label": hist_col,
                },
            )
        )

    # 6. Heatmap (correlation matrix if >= 3 numeric cols OR category x category cross-tab)
    if len(categorical_cols) >= 2 and primary_y:
        c1, c2 = categorical_cols[0], categorical_cols[1]
        u1 = list(dict.fromkeys(v for v in col_data[c1] if v != ""))
        u2 = list(dict.fromkeys(v for v in col_data[c2] if v != ""))
        if 2 <= len(u1) <= 10 and 2 <= len(u2) <= 10:
            cell_buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
            for a, b, val in zip(col_data[c1], col_data[c2], numeric_parsed[primary_y]):
                if a != "" and b != "" and val is not None:
                    cell_buckets[(a, b)].append(val)
            matrix = [
                [
                    round(sum(cell_buckets[(r_cat, c_cat)]) / len(cell_buckets[(r_cat, c_cat)]), 2)
                    if cell_buckets[(r_cat, c_cat)]
                    else None
                    for c_cat in u2
                ]
                for r_cat in u1
            ]
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_heatmap",
                    chart_type="heatmap",
                    title=f"{primary_y} Matrix ({c1} × {c2})",
                    recommended=True,
                    suitability_score=85,
                    reason=f"Two categorical dimensions ('{c1}' and '{c2}') with numeric '{primary_y}' form a clean 2D matrix.",
                    x_column=c2,
                    y_column=c1,
                    secondary_column=primary_y,
                    fields_used=[c1, c2, primary_y],
                    insight_revealed="Highlights high/low combinations across two categorical factors at once.",
                    limitations_to_avoid="Use a sequential color ramp with direct cell numbers so color perception is not solely relied upon.",
                    chart_spec={
                        "chart_type": "heatmap",
                        "row_labels": u1,
                        "col_labels": u2,
                        "matrix": matrix,
                        "value_label": primary_y,
                    },
                )
            )
    elif len(pure_numeric_cols) >= 3 and row_count >= 4:
        sub_cols = pure_numeric_cols[:6]
        mat_rows: list[list[Optional[float]]] = []
        for ci in sub_cols:
            row_vals: list[Optional[float]] = []
            for cj in sub_cols:
                pairs = [
                    (vx, vy)
                    for vx, vy in zip(numeric_parsed[ci], numeric_parsed[cj])
                    if vx is not None and vy is not None
                ]
                if len(pairs) >= 3 and np.std([p[0] for p in pairs]) > 0 and np.std([p[1] for p in pairs]) > 0:
                    r, _ = stats.pearsonr([p[0] for p in pairs], [p[1] for p in pairs])
                    row_vals.append(round(float(r), 2))
                else:
                    row_vals.append(1.0 if ci == cj else None)
            mat_rows.append(row_vals)
        recommendations.append(
            ChartRecommendationItem(
                id="rec_heatmap_corr",
                chart_type="heatmap",
                title="Numeric Correlation Matrix (Pearson r)",
                recommended=True,
                suitability_score=83,
                reason=f"Dataset contains {len(sub_cols)} numeric metrics; a correlation heatmap summarizes pairwise relationships simultaneously.",
                fields_used=sub_cols,
                insight_revealed="Surfaces positive and negative associations across all numeric columns.",
                limitations_to_avoid="Pairwise r only measures linear association and does not imply causation.",
                chart_spec={
                    "chart_type": "heatmap",
                    "row_labels": sub_cols,
                    "col_labels": sub_cols,
                    "matrix": mat_rows,
                    "value_label": "Pearson r",
                },
            )
        )

    # 7. Pie / Donut — ONLY when strictly appropriate!
    if cat_x and primary_y and not time_x:
        paired_pie = [
            (lbl, val)
            for lbl, val in zip(col_data[cat_x], numeric_parsed[primary_y])
            if lbl != "" and val is not None
        ]
        unique_pie = len(set(lbl for lbl, _ in paired_pie))
        vals_pie = [v for _, v in paired_pie]
        has_neg = any(v < 0 for v in vals_pie)
        is_pct_col = any(
            kw in primary_y.lower() for kw in ("%", "percent", "pct", "share")
        ) or any(p.name == primary_y and p.has_percent_suffix for p in dataset.columns)
        pct_sum_ok = (not is_pct_col) or (99.0 <= sum(vals_pie) <= 101.0)

        if 2 <= unique_pie <= 6 and unique_pie == len(paired_pie) and not has_neg and sum(vals_pie) > 0 and pct_sum_ok:
            recommendations.append(
                ChartRecommendationItem(
                    id="rec_donut",
                    chart_type="donut",
                    title=f"Part-to-Whole Share: {primary_y} by {cat_x}",
                    recommended=True,
                    suitability_score=74,
                    reason=f"Only {unique_pie} non-overlapping positive categories in '{cat_x}' exist, making a donut/pie chart acceptable for part-to-whole composition.",
                    x_column=cat_x,
                    y_column=primary_y,
                    fields_used=[cat_x, primary_y],
                    insight_revealed="Conveys simple proportional shares of a 100% total.",
                    limitations_to_avoid="Always label exact percentages directly; prefer a bar chart when comparing close slice sizes.",
                    chart_spec={
                        "chart_type": "donut",
                        "labels": [lbl for lbl, _ in paired_pie],
                        "values": vals_pie,
                        "y_label": primary_y,
                    },
                )
            )
        else:
            reasons = []
            if unique_pie > 6:
                reasons.append(f"{unique_pie} categories (>6 slices creates visual clutter)")
            if has_neg:
                reasons.append("negative values cannot form pie slices")
            if not pct_sum_ok:
                reasons.append(f"percentage column sums to {sum(vals_pie):.1f}% instead of ~100%")
            if unique_pie != len(paired_pie):
                reasons.append("duplicate category rows exist")
            if reasons:
                unsuitable_notes.append(f"Pie/Donut chart not recommended: {', '.join(reasons)}.")
    else:
        if time_x:
            unsuitable_notes.append("Pie/Donut chart not recommended for time-ordered data (use Line or Bar instead).")

    recommendations.sort(key=lambda r: r.suitability_score, reverse=True)
    for rec in recommendations:
        rec.why_better_than_current = _why_better(rec.chart_type, current_chart_type)

    return RecommendationsResponse(
        dataset_id=dataset.dataset_id,
        filename=dataset.filename,
        row_count=row_count,
        numeric_columns=numeric_cols,
        categorical_columns=categorical_cols,
        date_columns=date_cols,
        recommendations=recommendations,
        unsuitable_notes=unsuitable_notes,
    )
