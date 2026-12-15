from __future__ import annotations

import re

from app.csv_handler import StoredDataset
from app.schemas import ChartSettings, Finding, HighlightRegion, WhyFlaggedExplanation

_GENERIC_HEADER_RE = re.compile(r"^(?:column[_\s]?\d+|col[_\s]?\d+|series[_\s]?\d+|x|y|var\d+)$", re.IGNORECASE)
_UNIT_HINT_RE = re.compile(
    r"(%|pct|percent|usd|eur|gbp|\$|€|£|k|m|millions?|thousands?|billions?|hours?|days?|years?|months?|ms|sec|kg|km|rate|ratio|index|score|count|units?)",
    re.IGNORECASE,
)


def _severity_label_from_code(severity: str) -> str:
    if severity == "HIGH":
        return "High"
    if severity == "WARNING":
        return "Medium"
    return "Low"


def enrich_finding_explainability(f: Finding) -> Finding:
    """Populate severity_label, confidence, and structured 'Why was this flagged?' explanation."""
    sev_label = _severity_label_from_code(f.severity)
    ev = f.evidence or {}

    confidence_level = "High"
    confidence_score = 0.96
    why = f.why_flagged

    if why is None:
        if f.id == "truncated_axis":
            ymin = ev.get("configured_y_min", "?")
            ctype = ev.get("chart_type", "chart")
            is_bar = ctype == "bar"
            confidence_level = "High" if is_bar else "Medium"
            confidence_score = 0.98 if is_bar else 0.80
            why = WhyFlaggedExplanation(
                what_detected=f"The {ctype} chart starts its vertical axis at {ymin} rather than 0.",
                evidence_from_data=f.evidence_text,
                mathematical_explanation=(
                    f"Bar/position height from baseline is (value - {ymin}) instead of (value - 0), "
                    f"removing the lower {ymin} units from visual comparison."
                ),
                why_misleading=(
                    "Readers judge bar magnitudes by total visible bar length. Removing the zero baseline "
                    "makes small numerical gaps look dramatically larger."
                    if is_bar
                    else "Zoomed line baselines can be appropriate for small variations in large metrics, "
                    "but readers who miss the axis label may overestimate the percentage change."
                ),
                how_to_fix=f.suggested_fix,
            )
        elif f.id == "lie_factor":
            a = ev.get("a", "?")
            b = ev.get("b", "?")
            m = ev.get("m", "?")
            lf = ev.get("lie_factor", "?")
            vc = ev.get("visual_change")
            dc = ev.get("data_change")
            vc_txt = f"{vc * 100:.1f}%" if isinstance(vc, (int, float)) else "?"
            dc_txt = f"{dc * 100:.1f}%" if isinstance(dc, (int, float)) else "?"
            why = WhyFlaggedExplanation(
                what_detected="Visual change along the chart scale does not match the true numerical percentage change.",
                evidence_from_data=f.evidence_text,
                mathematical_explanation=(
                    f"visual_change = ({b} - {a}) / ({a} - {m}) = {vc_txt}; "
                    f"data_change = ({b} - {a}) / {a} = {dc_txt}; "
                    f"lie_factor = visual_change / data_change = {lf}."
                ),
                why_misleading=(
                    "When the lie factor falls outside 0.95–1.05, visual differences appear noticeably larger "
                    "(or smaller) than the underlying quantitative change."
                ),
                how_to_fix=f.suggested_fix,
            )
        elif f.id in ("pie_total_invalid", "pie_percentage_mismatch", "pie_negative", "pie_zero_total"):
            why = WhyFlaggedExplanation(
                what_detected=f.name,
                evidence_from_data=f.evidence_text,
                mathematical_explanation=(
                    "A valid pie chart partitions a positive whole where all slice shares satisfy "
                    "s_i >= 0 and sum(s_i) in [99%, 101%], matching (value_i / sum(values)) * 100."
                ),
                why_misleading="Broken pie totals or negative slices violate part-to-whole geometry and confuse relative shares.",
                how_to_fix=f.suggested_fix,
            )
        elif f.id in ("uneven_intervals", "non_monotonic_x"):
            confidence_level = "High" if ev.get("gap_ratio", 0) >= 2.0 else "Medium"
            confidence_score = 0.90
            why = WhyFlaggedExplanation(
                what_detected=f.name,
                evidence_from_data=f.evidence_text,
                mathematical_explanation=(
                    f"Gaps between consecutive X values span {ev.get('min_gap', '?')} to {ev.get('max_gap', '?')} "
                    f"{ev.get('unit', 'units')} (ratio {ev.get('gap_ratio', '?')}x), yet categorical plotting "
                    "assigns equal horizontal spacing Δx = 1 to every step."
                ),
                why_misleading="Equal horizontal steps visually compress long periods and stretch short intervals, altering apparent slopes.",
                how_to_fix=f.suggested_fix,
            )
        elif f.id in ("inverted_axis", "dual_axis", "effect_3d"):
            confidence_level = "High" if f.id == "inverted_axis" else "Medium"
            confidence_score = 0.95 if f.id == "inverted_axis" else 0.85
            why = WhyFlaggedExplanation(
                what_detected=f.name,
                evidence_from_data=f.evidence_text,
                mathematical_explanation="Presentation transform alters visual direction, secondary scaling, or 3D perspective projection.",
                why_misleading=f.impact,
                how_to_fix=f.suggested_fix,
            )
        elif f.id == "chosen_window":
            why = WhyFlaggedExplanation(
                what_detected="The plotted row window exhibits a substantially different linear trend than the full dataset.",
                evidence_from_data=f.evidence_text,
                mathematical_explanation=(
                    f"OLS slope(shown rows) = {ev.get('slope_shown', '?')} ({ev.get('direction_shown', '?')}) vs "
                    f"OLS slope(all rows) = {ev.get('slope_all', '?')} ({ev.get('direction_all', '?')})."
                ),
                why_misleading="Viewing only a narrow slice omits surrounding declines or reversals present in the complete dataset.",
                how_to_fix=f.suggested_fix,
            )
        else:
            confidence_level = "Medium" if f.severity == "WARNING" else "High"
            confidence_score = 0.85 if f.severity == "WARNING" else 0.94
            why = WhyFlaggedExplanation(
                what_detected=f.name,
                evidence_from_data=f.evidence_text,
                mathematical_explanation="Direct numeric comparison against dataset values and statistical sample size.",
                why_misleading=f.impact,
                how_to_fix=f.suggested_fix,
            )

    return f.model_copy(
        update={
            "severity_label": sev_label,
            "confidence_level": confidence_level,
            "confidence_score": confidence_score,
            "why_flagged": why,
        }
    )


def evaluate_label_and_unit_advisories(
    dataset: StoredDataset,
    settings: ChartSettings,
    title: str | None,
) -> tuple[list[Finding], list[str]]:
    """
    Detect missing/generic column names (Low finding) and subtle unit clarity notices (advisories).
    Keeps clean datasets free of false-positive findings while providing clear label/unit guidance.
    """
    findings: list[Finding] = []
    advisories: list[str] = []

    if _GENERIC_HEADER_RE.match(settings.y_column.strip()) or _GENERIC_HEADER_RE.match(settings.x_column.strip()):
        findings.append(
            enrich_finding_explainability(
                Finding(
                    id="missing_labels_or_units",
                    check_number=8,
                    name="Generic or Missing Axis Labels",
                    severity="INFO",
                    severity_label="Low",
                    confidence_level="Medium",
                    confidence_score=0.82,
                    evidence={"x_column": settings.x_column, "y_column": settings.y_column},
                    evidence_text=(
                        f"Axis labels use generic column identifier(s) ('{settings.x_column}', '{settings.y_column}') "
                        f"without descriptive metric names."
                    ),
                    impact="Readers cannot tell what quantity or category is being measured from generic labels.",
                    suggested_fix="Rename columns or axis titles to specify the metric and measurement unit (e.g., 'Revenue (USD Millions)').",
                    limits="Heuristic check inspects column header naming conventions only.",
                    highlight=HighlightRegion(kind="missing_labels", note="Generic axis label detected"),
                )
            )
        )

    y_has_unit = bool(_UNIT_HINT_RE.search(settings.y_column) or (title and _UNIT_HINT_RE.search(title)))
    if not y_has_unit and not settings.values_are_percentages:
        advisories.append(
            f"Unit clarity notice: '{settings.y_column}' does not explicitly state its measurement unit (e.g., USD, %, count). Adding units to the axis label prevents scale misinterpretation."
        )

    return findings, advisories
