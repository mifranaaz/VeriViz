from __future__ import annotations

import html
from typing import Sequence

from app.schemas import AnalysisResult, ChartRenderPayload


def _esc(val: object) -> str:
    return html.escape(str(val if val is not None else ""))


def _render_svg_chart(payload: ChartRenderPayload, title: str, accent: str) -> str:
    """Render a deterministic inline SVG representation of the configured or honest chart."""
    width, height = 420, 210
    pad_l, pad_r, pad_t, pad_b = 46, 16, 26, 36
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    vals = payload.values
    labels = payload.labels

    if not vals:
        return f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}"></svg>'

    if payload.chart_type == "pie":
        cx, cy, r = width // 2, height // 2 + 6, 68
        pos_vals = [max(0.0, v) for v in vals]
        total = sum(pos_vals) or 1.0
        colors = ["#477F78", "#7EA8A1", "#B8DCD4", "#91A39E", "#C98D32", "#B84A39"]
        import math

        angle = -math.pi / 2
        paths = []
        for idx, v in enumerate(pos_vals):
            sweep = (v / total) * (2 * math.pi)
            if sweep <= 0:
                continue
            x1 = cx + r * math.cos(angle)
            y1 = cy + r * math.sin(angle)
            x2 = cx + r * math.cos(angle + sweep)
            y2 = cy + r * math.sin(angle + sweep)
            large = 1 if sweep > math.pi else 0
            col = colors[idx % len(colors)]
            paths.append(
                f'<path d="M {cx} {cy} L {x1:.1f} {y1:.1f} A {r} {r} 0 {large} 1 {x2:.1f} {y2:.1f} Z" '
                f'fill="{col}" stroke="#FFFFFF" stroke-width="1.5"/>'
            )
            angle += sweep
        return (
            f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            f'xmlns="http://www.w3.org/2000/svg" style="background:#FCFDFB;border:1px solid #E5EAE5;border-radius:10px;">'
            f'<text x="14" y="18" font-family="Inter,sans-serif" font-size="11" font-weight="700" fill="{accent}">{_esc(title)}</text>'
            + "".join(paths)
            + "</svg>"
        )

    y_min = payload.y_min if payload.y_min is not None else (0.0 if payload.begin_at_zero else min(vals))
    y_max = payload.y_max if payload.y_max is not None else max(vals)
    if y_max <= y_min:
        y_max = y_min + 1.0

    def map_y(v: float) -> float:
        norm = (v - y_min) / (y_max - y_min)
        norm = max(0.0, min(1.0, norm))
        if payload.inverted_axis:
            return pad_t + norm * plot_h
        return pad_t + (1.0 - norm) * plot_h

    shapes = [
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#75827D" stroke-width="1"/>',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" stroke="#75827D" stroke-width="1"/>',
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="Inter,sans-serif" font-size="10" fill="#75827D">{(y_min if payload.inverted_axis else y_max):g}</text>',
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="Inter,sans-serif" font-size="10" fill="#75827D">{(y_max if payload.inverted_axis else y_min):g}</text>',
    ]

    if payload.chart_type == "bar":
        n = len(vals)
        step = plot_w / max(n, 1)
        bw = max(8.0, min(42.0, step * 0.62))
        base_y = pad_t if payload.inverted_axis else (pad_t + plot_h)
        for idx, v in enumerate(vals):
            cx = pad_l + step * (idx + 0.5)
            vy = map_y(v)
            top = min(base_y, vy)
            bh = max(2.0, abs(vy - base_y))
            shapes.append(
                f'<rect x="{cx - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{accent}" opacity="0.82"/>'
            )
            if n <= 12:
                shapes.append(
                    f'<text x="{cx:.1f}" y="{pad_t + plot_h + 14}" text-anchor="middle" font-family="Inter,sans-serif" font-size="9" fill="#75827D">{_esc(labels[idx][:8])}</text>'
                )
    else:
        coords: Sequence[float]
        if payload.x_scale_type == "linear" and payload.x_numeric_or_time:
            coords = payload.x_numeric_or_time
        else:
            coords = list(range(len(vals)))
        x_min, x_max = min(coords), max(coords)
        x_span = (x_max - x_min) or 1.0
        pts = []
        for idx, (xc, v) in enumerate(zip(coords, vals)):
            px = pad_l + ((xc - x_min) / x_span) * plot_w
            py = map_y(v)
            pts.append((px, py))
        poly = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        shapes.append(
            f'<polyline fill="none" stroke="{accent}" stroke-width="2.2" points="{poly}"/>'
        )
        for px, py in pts:
            shapes.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{accent}"/>')
        if labels:
            shapes.append(
                f'<text x="{pad_l}" y="{pad_t + plot_h + 14}" font-family="Inter,sans-serif" font-size="9" fill="#75827D">{_esc(labels[0][:12])}</text>'
            )
            shapes.append(
                f'<text x="{pad_l + plot_w}" y="{pad_t + plot_h + 14}" text-anchor="end" font-family="Inter,sans-serif" font-size="9" fill="#75827D">{_esc(labels[-1][:12])}</text>'
            )

    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'xmlns="http://www.w3.org/2000/svg" style="background:#FCFDFB;border:1px solid #E5EAE5;border-radius:10px;">'
        f'<text x="14" y="17" font-family="Inter,sans-serif" font-size="11" font-weight="700" fill="{accent}">{_esc(title)}</text>'
        + "".join(shapes)
        + "</svg>"
    )


def build_html_report(analysis: AnalysisResult) -> str:
    """Build a self-contained Editorial Intelligence HTML integrity report."""
    orig_svg = _render_svg_chart(analysis.original_chart, "Original (As Configured)", "#B84A39")
    honest_svg = _render_svg_chart(analysis.honest_chart, "Honest Redraw", "#477F78")

    if analysis.findings:
        findings_html = "".join(
            f"""
            <div class="finding">
              <div class="finding-top">
                <strong>Check {f.check_number}: {_esc(f.name)}</strong>
                <span class="badge {'high' if f.severity == 'HIGH' else 'warn'}">{_esc(f.severity)}</span>
              </div>
              <p class="impact">{_esc(f.impact)}</p>
              <div class="evidence"><strong>Evidence:</strong> {_esc(f.evidence_text)}</div>
              <p class="fix"><strong>Suggested Fix:</strong> {_esc(f.suggested_fix)}</p>
              <p class="limit"><strong>Check Limits:</strong> {_esc(f.limits)}</p>
            </div>
            """
            for f in analysis.findings
        )
    else:
        findings_html = """
        <div class="verified-box">
          <strong>No issues found by these checks</strong>
          <p>All applicable deterministic checks passed without raising visual distortion or claim mismatches.</p>
        </div>
        """

    corrections_html = (
        "<ul>" + "".join(f"<li>{_esc(c)}</li>" for c in analysis.corrections_applied) + "</ul>"
        if analysis.corrections_applied
        else "<p>No structural corrections were required.</p>"
    )

    passed_html = (
        "<ul>" + "".join(f"<li>{_esc(p)}</li>" for p in analysis.passed_checks) + "</ul>"
        if analysis.passed_checks
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>VeriViz ChartCheck Integrity Report — {_esc(analysis.title)}</title>
  <style>
    body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, sans-serif; background:#F7F8F5; color:#273B39; margin:0; padding:28px; }}
    .page {{ max-width:960px; margin:0 auto; background:#FFFFFF; border:1px solid #E5EAE5; border-radius:16px; padding:28px; }}
    .header {{ display:flex; justify-content:space-between; align-items:flex-start; border-bottom:1px solid #E5EAE5; padding-bottom:16px; margin-bottom:20px; }}
    .brand {{ font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; color:#477F78; }}
    h1 {{ margin:4px 0; font-size:22px; }}
    .meta {{ font-size:12.5px; color:#75827D; }}
    .score-box {{ text-align:right; }}
    .score {{ font-size:28px; font-weight:800; color:#477F78; }}
    .charts {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:22px; }}
    .finding {{ border:1px solid #E5EAE5; border-radius:12px; padding:14px 16px; margin-bottom:12px; background:#FFFFFF; }}
    .finding-top {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }}
    .badge {{ padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }}
    .high {{ background:#FBF0EE; color:#B84A39; border:1px solid #EAC8C2; }}
    .warn {{ background:#FDF6EA; color:#A86D20; border:1px solid #EAD8B5; }}
    .evidence {{ background:#F7F8F5; border:1px solid #E5EAE5; border-radius:8px; padding:8px 10px; font-size:12.5px; margin:8px 0; }}
    .impact {{ font-size:13px; color:#273B39; margin:4px 0; }}
    .fix, .limit {{ font-size:12.5px; color:#75827D; margin:4px 0; }}
    .verified-box {{ background:#E6F0EB; border:1px solid #B8DCD4; color:#3C6E67; border-radius:12px; padding:14px 16px; }}
    h2 {{ font-size:15px; margin:20px 0 10px; border-bottom:1px solid #E5EAE5; padding-bottom:6px; }}
    @media print {{ body {{ background:#FFFFFF; padding:0; }} .page {{ border:none; }} }}
  </style>
</head>
<body>
  <div class="page">
    <div class="header">
      <div>
        <div class="brand">VeriViz · ChartCheck Integrity Report</div>
        <h1>{_esc(analysis.title)}</h1>
        <div class="meta">Dataset: {_esc(analysis.filename)} · Rows {analysis.first_row}–{analysis.last_row} of {analysis.total_rows} · Generated {_esc(analysis.created_at)}</div>
      </div>
      <div class="score-box">
        <div class="score">{analysis.integrity_score}/100</div>
        <div class="meta">{_esc(analysis.status_message)}</div>
      </div>
    </div>

    <div class="charts">
      <div>{orig_svg}</div>
      <div>{honest_svg}</div>
    </div>

    <h2>Findings &amp; Mathematical Evidence</h2>
    {findings_html}

    <h2>Honest Redraw Corrections Applied</h2>
    {corrections_html}

    <h2>Passed / Non-Applicable Checks</h2>
    {passed_html}
  </div>
</body>
</html>"""
