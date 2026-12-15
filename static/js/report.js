function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderReportPreview(container, analysis) {
  if (!container) return;

  if (!analysis) {
    container.innerHTML = `
      <div class="empty-state">
        <svg width="52" height="52" viewBox="0 0 52 52" fill="none" aria-hidden="true">
          <rect x="10" y="6" width="32" height="40" rx="6" fill="#E6F0EB" stroke="#B8DCD4" stroke-width="1.5"/>
          <path d="M18 18H34M18 25H34M18 32H27" stroke="#477F78" stroke-width="2" stroke-linecap="round"/>
        </svg>
        <div style="font-weight:600;color:var(--text-main);margin-bottom:4px;">No integrity report generated yet</div>
        <div style="font-size:12.5px;">Run a chart audit first to preview and download a PDF, HTML, or JSON audit report.</div>
      </div>
    `;
    return;
  }

  const findingsBlock = analysis.findings?.length
    ? analysis.findings
        .map(
          (f) => `
          <div style="border:1px solid var(--border);border-radius:12px;padding:14px;margin-bottom:10px;background:var(--bg-main);">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong>Check ${f.check_number}: ${escapeHtml(f.name)}</strong>
              <span class="badge ${f.severity === "HIGH" ? "badge-high" : f.severity === "WARNING" ? "badge-warning" : "badge-neutral"}">${escapeHtml(f.severity_label || f.severity)}</span>
            </div>
            <div style="font-size:13px;color:var(--text-main);margin-bottom:6px;">${escapeHtml(f.impact)}</div>
            <div style="font-size:12px;background:#FFFFFF;border:1px solid var(--border);padding:8px 10px;border-radius:8px;margin-bottom:6px;">
              <strong>Evidence:</strong> ${escapeHtml(f.evidence_text)}
            </div>
            <div style="font-size:12px;color:var(--text-secondary);">
              <strong>Fix:</strong> ${escapeHtml(f.suggested_fix)}
            </div>
          </div>`
        )
        .join("")
    : `<div class="alert-banner alert-success"><strong>No issues found by these checks</strong></div>`;

  const correctionsBlock = analysis.corrections_applied?.length
    ? `<ul style="margin:8px 0 0 18px;font-size:13px;">${analysis.corrections_applied
        .map((c) => `<li>${escapeHtml(c)}</li>`)
        .join("")}</ul>`
    : `<p style="font-size:13px;color:var(--text-secondary);">No structural modifications required.</p>`;

  const uncBlock = analysis.uncertainty
    ? `<div style="margin-top:16px;padding:12px;border:1px solid var(--border);border-radius:10px;background:var(--bg-main);font-size:12.5px;">
        <strong>Statistical Uncertainty (${escapeHtml(analysis.uncertainty.column_name)}):</strong>
        n = ${analysis.uncertainty.sample_size}/${analysis.uncertainty.total_rows} (${analysis.uncertainty.completeness_pct}% complete).
        ${escapeHtml(analysis.uncertainty.plain_language_meaning)}
       </div>`
    : "";

  const accBlock = analysis.accessibility
    ? `<div style="margin-top:12px;padding:12px;border:1px solid var(--border);border-radius:10px;background:var(--bg-main);font-size:12.5px;">
        <strong>Accessibility Audit (${analysis.accessibility.accessibility_score}/100):</strong>
        ${escapeHtml(analysis.accessibility.wcag_level_summary)} · Alt Text: <em>${escapeHtml(analysis.accessibility.suggested_alt_text)}</em>
       </div>`
    : "";

  const recBlock = analysis.recommendations?.recommendations?.length
    ? `<div style="margin-top:12px;font-size:12.5px;">
        <strong>Top Recommended Visualizations:</strong>
        ${analysis.recommendations.recommendations.slice(0, 4).map((r) => `<span class="badge badge-pass" style="margin:3px 4px 0 0;">${escapeHtml(r.chart_type.toUpperCase())} (${r.suitability_score}/100)</span>`).join("")}
       </div>`
    : "";

  const imgBlock = analysis.image_analysis
    ? `<div style="margin-top:14px;">
        <strong style="font-size:13px;display:block;margin-bottom:6px;">Uploaded Chart Image (${analysis.image_analysis.width}×${analysis.image_analysis.height} px)</strong>
        <img src="${analysis.image_analysis.image_data_url}" alt="Uploaded chart thumbnail" style="max-height:180px;border:1px solid var(--border);border-radius:10px;" />
       </div>`
    : "";

  container.innerHTML = `
    <div style="border:1px solid var(--border);border-radius:14px;padding:22px;background:#FFFFFF;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;border-bottom:1px solid var(--border);padding-bottom:14px;margin-bottom:16px;gap:12px;flex-wrap:wrap;">
        <div>
          <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.08em;color:var(--accent-primary);">VeriViz · ChartCheck Audit Briefing</div>
          <h3 style="font-size:20px;margin:4px 0;">${escapeHtml(analysis.title)}</h3>
          <div style="font-size:12.5px;color:var(--text-secondary);">
            Source: ${escapeHtml(analysis.filename)} · Rows ${analysis.first_row}–${analysis.last_row} of ${analysis.total_rows} · ID ${escapeHtml(analysis.analysis_id)}
          </div>
        </div>
        <div style="text-align:right;">
          <div style="font-family:Manrope,sans-serif;font-size:28px;font-weight:800;color:var(--accent-primary);">${analysis.integrity_score}/100</div>
          <div style="font-size:12px;color:var(--text-secondary);">${escapeHtml(analysis.status_message)}</div>
        </div>
      </div>

      <h4 style="font-size:14px;margin-bottom:10px;">Findings &amp; Proof</h4>
      ${findingsBlock}

      <h4 style="font-size:14px;margin:18px 0 6px;">Corrections Applied in Honest Redraw</h4>
      ${correctionsBlock}

      ${uncBlock}
      ${accBlock}
      ${recBlock}
      ${imgBlock}
    </div>
  `;
}

export function downloadAnalysisPdf(analysis) {
  if (!analysis) return;
  window.location.assign(`/api/report/${encodeURIComponent(analysis.analysis_id)}/pdf`);
}

export function downloadAnalysisHtml(analysis) {
  if (!analysis) return;
  window.location.assign(`/api/report/${encodeURIComponent(analysis.analysis_id)}/html`);
}

export function downloadAnalysisJson(analysis) {
  if (!analysis) return;
  window.location.assign(`/api/report/${encodeURIComponent(analysis.analysis_id)}/json`);
}
