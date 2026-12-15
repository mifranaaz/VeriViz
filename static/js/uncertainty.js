import { api } from "./api.js";
import { renderUncertaintyChart } from "./charts.js";

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmt(val) {
  if (val == null || Number.isNaN(val)) return "—";
  return Math.abs(val) >= 1000 ? val.toLocaleString(undefined, { maximumFractionDigits: 2 }) : Number(val.toFixed(3)).toString();
}

export function renderUncertaintyPanel(container, uncertainty, dataset, onSolveAndReport = null) {
  if (!container) return;
  if (!uncertainty) {
    container.innerHTML = `<div class="empty-state">Run an analysis to inspect sample size, confidence intervals, and uncertainty warnings.</div>`;
    return;
  }

  const numericCols = (dataset?.columns || [])
    .filter((c) => c.inferred_type === "numeric" || c.numeric_count >= 2)
    .map((c) => c.name);

  const colSwitcher = numericCols.length > 1
    ? `<select class="select" id="uncColSelect" style="max-width:220px;">
         ${numericCols.map((c) => `<option value="${escapeHtml(c)}" ${c === uncertainty.column_name ? "selected" : ""}>${escapeHtml(c)}</option>`).join("")}
       </select>`
    : `<span class="badge badge-neutral">${escapeHtml(uncertainty.column_name)}</span>`;

  const ciLabel = uncertainty.ci_95_lower != null && uncertainty.ci_95_upper != null
    ? `[${fmt(uncertainty.ci_95_lower)}, ${fmt(uncertainty.ci_95_upper)}]`
    : "Withheld";
  const moeLabel = uncertainty.margin_of_error != null ? `±${fmt(uncertainty.margin_of_error)}` : "N/A";

  const warningsHtml = (uncertainty.warnings || []).length
    ? uncertainty.warnings
        .map((w) => `<div class="alert-banner alert-warn" style="margin-bottom:8px;"><div>${escapeHtml(w)}</div></div>`)
        .join("")
    : `<div class="alert-banner alert-success" style="margin-bottom:10px;"><div>No major sample-size, missingness, or distribution assumption warnings triggered.</div></div>`;

  const outliersHtml = (uncertainty.outliers || []).length
    ? `<div class="table-wrap" style="max-height:190px;margin-top:10px;">
        <table>
          <thead><tr><th>Row</th><th>Label</th><th>Value</th><th>Method</th><th>Z-Score</th></tr></thead>
          <tbody>
            ${uncertainty.outliers
              .map(
                (o) => `<tr>
                  <td class="row-num-col">${o.row_number}</td>
                  <td>${escapeHtml(o.label)}</td>
                  <td class="tabular-nums" style="color:var(--high-fg);font-weight:600;">${o.value}</td>
                  <td>${escapeHtml(o.method)}</td>
                  <td class="tabular-nums">${o.z_score != null ? o.z_score : "—"}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`
    : `<div style="font-size:12.5px;color:var(--text-secondary);margin-top:6px;">No statistical outliers flagged by 1.5×IQR or |z| &gt; 2.5.</div>`;

  container.innerHTML = `
    <div class="card" style="margin-bottom:16px;">
      <div class="card-header">
        <div>
          <h2 class="card-title">Statistical Confidence &amp; Uncertainty</h2>
          <p class="card-subtitle">Evaluates sample adequacy, completeness, dispersion, 95% confidence bounds, and outliers</p>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">${colSwitcher}</div>
      </div>

      <div class="sim-metrics-strip">
        <div class="metric-pill-card">
          <div class="metric-pill-label">Sample Size (n / rows)</div>
          <div class="metric-pill-val tabular-nums">${uncertainty.sample_size} / ${uncertainty.total_rows}</div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">Data Completeness</div>
          <div class="metric-pill-val tabular-nums">${uncertainty.completeness_pct}% <span style="font-size:12px;color:var(--text-secondary);">(${uncertainty.missing_count} missing)</span></div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">Std. Dev / Std. Error</div>
          <div class="metric-pill-val tabular-nums">${fmt(uncertainty.std_dev)} / ${fmt(uncertainty.standard_error)}</div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">95% CI (MoE ${moeLabel})</div>
          <div class="metric-pill-val tabular-nums" style="font-size:15px;">${ciLabel}</div>
        </div>
      </div>

      <div class="sim-metrics-strip" style="margin-top:0;">
        <div class="metric-pill-card">
          <div class="metric-pill-label">Mean / Median</div>
          <div class="metric-pill-val tabular-nums" style="font-size:15px;">${fmt(uncertainty.mean)} / ${fmt(uncertainty.median)}</div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">IQR (Q3 − Q1)</div>
          <div class="metric-pill-val tabular-nums" style="font-size:15px;">${fmt(uncertainty.iqr)}</div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">Coeff. of Variation</div>
          <div class="metric-pill-val tabular-nums" style="font-size:15px;">${uncertainty.coefficient_of_variation != null ? `${uncertainty.coefficient_of_variation}%` : "—"}</div>
        </div>
        <div class="metric-pill-card">
          <div class="metric-pill-label">Bootstrap 95% CI</div>
          <div class="metric-pill-val tabular-nums" style="font-size:14px;">${uncertainty.bootstrap_ci_lower != null ? `[${fmt(uncertainty.bootstrap_ci_lower)}, ${fmt(uncertainty.bootstrap_ci_upper)}]` : "Withheld"}</div>
        </div>
      </div>

      ${warningsHtml}

      <div class="grid-2" style="margin-top:14px;">
        <div>
          <div style="font-weight:700;font-size:13px;margin-bottom:8px;">Observations, Mean &amp; 95% Confidence Band</div>
          <div class="chart-stage" style="height:285px;"><canvas id="uncertaintyChartCanvas"></canvas></div>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          <div style="border:1px solid var(--border);border-radius:12px;padding:14px;background:var(--bg-main);">
            <div style="font-weight:700;font-size:13.5px;color:var(--accent-primary);margin-bottom:6px;">What does this mean?</div>
            <p style="font-size:13px;color:var(--text-main);">${escapeHtml(uncertainty.plain_language_meaning)}</p>
          </div>
          ${uncertainty.why_error_occurred ? `
          <div style="border:1px solid var(--border);border-radius:12px;padding:14px;background:#FFFFFF;">
            <div style="font-weight:700;font-size:13px;color:var(--high-fg);margin-bottom:4px;">Why Uncertainty Was Hidden / Error Occurred</div>
            <div style="font-size:12.5px;color:var(--text-main);margin-bottom:8px;">${escapeHtml(uncertainty.why_error_occurred)}</div>
            <div style="font-weight:700;font-size:12.5px;color:var(--accent-primary);margin-bottom:4px;">Recommended Solutions</div>
            <ul style="margin:0 0 8px 16px;padding:0;font-size:12px;color:var(--text-secondary);">
              ${(uncertainty.recommended_solutions || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("")}
            </ul>
            ${onSolveAndReport ? `<button class="btn btn-primary btn-sm" id="uncSolveReportBtn" type="button">Solve &amp; Generate Corrected Report</button>` : ""}
          </div>` : ""}
          <div style="border:1px solid var(--border);border-radius:12px;padding:14px;background:#FFFFFF;">
            <div style="font-weight:700;font-size:13px;margin-bottom:4px;">Method &amp; Limitations</div>
            <div style="font-size:12px;color:var(--text-secondary);margin-bottom:6px;">${escapeHtml(uncertainty.ci_method_note)}</div>
            <div style="font-size:12px;color:var(--text-secondary);">${escapeHtml(uncertainty.limitations)}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-header" style="margin-bottom:6px;">
        <div>
          <h3 class="card-title">Outlier Observations (${(uncertainty.outliers || []).length})</h3>
          <p class="card-subtitle">Flagged by 1.5×IQR fences and/or |z| &gt; 2.5</p>
        </div>
      </div>
      ${outliersHtml}
    </div>
  `;

  renderUncertaintyChart(document.getElementById("uncertaintyChartCanvas"), uncertainty);

  document.getElementById("uncSolveReportBtn")?.addEventListener("click", () => {
    if (onSolveAndReport) onSolveAndReport();
  });

  const selectEl = document.getElementById("uncColSelect");
  if (selectEl && dataset) {
    selectEl.addEventListener("change", async () => {
      try {
        const nextUnc = await api.getUncertainty(dataset.dataset_id, selectEl.value, dataset.suggested_x);
        renderUncertaintyPanel(container, nextUnc, dataset, onSolveAndReport);
      } catch (err) {
        container.insertAdjacentHTML("afterbegin", `<div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`);
      }
    });
  }
}
