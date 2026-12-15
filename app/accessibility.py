from __future__ import annotations

import re
from typing import Any, Optional

from app.image_analyzer import wcag_contrast_ratio
from app.schemas import (
    AccessibilityAuditReport,
    AccessibilityIssue,
    ChartRenderPayload,
    ChartSettings,
    ColorSwatchAudit,
    ImageAnalysisResult,
)

ACCESSIBLE_PALETTE = ["#1F4E48", "#B84A39", "#2B5B84", "#8F5A00", "#5C4B8A", "#273B39"]
DEFAULT_PIE_PALETTE = ["#477F78", "#7EA8A1", "#B8DCD4", "#91A39E", "#C98D32", "#B84A39", "#5C7672"]
_UNIT_HINT_RE = re.compile(
    r"(%|pct|percent|usd|eur|gbp|\$|€|£|k|m|millions?|thousands?|billions?|hours?|days?|years?|months?|ms|sec|kg|km|rate|ratio|index|score|count|units?)",
    re.IGNORECASE,
)


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def audit_chart_accessibility(
    settings: ChartSettings,
    chart_payload: ChartRenderPayload,
    user_title: Optional[str] = None,
    has_alt_text: bool = False,
    tick_color: str = "#75827D",
    font_size_px: int = 11,
    direct_labels: bool = False,
    legend_visible: Optional[bool] = None,
    palette_override: Optional[list[str]] = None,
    background_hex: str = "#FCFDFB",
    image_analysis: Optional[ImageAnalysisResult] = None,
) -> AccessibilityAuditReport:
    """
    Perform a deterministic WCAG 2.1-grounded accessibility audit on the chart configuration,
    typography, colors, structural labels, units, and optional image properties.
    """
    bg_rgb = _hex_to_rgb(background_hex)
    issues: list[AccessibilityIssue] = []
    passed: list[str] = []
    palette_audits: list[ColorSwatchAudit] = []

    if palette_override:
        used_palette = palette_override
    elif chart_payload.chart_type == "pie":
        used_palette = DEFAULT_PIE_PALETTE[: max(1, len(chart_payload.values))]
    elif chart_payload.dual_axis:
        used_palette = ["#4E6763", "#C98D32"]
    else:
        used_palette = ["#477F78"]

    # 1. Graphic Series Color Contrast (WCAG 1.4.11 >= 3.0:1)
    low_graphic_colors: list[ColorSwatchAudit] = []
    for idx, hx in enumerate(used_palette):
        cr = round(wcag_contrast_ratio(_hex_to_rgb(hx), bg_rgb), 2)
        swatch = ColorSwatchAudit(
            hex_color=hx,
            label=chart_payload.labels[idx] if chart_payload.chart_type == "pie" and idx < len(chart_payload.labels) else f"Series {idx + 1}",
            contrast_vs_bg=cr,
            passes_aa_text=cr >= 4.5,
            passes_graphic_3_1=cr >= 3.0,
        )
        palette_audits.append(swatch)
        if not swatch.passes_graphic_3_1:
            low_graphic_colors.append(swatch)

    if low_graphic_colors:
        worst = min(low_graphic_colors, key=lambda s: s.contrast_vs_bg)
        issues.append(
            AccessibilityIssue(
                id="acc_graphic_contrast",
                category="Color Contrast",
                title="Low Graphic Element Contrast Against Chart Background",
                severity="High",
                description=(
                    f"{len(low_graphic_colors)} series/slice color(s) (e.g., {worst.hex_color}) have a contrast ratio "
                    f"of {worst.contrast_vs_bg}:1 vs {background_hex}, below the WCAG 3.0:1 non-text threshold."
                ),
                wcag_criterion="WCAG 1.4.11 Non-text Contrast (>= 3.0:1)",
                measured_value=f"{worst.contrast_vs_bg}:1",
                recommended_fix="Replace light pastel fills with high-contrast colors meeting >= 3.0:1 against the canvas.",
            )
        )
    else:
        passed.append("Series colors meet WCAG >= 3.0:1 non-text contrast")

    # 2. Axis Tick Text Contrast (WCAG 1.4.3 >= 4.5:1)
    tick_cr = round(wcag_contrast_ratio(_hex_to_rgb(tick_color), bg_rgb), 2)
    if tick_cr < 4.5:
        issues.append(
            AccessibilityIssue(
                id="acc_text_contrast",
                category="Color Contrast",
                title="Axis Tick Text Below WCAG AA 4.5:1 Contrast",
                severity="Medium",
                description=(
                    f"Muted tick color {tick_color} against {background_hex} measures {tick_cr}:1, "
                    f"which is below the WCAG 2.1 AA 4.5:1 normal-text minimum."
                ),
                wcag_criterion="WCAG 1.4.3 Contrast Minimum (>= 4.5:1)",
                measured_value=f"{tick_cr}:1 ({tick_color} on {background_hex})",
                recommended_fix="Darken axis tick text to #273B39 (~11.5:1 contrast).",
            )
        )
    else:
        passed.append(f"Axis tick text meets WCAG AA ({tick_cr}:1 >= 4.5:1)")

    # 3. Reliance on Color Alone (WCAG 1.4.1)
    if (chart_payload.chart_type == "pie" or chart_payload.dual_axis) and not direct_labels:
        issues.append(
            AccessibilityIssue(
                id="acc_color_alone",
                category="Color Independence",
                title="Reliance on Color Alone to Distinguish Slices/Series",
                severity="Medium",
                description=(
                    "Distinguishing pie wedges or dual series solely via color hue creates barriers for "
                    "readers with deuteranopia, protanopia, or monochrome printouts."
                ),
                wcag_criterion="WCAG 1.4.1 Use of Color",
                measured_value="Direct value/series labels disabled",
                recommended_fix="Enable direct data labels on slices/bars and use distinct line dash patterns & point markers.",
            )
        )
    else:
        passed.append("Visual encoding does not rely solely on hue")

    # 4. Typography & Readability
    if font_size_px < 12:
        issues.append(
            AccessibilityIssue(
                id="acc_small_text",
                category="Readability",
                title="Small Axis & Legend Typography (< 12px)",
                severity="Low",
                description=f"Default chart tick size is {font_size_px}px, which can be difficult to read on tablets or projectors.",
                wcag_criterion="WCAG 1.4.4 Resize Text / Visual Hierarchy",
                measured_value=f"{font_size_px}px",
                recommended_fix="Increase axis, tick, and legend font sizes to at least 13px.",
            )
        )
    else:
        passed.append(f"Typography size >= 12px ({font_size_px}px)")

    if len(chart_payload.labels) > 12 and chart_payload.chart_type != "line":
        issues.append(
            AccessibilityIssue(
                id="acc_crowded_labels",
                category="Readability",
                title="High Label Density on Categorical Axis",
                severity="Low",
                description=f"{len(chart_payload.labels)} categorical labels crowd the horizontal axis.",
                wcag_criterion="WCAG 1.4.8 Visual Presentation",
                measured_value=f"{len(chart_payload.labels)} labels",
                recommended_fix="Increase spacing, rotate labels cleanly, or group long-tail categories.",
            )
        )

    # 5. Missing Title, Labels, Legends, Units
    if not (user_title and user_title.strip()):
        issues.append(
            AccessibilityIssue(
                id="acc_missing_title",
                category="Structure & Labels",
                title="Missing Explicit Chart Title",
                severity="Medium",
                description="No descriptive chart title was provided; readers and screen readers lack immediate context.",
                wcag_criterion="WCAG 2.4.6 Headings and Labels",
                measured_value="Empty custom title",
                recommended_fix="Add a concise title stating what metric, population, and timeframe are plotted.",
            )
        )
    else:
        passed.append("Descriptive chart title provided")

    y_has_unit = bool(
        _UNIT_HINT_RE.search(chart_payload.y_label)
        or (user_title and _UNIT_HINT_RE.search(user_title))
        or settings.values_are_percentages
    )
    if not y_has_unit:
        issues.append(
            AccessibilityIssue(
                id="acc_unclear_units",
                category="Structure & Labels",
                title="Unclear Measurement Units in Axis Label",
                severity="Low",
                description=f"Label '{chart_payload.y_label}' does not state explicit units (e.g. %, USD, thousands).",
                wcag_criterion="WCAG 3.3.2 Labels or Instructions",
                measured_value=chart_payload.y_label,
                recommended_fix=f"Clarify units in the Y-axis label (e.g. '{chart_payload.y_label} (Units)').",
            )
        )
    else:
        passed.append("Measurement units clearly indicated")

    is_legend_shown = legend_visible if legend_visible is not None else (
        chart_payload.chart_type == "pie" or chart_payload.dual_axis or bool(chart_payload.trendline_all)
    )
    if (chart_payload.dual_axis or chart_payload.chart_type == "pie") and not is_legend_shown:
        issues.append(
            AccessibilityIssue(
                id="acc_missing_legend",
                category="Structure & Labels",
                title="Legend Missing for Multi-Category Visualization",
                severity="Medium",
                description="Multiple categories or series are shown without an active legend.",
                wcag_criterion="WCAG 1.3.1 Info and Relationships",
                measured_value="Legend hidden",
                recommended_fix="Display a clear bottom or top legend paired with direct labels.",
            )
        )

    # 6. Alt Text
    if not has_alt_text:
        issues.append(
            AccessibilityIssue(
                id="acc_alt_text",
                category="Screen Reader Support",
                title="Alternative Text Not Attached",
                severity="Medium",
                description="Charts require concise alt text and a plain-language summary for assistive technology.",
                wcag_criterion="WCAG 1.1.1 Non-text Content",
                measured_value="Missing alt text",
                recommended_fix="Use the generated Alt Text and plain-language summary below when publishing.",
            )
        )
    else:
        passed.append("Descriptive alt text attached")

    # Merge image-only pixel contrast issues if an uploaded image had extra contrast gaps
    if image_analysis and image_analysis.accessibility_preview:
        for img_iss in image_analysis.accessibility_preview.issues:
            if img_iss.id == "acc_img_contrast" and not any(i.id == "acc_graphic_contrast" for i in issues):
                issues.append(img_iss)

    # Documented scoring rubric
    score = 100
    for iss in issues:
        score -= 20 if iss.severity == "High" else (10 if iss.severity == "Medium" else 5)
    score = max(0, score)

    vals = chart_payload.values
    lbls = chart_payload.labels
    min_v = min(vals) if vals else 0.0
    max_v = max(vals) if vals else 0.0
    min_lbl = lbls[vals.index(min_v)] if vals and lbls else ""
    max_lbl = lbls[vals.index(max_v)] if vals and lbls else ""
    resolved_title = (user_title or "").strip() or f"{chart_payload.y_label} by {settings.x_column}"

    alt_text = (
        f"{chart_payload.chart_type.title()} chart titled '{resolved_title}' showing {len(vals)} values "
        f"from {lbls[0] if lbls else 'start'} to {lbls[-1] if lbls else 'end'}, ranging from "
        f"{min_v:g} ({min_lbl}) to {max_v:g} ({max_lbl})."
    )
    plain_desc = (
        f"This {chart_payload.chart_type} chart plots '{chart_payload.y_label}' across '{settings.x_column}' "
        f"({len(vals)} data points). The lowest value is {min_v:g} at '{min_lbl}' and the highest is "
        f"{max_v:g} at '{max_lbl}'."
    )

    wcag_summary = (
        "Passes core WCAG AA contrast & structural checks"
        if score >= 85 and not any(i.severity == "High" for i in issues)
        else "Accessibility improvements recommended"
    )

    improved_spec: dict[str, Any] = {
        "title": resolved_title,
        "palette": ACCESSIBLE_PALETTE[: max(1, len(chart_payload.values) if chart_payload.chart_type == "pie" else (2 if chart_payload.dual_axis else 1))],
        "tick_color": "#273B39",
        "font_size_px": 13,
        "direct_labels": True,
        "distinct_patterns": True,
        "legend_visible": True,
        "alt_text": alt_text,
        "y_label": chart_payload.y_label if y_has_unit else f"{chart_payload.y_label} (Units)",
    }

    return AccessibilityAuditReport(
        accessibility_score=score,
        scoring_method="Starts at 100; deducts 20 pts per High, 10 pts per Medium, and 5 pts per Low WCAG/readability issue (min 0).",
        wcag_level_summary=wcag_summary,
        background_hex=background_hex,
        palette_audits=palette_audits,
        issues=issues,
        passed_checks=passed,
        suggested_palette=ACCESSIBLE_PALETTE,
        suggested_alt_text=alt_text,
        plain_language_description=plain_desc,
        can_auto_improve=True,
        improved_chart_spec=improved_spec,
    )
