from __future__ import annotations

import base64
import io
import re
from typing import Optional
import uuid

import numpy as np
from PIL import Image

from app.csv_handler import DatasetValidationError
from app.schemas import (
    AccessibilityAuditReport,
    AccessibilityIssue,
    ColorSwatchAudit,
    Finding,
    HighlightRegion,
    ImageAnalysisResult,
    ImageColorInfo,
    WhyFlaggedExplanation,
)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

_UNIT_PATTERNS = re.compile(
    r"(%|percent|usd|\$|€|£|thousand|million|billion|kg|km|hours|days|years|rate|index|score)",
    re.IGNORECASE,
)


def _srgb_channel(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (ch / 255.0 for ch in rgb)
    return 0.2126 * _srgb_channel(r) + 0.7152 * _srgb_channel(g) + 0.0722 * _srgb_channel(b)


def wcag_contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _extract_ocr_pairs(ocr_text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    pair_re = re.compile(r"^(.+?)[\s:|\-–]+([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?)$")
    for raw_line in (ocr_text or "").splitlines():
        line = raw_line.strip()
        if len(line) < 2:
            continue
        m = pair_re.match(line)
        if m:
            lbl = m.group(1).strip(" :|-–")
            val = m.group(2).strip()
            if lbl and not lbl.isdigit():
                rows.append([lbl, val])
    return rows


def analyze_chart_image_bytes(
    raw_bytes: bytes,
    filename: str = "chart.png",
    ocr_text: str = "",
) -> tuple[ImageAnalysisResult, bytes]:
    """
    Analyze an uploaded chart image using Pillow & NumPy:
    resolution, aspect ratio, dominant canvas/series colors, WCAG contrast ratios,
    and optional OCR text cues (units, tick baseline hints).
    """
    if not raw_bytes:
        raise DatasetValidationError("Uploaded chart image is empty.", status_code=400)
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise DatasetValidationError(
            "Uploaded chart image exceeds 10 MB limit.",
            status_code=413,
        )

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img_format = (img.format or "PNG").upper()
        rgb_img = img.convert("RGB")
    except Exception as exc:
        raise DatasetValidationError(
            f"Could not decode uploaded image '{filename}'. Please upload a valid PNG, JPG, or WEBP chart image.",
            status_code=400,
        ) from exc

    width, height = rgb_img.size
    if width < 32 or height < 32:
        raise DatasetValidationError(
            f"Image dimensions ({width}×{height}) are too small to represent a readable chart.",
            status_code=400,
        )
    aspect_ratio = round(width / height, 2)

    # Downsample thumbnail for fast deterministic color quantization & embedded preview
    analysis_img = rgb_img.copy()
    analysis_img.thumbnail((360, 360))
    arr = np.asarray(analysis_img, dtype=np.uint8)

    # Estimate canvas background from outer border pixels (top/bottom/left/right edges)
    border_pixels = np.concatenate(
        [arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]],
        axis=0,
    )
    bg_rgb_arr = np.median(border_pixels, axis=0).astype(int)
    bg_rgb = (int(bg_rgb_arr[0]), int(bg_rgb_arr[1]), int(bg_rgb_arr[2]))
    bg_hex = rgb_to_hex(bg_rgb)

    # Quantize to 12 dominant clusters via Pillow median-cut
    quant = analysis_img.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    palette = quant.getpalette() or []
    counts = quant.getcolors() or []
    total_px = sum(c for c, _ in counts) or 1

    color_infos: list[ImageColorInfo] = []
    for count, idx in sorted(counts, reverse=True):
        base = idx * 3
        if base + 2 >= len(palette):
            continue
        rgb = (palette[base], palette[base + 1], palette[base + 2])
        # Skip colors nearly identical to background
        dist_bg = float(np.linalg.norm(np.array(rgb) - np.array(bg_rgb)))
        if dist_bg < 22.0:
            continue
        share = round((count / total_px) * 100.0, 2)
        if share < 0.25:
            continue
        cr = round(wcag_contrast_ratio(rgb, bg_rgb), 2)
        color_infos.append(
            ImageColorInfo(
                hex_color=rgb_to_hex(rgb),
                pixel_share_pct=share,
                contrast_vs_bg=cr,
                passes_aa_text=cr >= 4.5,
                passes_graphic_3_1=cr >= 3.0,
            )
        )
        if len(color_infos) >= 6:
            break

    # Normalize preview thumbnail for UI + PDF embedding
    preview_img = rgb_img.copy()
    preview_img.thumbnail((900, 650))
    buf = io.BytesIO()
    preview_img.save(buf, format="PNG")
    png_bytes = buf.getvalue()
    data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")

    # Image-level findings & accessibility preview
    image_findings: list[Finding] = []
    acc_issues: list[AccessibilityIssue] = []
    passed_acc: list[str] = []

    if width < 480 or height < 280:
        image_findings.append(
            Finding(
                id="image_low_resolution",
                check_number=8,
                name="Low Chart Image Resolution",
                severity="WARNING",
                severity_label="Medium",
                confidence_level="High",
                confidence_score=0.95,
                evidence={"width": width, "height": height},
                evidence_text=f"Uploaded image is {width}×{height} px (below 480×280 px readability threshold).",
                impact="Small chart images compress axis labels and tick marks, increasing misreading risk.",
                suggested_fix="Upload a higher-resolution PNG/SVG export or attach the underlying CSV/Excel dataset.",
                limits="Image resolution alone cannot verify data accuracy without extracted values.",
                why_flagged=WhyFlaggedExplanation(
                    what_detected="Low pixel dimensions on the uploaded chart image.",
                    evidence_from_data=f"Measured image size: {width} px wide × {height} px tall.",
                    mathematical_explanation="Width < 480 px or height < 280 px reduces legible label height below ~10–12 px.",
                    why_misleading="Blurry or cramped axis ticks make baseline breaks and scale increments hard to read.",
                    how_to_fix="Export at >= 800 px width or pair the image with its CSV/Excel data.",
                ),
                highlight=HighlightRegion(kind="none"),
            )
        )
        acc_issues.append(
            AccessibilityIssue(
                id="acc_img_resolution",
                category="Readability",
                title="Low Image Resolution May Degrade Small Text",
                severity="Medium",
                description=f"Chart image measures {width}×{height} px, which often leaves axis numbers blurry.",
                wcag_criterion="WCAG 1.4.4 Resize Text / Readability",
                measured_value=f"{width}×{height} px",
                recommended_fix="Re-export at 2x scale (>= 960 px wide) with >= 12pt labels.",
            )
        )
    else:
        passed_acc.append(f"Image resolution adequate ({width}×{height} px)")

    if aspect_ratio > 3.0 or aspect_ratio < 0.55:
        image_findings.append(
            Finding(
                id="image_extreme_aspect_ratio",
                check_number=8,
                name="Extreme Aspect Ratio Distortion Risk",
                severity="WARNING",
                severity_label="Medium",
                confidence_level="Medium",
                confidence_score=0.82,
                evidence={"aspect_ratio": aspect_ratio, "width": width, "height": height},
                evidence_text=f"Image aspect ratio is {aspect_ratio}:1 ({width}×{height} px), outside typical 0.65–2.8 range.",
                impact="Very wide or tall charts stretch or compress visual trend slopes without changing the numbers.",
                suggested_fix="Inspect slope effects in the Truth Simulator or use a balanced ~1.6:1 to 2.2:1 aspect ratio.",
                limits="Ideal aspect ratio depends on chart type (banking to 45° for trends vs wide bars).",
                why_flagged=WhyFlaggedExplanation(
                    what_detected="Unusually elongated or narrow chart proportions.",
                    evidence_from_data=f"Aspect ratio = {width} / {height} = {aspect_ratio:.2f}.",
                    mathematical_explanation="Perceived slope tan(θ) scales inversely with horizontal width when height is fixed.",
                    why_misleading="Squashing the vertical height flattens steep changes; stretching height exaggerates small shifts.",
                    how_to_fix="Use standard ~1.8:1 proportions and verify values with the underlying dataset.",
                ),
            )
        )

    low_contrast_colors = [c for c in color_infos if not c.passes_graphic_3_1]
    if low_contrast_colors:
        sample_c = low_contrast_colors[0]
        acc_issues.append(
            AccessibilityIssue(
                id="acc_img_contrast",
                category="Color Contrast",
                title="Low Contrast Foreground Color Detected in Image",
                severity="High",
                description=(
                    f"{len(low_contrast_colors)} prominent chart color(s) fall below the WCAG 3.0:1 "
                    f"non-text contrast threshold against background {bg_hex}."
                ),
                wcag_criterion="WCAG 1.4.11 Non-text Contrast (>= 3.0:1)",
                measured_value=f"{sample_c.hex_color} vs {bg_hex} = {sample_c.contrast_vs_bg}:1",
                recommended_fix="Darken bars/lines or brighten background so graphical elements reach >= 3.0:1 (and text >= 4.5:1).",
            )
        )
    elif color_infos:
        passed_acc.append(f"Dominant extracted colors meet >= 3.0:1 contrast vs {bg_hex}")

    # OCR text cues (when client Tesseract.js passed OCR text or user supplied caption)
    detected_units = sorted(set(m.group(0) for m in _UNIT_PATTERNS.finditer(ocr_text or "")))
    extracted_rows = _extract_ocr_pairs(ocr_text)

    if ocr_text.strip():
        # Check for isolated numeric tick tokens hinting at non-zero Y-axis
        tick_nums: list[float] = []
        for line in ocr_text.splitlines():
            s = line.strip()
            if re.fullmatch(r"\d+(?:\.\d+)?", s):
                try:
                    tick_nums.append(float(s))
                except ValueError:
                    pass
        if len(tick_nums) >= 3 and min(tick_nums) > 0 and 0.0 not in tick_nums:
            image_findings.append(
                Finding(
                    id="image_ocr_nonzero_ticks",
                    check_number=8,
                    name="Possible Non-Zero Y-Axis Ticks in OCR Text",
                    severity="WARNING",
                    severity_label="Medium",
                    confidence_level="Low",
                    confidence_score=0.58,
                    evidence={"ocr_tick_numbers": tick_nums[:8]},
                    evidence_text=(
                        f"OCR detected standalone numeric axis/label values {tick_nums[:6]} without 0; "
                        f"confirm in the editable table whether the Y-axis starts above 0."
                    ),
                    impact="If a bar chart begins above zero, visual height ratios exaggerate differences.",
                    suggested_fix="Verify extracted values in the editable table and run full dataset checks.",
                    limits="OCR may confuse data labels with axis ticks; manual verification is required.",
                    why_flagged=WhyFlaggedExplanation(
                        what_detected="Standalone numeric tokens extracted by OCR did not include 0.",
                        evidence_from_data=f"Recognized numbers: {tick_nums[:6]}.",
                        mathematical_explanation="Minimum recognized standalone number is > 0.",
                        why_misleading="A truncated baseline above 0 distorts bar lengths.",
                        how_to_fix="Commit the corrected OCR table and set Y-axis min in Chart Settings.",
                    ),
                )
            )
        if not detected_units:
            acc_issues.append(
                AccessibilityIssue(
                    id="acc_img_units",
                    category="Labels & Units",
                    title="No Clear Measurement Units Detected in Chart Text",
                    severity="Low",
                    description="OCR text did not show explicit unit symbols (e.g., %, $, USD, thousands).",
                    wcag_criterion="WCAG 3.3.2 Labels or Instructions",
                    measured_value="0 unit tokens found in OCR text",
                    recommended_fix="Add explicit units to axis titles or chart subtitle.",
                )
            )
    else:
        acc_issues.append(
            AccessibilityIssue(
                id="acc_img_alt_missing",
                category="Screen Reader Support",
                title="Uploaded Chart Image Lacks Alt Text & Underlying Data",
                severity="Medium",
                description="Raster images cannot be read by screen readers unless accompanied by descriptive alt text or structured data.",
                wcag_criterion="WCAG 1.1.1 Non-text Content",
                measured_value="Image-only input (no alt attribute)",
                recommended_fix="Attach the generated alt text and plain-language summary when publishing this chart.",
            )
        )

    score = 100
    for issue in acc_issues:
        score -= 20 if issue.severity == "High" else (10 if issue.severity == "Medium" else 5)
    score = max(0, score)

    palette_audits = [
        ColorSwatchAudit(
            hex_color=c.hex_color,
            label=f"Extracted region ({c.pixel_share_pct}%)",
            contrast_vs_bg=c.contrast_vs_bg,
            passes_aa_text=c.passes_aa_text,
            passes_graphic_3_1=c.passes_graphic_3_1,
        )
        for c in color_infos
    ]

    acc_preview = AccessibilityAuditReport(
        accessibility_score=score,
        scoring_method="Starts at 100; deducts 20 pts per High, 10 pts per Medium, 5 pts per Low issue.",
        wcag_level_summary="Meets 3.0:1 graphic contrast" if not low_contrast_colors else "WCAG contrast review needed",
        background_hex=bg_hex,
        palette_audits=palette_audits,
        issues=acc_issues,
        passed_checks=passed_acc,
        suggested_palette=["#1F4E48", "#B84A39", "#2B5B84", "#8F5A00", "#5C4B8A"],
        suggested_alt_text=(
            f"Uploaded chart image '{filename}' ({width}×{height} px)"
            + (f" with extracted values for {len(extracted_rows)} items." if extracted_rows else ".")
        ),
        plain_language_description=(
            f"Visual inspection of '{filename}' ({width}×{height} px, aspect ratio {aspect_ratio}:1) "
            f"measured background {bg_hex} and {len(color_infos)} prominent foreground colors."
        ),
        can_auto_improve=False,
    )

    result = ImageAnalysisResult(
        image_id=uuid.uuid4().hex[:12],
        filename=filename,
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        format=img_format,
        background_hex=bg_hex,
        dominant_colors=color_infos,
        ocr_text=ocr_text,
        extracted_rows=extracted_rows,
        detected_units=detected_units,
        image_findings=image_findings,
        accessibility_preview=acc_preview,
        checks_run_from_image=[
            "Image resolution & pixel readability check",
            "Aspect ratio visual slope distortion risk",
            "Pixel-level WCAG 2.1 contrast ratio audit (background vs extracted colors)",
            "OCR label/unit & numeric tick cues (when OCR text provided)",
        ],
        checks_requiring_dataset=[
            "Exact Lie Factor ((b-a)/(a-m)) / ((b-a)/a) — requires plotted numeric values & baseline",
            "Chosen Window OLS trend vs full dataset — requires full CSV/Excel rows",
            "Statistical Uncertainty (SD, SE, 95% CI, outliers) — requires numeric observations",
            "Intelligent Chart Recommendations — requires column schema & data types",
            "Truth Simulator interactive what-if redraws — requires underlying tabular data",
        ],
        image_data_url=data_url,
        limitations=(
            "Chart-only analysis inspects pixel properties, contrast, resolution, and optional OCR text. "
            "Upload a CSV/Excel dataset or confirm the OCR-extracted table to unlock full mathematical checks."
        ),
    )
    return result, png_bytes
