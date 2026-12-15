import { api } from "./api.js";
import { renderChart } from "./charts.js";

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderAccessibilityPanel(container, analysis, improvedReport = null) {
  if (!container) return;
  const acc = analysis?.accessibility;
  if (!analysis || !acc) {
    container.innerHTML = `<div class="empty-state">Run an analysis to evaluate WCAG contrast, label readability, and alt-text readiness.</div>`;
    return;
  }

  const shownReport = improvedReport || acc;
  const isImproved = Boolean(improvedReport);

  const swatchesHtml = (shownReport.palette_audits || [])
    .map(
      (sw) => `
      <div class="swatch-card">
        <div class="swatch-chip" style="background:${escapeHtml(sw.hex_color)};"></div>
        <div style="min-width:0;">
          <div style="font-weight:600;font-size:12.5px;">${escapeHtml(sw.hex_color)} · ${escapeHtml(sw.label)}</div>
          <div style="font-size:11.5px;color:var(--text-secondary);">
            Contrast: <strong class="tabular-nums">${sw.contrast_vs_bg}:1</strong> ·
            <span style="color:${sw.passes_graphic_3_1 ? "var(--pass-fg)" : "var(--high-fg)"};font-weight:600;">
              ${sw.passes_graphic_3_1 ? "Passes 3:1" : "Fails 3:1"}
            </span>
          </div>
        </div>
      </div>`
    )
    .join("");

  const issuesHtml = (shownReport.issues || []).length
    ? shownReport.issues
        .map(
          (iss) => `
          <div style="border:1px solid var(--border);border-radius:12px;padding:12px 14px;background:#FFFFFF;margin-bottom:10px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:5px;">
              <strong style="font-size:13.5px;">${escapeHtml(iss.title)}</strong>
              <span class="badge ${iss.severity === "High" ? "badge-high" : iss.severity === "Medium" ? "badge-warning" : "badge-neutral"}">${escapeHtml(iss.severity)}</span>
            </div>
            <div style="font-size:12.5px;color:var(--text-secondary);margin-bottom:5px;">${escapeHtml(iss.description)}</div>
            <div style="font-size:12px;color:var(--text-main);">
              <strong>Criterion:</strong> ${escapeHtml(iss.wcag_criterion)}
              ${iss.measured_value ? ` · <strong>Measured:</strong> ${escapeHtml(iss.measured_value)}` : ""}
            </div>
            <div style="font-size:12px;color:var(--accent-primary);margin-top:4px;">
              <strong>Fix:</strong> ${escapeHtml(iss.recommended_fix)}
            </div>
          </div>`
        )
        .join("")
    : `<div class="alert-banner alert-success"><div><strong>All audited WCAG contrast &amp; structural accessibility checks pass!</strong></div></div>`;

  container.innerHTML = `
    <div class="card" style="margin-bottom:16px;">
      <div class="card-header">
        <div>
          <h2 class="card-title">Accessibility Audit ${isImproved ? "(Improved Applied)" : ""}</h2>
          <p class="card-subtitle">${escapeHtml(shownReport.scoring_method)}</p>
        </div>
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span class="badge ${shownReport.accessibility_score >= 85 ? "badge-pass" : "badge-warning"}" style="font-size:13px;padding:6px 12px;">
            Accessibility Score: ${shownReport.accessibility_score}/100
          </span>
          <button class="btn btn-primary btn-sm" id="applyAccImproveBtn" type="button">
            ${isImproved ? "Improvements Active" : "Apply Accessibility Improvements"}
          </button>
        </div>
      </div>

      <div class="swatch-grid">${swatchesHtml}</div>

      <div class="grid-2" style="margin-top:12px;">
        <div style="border:1px solid var(--border);border-radius:12px;padding:13px;background:var(--bg-main);">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong style="font-size:12.5px;">Suggested Alternative Text (WCAG 1.1.1)</strong>
            <button class="btn btn-sm" id="copyAltTextBtn" type="button">Copy Alt Text</button>
          </div>
          <div style="font-size:12.5px;color:var(--text-main);" id="accAltTextBody">${escapeHtml(shownReport.suggested_alt_text)}</div>
        </div>
        <div style="border:1px solid var(--border);border-radius:12px;padding:13px;background:var(--bg-main);">
          <strong style="font-size:12.5px;display:block;margin-bottom:6px;">Plain-Language Chart Description</strong>
          <div style="font-size:12.5px;color:var(--text-main);">${escapeHtml(shownReport.plain_language_description)}</div>
        </div>
      </div>
    </div>

    <div class="card" style="margin-bottom:16px;">
      <div class="card-header">
        <div>
          <h3 class="card-title">Before &amp; After Accessibility Comparison</h3>
          <p class="card-subtitle">Compares baseline presentation (${acc.accessibility_score}/100) against WCAG-enhanced rendering (${isImproved ? shownReport.accessibility_score : "Preview"}/100)</p>
        </div>
      </div>
      <div class="grid-2">
        <div>
          <div style="margin-bottom:6px;"><span class="badge badge-neutral">Before · Original Style (${acc.accessibility_score}/100)</span></div>
          <div class="chart-stage" style="height:270px;"><canvas id="accBeforeCanvas"></canvas></div>
        </div>
        <div>
          <div style="margin-bottom:6px;"><span class="badge badge-pass">After · WCAG Accessible (${isImproved ? shownReport.accessibility_score : "Ready"}/100)</span></div>
          <div class="chart-stage" style="height:270px;"><canvas id="accAfterCanvas"></canvas></div>
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header"><h3 class="card-title">Detected Accessibility Issues (${(shownReport.issues || []).length})</h3></div>
        ${issuesHtml}
      </div>
      <div class="card">
        <div class="card-header"><h3 class="card-title">Passed Checks &amp; Accessible Palette</h3></div>
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px;">
          ${(shownReport.passed_checks || []).map((p) => `<span class="badge badge-pass">${escapeHtml(p)}</span>`).join("")}
        </div>
        <div style="font-size:12px;color:var(--text-secondary);margin-bottom:6px;">Colorblind-Safe High-Contrast Palette:</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${(shownReport.suggested_palette || [])
            .map((hx) => `<span class="badge badge-neutral" style="gap:6px;"><span style="width:10px;height:10px;border-radius:3px;background:${escapeHtml(hx)};display:inline-block;"></span>${escapeHtml(hx)}</span>`)
            .join("")}
        </div>
      </div>
    </div>
  `;

  renderChart(document.getElementById("accBeforeCanvas"), analysis.honest_chart, {
    isOriginal: true,
    tickColor: "#75827D",
    fontSizePx: 11,
    animated: false,
  });

  const spec = acc.improved_chart_spec || {};
  const improvedPayload = {
    ...analysis.honest_chart,
    y_label: spec.y_label || analysis.honest_chart.y_label,
  };
  renderChart(document.getElementById("accAfterCanvas"), improvedPayload, {
    isOriginal: false,
    paletteOverride: spec.palette,
    tickColor: spec.tick_color || "#273B39",
    fontSizePx: spec.font_size_px || 13,
    directLabels: true,
    distinctPatterns: true,
    legendVisible: true,
    chartTitle: spec.title || analysis.title,
    animated: false,
  });

  document.getElementById("copyAltTextBtn")?.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(shownReport.suggested_alt_text);
      document.getElementById("copyAltTextBtn").textContent = "Copied";
    } catch {
      document.getElementById("copyAltTextBtn").textContent = "Select & Copy";
    }
  });

  document.getElementById("applyAccImproveBtn")?.addEventListener("click", async () => {
    const btn = document.getElementById("applyAccImproveBtn");
    btn.disabled = true;
    btn.textContent = "Applying...";
    try {
      const updated = await api.applyAccessibilityImprovements(analysis.analysis_id);
      renderAccessibilityPanel(container, analysis, updated);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Apply Accessibility Improvements";
      container.insertAdjacentHTML("afterbegin", `<div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`);
    }
  });
}
