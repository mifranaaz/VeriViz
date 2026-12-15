import { api } from "./api.js";
import { renderChart } from "./charts.js";

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderTruthSimulator(container, analysis, options = {}) {
  if (!container) return;
  if (!analysis) {
    container.innerHTML = `<div class="empty-state">Run an analysis first to open the Truth Simulator.</div>`;
    return;
  }

  const orig = analysis.original_chart;
  const fullChart = analysis.honest_chart;
  const fullLabels = fullChart.labels || orig.labels || [];
  const fullValues = fullChart.values || orig.values || [];
  const totalRows = analysis.total_rows || fullValues.length || 1;
  const initFirst = analysis.first_row || 1;
  const initLast = analysis.last_row || totalRows;

  const vals = orig.values || [];
  const dataMin = vals.length ? Math.min(...vals) : 0;
  const dataMax = vals.length ? Math.max(...vals) : 100;
  const initYMin = orig.y_min != null ? orig.y_min : (orig.begin_at_zero && dataMin >= 0 ? 0 : dataMin);
  const initYMax = orig.y_max != null ? orig.y_max : dataMax;

  container.innerHTML = `
    <div class="alert-banner alert-warn" style="margin-bottom:14px;">
      <div>
        <strong>Presentation-Only Simulation:</strong> Adjusting Y-axis starting point, scale intervals, chart proportions, or data ranges changes the visual impression only. The underlying dataset numbers remain 100% unchanged.
      </div>
      <button class="btn btn-sm" id="simResetBtn" type="button">Reset to Original</button>
    </div>

    <div class="card" style="margin-bottom:16px;background:var(--bg-main);">
      <div class="sim-controls-grid" style="grid-template-columns:repeat(4,minmax(0,1fr));">
        <div class="field">
          <label for="simYMin">Y-Axis Starting Point (<span id="simYMinVal" class="tabular-nums">${initYMin}</span>)</label>
          <input class="input tabular-nums" id="simYMin" type="number" step="any" value="${initYMin}" />
        </div>
        <div class="field">
          <label for="simYMax">Y-Axis Max (<span id="simYMaxVal" class="tabular-nums">${initYMax}</span>)</label>
          <input class="input tabular-nums" id="simYMax" type="number" step="any" value="${initYMax}" />
        </div>
        <div class="field">
          <label for="simStepSize">Scale Interval (Step Size)</label>
          <input class="input tabular-nums" id="simStepSize" type="number" step="any" min="0.01" placeholder="Auto" />
        </div>
        <div class="field">
          <label for="simAspectRatio">Chart Proportions (<span id="simAspectVal">1.80:1</span>)</label>
          <input type="range" id="simAspectRatio" min="0.85" max="2.8" step="0.05" value="1.8" style="accent-color:var(--accent-primary);" />
        </div>
        <div class="field">
          <label for="simFirstRow">Data Range: First Row (1–${totalRows})</label>
          <input class="input tabular-nums" id="simFirstRow" type="number" min="1" max="${totalRows}" value="${initFirst}" />
        </div>
        <div class="field">
          <label for="simLastRow">Data Range: Last Row (1–${totalRows})</label>
          <input class="input tabular-nums" id="simLastRow" type="number" min="1" max="${totalRows}" value="${initLast}" />
        </div>
        <div class="field">
          <label for="simHeadroom">Scale Headroom (<span id="simHeadroomVal">0%</span>)</label>
          <input type="range" id="simHeadroom" min="0" max="120" step="5" value="0" style="accent-color:var(--accent-primary);" />
        </div>
        <div class="field">
          <label for="simBaselineMode">Bar / Line Baseline</label>
          <select class="select" id="simBaselineMode">
            <option value="custom">Custom Y-Min</option>
            <option value="zero">Zero Baseline (0)</option>
            <option value="data_min">Data Minimum (${dataMin})</option>
          </select>
        </div>
      </div>

      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;">
        <label class="toggle-chip" style="background:#FFFFFF;">
          <input type="checkbox" id="simInverted" ${orig.inverted_axis ? "checked" : ""} /> Invert Y-Axis
        </label>
        <div id="simChangesBadges" style="display:flex;gap:6px;flex-wrap:wrap;"></div>
      </div>
    </div>

    <div class="sim-metrics-strip">
      <div class="metric-pill-card">
        <div class="metric-pill-label">Original Visual Ratio</div>
        <div class="metric-pill-val tabular-nums" id="simOrigRatio">—</div>
      </div>
      <div class="metric-pill-card">
        <div class="metric-pill-label">Simulated Visual Ratio</div>
        <div class="metric-pill-val tabular-nums" id="simNewRatio" style="color:var(--accent-primary);">—</div>
      </div>
      <div class="metric-pill-card">
        <div class="metric-pill-label">Simulated Lie Factor</div>
        <div class="metric-pill-val tabular-nums" id="simLieFactor">—</div>
      </div>
      <div class="metric-pill-card">
        <div class="metric-pill-label">Window vs Full Slope</div>
        <div class="metric-pill-val tabular-nums" id="simSlopeDelta" style="font-size:15px;">—</div>
      </div>
    </div>

    <div class="alert-banner alert-success" id="simImpactText" style="margin-bottom:16px;">
      Adjust controls above to inspect visual impact.
    </div>

    <div class="grid-2" style="margin-bottom:16px;">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <span class="badge badge-neutral">Original Visualization</span>
          <span style="font-size:12px;color:var(--text-secondary);">Rows ${initFirst}–${initLast} · Y: ${initYMin}–${initYMax}</span>
        </div>
        <div class="chart-stage"><canvas id="simOrigCanvas"></canvas></div>
      </div>
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <span class="badge badge-pass">Modified Visualization</span>
          <span style="font-size:12px;color:var(--text-secondary);" id="simModifiedMeta">Live preview</span>
        </div>
        <div class="chart-stage" id="simModStage"><canvas id="simModCanvas"></canvas></div>
      </div>
    </div>

    <div class="card">
      <div class="card-header" style="margin-bottom:10px;">
        <div>
          <h3 class="card-title">Full Underlying Dataset (Unchanged)</h3>
          <p class="card-subtitle">Highlighted rows are currently visible in your Data Range selection</p>
        </div>
      </div>
      <div class="table-wrap" style="max-height:210px;">
        <table>
          <thead><tr><th>#</th><th>${escapeHtml(analysis.settings.x_column)}</th><th>${escapeHtml(analysis.settings.y_column)}</th><th>In Range</th></tr></thead>
          <tbody id="simDataRowsBody"></tbody>
        </table>
      </div>
    </div>
  `;

  renderChart(document.getElementById("simOrigCanvas"), orig, {
    isOriginal: true,
    projectorMode: options.projectorMode,
    animated: false,
  });

  const yMinInput = document.getElementById("simYMin");
  const yMaxInput = document.getElementById("simYMax");
  const stepInput = document.getElementById("simStepSize");
  const headroomInput = document.getElementById("simHeadroom");
  const baselineSelect = document.getElementById("simBaselineMode");
  const aspectInput = document.getElementById("simAspectRatio");
  const firstRowInput = document.getElementById("simFirstRow");
  const lastRowInput = document.getElementById("simLastRow");
  const invertedInput = document.getElementById("simInverted");
  const modStage = document.getElementById("simModStage");

  let simTimer = null;

  function renderDataRowsTable(firstR, lastR) {
    const tbody = document.getElementById("simDataRowsBody");
    if (!tbody) return;
    tbody.innerHTML = fullLabels
      .slice(0, 100)
      .map((lbl, idx) => {
        const rowNum = idx + 1;
        const inRange = rowNum >= firstR && rowNum <= lastR;
        return `<tr style="${inRange ? "" : "opacity:0.45;"}">
          <td class="row-num-col">${rowNum}</td>
          <td>${escapeHtml(lbl)}</td>
          <td class="tabular-nums">${fullValues[idx]}</td>
          <td>${inRange ? '<span class="badge badge-pass">Shown</span>' : '<span class="badge badge-neutral">Excluded</span>'}</td>
        </tr>`;
      })
      .join("");
  }

  async function runSim() {
    const simYMin = Number(yMinInput.value);
    const padPct = Number(headroomInput.value || 0);
    const firstR = Math.max(1, Math.min(totalRows, Number.parseInt(firstRowInput.value, 10) || 1));
    const lastR = Math.max(firstR, Math.min(totalRows, Number.parseInt(lastRowInput.value, 10) || totalRows));

    const slicedLabels = fullLabels.slice(firstR - 1, lastR);
    const slicedValues = fullValues.slice(firstR - 1, lastR);
    const sliceMax = slicedValues.length ? Math.max(...slicedValues) : dataMax;

    const baseMax = Number(yMaxInput.value);
    const spanBase = Math.max(1, sliceMax - simYMin);
    const effectiveMax = padPct > 0 ? Math.max(baseMax, sliceMax + (spanBase * padPct) / 100) : Math.max(baseMax, sliceMax);

    document.getElementById("simYMinVal").textContent = String(simYMin);
    document.getElementById("simYMaxVal").textContent = effectiveMax.toFixed(1).replace(/\.0$/, "");
    document.getElementById("simHeadroomVal").textContent = `${padPct}%`;

    const aspect = Number(aspectInput.value || 1.8);
    document.getElementById("simAspectVal").textContent = `${aspect.toFixed(2)}:1`;
    const newHeight = Math.round(Math.max(210, Math.min(430, 520 / aspect)));
    modStage.style.height = `${newHeight}px`;

    renderDataRowsTable(firstR, lastR);

    const stepRaw = stepInput.value.trim();
    const stepSize = stepRaw === "" ? null : Number(stepRaw);
    if (Number.isNaN(simYMin) || Number.isNaN(effectiveMax) || simYMin >= effectiveMax) {
      document.getElementById("simImpactText").className = "alert-banner alert-error";
      document.getElementById("simImpactText").textContent = "Simulated Y-axis Min must be strictly less than Y-axis Max.";
      return;
    }

    const localSimPayload = {
      ...orig,
      labels: slicedLabels,
      values: slicedValues,
      y_min: simYMin,
      y_max: effectiveMax,
      begin_at_zero: simYMin <= 0,
      inverted_axis: invertedInput.checked,
      is_3d: false,
    };

    renderChart(document.getElementById("simModCanvas"), localSimPayload, {
      isOriginal: false,
      stepSize: stepSize && stepSize > 0 ? stepSize : undefined,
      projectorMode: options.projectorMode,
      animated: false,
    });
    document.getElementById("simModifiedMeta").textContent = `Rows ${firstR}–${lastR} · Y: ${simYMin}–${effectiveMax.toFixed(1).replace(/\.0$/, "")} · ${aspect.toFixed(2)}:1`;

    clearTimeout(simTimer);
    simTimer = setTimeout(async () => {
      try {
        const res = await api.simulateChart({
          dataset_id: analysis.dataset_id,
          settings: analysis.settings,
          sim_y_min: simYMin,
          sim_y_max: effectiveMax,
          sim_step_size: stepSize && stepSize > 0 ? stepSize : null,
          sim_baseline_zero: baselineSelect.value === "zero",
          sim_aspect_ratio: aspect,
          sim_inverted: invertedInput.checked,
          sim_first_row: firstR,
          sim_last_row: lastR,
        });
        document.getElementById("simOrigRatio").textContent = res.original_visual_ratio != null ? `${res.original_visual_ratio}x` : "N/A";
        document.getElementById("simNewRatio").textContent = res.simulated_visual_ratio != null ? `${res.simulated_visual_ratio}x` : "N/A";
        document.getElementById("simLieFactor").textContent = res.simulated_lie_factor != null ? `${res.simulated_lie_factor.toFixed(2)}x` : "N/A";
        document.getElementById("simSlopeDelta").textContent =
          res.simulated_slope != null && res.full_dataset_slope != null
            ? `${res.simulated_slope} vs ${res.full_dataset_slope}`
            : `${res.original_span} → ${res.simulated_span}`;
        document.getElementById("simImpactText").className = "alert-banner alert-success";
        document.getElementById("simImpactText").textContent = res.visual_impact_summary;
        document.getElementById("simChangesBadges").innerHTML = res.changes_from_original
          .map((c) => `<span class="badge badge-neutral">${escapeHtml(c)}</span>`)
          .join("");
      } catch (err) {
        document.getElementById("simImpactText").className = "alert-banner alert-error";
        document.getElementById("simImpactText").textContent = err.message;
      }
    }, 120);
  }

  baselineSelect.addEventListener("change", () => {
    if (baselineSelect.value === "zero") yMinInput.value = "0";
    else if (baselineSelect.value === "data_min") yMinInput.value = String(dataMin);
    runSim();
  });

  [yMinInput, yMaxInput, stepInput, headroomInput, aspectInput, firstRowInput, lastRowInput, invertedInput].forEach((el) => {
    el.addEventListener("input", runSim);
    el.addEventListener("change", runSim);
  });

  document.getElementById("simResetBtn").addEventListener("click", () => {
    yMinInput.value = String(initYMin);
    yMaxInput.value = String(initYMax);
    stepInput.value = "";
    headroomInput.value = "0";
    baselineSelect.value = "custom";
    aspectInput.value = "1.8";
    firstRowInput.value = String(initFirst);
    lastRowInput.value = String(initLast);
    invertedInput.checked = Boolean(orig.inverted_axis);
    runSim();
  });

  runSim();
}
