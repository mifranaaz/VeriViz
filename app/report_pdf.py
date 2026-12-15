from __future__ import annotations

import io
import math
import os
import textwrap
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from app.schemas import AnalysisResult, ChartRenderPayload

PAGE_W, PAGE_H = 1240, 1754
MARGIN = 72
CONTENT_W = PAGE_W - 2 * MARGIN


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


def _draw_chart_card(
    payload: ChartRenderPayload,
    title: str,
    accent: str,
    width: int = 520,
    height: int = 330,
) -> Image.Image:
    card = Image.new("RGB", (width, height), "#FCFDFB")
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, width - 1, height - 1], radius=14, outline="#E5EAE5", width=2)

    f_title = _load_font(18, bold=True)
    f_small = _load_font(13, bold=False)
    d.text((18, 14), title, fill=accent, font=f_title)

    vals = payload.values
    labels = payload.labels
    if not vals:
        d.text((width // 2 - 40, height // 2), "No data", fill="#75827D", font=f_small)
        return card

    if payload.chart_type == "pie":
        pos_vals = [max(0.0, v) for v in vals]
        total = sum(pos_vals)
        if total <= 0:
            d.text((width // 2 - 65, height // 2), "Non-positive values", fill="#B84A39", font=f_small)
            return card
        palette = ["#477F78", "#7EA8A1", "#B8DCD4", "#91A39E", "#C98D32", "#B84A39"]
        cx, cy, r = width // 2, height // 2 + 12, 95
        bbox = [cx - r, cy - r, cx + r, cy + r]
        angle = -90.0
        for idx, v in enumerate(pos_vals):
            sweep = (v / total) * 360.0
            if sweep <= 0.2:
                continue
            d.pieslice(bbox, start=angle, end=angle + sweep, fill=palette[idx % len(palette)], outline="#FFFFFF", width=2)
            angle += sweep
        return card

    pad_l, pad_r, pad_t, pad_b = 64, 24, 54, 48
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    y_min = payload.y_min if payload.y_min is not None else (0.0 if payload.begin_at_zero and min(vals) >= 0 else min(vals))
    y_max = payload.y_max if payload.y_max is not None else max(vals)
    if y_max <= y_min:
        y_max = y_min + 1.0

    def map_y(v: float) -> float:
        norm = max(0.0, min(1.0, (v - y_min) / (y_max - y_min)))
        if payload.inverted_axis:
            return pad_t + norm * plot_h
        return pad_t + (1.0 - norm) * plot_h

    # Grid & axes
    for frac in (0.0, 0.5, 1.0):
        gy = pad_t + frac * plot_h
        d.line([(pad_l, gy), (pad_l + plot_w, gy)], fill="#E5EAE5", width=1)
    d.line([(pad_l, pad_t), (pad_l, pad_t + plot_h)], fill="#75827D", width=2)
    d.line([(pad_l, pad_t + plot_h), (pad_l + plot_w, pad_t + plot_h)], fill="#75827D", width=2)

    top_lbl = f"{y_min:g}" if payload.inverted_axis else f"{y_max:g}"
    bot_lbl = f"{y_max:g}" if payload.inverted_axis else f"{y_min:g}"
    d.text((8, pad_t - 6), top_lbl, fill="#75827D", font=f_small)
    d.text((8, pad_t + plot_h - 10), bot_lbl, fill="#75827D", font=f_small)

    if payload.chart_type == "bar":
        n = len(vals)
        step = plot_w / max(n, 1)
        bw = max(8.0, min(52.0, step * 0.62))
        base_y = pad_t if payload.inverted_axis else (pad_t + plot_h)
        for idx, v in enumerate(vals):
            cx = pad_l + step * (idx + 0.5)
            vy = map_y(v)
            top = min(base_y, vy)
            bot = max(base_y, vy)
            if bot - top < 2:
                bot = top + 2
            d.rectangle([cx - bw / 2, top, cx + bw / 2, bot], fill=accent)
            if n <= 8 or idx in (0, n - 1):
                d.text((cx - 16, pad_t + plot_h + 8), str(labels[idx])[:8], fill="#75827D", font=f_small)
    else:
        coords = (
            payload.x_numeric_or_time
            if payload.x_scale_type == "linear" and payload.x_numeric_or_time
            else list(range(len(vals)))
        )
        x_min, x_max = min(coords), max(coords)
        x_span = (x_max - x_min) or 1.0
        pts = [(pad_l + ((xc - x_min) / x_span) * plot_w, map_y(v)) for xc, v in zip(coords, vals)]
        if len(pts) >= 2:
            d.line(pts, fill=accent, width=3)
        for px, py in pts:
            d.ellipse([px - 4, py - 4, px + 4, py + 4], fill=accent)
        if payload.trendline_all and len(payload.trendline_all) == len(coords):
            tpts = [
                (pad_l + ((xc - x_min) / x_span) * plot_w, map_y(tv))
                for xc, tv in zip(coords, payload.trendline_all)
            ]
            if len(tpts) >= 2:
                d.line(tpts, fill="#B84A39", width=2)
        if labels:
            d.text((pad_l, pad_t + plot_h + 8), str(labels[0])[:12], fill="#75827D", font=f_small)
            d.text((pad_l + plot_w - 75, pad_t + plot_h + 8), str(labels[-1])[:12], fill="#75827D", font=f_small)

    return card


def build_pdf_report(
    analysis: AnalysisResult,
    uploaded_image_bytes: Optional[bytes] = None,
) -> bytes:
    """Generate a multi-page Editorial Intelligence PDF audit report using Pillow."""
    f_brand = _load_font(16, bold=True)
    f_h1 = _load_font(28, bold=True)
    f_h2 = _load_font(20, bold=True)
    f_body = _load_font(16, bold=False)
    f_body_bold = _load_font(16, bold=True)
    f_small = _load_font(14, bold=False)

    pages: list[Image.Image] = []

    def new_page() -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
        pg = Image.new("RGB", (PAGE_W, PAGE_H), "#FFFFFF")
        dr = ImageDraw.Draw(pg)
        return pg, dr, MARGIN

    def draw_wrapped(dr: ImageDraw.ImageDraw, x: int, y: int, text: str, font, fill: str, width_chars: int = 92, line_h: int = 24) -> int:
        for para in str(text or "").splitlines() or [""]:
            lines = textwrap.wrap(para, width=width_chars) or [""]
            for ln in lines:
                dr.text((x, y), ln, fill=fill, font=font)
                y += line_h
        return y

    # --- Page 1 ---
    pg1, d1, y = new_page()
    d1.text((MARGIN, y), "VERIVIZ · CHARTCHECK INTEGRITY AUDIT REPORT", fill="#477F78", font=f_brand)
    y += 28
    y = draw_wrapped(d1, MARGIN, y, analysis.title, f_h1, "#273B39", width_chars=58, line_h=34)
    y = draw_wrapped(
        d1,
        MARGIN,
        y + 4,
        f"Dataset: {analysis.filename}  |  Rows {analysis.first_row}–{analysis.last_row} of {analysis.total_rows}  |  ID: {analysis.analysis_id}",
        f_small,
        "#75827D",
        width_chars=96,
        line_h=22,
    )
    y += 12
    d1.line([(MARGIN, y), (PAGE_W - MARGIN, y)], fill="#E5EAE5", width=2)
    y += 18

    # Score Banner
    acc_txt = f"{analysis.accessibility.accessibility_score}/100" if analysis.accessibility else "Pending"
    d1.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + 66], radius=12, fill="#F7F8F5", outline="#E5EAE5", width=2)
    d1.text((MARGIN + 20, y + 12), f"Integrity Score: {analysis.integrity_score}/100", fill="#477F78", font=f_h2)
    d1.text((MARGIN + 20, y + 40), analysis.status_message, fill="#75827D", font=f_small)
    d1.text((PAGE_W - MARGIN - 270, y + 20), f"Accessibility: {acc_txt}", fill="#273B39", font=f_body_bold)
    y += 88

    # Side-by-side Original vs Honest charts
    orig_card = _draw_chart_card(analysis.original_chart, "Original (As Configured)", "#B84A39", width=530, height=330)
    hon_card = _draw_chart_card(analysis.honest_chart, "Honest Redraw (Corrected)", "#477F78", width=530, height=330)
    pg1.paste(orig_card, (MARGIN, y))
    pg1.paste(hon_card, (MARGIN + 560, y))
    y += 354

    # Optional Uploaded Chart Image
    if uploaded_image_bytes:
        try:
            up_img = Image.open(io.BytesIO(uploaded_image_bytes)).convert("RGB")
            up_img.thumbnail((480, 240))
            d1.text((MARGIN, y), "Uploaded Chart Image", fill="#273B39", font=f_h2)
            pg1.paste(up_img, (MARGIN, y + 32))
            corr_y = y + 32
            d1.text((MARGIN + 520, corr_y), "Corrections Applied", fill="#273B39", font=f_h2)
            corr_y += 30
            corr_list = analysis.corrections_applied or ["No structural corrections required."]
            for c in corr_list[:7]:
                corr_y = draw_wrapped(d1, MARGIN + 520, corr_y, f"• {c}", f_small, "#273B39", width_chars=48, line_h=22)
            y += max(280, up_img.height + 54)
        except Exception:
            pass
    else:
        d1.text((MARGIN, y), "Corrections Applied", fill="#273B39", font=f_h2)
        y += 30
        corr_list = analysis.corrections_applied or ["No structural corrections were required."]
        for c in corr_list[:6]:
            y = draw_wrapped(d1, MARGIN, y, f"• {c}", f_body, "#273B39", width_chars=90, line_h=24)
        y += 14

    d1.text((MARGIN, y), "Detected Integrity Issues & Numerical Evidence", fill="#273B39", font=f_h2)
    y += 32

    if not analysis.findings:
        d1.rounded_rectangle([MARGIN, y, PAGE_W - MARGIN, y + 54], radius=10, fill="#E6F0EB", outline="#B8DCD4", width=2)
        d1.text((MARGIN + 18, y + 15), "No issues found by these checks.", fill="#3C6E67", font=f_body_bold)
        y += 70
    else:
        for f in analysis.findings:
            if y > PAGE_H - 180:
                pages.append(pg1)
                pg1, d1, y = new_page()
                d1.text((MARGIN, y), "Integrity Findings (Continued)", fill="#477F78", font=f_h2)
                y += 36
            d1.text((MARGIN, y), f"[{f.severity_label.upper()}] Check {f.check_number}: {f.name}", fill="#B84A39" if f.severity == "HIGH" else "#A86D20", font=f_body_bold)
            y += 24
            y = draw_wrapped(d1, MARGIN + 12, y, f"Evidence: {f.evidence_text}", f_small, "#273B39", width_chars=92, line_h=20)
            y = draw_wrapped(d1, MARGIN + 12, y, f"Impact: {f.impact}", f_small, "#75827D", width_chars=92, line_h=20)
            y = draw_wrapped(d1, MARGIN + 12, y, f"Fix: {f.suggested_fix}", f_small, "#477F78", width_chars=92, line_h=20)
            y += 14

    pages.append(pg1)

    # --- Page 2: Statistical Uncertainty, Accessibility & Recommendations ---
    pg2, d2, y2 = new_page()
    d2.text((MARGIN, y2), "STATISTICAL UNCERTAINTY, ACCESSIBILITY & RECOMMENDATIONS", fill="#477F78", font=f_brand)
    y2 += 38

    if analysis.uncertainty:
        u = analysis.uncertainty
        d2.text((MARGIN, y2), f"Statistical Uncertainty ({u.column_name})", fill="#273B39", font=f_h2)
        y2 += 30
        lines = [
            f"Sample size: n = {u.sample_size} / {u.total_rows} rows (Completeness: {u.completeness_pct:.1f}%, Missing: {u.missing_count})",
        ]
        if u.sufficient_for_stats and u.mean is not None:
            ci_str = (
                f"[{u.ci_95_lower:.3g}, {u.ci_95_upper:.3g}] (MoE ±{u.margin_of_error:.3g})"
                if u.ci_95_lower is not None and u.ci_95_upper is not None and u.margin_of_error is not None
                else "Not computed"
            )
            lines.append(f"Mean: {u.mean:.3g} | Median: {u.median:.3g} | SD: {u.std_dev:.3g} | SE: {u.standard_error:.3g}")
            lines.append(f"95% Confidence Interval: {ci_str} | Outliers: {len(u.outliers)}")
        else:
            lines.append(f"Warning: {u.insufficiency_reason or 'Insufficient data for inference.'}")
        lines.append(f"What this means: {u.plain_language_meaning}")
        lines.append(f"Limitations: {u.limitations}")
        for ln in lines:
            y2 = draw_wrapped(d2, MARGIN, y2, ln, f_small, "#273B39", width_chars=94, line_h=21)
        y2 += 20

    if analysis.accessibility:
        a = analysis.accessibility
        d2.text((MARGIN, y2), f"Accessibility Audit (Score: {a.accessibility_score}/100)", fill="#273B39", font=f_h2)
        y2 += 30
        y2 = draw_wrapped(d2, MARGIN, y2, f"WCAG Summary: {a.wcag_level_summary}", f_small, "#477F78", width_chars=94, line_h=21)
        y2 = draw_wrapped(d2, MARGIN, y2, f"Suggested Alt Text: {a.suggested_alt_text}", f_small, "#273B39", width_chars=94, line_h=21)
        for iss in a.issues[:6]:
            y2 = draw_wrapped(
                d2,
                MARGIN + 10,
                y2,
                f"• [{iss.severity}] {iss.title} ({iss.wcag_criterion}): {iss.recommended_fix}",
                f_small,
                "#75827D",
                width_chars=90,
                line_h=20,
            )
        y2 += 20

    if analysis.recommendations and analysis.recommendations.recommendations:
        d2.text((MARGIN, y2), "Recommended Visualizations", fill="#273B39", font=f_h2)
        y2 += 30
        for rec in analysis.recommendations.recommendations[:6]:
            y2 = draw_wrapped(
                d2,
                MARGIN + 10,
                y2,
                f"• {rec.chart_type.upper()} ({rec.suitability_score}/100) — Fields: {', '.join(rec.fields_used)}. {rec.reason}",
                f_small,
                "#273B39",
                width_chars=90,
                line_h=21,
            )
        y2 += 20

    d2.text((MARGIN, y2), "Limitations & Methodology", fill="#273B39", font=f_h2)
    y2 += 30
    draw_wrapped(
        d2,
        MARGIN,
        y2,
        "VeriViz reports measurable visual presentation metrics and statistical uncertainty indicators without attributing "
        "editorial intent. Confidence intervals assume independent sampling unless time-ordering warnings apply; "
        "observational chart data alone does not prove causality.",
        f_small,
        "#75827D",
        width_chars=94,
        line_h=21,
    )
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
