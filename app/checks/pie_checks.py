from __future__ import annotations

from typing import Optional

from app.schemas import ChartSettings, Finding, HighlightRegion

PIE_CHECK_LIMITS = (
    "Validates pie charts for negative slices, total declared percentages outside 99%–101%, "
    "and mismatches (>1.0 pp) between stated percentages and value/total. Raw counts without "
    "percentage mode enabled are normalized cleanly unless negative."
)


def check_pie_chart(
    settings: ChartSettings,
    labels_shown: list[str],
    values_shown: list[float],
    declared_pcts_shown: Optional[list[float]] = None,
) -> tuple[list[Finding], Optional[str]]:
    """Check 3: Validate pie chart totals (99-101%), slice value/total match, and negatives."""
    if settings.chart_type != "pie":
        return [], None

    findings: list[Finding] = []

    neg_indices = [i for i, v in enumerate(values_shown) if v < 0]
    if declared_pcts_shown is not None:
        neg_pct_indices = [i for i, p in enumerate(declared_pcts_shown) if p < 0]
        neg_indices = sorted(set(neg_indices + neg_pct_indices))

    if neg_indices:
        neg_items = [f"'{labels_shown[i]}' ({values_shown[i]:g})" for i in neg_indices]
        findings.append(
            Finding(
                id="pie_negative",
                check_number=3,
                name="Negative Values in Pie Chart",
                severity="HIGH",
                evidence={
                    "negative_slices": [
                        {"label": labels_shown[i], "value": values_shown[i]} for i in neg_indices
                    ]
                },
                evidence_text=f"Pie chart contains negative slice value(s): {', '.join(neg_items)}.",
                impact=(
                    "Pie charts represent parts of a positive whole (100%). Negative values have no valid "
                    "angular representation and cause misleading or missing slices."
                ),
                suggested_fix="Use a bar or waterfall chart when data contains negative values.",
                limits=PIE_CHECK_LIMITS,
                highlight=HighlightRegion(
                    kind="pie_slices",
                    indices=neg_indices,
                    note="Negative slice(s) cannot exist on a pie chart",
                ),
            )
        )

    # Check declared percentages summing 99..101
    pct_series: Optional[list[float]] = None
    pct_source = ""
    if declared_pcts_shown is not None:
        pct_series = declared_pcts_shown
        pct_source = settings.declared_pct_column or "declared percentages"
    elif settings.values_are_percentages:
        pct_series = values_shown
        pct_source = settings.y_column

    if pct_series is not None:
        pct_total = sum(pct_series)
        if pct_total < 99.0 or pct_total > 101.0:
            terms = " + ".join(f"{v:g}%" for v in pct_series[:6])
            if len(pct_series) > 6:
                terms += " + ..."
            findings.append(
                Finding(
                    id="pie_total_invalid",
                    check_number=3,
                    name="Pie Percentages Do Not Total 100%",
                    severity="HIGH",
                    evidence={
                        "source_column": pct_source,
                        "declared_total": round(pct_total, 4),
                        "expected_min": 99.0,
                        "expected_max": 101.0,
                        "values": pct_series,
                    },
                    evidence_text=(
                        f"Declared pie percentages in '{pct_source}' total {pct_total:g}% ({terms}), "
                        f"outside the valid 99%–101% range."
                    ),
                    impact=(
                        "When pie slices do not add up to ~100%, the chart either double-counts overlapping "
                        "categories or omits segments, misrepresenting relative share."
                    ),
                    suggested_fix=(
                        "Verify whether categories overlap (multi-select survey) and switch to a bar chart, "
                        "or normalize shares so slices sum to 100%."
                    ),
                    limits=PIE_CHECK_LIMITS,
                    highlight=HighlightRegion(
                        kind="pie_slices",
                        indices=list(range(len(pct_series))),
                        note=f"Total declared share is {pct_total:g}% (expected 99%–101%)",
                    ),
                )
            )

    # Check stated percentages vs value / total when raw values + declared_pct_column both exist
    total_val = sum(values_shown)
    if not neg_indices and total_val <= 0:
        findings.append(
            Finding(
                id="pie_zero_total",
                check_number=3,
                name="Pie Values Sum to Zero",
                severity="HIGH",
                evidence={"total_value": total_val},
                evidence_text=f"Sum of pie values is {total_val:g}; cannot divide by zero to compute slice proportions.",
                impact="A pie chart requires a strictly positive total to represent shares of a whole.",
                suggested_fix="Include positive quantities or switch to a bar/line chart.",
                limits=PIE_CHECK_LIMITS,
                highlight=HighlightRegion(kind="pie_slices", indices=list(range(len(values_shown)))),
            )
        )
    elif declared_pcts_shown is not None and not neg_indices and total_val > 0:
        mismatches = []
        mismatch_indices = []
        for idx, (lbl, val, stated) in enumerate(zip(labels_shown, values_shown, declared_pcts_shown)):
            expected = (val / total_val) * 100.0
            diff = abs(stated - expected)
            if diff > 1.0:
                mismatch_indices.append(idx)
                mismatches.append(
                    {
                        "label": lbl,
                        "value": val,
                        "stated_pct": round(stated, 2),
                        "expected_pct": round(expected, 2),
                        "diff_pp": round(diff, 2),
                    }
                )
        if mismatches:
            summary = "; ".join(
                f"'{m['label']}': stated {m['stated_pct']}% vs actual {m['expected_pct']}%"
                for m in mismatches[:4]
            )
            findings.append(
                Finding(
                    id="pie_percentage_mismatch",
                    check_number=3,
                    name="Stated Percentages Mismatch Actual Value/Total",
                    severity="HIGH",
                    evidence={"total_value": total_val, "mismatches": mismatches},
                    evidence_text=f"Stated slice percentages disagree with value / total ({total_val:g}): {summary}.",
                    impact="Readers looking at the labels receive different proportions than the underlying raw numbers.",
                    suggested_fix="Recompute slice percentages directly as (slice value / sum of values) × 100.",
                    limits=PIE_CHECK_LIMITS,
                    highlight=HighlightRegion(
                        kind="pie_slices",
                        indices=mismatch_indices,
                        note="Slice labels conflict with value / total proportions",
                    ),
                )
            )

    if findings:
        return findings, None
    return [], "Check 3 (Pie Chart Math): Passed (valid positive proportions totaling ~100%)."
