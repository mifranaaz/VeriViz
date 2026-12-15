from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
import uuid

from app.accessibility import audit_chart_accessibility
from app.ai_service import maybe_synthesize_editorial_brief
from app.claim_extractor import extract_and_verify_claims
from app.checks.axis_checks import (
    DUAL_AXIS_LIMITS,
    EFFECT_3D_LIMITS,
    INVERTED_AXIS_LIMITS,
    LIE_FACTOR_LIMITS,
    TRUNCATED_AXIS_LIMITS,
    check_lie_factor,
    check_truncated_axis,
    check_visual_settings,
)
from app.checks.claim_checks import CLAIM_CHECK_LIMITS, check_claim
from app.checks.interval_checks import (
    INTERVAL_CHECK_LIMITS,
    analyze_x_axis_scale,
    check_uneven_intervals,
)
from app.checks.pie_checks import PIE_CHECK_LIMITS, check_pie_chart
from app.checks.window_checks import WINDOW_CHECK_LIMITS, check_chosen_window
from app.csv_handler import (
    DatasetValidationError,
    StoredDataset,
    extract_label_series,
    extract_numeric_series,
)
from app.explainability import (
    enrich_finding_explainability,
    evaluate_label_and_unit_advisories,
)
from app.recommendations import generate_chart_recommendations
from app.schemas import (
    AnalysisResult,
    ChartRenderPayload,
    ChartSettings,
    CheckLimitInfo,
    ClaimInput,
    Finding,
    ImageAnalysisResult,
)
from app.uncertainty import analyze_statistical_uncertainty


def resolve_window_bounds(settings: ChartSettings, total_rows: int) -> tuple[int, int]:
    """Validate and resolve 1-based inclusive window bounds (first_row, last_row)."""
    first_row = settings.first_row
    last_row = settings.last_row if settings.last_row is not None else total_rows

    if first_row < 1 or first_row > total_rows:
        raise DatasetValidationError(
            f"first_row ({first_row}) must be between 1 and {total_rows}.",
            status_code=400,
        )
    if last_row < first_row or last_row > total_rows:
        raise DatasetValidationError(
            f"last_row ({last_row}) must be between first_row ({first_row}) and {total_rows}.",
            status_code=400,
        )
    return first_row, last_row


def build_configured_chart(
    settings: ChartSettings,
    labels_shown: list[str],
    values_shown: list[float],
    y2_shown: Optional[list[float]],
) -> ChartRenderPayload:
    """Build the Chart.js payload reflecting the user's configured (potentially misleading) settings."""
    if settings.y_min is not None and settings.y_max is not None and settings.y_min >= settings.y_max:
        raise DatasetValidationError(
            f"y_min ({settings.y_min}) must be strictly less than y_max ({settings.y_max}).",
            status_code=400,
        )

    begin_at_zero = settings.y_min is None and settings.chart_type == "bar"
    if settings.y_min is not None:
        begin_at_zero = settings.y_min <= 0

    return ChartRenderPayload(
        chart_type=settings.chart_type,
        labels=labels_shown,
        x_scale_type="category",
        values=values_shown,
        y2_values=y2_shown if settings.dual_axis else None,
        y_label=settings.y_column,
        y2_label=settings.y2_column if settings.dual_axis else None,
        y_min=settings.y_min,
        y_max=settings.y_max,
        begin_at_zero=begin_at_zero,
        inverted_axis=settings.inverted_axis,
        dual_axis=settings.dual_axis,
        is_3d=settings.is_3d,
    )


def compute_integrity_score(findings: list[Finding]) -> tuple[int, str, str]:
    """Compute deterministic integrity score (0..100), status key, and status message."""
    if not findings:
        return 100, "verified", "No issues found by these checks"

    high_count = sum(1 for f in findings if f.severity == "HIGH")
    warn_count = sum(1 for f in findings if f.severity == "WARNING")
    penalty = high_count * 25 + warn_count * 12
    score = max(10, 100 - penalty)

    if high_count > 0:
        status = "issues_detected"
        msg = f"{high_count} high-severity and {warn_count} warning issue(s) detected"
    else:
        status = "warnings"
        msg = f"{warn_count} warning(s) detected"
    return score, status, msg


def build_honest_chart(
    settings: ChartSettings,
    labels_all: list[str],
    values_all: list[float],
    findings: list[Finding],
    x_diag_all: dict,
    trendline_all: Optional[list[float]] = None,
) -> tuple[ChartRenderPayload, list[str]]:
    """Construct the honest redraw chart payload and a clear list of applied fixes."""
    corrections: list[str] = []
    finding_ids = {f.id for f in findings}

    honest_type = settings.chart_type
    honest_values = list(values_all)
    honest_y_label = settings.y_column

    # Handle pie chart invalid states by switching to bar or using true proportions
    if settings.chart_type == "pie":
        if "pie_negative" in finding_ids or "pie_total_invalid" in finding_ids or "pie_zero_total" in finding_ids:
            honest_type = "bar"
            corrections.append("Converted invalid pie chart to 2D bar chart starting at 0")
        elif "pie_percentage_mismatch" in finding_ids and sum(values_all) > 0:
            total = sum(values_all)
            honest_values = [round((v / total) * 100.0, 2) for v in values_all]
            honest_y_label = f"{settings.y_column} (% of total)"
            corrections.append("Recomputed slice percentages as value / total")

    has_negatives = any(v < 0 for v in honest_values)
    honest_y_min = 0.0 if (not has_negatives and honest_type in ("bar", "line")) else None

    if settings.y_min is not None and settings.y_min > 0 and honest_type in ("bar", "line"):
        corrections.append(f"Restored Y-axis baseline from {settings.y_min:g} to 0")
    if settings.y_max is not None and settings.y_max < max(honest_values):
        corrections.append("Removed upper Y-axis clipping")
    if settings.inverted_axis and honest_type in ("bar", "line"):
        corrections.append("Restored upward Y-axis orientation")
    if settings.dual_axis:
        corrections.append("Removed secondary independent Y-axis scale")
    if settings.is_3d:
        corrections.append("Removed 3D perspective distortion")

    # Proportional X axis when uneven intervals flagged on bar/line
    x_scale_type = "category"
    x_coords: Optional[list[float]] = None
    x_origin_iso: Optional[str] = None
    if honest_type in ("bar", "line") and "uneven_intervals" in finding_ids and x_diag_all.get("coords"):
        if honest_type == "bar":
            honest_type = "line"
            corrections.append("Plotted uneven intervals on proportional continuous X-axis")
        else:
            corrections.append("Converted X-axis to proportional linear scale")
        x_scale_type = "linear"
        x_coords = [float(c) for c in x_diag_all["coords"]]
        x_origin_iso = x_diag_all.get("origin_iso")

    if settings.first_row > 1 or (settings.last_row is not None and settings.last_row < len(labels_all)):
        if "chosen_window" in finding_ids:
            corrections.append(f"Restored full dataset (all {len(labels_all)} rows)")

    payload = ChartRenderPayload(
        chart_type=honest_type,  # type: ignore[arg-type]
        labels=labels_all,
        x_numeric_or_time=x_coords,
        x_origin_iso=x_origin_iso,
        x_scale_type=x_scale_type,  # type: ignore[arg-type]
        values=honest_values,
        y2_values=None,
        y_label=honest_y_label,
        y2_label=None,
        y_min=honest_y_min,
        y_max=None,
        begin_at_zero=not has_negatives,
        inverted_axis=False,
        dual_axis=False,
        is_3d=False,
        trendline_all=trendline_all if "chosen_window" in finding_ids and honest_type != "pie" else None,
    )
    return payload, corrections


def build_check_limits_catalog() -> list[CheckLimitInfo]:
    return [
        CheckLimitInfo(
            check_number=1,
            name="Truncated Axis",
            summary="Bar y_min > 0 is HIGH; Line y_min > 0 is WARNING.",
            limits=TRUNCATED_AXIS_LIMITS,
        ),
        CheckLimitInfo(
            check_number=2,
            name="Lie Factor",
            summary="Flags ((b-a)/(a-m)) / ((b-a)/a) outside 0.95–1.05.",
            limits=LIE_FACTOR_LIMITS,
        ),
        CheckLimitInfo(
            check_number=3,
            name="Pie Chart Math",
            summary="Flags negative slices, totals outside 99–101%, or value/total mismatch.",
            limits=PIE_CHECK_LIMITS,
        ),
        CheckLimitInfo(
            check_number=4,
            name="Uneven Intervals",
            summary="Flags uneven numeric or non-calendar date spacing plotted evenly.",
            limits=INTERVAL_CHECK_LIMITS,
        ),
        CheckLimitInfo(
            check_number=5,
            name="Inverted, Dual & 3D",
            summary="Flags inverted axes, independent dual Y scales, and 3D effects.",
            limits=f"{INVERTED_AXIS_LIMITS} {DUAL_AXIS_LIMITS} {EFFECT_3D_LIMITS}",
        ),
        CheckLimitInfo(
            check_number=6,
            name="Chosen Window",
            summary="Flags shown windows whose OLS slope direction flips or magnitude differs >2x vs all rows.",
            limits=WINDOW_CHECK_LIMITS,
        ),
        CheckLimitInfo(
            check_number=7,
            name="Claim Verification",
            summary="Checks direction, size (% or times), causal unsupported claims, correlation, and n < 10.",
            limits=CLAIM_CHECK_LIMITS,
        ),
    ]


def run_analysis(
    dataset: StoredDataset,
    settings: ChartSettings,
    claim: Optional[ClaimInput] = None,
    claim_text: Optional[str] = None,
    title: Optional[str] = None,
    image_analysis: Optional[ImageAnalysisResult] = None,
) -> AnalysisResult:
    """Validate selected columns, run statistical & design checks, and return full analysis."""
    labels_all = extract_label_series(dataset, settings.x_column)
    values_all, y_had_percent = extract_numeric_series(dataset, settings.y_column)

    y2_all: Optional[list[float]] = None
    if settings.y2_column:
        if settings.y2_column == settings.y_column:
            raise DatasetValidationError(
                "Secondary Y column must be different from primary Y column.",
                status_code=400,
            )
        y2_all, _ = extract_numeric_series(dataset, settings.y2_column)

    declared_pcts_all: Optional[list[float]] = None
    if settings.declared_pct_column:
        declared_pcts_all, _ = extract_numeric_series(dataset, settings.declared_pct_column)

    total_rows = len(values_all)
    first_row, last_row = resolve_window_bounds(settings, total_rows)
    start_idx = first_row - 1
    end_idx = last_row

    labels_shown = labels_all[start_idx:end_idx]
    values_shown = values_all[start_idx:end_idx]
    y2_shown = y2_all[start_idx:end_idx] if y2_all is not None else None
    declared_pcts_shown = declared_pcts_all[start_idx:end_idx] if declared_pcts_all is not None else None

    effective_settings = settings.model_copy(
        update={
            "last_row": last_row,
            "values_are_percentages": settings.values_are_percentages or y_had_percent,
        }
    )

    findings: list[Finding] = []
    passed_checks: list[str] = []

    # Check 1: Truncated axis
    f1, p1 = check_truncated_axis(effective_settings, values_shown)
    findings.extend(f1)
    if p1:
        passed_checks.append(p1)

    # Check 2: Lie factor
    f2, p2 = check_lie_factor(effective_settings, labels_shown, values_shown, claim=claim)
    findings.extend(f2)
    if p2:
        passed_checks.append(p2)

    # Check 3: Pie chart
    f3, p3 = check_pie_chart(effective_settings, labels_shown, values_shown, declared_pcts_shown)
    findings.extend(f3)
    if p3:
        passed_checks.append(p3)

    # Check 4: Uneven intervals
    f4, p4, _ = check_uneven_intervals(effective_settings, labels_shown)
    findings.extend(f4)
    if p4:
        passed_checks.append(p4)

    # Check 5: Inverted axis, dual axis, 3D
    f5, p5_list = check_visual_settings(effective_settings, values_shown, y2_shown)
    findings.extend(f5)
    passed_checks.extend(p5_list)

    # Advisory / Generic label check
    f_label, advisory_notes = evaluate_label_and_unit_advisories(
        dataset=dataset,
        settings=effective_settings,
        title=title,
    )
    findings.extend(f_label)

    x_diag_all = analyze_x_axis_scale(labels_all)

    # Free-text claim extraction from title / caption / accompanying text
    combined_claim_source = "\n".join(p.strip() for p in (title or "", claim_text or "") if p and p.strip())
    extracted_claims = extract_and_verify_claims(
        text=combined_claim_source or None,
        structured_claim=claim,
        settings=effective_settings,
        labels_all=labels_all,
        values_all=values_all,
        y2_all=y2_all,
        x_diag_all=x_diag_all,
        first_row=first_row,
        last_row=last_row,
    )
    if claim is None and claim_text and claim_text.strip():
        for idx_ec, ec in enumerate(extracted_claims):
            if ec.verdict == "Contradicted":
                findings.append(
                    Finding(
                        id=f"claim_text_contradicted_{idx_ec}",
                        check_number=7,
                        name="Extracted Claim Contradicts Source Data",
                        severity="HIGH",
                        evidence={
                            "raw_statement": ec.raw_statement,
                            "verdict": ec.verdict,
                            "actual_change_pct": ec.actual_change_pct,
                            "sample_size": ec.sample_size,
                        },
                        evidence_text=f"Statement \"{ec.raw_statement}\" — {ec.explanation} ({ec.evidence_summary})",
                        impact="The accompanying title or caption states a direction or magnitude that disagrees with the underlying dataset.",
                        suggested_fix=f"Update the caption to match the recalculated data ({ec.evidence_summary}).",
                        limits=CLAIM_CHECK_LIMITS,
                    )
                )
            elif ec.claims_causation:
                findings.append(
                    Finding(
                        id=f"claim_text_causation_{idx_ec}",
                        check_number=7,
                        name="Extracted Causal Claim Unsupported by Data Alone",
                        severity="HIGH",
                        evidence={"raw_statement": ec.raw_statement, "verdict": ec.verdict},
                        evidence_text=f"Statement \"{ec.raw_statement}\" asserts cause and effect, which is not supported by this data alone ({ec.evidence_summary}).",
                        impact="A causal claim is not supported by this data alone without controlled experimental evidence.",
                        suggested_fix="Reframe as an observed correlation or difference rather than a causal claim.",
                        limits=CLAIM_CHECK_LIMITS,
                    )
                )

    # Check 6: Chosen window linear trend vs all rows
    f6, p6, trendline_all = check_chosen_window(
        effective_settings,
        labels_all=labels_all,
        values_all=values_all,
        first_row=first_row,
        last_row=last_row,
        x_diag_all=x_diag_all,
    )
    findings.extend(f6)
    if p6:
        passed_checks.append(p6)

    # Check 7: Claim direction, magnitude, causation, correlation & sample size
    f7, p7 = check_claim(
        effective_settings,
        claim=claim,
        labels_all=labels_all,
        values_all=values_all,
        y2_all=y2_all,
        x_diag_all=x_diag_all,
        first_row=first_row,
        last_row=last_row,
    )
    findings.extend(f7)
    if p7:
        passed_checks.append(p7)

    findings = [enrich_finding_explainability(f) for f in findings]

    original_chart = build_configured_chart(
        effective_settings,
        labels_shown=labels_shown,
        values_shown=values_shown,
        y2_shown=y2_shown,
    )
    honest_chart, corrections = build_honest_chart(
        effective_settings,
        labels_all=labels_all,
        values_all=values_all,
        findings=findings,
        x_diag_all=x_diag_all,
        trendline_all=trendline_all,
    )
    score, status, status_message = compute_integrity_score(findings)

    analysis_id = uuid.uuid4().hex[:12]
    resolved_title = (title or "").strip() or f"{dataset.filename} ({settings.chart_type.title()})"
    ai_status = maybe_synthesize_editorial_brief(
        title=resolved_title,
        chart_type=effective_settings.chart_type,
        findings=findings,
        integrity_score=score,
    )
    uncertainty_report = analyze_statistical_uncertainty(
        dataset=dataset,
        column_name=effective_settings.y_column,
        x_column=effective_settings.x_column,
    )
    rec_report = generate_chart_recommendations(
        dataset,
        current_chart_type=effective_settings.chart_type,
    )
    acc_report = audit_chart_accessibility(
        settings=effective_settings,
        chart_payload=original_chart,
        user_title=title,
        image_analysis=image_analysis,
    )

    return AnalysisResult(
        analysis_id=analysis_id,
        dataset_id=dataset.dataset_id,
        image_id=image_analysis.image_id if image_analysis else None,
        filename=dataset.filename,
        title=resolved_title,
        created_at=datetime.now(timezone.utc).isoformat(),
        integrity_score=score,
        status=status,  # type: ignore[arg-type]
        status_message=status_message,
        total_rows=total_rows,
        shown_rows=len(values_shown),
        first_row=first_row,
        last_row=last_row,
        settings=effective_settings,
        claim=claim,
        claim_text=claim_text,
        extracted_claims=extracted_claims,
        findings=findings,
        advisory_notes=advisory_notes,
        passed_checks=passed_checks,
        check_limits=build_check_limits_catalog(),
        original_chart=original_chart,
        honest_chart=honest_chart,
        corrections_applied=corrections,
        uncertainty=uncertainty_report,
        accessibility=acc_report,
        recommendations=rec_report,
        image_analysis=image_analysis,
        ai_status=ai_status,
    )


def solve_and_correct_analysis(analysis: AnalysisResult) -> AnalysisResult:
    """
    Resolve detected presentation, uncertainty-reporting, and accessibility issues,
    returning an updated solved AnalysisResult ready for corrected report export.
    """
    acc_base = analysis.accessibility or audit_chart_accessibility(
        settings=analysis.settings,
        chart_payload=analysis.honest_chart,
        user_title=analysis.title,
    )
    spec = acc_base.improved_chart_spec or {}
    improved_y_label = spec.get("y_label", analysis.honest_chart.y_label)
    ci_note = ""
    if analysis.uncertainty:
        u = analysis.uncertainty
        if u.ci_95_lower is not None and u.ci_95_upper is not None:
            ci_note = f"n={u.sample_size} | 95% CI [{u.ci_95_lower:.3g}, {u.ci_95_upper:.3g}]"
        else:
            ci_note = f"n={u.sample_size} ({u.completeness_pct:.0f}% complete)"

    solved_honest = analysis.honest_chart.model_copy(
        update={
            "y_label": improved_y_label,
            "annotation_note": ci_note or analysis.honest_chart.annotation_note,
        }
    )
    solved_acc = audit_chart_accessibility(
        settings=analysis.settings,
        chart_payload=solved_honest,
        user_title=spec.get("title", analysis.title),
        has_alt_text=True,
        tick_color=spec.get("tick_color", "#273B39"),
        font_size_px=int(spec.get("font_size_px", 13)),
        direct_labels=True,
        legend_visible=True,
        palette_override=spec.get("palette"),
    )
    extra_fixes = list(analysis.corrections_applied)
    if ci_note and not any("uncertainty" in c.lower() for c in extra_fixes):
        extra_fixes.append(f"Annotated sample size and statistical uncertainty ({ci_note})")
    if not any("wcag" in c.lower() for c in extra_fixes):
        extra_fixes.append(f"Applied WCAG accessible palette, 13px typography, direct labels, and alt text (Score {solved_acc.accessibility_score}/100)")

    return analysis.model_copy(
        update={
            "honest_chart": solved_honest,
            "accessibility": solved_acc,
            "corrections_applied": extra_fixes,
            "solved": True,
        }
    )
