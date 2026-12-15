import { renderChart } from "./charts.js";

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function buildCorrectionDiffRows(analysis) {
  const orig = analysis.original_chart;
  const hon = analysis.honest_chart;

  const rows = [
    ["Chart Geometry", `${orig.chart_type.toUpperCase()}${orig.is_3d ? " (3D)" : ""}`, `${hon.chart_type.toUpperCase()} (2D)`],
    ["Y-Axis Baseline", orig.y_min != null ? String(orig.y_min) : orig.begin_at_zero ? "0" : "Auto", hon.y_min != null ? String(hon.y_min) : "Auto (Full Range)"],
    ["Y-Axis Orientation", orig.inverted_axis ? "Inverted (Reversed)" : "Standard (Upward)", "Standard (Upward)"],
    ["Scale Count", orig.dual_axis ? "Dual Independent Axes" : "Single Axis", "Single Axis"],
    ["X-Axis Spacing", "Categorical (Uniform Steps)", hon.x_scale_type === "linear" ? "Proportional Continuous Scale" : "Categorical"],
    ["Rows Plotted", `${analysis.first_row}–${analysis.last_row} (${analysis.shown_rows} of ${analysis.total_rows})`, `1–${analysis.total_rows} (${analysis.total_rows} of ${analysis.total_rows})`],
  ];

  return rows
    .map(([prop, before, after]) => {
      const changed = before !== after;
      return `
        <tr>
          <td style="font-weight:600;">${escapeHtml(prop)}</td>
          <td style="color:${changed ? "var(--high-fg)" : "var(--text-secondary)"};">${escapeHtml(before)}</td>
          <td style="color:${changed ? "var(--accent-primary)" : "var(--text-secondary)"};font-weight:${changed ? "600" : "400"};">${escapeHtml(after)}</td>
        </tr>
      `;
    })
    .join("");
}

export function renderStudio(container, analysis, options = {}) {
  if (!container) return;

  if (!analysis) {
    container.innerHTML = `
      <div class="empty-state">
        <svg width="52" height="52" viewBox="0 0 52 52" fill="none" aria-hidden="true">
          <rect x="6" y="10" width="40" height="32" rx="8" fill="#E6F0EB" stroke="#B8DCD4" stroke-width="1.5"/>
          <line x1="26" y1="10" x2="26" y2="42" stroke="#477F78" stroke-width="2" stroke-dasharray="3 3"/>
        </svg>
        <div style="font-weight:600;color:var(--text-main);margin-bottom:4px;">No analysis selected for Correction Studio</div>
        <div style="font-size:12.5px;">Run an audit in New Analysis to compare the original chart against its honest redraw with the interactive slider.</div>
      </div>
    `;
    return;
  }

  const mode = options.mode || "slider";
  const renderOpts = {
    projectorMode: Boolean(options.projectorMode),
    animated: false,
  };

  const diffTable = `
    <div style="margin-top:18px;">
      <div style="font-weight:700;font-size:13.5px;margin-bottom:8px;">Structural Corrections Summary</div>
      <div class="table-wrap" style="max-height:none;">
        <table>
          <thead>
            <tr>
              <th>Property</th>
              <th>Original Configured</th>
              <th>Honest Redraw</th>
            </tr>
          </thead>
          <tbody>${buildCorrectionDiffRows(analysis)}</tbody>
        </table>
      </div>
    </div>
  `;

  if (mode === "side") {
    container.innerHTML = `
      <div class="grid-2">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <span class="badge badge-high">Before · Original</span>
            <span style="font-size:12px;color:var(--text-secondary);">${escapeHtml(analysis.title)}</span>
          </div>
          <div class="chart-stage" style="height:360px;"><canvas id="studioBeforeCanvas"></canvas></div>
        </div>
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <span class="badge badge-pass">After · Honest Redraw</span>
            <span style="font-size:12px;color:var(--text-secondary);">${analysis.corrections_applied.length} fix(es)</span>
          </div>
          <div class="chart-stage" style="height:360px;"><canvas id="studioAfterCanvas"></canvas></div>
        </div>
      </div>
      ${diffTable}
    `;
    renderChart(document.getElementById("studioBeforeCanvas"), analysis.original_chart, { ...renderOpts, isOriginal: true });
    renderChart(document.getElementById("studioAfterCanvas"), analysis.honest_chart, { ...renderOpts, isOriginal: false });
    return;
  }

  container.innerHTML = `
    <div class="slider-stage" id="studioSliderStage">
      <div class="slider-layer">
        <span class="badge badge-high slider-badge-left">Before · Original</span>
        <canvas id="studioSliderBefore"></canvas>
      </div>
      <div class="slider-layer slider-layer-after" id="studioAfterLayer">
        <span class="badge badge-pass slider-badge-right">After · Honest Redraw</span>
        <canvas id="studioSliderAfter"></canvas>
      </div>
      <div class="slider-divider" id="studioDivider" role="separator" aria-orientation="vertical" aria-valuenow="50">
        <div class="slider-handle" aria-hidden="true">↔</div>
      </div>
    </div>
    <div style="display:flex;align-items:center;gap:12px;margin-top:12px;">
      <span style="font-size:12px;font-weight:600;color:var(--high-fg);">Original</span>
      <input type="range" id="studioRangeInput" min="0" max="100" value="50" style="flex:1;accent-color:var(--accent-primary);" aria-label="Before and after comparison position" />
      <span style="font-size:12px;font-weight:600;color:var(--accent-primary);">Honest Redraw</span>
    </div>
    ${diffTable}
  `;

  renderChart(document.getElementById("studioSliderBefore"), analysis.original_chart, { ...renderOpts, isOriginal: true });
  renderChart(document.getElementById("studioSliderAfter"), analysis.honest_chart, { ...renderOpts, isOriginal: false });

  const stage = document.getElementById("studioSliderStage");
  const afterLayer = document.getElementById("studioAfterLayer");
  const divider = document.getElementById("studioDivider");
  const range = document.getElementById("studioRangeInput");

  const setSplit = (pct) => {
    const clamped = Math.max(0, Math.min(100, pct));
    afterLayer.style.clipPath = `inset(0 0 0 ${clamped}%)`;
    divider.style.left = `${clamped}%`;
    divider.setAttribute("aria-valuenow", String(Math.round(clamped)));
    range.value = String(Math.round(clamped));
  };

  range.addEventListener("input", (e) => setSplit(Number(e.target.value)));

  let dragging = false;
  const updateFromClientX = (clientX) => {
    const rect = stage.getBoundingClientRect();
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setSplit(pct);
  };

  divider.addEventListener("pointerdown", (e) => {
    dragging = true;
    divider.setPointerCapture(e.pointerId);
  });
  stage.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    updateFromClientX(e.clientX);
  });
  window.addEventListener("pointerup", () => {
    dragging = false;
  });
}
