from __future__ import annotations

import io
import os
import textwrap
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from app.schemas import (
    RepairChangeLogEntry,
    RepairIssueSummary,
    RepairReviewItem,
    RepairValidationMetrics,
)

PAGE_W, PAGE_H = 1240, 1754
MARGIN = 72


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def build_repair_correction_pdf(
    original_filename: str,
    repair_id: str,
    created_at: str,
    original_records: int,
    corrected_records: int,
    column_count: int,
    quality_before: float,
    quality_after: float,
    quality_method: str,
    val_before: RepairValidationMetrics,
    val_after: RepairValidationMetrics,
    issue_summaries: list[RepairIssueSummary],
    change_log: list[RepairChangeLogEntry],
    review_items: list[RepairReviewItem],
    limitations: list[str],
) -> bytes:
    """Generate veriviz_correction_report.pdf using Pillow."""
    f_brand = _load_font(16, bold=True)
    f_h1 = _load_font(28, bold=True)
    f_h2 = _load_font(20, bold=True)
    f_body = _load_font(16, bold=False)
    f_body_bold = _load_font(16, bold=True)
    f_small = _load_font(14, bold=False)

    pages: list[Image.Image] = []

    def new_page(subtitle: Optional[str] = None) -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
        pg = Image.new("RGB", (PAGE_W, PAGE_H), "#FFFFFF")
        dr = ImageDraw.Draw(pg)
        y0 = MARGIN
        if subtitle:
            dr.text((MARGIN, y0), subtitle, fill="#477F78", font=f_brand)
            y0 += 36
        return pg, dr, y0

    def draw_wrapped(dr: ImageDraw.ImageDraw, x: int, y: int, text: str, font, fill: str, width_chars: int = 94, line_h: int = 22) -> int:
        for para in str(text or "").splitlines() or [""]:
            for ln in textwrap.wrap(para, width=width_chars) or [""]:
                dr.text((x, y), ln, fill=fill, font=font)
                y += line_h
        return y

    # --- Page 1: Dataset Summary, Quality Metrics & Detected Issues ---
    pg, dr, y = new_page()
    dr.text((MARGIN, y), "VERIVIZ AI · AUTOMATIC CSV DATA CORRECTION REPORT", fill="#477F78", font=f_brand)
    y += 28
    y = draw_wrapped(dr, MARGIN, y, f"Data Repair Report: {original_filename}", f_h1, "#273B39", width_chars=54, line_h=34)
    y = draw_wrapped(
        dr,
        MARGIN,
        y + 4,
        f"Repair ID: {repair_id}  |  Original Rows: {original_records}  |  Cleaned Rows: {corrected_records}  |  Columns: {column_count}  |  Generated: {created_at[:19]} UTC",
        f_small,
        "#75827D",
        width_chars=98,
        line_h=20,
    )
    y += 14
    dr.line([(MARGIN, y), (PAGE_W - MARGIN, y)], fill="#E5EAE5", width=2)
    y += 18

    # Quality Score Banner
    dr.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + 84], radius=12, fill="#F7F8F5", outline="#E5EAE5", width=2)
    dr.text((MARGIN + 22, y + 14), f"Data Quality Before: {quality_before:.1f}/100", fill="#B84A39", font=f_h2)
    dr.text((MARGIN + 420, y + 14), f"Data Quality After: {quality_after:.1f}/100", fill="#477F78", font=f_h2)
    dr.text(
        (MARGIN + 22, y + 48),
        f"Auto-Fixed Transformations: {len(change_log)}   |   Records Requiring Human Review: {len(review_items)}",
        fill="#273B39",
        font=f_small,
    )
    y += 104

    y = draw_wrapped(dr, MARGIN, y, f"Quality Scoring Formula: {quality_method}", f_small, "#75827D", width_chars=96, line_h=20)
    y += 16

    # Before & After Validation Comparison Table
    dr.text((MARGIN, y), "Before & After Validation Metrics", fill="#273B39", font=f_h2)
    y += 32
    metrics_rows = [
        ("Missing Values", val_before.missing_values, val_after.missing_values),
        ("Exact Duplicate Rows", val_before.duplicate_rows, val_after.duplicate_rows),
        ("Invalid Data Types (Non-Numeric)", val_before.invalid_data_types, val_after.invalid_data_types),
        ("Invalid Dates", val_before.invalid_dates, val_after.invalid_dates),
        ("Inconsistent Categories (Case/Space)", val_before.inconsistent_categories, val_after.inconsistent_categories),
        ("Formatting Inconsistencies", val_before.formatting_inconsistencies, val_after.formatting_inconsistencies),
        ("Invalid Percentages (<0% or >100%)", val_before.invalid_percentages, val_after.invalid_percentages),
        ("Negative Value Flags", val_before.negative_value_flags, val_after.negative_value_flags),
        ("Extreme Statistical Outliers", val_before.extreme_outliers, val_after.extreme_outliers),
        ("Out-of-Range Values", val_before.out_of_range_values, val_after.out_of_range_values),
    ]
    dr.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + 36], radius=6, fill="#E6F0EB")
    dr.text((MARGIN + 16, y + 8), "Validation Check", fill="#273B39", font=f_body_bold)
    dr.text((MARGIN + 560, y + 8), "Before", fill="#273B39", font=f_body_bold)
    dr.text((MARGIN + 760, y + 8), "After Cleaning", fill="#273B39", font=f_body_bold)
    y += 40
    for label, b_val, a_val in metrics_rows:
        dr.text((MARGIN + 16, y), label, fill="#273B39", font=f_small)
        dr.text((MARGIN + 575, y), str(b_val), fill="#B84A39" if b_val > 0 else "#75827D", font=f_small)
        dr.text((MARGIN + 790, y), str(a_val), fill="#477F78" if a_val == 0 else "#A86D20", font=f_small)
        y += 26
        dr.line([(MARGIN, y - 4), (PAGE_W - MARGIN, y - 4)], fill="#F1F4F0", width=1)
    y += 18

    # Issue Summaries
    dr.text((MARGIN, y), "Issues Detected & Methods Applied", fill="#273B39", font=f_h2)
    y += 30
    if not issue_summaries:
        y = draw_wrapped(dr, MARGIN, y, "No data quality errors detected in the uploaded CSV.", f_body, "#477F78")
    else:
        for iss in issue_summaries:
            if y > PAGE_H - 160:
                pages.append(pg)
                pg, dr, y = new_page("VERIVIZ AI · CORRECTION SUMMARY (CONTINUED)")
            y = draw_wrapped(
                dr,
                MARGIN,
                y,
                f"• [{iss.category}] Column '{iss.column_name}': {iss.detected_count} detected, {iss.auto_fixed_count} auto-fixed, {iss.review_required_count} review — {iss.description}",
                f_small,
                "#273B39",
                width_chars=96,
                line_h=20,
            )
            y += 6

    pages.append(pg)

    # --- Page 2: Before-and-After Change Log, Unresolved Review Records & Limitations ---
    pg2, dr2, y2 = new_page("VERIVIZ AI · BEFORE-AND-AFTER TRANSFORMATION LOG & REVIEW ITEMS")
    dr2.text((MARGIN, y2), "Detailed Before-and-After Change Log (Sample / Full)", fill="#273B39", font=f_h2)
    y2 += 30
    if not change_log:
        y2 = draw_wrapped(dr2, MARGIN, y2, "No cell modifications were needed.", f_small, "#75827D")
    else:
        for ch in change_log[:22]:
            if y2 > PAGE_H - 180:
                pages.append(pg2)
                pg2, dr2, y2 = new_page("VERIVIZ AI · CHANGE LOG (CONTINUED)")
            line = f"Row {ch.row_id} | {ch.column_name}: '{ch.original_value}' → '{ch.new_value}' [{ch.issue_category} via {ch.correction_method}]"
            y2 = draw_wrapped(dr2, MARGIN, y2, line, f_small, "#273B39", width_chars=96, line_h=20)
            y2 += 2
        if len(change_log) > 22:
            y2 = draw_wrapped(dr2, MARGIN, y2 + 4, f"... plus {len(change_log) - 22} more entries in veriviz_change_log.csv.", f_small, "#75827D")
    y2 += 20

    dr2.text((MARGIN, y2), f"Unresolved Records Requiring Human Review ({len(review_items)})", fill="#273B39", font=f_h2)
    y2 += 30
    if not review_items:
        y2 = draw_wrapped(dr2, MARGIN, y2, "No unresolved records flagged for manual review.", f_small, "#477F78")
    else:
        for rv in review_items[:14]:
            if y2 > PAGE_H - 160:
                pages.append(pg2)
                pg2, dr2, y2 = new_page("VERIVIZ AI · REVIEW ITEMS (CONTINUED)")
            status_tag = "ISOLATED" if rv.isolated_from_cleaned else "FLAGGED IN CLEANED CSV"
            line = f"Orig Row {rv.original_row} | {rv.column_name} = '{rv.flagged_value}' [{rv.issue_category} · {status_tag}] — {rv.review_reason}"
            y2 = draw_wrapped(dr2, MARGIN, y2, line, f_small, "#B84A39" if rv.isolated_from_cleaned else "#A86D20", width_chars=96, line_h=20)
            y2 += 4

    y2 += 18
    if y2 > PAGE_H - 220:
        pages.append(pg2)
        pg2, dr2, y2 = new_page("VERIVIZ AI · LIMITATIONS & METHODOLOGY")

    dr2.text((MARGIN, y2), "Limitations of Automated Corrections", fill="#273B39", font=f_h2)
    y2 += 28
    for lim in limitations:
        y2 = draw_wrapped(dr2, MARGIN, y2, f"• {lim}", f_small, "#75827D", width_chars=96, line_h=21)
        y2 += 4

    pages.append(pg2)

    out = io.BytesIO()
    pages[0].save(
        out,
        format="PDF",
        resolution=150.0,
        save_all=True,
        append_images=pages[1:],
    )
    return out.getvalue()
