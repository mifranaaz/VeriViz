import { renderExtendedChart, renderMiniSparklineSvg } from "./charts.js";

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderRecommendationsPanel(container, recReport) {
  if (!container) return;
  if (!recReport) {
    container.innerHTML = `<div class="empty-state">Upload a CSV or Excel dataset to generate dataset-aware chart recommendations.</div>`;
    return;
  }

  const recs = recReport.recommendations || [];
  const generatedCharts = [];

  const schemaBadges = [
    ...recReport.numeric_columns.map((c) => `<span class="badge badge-pass">Numeric: ${escapeHtml(c)}</span>`),
    ...recReport.date_columns.map((c) => `<span class="badge badge-neutral">Date: ${escapeHtml(c)}</span>`),
    ...recReport.categorical_columns.map((c) => `<span class="badge badge-neutral">Category: ${escapeHtml(c)}</span>`),
  ].join("");

  const unsuitableHtml = (recReport.unsuitable_notes || []).length
    ? `<div class="alert-banner alert-warn" style="margin-top:12px;">
        <div><strong>Why some chart types were excluded:</strong> ${recReport.unsuitable_notes.map(escapeHtml).join(" · ")}</div>
       </div>`
    : "";

  container.innerHTML = `
    <div class="card" style="margin-bottom:16px;">
      <div class="card-header">
        <div>
          <h2 class="card-title">Recommended Visualizations</h2>
          <p class="card-subtitle">Selected from '${escapeHtml(recReport.filename)}' (${recReport.row_count} rows) based on column types and analytical suitability</p>
        </div>
        <span class="badge badge-pass">${recs.length} Suitable Types</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;">${schemaBadges}</div>
      ${unsuitableHtml}
    </div>

    <div class="rec-grid" style="margin-bottom:18px;">
      ${recs
        .map((r) => {
          const previewVals = r.chart_spec?.values || (r.chart_spec?.points || []).map((p) => p.y) || [1, 2, 3];
          return `
            <article class="rec-card">
              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
                  <div style="display:flex;align-items:center;gap:10px;">
                    <div class="history-thumb" style="width:64px;height:38px;">${renderMiniSparklineSvg(previewVals, r.chart_type)}</div>
                    <div>
                      <span class="badge badge-pass" style="text-transform:uppercase;font-size:10.5px;">${escapeHtml(r.chart_type)}</span>
                      <h3 style="font-size:14px;margin-top:3px;">${escapeHtml(r.title)}</h3>
                    </div>
                  </div>
                  <span class="badge badge-neutral tabular-nums">${r.suitability_score}/100</span>
                </div>
                <p style="font-size:12.5px;color:var(--text-main);margin-bottom:6px;">${escapeHtml(r.reason)}</p>
                <div style="font-size:12px;color:var(--text-secondary);margin-bottom:4px;">
                  <strong>Fields:</strong> ${r.fields_used.map(escapeHtml).join(", ")}
                </div>
                <div style="font-size:12px;color:var(--text-secondary);margin-bottom:4px;">
                  <strong>Insight:</strong> ${escapeHtml(r.insight_revealed)}
                </div>
                ${r.why_better_than_current ? `<div style="font-size:12px;color:var(--accent-primary);margin-bottom:4px;"><strong>Why Better:</strong> ${escapeHtml(r.why_better_than_current)}</div>` : ""}
                <div style="font-size:11.5px;color:var(--warn-fg);">
                  <strong>Avoid:</strong> ${escapeHtml(r.limitations_to_avoid)}
                </div>
              </div>
              <div style="display:flex;justify-content:flex-end;">
                <button class="btn btn-primary btn-sm rec-generate-btn" data-rec-id="${escapeHtml(r.id)}" type="button">Generate Chart</button>
              </div>
            </article>
          `;
        })
        .join("")}
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h3 class="card-title">Generated Chart Comparison Stage</h3>
          <p class="card-subtitle">Click "Generate Chart" on any recommendation above to render and compare charts from your real dataset</p>
        </div>
        <button class="btn btn-sm" id="recClearComparisonBtn" type="button">Clear Stage</button>
      </div>
      <div id="recComparisonStage" class="grid-2">
        <div class="empty-state" style="grid-column:1 / -1;">
          Select <strong>Generate Chart</strong> on one or more recommended visualizations to compare them side by side.
        </div>
      </div>
    </div>
  `;

  function repaintComparison() {
    const stage = document.getElementById("recComparisonStage");
    if (!generatedCharts.length) {
      stage.innerHTML = `<div class="empty-state" style="grid-column:1 / -1;">Select <strong>Generate Chart</strong> on any recommendation above to compare live charts.</div>`;
      return;
    }
    stage.innerHTML = generatedCharts
      .map(
        (rec, idx) => `
        <div style="border:1px solid var(--border);border-radius:12px;padding:14px;background:#FFFFFF;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <div>
              <span class="badge badge-pass" style="text-transform:uppercase;">${escapeHtml(rec.chart_type)}</span>
              <strong style="margin-left:6px;font-size:13.5px;">${escapeHtml(rec.title)}</strong>
            </div>
            <button class="btn btn-sm rec-remove-gen" data-idx="${idx}" type="button">Remove</button>
          </div>
          <div class="chart-stage" id="recStageSlot-${idx}" style="height:280px;"></div>
        </div>
      `
      )
      .join("");

    generatedCharts.forEach((rec, idx) => {
      renderExtendedChart(document.getElementById(`recStageSlot-${idx}`), rec.chart_spec);
    });

    stage.querySelectorAll(".rec-remove-gen").forEach((btn) => {
      btn.addEventListener("click", () => {
        generatedCharts.splice(Number(btn.dataset.idx), 1);
        repaintComparison();
      });
    });
  }

  container.querySelectorAll(".rec-generate-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const rec = recs.find((r) => r.id === btn.dataset.recId);
      if (!rec) return;
      if (!generatedCharts.some((g) => g.id === rec.id)) {
        if (generatedCharts.length >= 4) generatedCharts.shift();
        generatedCharts.push(rec);
      }
      repaintComparison();
      document.getElementById("recComparisonStage")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  });

  document.getElementById("recClearComparisonBtn")?.addEventListener("click", () => {
    generatedCharts.length = 0;
    repaintComparison();
  });

  // Auto-generate top recommendation for immediate visual richness
  if (recs.length > 0) {
    generatedCharts.push(recs[0]);
    repaintComparison();
  }
}
