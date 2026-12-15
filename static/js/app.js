import { renderAccessibilityPanel } from "./accessibility.js";
import { api } from "./api.js";
import { renderChart, renderMiniSparklineSvg } from "./charts.js";
import { initOcrWorkspace } from "./ocr.js";
import { renderRecommendationsPanel } from "./recommendations.js";
import { renderDataRepairPage } from "./repair.js";
import {
  downloadAnalysisHtml,
  downloadAnalysisJson,
  downloadAnalysisPdf,
  renderReportPreview,
} from "./report.js";
import { renderTruthSimulator } from "./simulator.js";
import { renderStudio } from "./studio.js";
import { renderUncertaintyPanel } from "./uncertainty.js";

const VIEW_META = {
  overview: { title: "Editorial Overview", crumb: "Overview" },
  workspace: { title: "Analysis Workspace", crumb: "New Analysis" },
  repair: { title: "Data Repair Results", crumb: "Data Repair" },
  history: { title: "Analysis History", crumb: "Analysis History" },
  studio: { title: "Correction Studio", crumb: "Correction Studio" },
  reports: { title: "Integrity Reports", crumb: "Reports" },
  settings: { title: "Workspace Settings", crumb: "Settings" },
};

const state = {
  currentView: "overview",
  currentResultsTab: "overview",
  dataset: null,
  repairResult: null,
  imageAnalysis: null,
  analysis: null,
  selectedFindingId: null,
  samples: [],
  history: [],
  aiStatus: null,
  projectorMode: false,
  chartAnim: true,
  studioMode: "slider",
  renderedTabs: new Set(),
};

const $ = (id) => document.getElementById(id);

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showAlert(message, type = "error") {
  const banner = $("globalAlert");
  const text = $("globalAlertText");
  banner.className = `alert-banner ${type === "error" ? "alert-error" : type === "warn" ? "alert-warn" : "alert-success"}`;
  text.textContent = message;
  banner.classList.remove("hidden");
}

function hideAlert() {
  $("globalAlert").classList.add("hidden");
}

function setTimelineStep(activeStep) {
  const order = ["upload", "recognition", "validation", "findings", "correction"];
  const idx = order.indexOf(activeStep);
  document.querySelectorAll(".timeline-step").forEach((el) => {
    const stepIdx = order.indexOf(el.dataset.step);
    el.classList.remove("active", "done");
    if (stepIdx < idx) el.classList.add("done");
    else if (stepIdx === idx) el.classList.add("active");
  });
}

function switchView(viewName) {
  if (!VIEW_META[viewName]) return;
  state.currentView = viewName;

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `view-${viewName}`);
  });

  $("pageTitle").textContent = VIEW_META[viewName].title;
  $("breadcrumbCurrent").textContent = VIEW_META[viewName].crumb;
  $("sidebar").classList.remove("open");

  if (viewName === "studio") {
    renderStudio($("studioBody"), state.analysis, {
      mode: state.studioMode,
      projectorMode: state.projectorMode,
      animated: state.chartAnim,
    });
  } else if (viewName === "reports") {
    renderReportPreview($("reportPreviewContainer"), state.analysis);
  } else if (viewName === "repair") {
    renderRepairView();
  }
}

function applyRepairedDatasetResult(repairResult) {
  state.repairResult = repairResult;
  state.analysis = null;
  state.renderedTabs.clear();
  if (repairResult?.cleaned_dataset_preview) {
    applyDataset(repairResult.cleaned_dataset_preview);
  }
  switchView("repair");
  showAlert(
    `${repairResult.status_message} Cleaned CSV is active in your workbench — no second upload required.`,
    "success"
  );
}

function renderRepairView() {
  renderDataRepairPage($("repairResultsContainer"), state.repairResult, {
    activeDataset: state.dataset,
    onUploadFile: handleRepairCsvUpload,
    onRepairActive: handleRepairCurrentDataset,
    onRepairSample: handleRepairSampleDataset,
    onAnalyzeCleaned: async (repairResult) => {
      if (repairResult?.cleaned_dataset_preview) {
        applyDataset(repairResult.cleaned_dataset_preview);
      }
      switchView("workspace");
      await executeAnalysis();
    },
  });
}

async function handleRepairCsvUpload(file) {
  if (!file) return;
  try {
    hideAlert();
    const res = await api.repairCsv(file);
    applyRepairedDatasetResult(res);
  } catch (err) {
    showAlert(err.message);
  }
}

async function handleRepairCurrentDataset() {
  if (!state.dataset?.dataset_id) {
    $("overviewRepairFileInput")?.click();
    return;
  }
  try {
    hideAlert();
    const res = await api.repairDataset(state.dataset.dataset_id);
    applyRepairedDatasetResult(res);
  } catch (err) {
    showAlert(err.message);
  }
}

async function handleRepairSampleDataset(sampleId) {
  try {
    hideAlert();
    const res = await api.repairSample(sampleId);
    applyRepairedDatasetResult(res);
  } catch (err) {
    showAlert(err.message);
  }
}

function switchResultsTab(tabName) {
  state.currentResultsTab = tabName;
  document.querySelectorAll("[data-results-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.resultsTab === tabName);
  });
  document.querySelectorAll(".results-tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `results-tab-${tabName}`);
  });

  if (!state.analysis) return;

  // Render on demand and keep charts responsive
  if (tabName === "explainability") {
    drawExplainabilityChart(state.analysis);
  } else if (tabName === "simulator" && !state.renderedTabs.has("simulator")) {
    state.renderedTabs.add("simulator");
    renderTruthSimulator($("truthSimulatorContainer"), state.analysis, {
      projectorMode: state.projectorMode,
    });
  } else if (tabName === "recommendations" && !state.renderedTabs.has("recommendations")) {
    state.renderedTabs.add("recommendations");
    renderRecommendationsPanel($("recommendationsContainer"), state.analysis.recommendations);
  } else if (tabName === "uncertainty" && !state.renderedTabs.has("uncertainty")) {
    state.renderedTabs.add("uncertainty");
    renderUncertaintyPanel($("uncertaintyContainer"), state.analysis.uncertainty, state.dataset, handleSolveAndReport);
  } else if (tabName === "accessibility" && !state.renderedTabs.has("accessibility")) {
    state.renderedTabs.add("accessibility");
    renderAccessibilityPanel($("accessibilityContainer"), state.analysis);
  }
}

function switchIntakeTab(tabName) {
  document.querySelectorAll("[data-intake-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.intakeTab === tabName);
  });
  $("intake-csv-panel").classList.toggle("hidden", tabName !== "csv");
  $("intake-ocr-panel").classList.toggle("hidden", tabName !== "ocr");
}

function renderCsvPreview(dataset) {
  const sheetSuffix = dataset.sheet_name ? ` · Sheet '${dataset.sheet_name}'` : "";
  $("activeDatasetMeta").textContent = `${dataset.filename}${sheetSuffix} · ${dataset.row_count} rows · ${dataset.headers.length} columns (${dataset.source.toUpperCase()})`;

  const warningsEl = $("datasetWarnings");
  if (dataset.warnings && dataset.warnings.length > 0) {
    warningsEl.innerHTML = `<div><strong>Data notices:</strong> ${dataset.warnings.map(escapeHtml).join(" · ")}</div>`;
    warningsEl.classList.remove("hidden");
  } else {
    warningsEl.classList.add("hidden");
  }

  const profileMap = Object.fromEntries(dataset.columns.map((c) => [c.name, c]));
  const thCells = dataset.headers
    .map((h) => {
      const p = profileMap[h];
      const badge = p ? `<span class="badge badge-neutral" style="margin-left:5px;font-size:10px;">${escapeHtml(p.inferred_type)}</span>` : "";
      return `<th>${escapeHtml(h)}${badge}</th>`;
    })
    .join("");

  const bodyRows = dataset.preview_rows
    .map((row, idx) => {
      const tds = row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("");
      return `<tr><td class="row-num-col">${idx + 1}</td>${tds}</tr>`;
    })
    .join("");

  const truncatedNote =
    dataset.row_count > dataset.preview_rows.length
      ? `<div style="padding:8px 12px;font-size:12px;color:var(--text-secondary);background:var(--bg-main);border-top:1px solid var(--border);">Showing first ${dataset.preview_rows.length} of ${dataset.row_count} rows (all ${dataset.row_count} rows are included in Python checks).</div>`
      : "";

  $("csvPreviewWrap").innerHTML = `
    <table>
      <thead><tr><th class="row-num-col">#</th>${thCells}</tr></thead>
      <tbody>${bodyRows}</tbody>
    </table>
    ${truncatedNote}
  `;
}

function renderChartOnlyPanel(imgRes) {
  const panel = $("chartOnlyPanel");
  if (!imgRes) {
    panel.classList.add("hidden");
    return;
  }
  panel.classList.remove("hidden");

  const swatches = (imgRes.dominant_colors || [])
    .map(
      (c) => `
      <div class="swatch-card">
        <div class="swatch-chip" style="background:${escapeHtml(c.hex_color)};"></div>
        <div>
          <div style="font-weight:600;font-size:12px;">${escapeHtml(c.hex_color)} (${c.pixel_share_pct}%)</div>
          <div style="font-size:11.5px;color:var(--text-secondary);">Contrast vs ${escapeHtml(imgRes.background_hex)}: <strong>${c.contrast_vs_bg}:1</strong> ${c.passes_graphic_3_1 ? "✓" : "⚠"}</div>
        </div>
      </div>`
    )
    .join("");

  const findingsHtml = (imgRes.image_findings || []).length
    ? imgRes.image_findings
        .map(
          (f) => `
          <div class="finding-card" style="cursor:default;margin-bottom:8px;">
            <div class="finding-head">
              <strong style="font-size:13.5px;">${escapeHtml(f.name)}</strong>
              <span class="badge ${f.severity_label === "High" ? "badge-high" : "badge-warning"}">${escapeHtml(f.severity_label)}</span>
            </div>
            <p class="finding-impact">${escapeHtml(f.impact)}</p>
            <div class="finding-evidence-preview">${escapeHtml(f.evidence_text)}</div>
          </div>`
        )
        .join("")
    : `<div class="alert-banner alert-success" style="margin-bottom:8px;"><div>No image-level contrast, resolution, or aspect ratio issues detected.</div></div>`;

  panel.innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Chart-Only Visual &amp; Accessibility Inspection: ${escapeHtml(imgRes.filename)}</h2>
          <p class="card-subtitle">${imgRes.width}×${imgRes.height} px · Aspect ${imgRes.aspect_ratio}:1 · Background ${escapeHtml(imgRes.background_hex)} · WCAG Preview ${imgRes.accessibility_preview?.accessibility_score ?? "—"}/100</p>
        </div>
        <button class="btn btn-sm" id="closeChartOnlyBtn" type="button">Dismiss</button>
      </div>
      <div class="grid-2">
        <div>
          <img src="${imgRes.image_data_url}" alt="Analyzed chart" class="ocr-preview-img" style="max-height:240px;" />
          <div class="swatch-grid">${swatches}</div>
        </div>
        <div>
          ${findingsHtml}
          <div style="border:1px solid var(--border);border-radius:10px;padding:10px 12px;background:var(--bg-main);font-size:12px;margin-bottom:8px;">
            <strong style="color:var(--accent-primary);display:block;margin-bottom:4px;">Checks Completed From Image Alone</strong>
            <ul style="margin:0 0 0 16px;padding:0;">${imgRes.checks_run_from_image.map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>
          </div>
          <div style="border:1px solid var(--warn-border);border-radius:10px;padding:10px 12px;background:var(--warn-bg);font-size:12px;">
            <strong style="color:var(--warn-fg);display:block;margin-bottom:4px;">Checks Requiring Underlying Dataset (Upload CSV/Excel or Commit OCR Table)</strong>
            <ul style="margin:0 0 0 16px;padding:0;">${imgRes.checks_requiring_dataset.map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>
          </div>
        </div>
      </div>
    </div>
  `;

  document.getElementById("closeChartOnlyBtn")?.addEventListener("click", () => {
    panel.classList.add("hidden");
  });
}

function populateColumnSelectors(dataset, presetSettings = null, presetClaim = null) {
  const headers = dataset.headers;
  const xSelect = $("cfgXCol");
  const ySelect = $("cfgYCol");
  const y2Select = $("cfgY2Col");
  const pctSelect = $("cfgPctCol");

  xSelect.innerHTML = headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`).join("");
  ySelect.innerHTML = headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`).join("");
  y2Select.innerHTML = `<option value="">None</option>` + headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`).join("");
  pctSelect.innerHTML = `<option value="">None</option>` + headers.map((h) => `<option value="${escapeHtml(h)}">${escapeHtml(h)}</option>`).join("");

  xSelect.value = presetSettings?.x_column || dataset.suggested_x || headers[0];
  ySelect.value = presetSettings?.y_column || dataset.suggested_y || headers[Math.min(1, headers.length - 1)];
  y2Select.value = presetSettings?.y2_column || "";
  pctSelect.value = presetSettings?.declared_pct_column || dataset.suggested_pct || "";

  $("cfgChartType").value = presetSettings?.chart_type || "bar";
  $("cfgYMin").value = presetSettings?.y_min ?? "";
  $("cfgYMax").value = presetSettings?.y_max ?? "";
  $("cfgInverted").checked = Boolean(presetSettings?.inverted_axis);
  $("cfgDual").checked = Boolean(presetSettings?.dual_axis);
  $("cfg3D").checked = Boolean(presetSettings?.is_3d);

  const selectedYProfile = dataset.columns.find((c) => c.name === ySelect.value);
  const autoPct = Boolean(
    presetSettings?.values_are_percentages ??
      (selectedYProfile &&
        (selectedYProfile.has_percent_suffix || /%|percent|pct|share/i.test(selectedYProfile.name)))
  );
  $("cfgPctMode").checked = autoPct;

  $("cfgFirstRow").value = presetSettings?.first_row ?? 1;
  $("cfgFirstRow").max = dataset.row_count;
  $("cfgLastRow").value = presetSettings?.last_row ?? dataset.row_count;
  $("cfgLastRow").max = dataset.row_count;
  $("cfgTitle").value = "";

  updateClaimItemOptions(dataset, xSelect.value, presetClaim);
  $("runAnalysisBtn").disabled = false;
}

function updateClaimItemOptions(dataset, xColName, presetClaim = null) {
  const idx = dataset.headers.indexOf(xColName);
  const items = idx >= 0 ? dataset.preview_rows.map((r) => r[idx]).filter((v) => v !== "") : [];
  const uniqueItems = [...new Set(items)];
  const opts = uniqueItems.map((val) => `<option value="${escapeHtml(val)}"></option>`).join("");
  $("claimItemsDatalist").innerHTML = opts;
  if (uniqueItems.length > 1) {
    $("claimItemA").value = presetClaim?.item_a || uniqueItems[0];
    $("claimItemB").value = presetClaim?.item_b || uniqueItems[uniqueItems.length - 1];
  } else {
    $("claimItemA").value = presetClaim?.item_a || "";
    $("claimItemB").value = presetClaim?.item_b || "";
  }
  if (presetClaim) {
    $("claimDirection").value = presetClaim.direction || "";
    $("claimMagnitude").value = presetClaim.magnitude_value ?? "";
    $("claimUnit").value = presetClaim.magnitude_unit || "percent";
    $("claimCausation").checked = Boolean(presetClaim.claims_causation);
    $("claimDetails").open = true;
  } else {
    $("claimDirection").value = "";
    $("claimMagnitude").value = "";
    $("claimUnit").value = "percent";
    $("claimCausation").checked = false;
  }
  if ($("cfgClaimText")) $("cfgClaimText").value = "";
}

function applyDataset(dataset, presetSettings = null, presetClaim = null) {
  hideAlert();
  state.dataset = dataset;
  renderCsvPreview(dataset);
  populateColumnSelectors(dataset, presetSettings, presetClaim);
  setTimelineStep("validation");
}

function buildAnalyzePayload() {
  const yMinRaw = $("cfgYMin").value.trim();
  const yMaxRaw = $("cfgYMax").value.trim();
  const firstRow = Number.parseInt($("cfgFirstRow").value, 10) || 1;
  const lastRow = Number.parseInt($("cfgLastRow").value, 10) || state.dataset.row_count;

  const settings = {
    chart_type: $("cfgChartType").value,
    x_column: $("cfgXCol").value,
    y_column: $("cfgYCol").value,
    y2_column: $("cfgY2Col").value || null,
    declared_pct_column: $("cfgPctCol").value || null,
    values_are_percentages: $("cfgPctMode").checked,
    y_min: yMinRaw === "" ? null : Number(yMinRaw),
    y_max: yMaxRaw === "" ? null : Number(yMaxRaw),
    inverted_axis: $("cfgInverted").checked,
    dual_axis: $("cfgDual").checked,
    is_3d: $("cfg3D").checked,
    first_row: firstRow,
    last_row: lastRow,
  };

  let claim = null;
  const dir = $("claimDirection").value;
  if (dir) {
    const magRaw = $("claimMagnitude").value.trim();
    claim = {
      item_a: $("claimItemA").value,
      item_b: $("claimItemB").value,
      direction: dir,
      magnitude_value: magRaw === "" ? null : Number(magRaw),
      magnitude_unit: $("claimUnit").value,
      claims_causation: $("claimCausation").checked,
    };
  }

  const claimTextRaw = ($("cfgClaimText")?.value || "").trim();

  return {
    dataset_id: state.dataset.dataset_id,
    image_id: state.imageAnalysis?.image_id || null,
    settings,
    claim,
    claim_text: claimTextRaw || null,
    title: $("cfgTitle").value.trim() || null,
  };
}

function renderScoreRing(score, status) {
  const circumference = 175.93;
  const clamped = Math.max(0, Math.min(100, score));
  const offset = circumference - (clamped / 100) * circumference;
  const circle = $("scoreRingCircle");
  circle.style.strokeDashoffset = String(offset);
  circle.style.stroke =
    status === "verified" ? "#477F78" : status === "warnings" ? "#A86D20" : "#B84A39";
  $("scoreRingText").textContent = String(clamped);
}

function renderFindingsList(analysis) {
  const list = $("findingsList");
  const findings = analysis.findings || [];
  $("findingsCountBadge").textContent =
    findings.length === 0 ? "0 issues" : `${findings.length} finding${findings.length === 1 ? "" : "s"}`;

  if (findings.length === 0) {
    list.innerHTML = `
      <div class="alert-banner alert-success" style="margin-bottom:0;">
        <div>
          <strong>No issues found by these checks</strong>
          <div style="font-size:12.5px;margin-top:4px;">
            All applicable checks completed on ${analysis.shown_rows} of ${analysis.total_rows} rows without triggering truncation, scaling, pie total, interval, window, or claim violations.
          </div>
        </div>
        <span class="badge badge-pass">Verified</span>
      </div>
    `;
    return;
  }

  list.innerHTML = findings
    .map((f) => {
      const selected = state.selectedFindingId === f.id ? "selected" : "";
      const sevLabel = f.severity_label || (f.severity === "HIGH" ? "High" : f.severity === "WARNING" ? "Medium" : "Low");
      const sevClass = sevLabel === "High" ? "badge-high" : sevLabel === "Medium" ? "badge-warning" : "badge-neutral";
      const confText = f.confidence_level ? `${f.confidence_level} (${Math.round((f.confidence_score || 0.9) * 100)}%)` : "High";
      const why = f.why_flagged;

      const whyHtml = why
        ? `
          <details class="why-flagged-details" ${selected ? "open" : ""}>
            <summary>Why was this flagged?</summary>
            <div class="why-flagged-grid">
              <div class="why-item">
                <div class="drawer-label">What Was Detected</div>
                <div>${escapeHtml(why.what_detected)}</div>
              </div>
              <div class="why-item">
                <div class="drawer-label">Evidence From Data / Chart</div>
                <div>${escapeHtml(why.evidence_from_data)}</div>
              </div>
              <div class="why-item">
                <div class="drawer-label">Mathematical Explanation</div>
                <div class="tabular-nums">${escapeHtml(why.mathematical_explanation)}</div>
              </div>
              <div class="why-item">
                <div class="drawer-label">Why It May Mislead Readers</div>
                <div>${escapeHtml(why.why_misleading)}</div>
              </div>
            </div>
            <div style="margin-top:8px;font-size:12.5px;color:var(--accent-primary);">
              <strong>How to fix it:</strong> ${escapeHtml(why.how_to_fix)}
            </div>
          </details>`
        : "";

      return `
        <article class="finding-card ${selected}" data-finding-id="${escapeHtml(f.id)}">
          <div class="finding-head">
            <h3 class="finding-title">Check ${f.check_number}: ${escapeHtml(f.name)}</h3>
            <div style="display:flex;gap:6px;align-items:center;">
              <span class="badge badge-neutral" title="Detection confidence">Confidence: ${escapeHtml(confText)}</span>
              <span class="badge ${sevClass}">${escapeHtml(sevLabel)}</span>
            </div>
          </div>
          <p class="finding-impact">${escapeHtml(f.impact)}</p>
          <div class="finding-evidence-preview">${escapeHtml(f.evidence_text)}</div>
          ${whyHtml}
          <div class="finding-drawer">
            <div class="drawer-block">
              <div class="drawer-label">Recommended Correction</div>
              <div>${escapeHtml(f.suggested_fix)}</div>
            </div>
            <div class="drawer-block">
              <div class="drawer-label">Limitations &amp; Caveats</div>
              <div style="color:var(--text-secondary);">${escapeHtml(f.limits)}</div>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  list.querySelectorAll(".finding-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest("summary") || e.target.closest(".why-flagged-details")) return;
      const id = card.dataset.findingId;
      state.selectedFindingId = state.selectedFindingId === id ? null : id;
      renderFindingsList(analysis);
      drawAnalysisCharts(analysis);
      drawExplainabilityChart(analysis);
    });
  });
}

function renderExplainability(analysis) {
  const panel = $("explainabilityPanel");
  const passed = analysis.passed_checks || [];
  const advisories = analysis.advisory_notes || [];
  const limits = analysis.check_limits || [];

  const advisoryHtml = advisories.length
    ? `<div class="alert-banner alert-warn" style="margin-bottom:12px;">
        <div><strong>Advisories:</strong> ${advisories.map(escapeHtml).join(" · ")}</div>
       </div>`
    : "";

  const passedHtml = passed.length
    ? `<div style="margin-bottom:14px;">
        <div class="drawer-label">Checks Passed</div>
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;">
          ${passed.map((p) => `<span class="badge badge-pass">${escapeHtml(p)}</span>`).join("")}
        </div>
      </div>`
    : "";

  const limitsHtml = limits.length
    ? `<div style="display:flex;flex-direction:column;gap:8px;">
        <div class="drawer-label">Scope &amp; Known Limits of Each Check</div>
        ${limits
          .map(
            (lim) => `
          <div style="border:1px solid var(--border);border-radius:10px;padding:9px 11px;background:#FFFFFF;">
            <div style="font-weight:600;font-size:12.5px;">Check ${lim.check_number}: ${escapeHtml(lim.name)}</div>
            <div style="font-size:12px;color:var(--text-secondary);margin-top:2px;">${escapeHtml(lim.limits)}</div>
          </div>`
          )
          .join("")}
      </div>`
    : "";

  panel.innerHTML = advisoryHtml + passedHtml + limitsHtml;
}

function drawExplainabilityChart(analysis) {
  const canvas = $("explainOriginalCanvas");
  if (!canvas) return;
  const selectedFinding = (analysis.findings || []).find((f) => f.id === state.selectedFindingId);
  const highlight = selectedFinding ? selectedFinding.highlight : { kind: "none" };
  renderChart(canvas, analysis.original_chart, {
    isOriginal: true,
    highlight,
    projectorMode: state.projectorMode,
    animated: false,
  });
  const badge = $("explainHighlightBadge");
  if (selectedFinding && highlight && highlight.kind !== "none") {
    badge.textContent = highlight.note || selectedFinding.name;
    badge.className = "badge badge-high";
  } else {
    badge.textContent = "Select a finding";
    badge.className = "badge badge-neutral";
  }
}

function drawAnalysisCharts(analysis) {
  const selectedFinding = (analysis.findings || []).find((f) => f.id === state.selectedFindingId);
  const highlight = selectedFinding ? selectedFinding.highlight : { kind: "none" };

  renderChart($("originalChartCanvas"), analysis.original_chart, {
    isOriginal: true,
    highlight,
    projectorMode: state.projectorMode,
    animated: state.chartAnim,
  });

  renderChart($("honestChartCanvas"), analysis.honest_chart, {
    isOriginal: false,
    projectorMode: state.projectorMode,
    animated: state.chartAnim,
  });

  const banner = $("highlightBanner");
  if (selectedFinding && highlight && highlight.kind !== "none") {
    banner.textContent = `Highlighting: ${highlight.note || selectedFinding.name}`;
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
}

function renderOverviewSnapshots(analysis) {
  const unc = analysis.uncertainty;
  const acc = analysis.accessibility;
  const recCount = analysis.recommendations?.recommendations?.length ?? 0;

  $("overviewModuleSnapshots").innerHTML = `
    <div class="metric-pill-card" style="cursor:pointer;" data-jump-tab="explainability">
      <div class="metric-pill-label">Explainable Findings</div>
      <div class="metric-pill-val tabular-nums">${analysis.findings.length} <span style="font-size:12px;color:var(--text-secondary);">flagged</span></div>
    </div>
    <div class="metric-pill-card" style="cursor:pointer;" data-jump-tab="uncertainty">
      <div class="metric-pill-label">Sample Size &amp; 95% CI</div>
      <div class="metric-pill-val tabular-nums" style="font-size:15px;">n=${unc?.sample_size ?? analysis.total_rows} · ${unc?.ci_95_lower != null ? `[${unc.ci_95_lower.toFixed(1)}, ${unc.ci_95_upper.toFixed(1)}]` : "Withheld"}</div>
    </div>
    <div class="metric-pill-card" style="cursor:pointer;" data-jump-tab="accessibility">
      <div class="metric-pill-label">WCAG Accessibility</div>
      <div class="metric-pill-val tabular-nums">${acc ? `${acc.accessibility_score}/100` : "—"}</div>
    </div>
    <div class="metric-pill-card" style="cursor:pointer;" data-jump-tab="recommendations">
      <div class="metric-pill-label">Recommended Charts</div>
      <div class="metric-pill-val tabular-nums">${recCount} <span style="font-size:12px;color:var(--text-secondary);">suitable types</span></div>
    </div>
  `;

  $("overviewModuleSnapshots").querySelectorAll("[data-jump-tab]").forEach((el) => {
    el.addEventListener("click", () => switchResultsTab(el.dataset.jumpTab));
  });
}

function renderExtractedClaims(analysis) {
  const container = $("extractedClaimsContainer");
  if (!container) return;
  const claims = analysis.extracted_claims || [];
  if (!claims.length) {
    container.innerHTML = "";
    return;
  }

  const badgeClass = (verdict) => {
    if (verdict === "Verified") return "badge-verdict-verified";
    if (verdict === "Partially supported") return "badge-verdict-partial";
    if (verdict === "Contradicted") return "badge-verdict-contradicted";
    return "badge-verdict-insufficient";
  };

  container.innerHTML = `
    <div class="card" style="background:var(--bg-main);">
      <div class="card-header" style="margin-bottom:10px;">
        <div>
          <h3 class="card-title">Statistical Claim Verification</h3>
          <p class="card-subtitle">Statements extracted from title, caption, or claim form recalculated against source data</p>
        </div>
        <span class="badge badge-neutral">${claims.length} Claim(s) Checked</span>
      </div>
      <div style="display:flex;flex-direction:column;gap:10px;">
        ${claims
          .map(
            (c) => `
            <div style="border:1px solid var(--border);border-radius:10px;padding:12px;background:#FFFFFF;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:5px;flex-wrap:wrap;">
                <strong style="font-size:13px;">"${escapeHtml(c.raw_statement)}"</strong>
                <span class="badge ${badgeClass(c.verdict)}">${escapeHtml(c.verdict)}</span>
              </div>
              <div style="font-size:12.5px;color:var(--text-main);margin-bottom:4px;">${escapeHtml(c.explanation)}</div>
              <div style="font-size:12px;color:var(--text-secondary);">${escapeHtml(c.evidence_summary)}</div>
            </div>`
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderAnalysisResult(analysis) {
  state.analysis = analysis;
  state.renderedTabs.clear();
  state.selectedFindingId = analysis.findings?.length ? analysis.findings[0].id : null;

  $("workspaceEmptyState").classList.add("hidden");
  $("workspaceResults").classList.remove("hidden");

  renderScoreRing(analysis.integrity_score, analysis.status);
  $("resultTitle").textContent = analysis.title;
  $("resultSubtitle").textContent = `${analysis.status_message} · Showing rows ${analysis.first_row}–${analysis.last_row} of ${analysis.total_rows}`;

  const badge = $("resultStatusBadge");
  if (analysis.status === "verified") {
    badge.className = "badge badge-pass";
    badge.textContent = "Verified";
  } else if (analysis.status === "warnings") {
    badge.className = "badge badge-warning";
    badge.textContent = "Warnings";
  } else {
    badge.className = "badge badge-high";
    badge.textContent = "Issues Detected";
  }

  $("resultAccBadge").textContent = analysis.accessibility
    ? `WCAG: ${analysis.accessibility.accessibility_score}/100`
    : "WCAG: —";
  $("resultAiBadge").textContent = analysis.ai_status?.configured ? `AI: ${analysis.ai_status.model}` : "Deterministic Engine";

  const aiBox = $("aiBriefBox");
  if (analysis.ai_status?.narrative_summary) {
    aiBox.innerHTML = `<div><strong>Gemini Editorial Brief:</strong> ${escapeHtml(analysis.ai_status.narrative_summary)}</div>`;
    aiBox.classList.remove("hidden");
  } else {
    aiBox.classList.add("hidden");
  }

  $("origMetaBadge").textContent = `${analysis.settings.chart_type.toUpperCase()} · rows ${analysis.first_row}–${analysis.last_row}`;
  $("correctionsSummary").textContent = analysis.corrections_applied?.length
    ? `Applied: ${analysis.corrections_applied.join(" · ")}`
    : "No structural modifications required.";

  $("reportDownloadPdfBtn").disabled = false;
  $("reportDownloadHtmlBtn").disabled = false;
  $("reportDownloadJsonBtn").disabled = false;

  drawAnalysisCharts(analysis);
  renderFindingsList(analysis);
  renderExplainability(analysis);
  renderOverviewSnapshots(analysis);
  renderExtractedClaims(analysis);
  const solveSpan = $("solveAndCorrectBtn")?.querySelector("span");
  if (solveSpan) {
    solveSpan.textContent = analysis.solved ? "Solved (Update Report)" : "Solve & Correct Report";
  }
  switchResultsTab(state.currentResultsTab || "overview");
  setTimelineStep("correction");
}

async function handleSolveAndReport() {
  if (!state.analysis) return;
  const btn = $("solveAndCorrectBtn");
  if (btn) btn.disabled = true;
  try {
    const solved = await api.solveAnalysis(state.analysis.analysis_id);
    renderAnalysisResult(solved);
    await refreshDashboardData();
    switchView("reports");
    showAlert(
      "Applied honest axes, statistical uncertainty annotations, and WCAG accessibility fixes. Corrected report ready for PDF/HTML export.",
      "success"
    );
  } catch (err) {
    showAlert(err.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function refreshDashboardData() {
  const [stats, history] = await Promise.all([api.getStats(), api.getHistory()]);
  state.history = history;

  $("statAnalyzed").textContent = String(stats.charts_analyzed);
  $("statVerified").textContent = String(stats.verified_charts);
  $("statIssues").textContent = String(stats.detected_issues);
  const intStr = stats.average_integrity_score != null ? `${stats.average_integrity_score}%` : "—";
  const accStr = stats.average_accessibility_score != null ? `${stats.average_accessibility_score}%` : "—";
  $("statAvgScore").textContent = `${intStr} / ${accStr}`;

  renderHistoryContainers(history);
  renderNotifications(history);
}

function renderNotifications(history) {
  const dot = $("notifDot");
  const badge = $("notifCountBadge");
  const list = $("notifList");
  badge.textContent = String(history.length);

  if (!history.length) {
    dot.classList.remove("visible");
    list.textContent = "No audits executed yet in this session.";
    return;
  }
  dot.classList.add("visible");
  list.innerHTML = history
    .slice(0, 4)
    .map(
      (item) => `
      <div style="padding:6px 0;border-bottom:1px solid var(--border);">
        <div style="font-weight:600;color:var(--text-main);">${escapeHtml(item.title)}</div>
        <div style="font-size:11.5px;color:var(--text-secondary);">Integrity ${item.integrity_score}% · WCAG ${item.accessibility_score ?? "—"}% · ${item.total_findings} finding(s)</div>
      </div>`
    )
    .join("");
}

function renderHistoryContainers(history) {
  const renderRows = (items, emptyMsg, allowDelete = false) => {
    if (!items.length) {
      return `
        <div class="empty-state">
          <div style="font-weight:600;color:var(--text-main);margin-bottom:4px;">${emptyMsg}</div>
          <div style="font-size:12.5px;">Run an analysis on a CSV, Excel, or sample dataset to build your audit trail.</div>
        </div>
      `;
    }
    return items
      .map((item) => {
        const statusBadge =
          item.status === "verified"
            ? `<span class="badge badge-pass">Verified</span>`
            : item.status === "warnings"
            ? `<span class="badge badge-warning">Warnings (${item.warning_count})</span>`
            : `<span class="badge badge-high">High (${item.high_count})</span>`;

        const delBtn = allowDelete
          ? `<button class="btn btn-sm delete-history-btn" data-analysis-id="${escapeHtml(item.analysis_id)}" type="button" title="Delete entry">Delete</button>`
          : "";

        return `
          <div class="history-row">
            <div style="display:flex;align-items:center;gap:12px;min-width:0;">
              <div class="history-thumb">${renderMiniSparklineSvg(item.preview_values, item.chart_type)}</div>
              <div style="min-width:0;">
                <div style="font-weight:600;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(item.title)}</div>
                <div style="font-size:12px;color:var(--text-secondary);">${escapeHtml(item.filename)} · ${item.chart_type.toUpperCase()} · Integrity ${item.integrity_score}% · WCAG ${item.accessibility_score ?? "—"}%</div>
              </div>
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-shrink:0;">
              ${statusBadge}
              <button class="btn btn-sm open-history-btn" data-analysis-id="${escapeHtml(item.analysis_id)}" type="button">Open</button>
              ${delBtn}
            </div>
          </div>
        `;
      })
      .join("");
  };

  $("overviewHistoryList").innerHTML = renderRows(history.slice(0, 5), "No recent analyses yet", false);

  const filterTerm = ($("historySearchInput")?.value || "").trim().toLowerCase();
  const filtered = filterTerm
    ? history.filter(
        (h) => h.title.toLowerCase().includes(filterTerm) || h.filename.toLowerCase().includes(filterTerm)
      )
    : history;
  $("historyFullList").innerHTML = renderRows(filtered, "No matching analyses found", true);

  document.querySelectorAll(".open-history-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const record = await api.getHistoryItem(btn.dataset.analysisId);
        switchView("workspace");
        renderAnalysisResult(record);
      } catch (err) {
        showAlert(err.message);
      }
    });
  });

  document.querySelectorAll(".delete-history-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.deleteHistoryItem(btn.dataset.analysisId);
        if (state.analysis?.analysis_id === btn.dataset.analysisId) {
          state.analysis = null;
          $("workspaceResults").classList.add("hidden");
          $("workspaceEmptyState").classList.remove("hidden");
        }
        await refreshDashboardData();
      } catch (err) {
        showAlert(err.message);
      }
    });
  });
}

async function handleDatasetFileUpload(file) {
  if (!file) return;
  try {
    hideAlert();
    setTimelineStep("upload");
    const preview = await api.uploadDataset(file);
    switchView("workspace");
    switchIntakeTab("csv");
    applyDataset(preview);
  } catch (err) {
    showAlert(err.message);
  }
}

async function handleLoadSample(sampleId, autoRun = false) {
  if (!sampleId) return;
  const meta = state.samples.find((s) => s.id === sampleId);
  try {
    hideAlert();
    const preview = await api.loadSample(sampleId);
    switchView("workspace");
    switchIntakeTab("csv");
    applyDataset(preview, meta?.preset_settings || null, meta?.preset_claim || null);
    if (autoRun) {
      await executeAnalysis();
    }
  } catch (err) {
    showAlert(err.message);
  }
}

async function executeAnalysis() {
  if (!state.dataset) {
    showAlert("Upload a CSV/Excel dataset or commit an OCR table first.");
    return;
  }
  const btn = $("runAnalysisBtn");
  const prevHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span>Running 5 Modules...</span>`;
  $("auditProgressCard").classList.remove("hidden");
  setTimelineStep("findings");
  try {
    hideAlert();
    const payload = buildAnalyzePayload();
    const result = await api.analyzeChart(payload);
    renderAnalysisResult(result);
    await refreshDashboardData();
  } catch (err) {
    showAlert(err.message);
    setTimelineStep("validation");
  } finally {
    $("auditProgressCard").classList.add("hidden");
    btn.disabled = false;
    btn.innerHTML = prevHtml;
    if (typeof lucide !== "undefined") lucide.createIcons();
  }
}

function renderSamples(samples) {
  state.samples = samples;
  const select = $("workspaceSampleSelect");
  select.innerHTML =
    `<option value="">Or load a sample CSV...</option>` +
    samples.map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)}</option>`).join("");

  const list = $("overviewSamplesList");
  list.innerHTML = samples
    .map(
      (s) => `
      <div class="sample-item">
        <div>
          <div class="sample-name">${escapeHtml(s.name)}</div>
          <div class="sample-desc">${escapeHtml(s.description)}</div>
        </div>
        <button class="btn btn-sage btn-sm run-sample-btn" data-sample-id="${escapeHtml(s.id)}" type="button">Audit</button>
      </div>`
    )
    .join("");

  list.querySelectorAll(".run-sample-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleLoadSample(btn.dataset.sampleId, true));
  });
}

function renderAiStatusInSettings(aiStatus) {
  state.aiStatus = aiStatus;
  if (!aiStatus) return;

  $("overviewEngineBadge").textContent = aiStatus.configured ? `Gemini (${aiStatus.model})` : "Local Python Engine";
  $("sidebarAiTitle").textContent = aiStatus.configured ? "Hybrid Python + Gemini" : "Deterministic Audit";

  const box = $("settingsAiStatusBox");
  if (!box) return;
  const reqVars = (aiStatus.required_env_vars || []).length
    ? `<div style="margin-top:6px;font-size:12px;"><strong>Required Environment Variable(s):</strong> <code>${aiStatus.required_env_vars.map(escapeHtml).join(", ")}</code></div>`
    : "";

  box.innerHTML = `
    <div class="alert-banner ${aiStatus.configured ? "alert-success" : "alert-warn"}" style="margin-bottom:0;">
      <div>
        <strong>${aiStatus.configured ? "Gemini API Connected" : "Optional Gemini Integration (Unconfigured)"}</strong>
        <div style="font-size:12.5px;margin-top:4px;">${escapeHtml(aiStatus.note)}</div>
        ${reqVars}
      </div>
    </div>
  `;
}

function renderStaticCheckLimitsInSettings() {
  const items = [
    ["1. Truncated Axis & Lie Factor", "Bar y_min > 0 is HIGH; Line y_min > 0 is WARNING. Lie factor flags ratios outside 0.95–1.05."],
    ["2. Pie Math, Intervals & Settings", "Checks pie sums (99%–101%), slice value/total parity, uneven numeric/date gaps, inverted, dual, and 3D settings."],
    ["3. Window & Claim Verification", "OLS trend comparison across shown vs all rows (>2x slope or flip), plus direction, magnitude (% / times), causal claims, Pearson r, and n < 10."],
    ["4. Statistical Uncertainty", "Computes SD, SE, Student-t 95% CI + Bootstrap check, MoE, IQR/Z-score outliers; withholds CIs when n < 5 and warns on time-ordering/skew."],
    ["5. WCAG Accessibility Scoring", "Starts at 100; deducts 20 (High), 10 (Medium), 5 (Low) across WCAG 1.4.11 (>=3.0:1 graphics), 1.4.3 (>=4.5:1 text), 1.4.1 color independence, and 1.1.1 alt text."],
  ];
  $("settingsLimitsList").innerHTML = items
    .map(
      ([name, desc]) => `
      <div style="border:1px solid var(--border);border-radius:10px;padding:10px 12px;background:var(--bg-main);">
        <div style="font-weight:600;margin-bottom:2px;">${escapeHtml(name)}</div>
        <div style="color:var(--text-secondary);">${escapeHtml(desc)}</div>
      </div>`
    )
    .join("");
}

function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  document.querySelectorAll("[data-results-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchResultsTab(btn.dataset.resultsTab));
  });

  $("mobileMenuBtn").addEventListener("click", () => $("sidebar").classList.toggle("open"));
  $("dismissAlertBtn").addEventListener("click", hideAlert);

  $("quickNewAnalysisBtn").addEventListener("click", () => switchView("workspace"));
  $("overviewRepairBtn")?.addEventListener("click", () => $("overviewRepairFileInput")?.click());
  $("overviewRepairFileInput")?.addEventListener("change", (e) => handleRepairCsvUpload(e.target.files[0]));
  $("workspaceRepairBtn")?.addEventListener("click", handleRepairCurrentDataset);
  $("goCsvWorkspaceBtn").addEventListener("click", () => {
    switchView("workspace");
    switchIntakeTab("csv");
  });
  $("goOcrWorkspaceBtn").addEventListener("click", () => {
    switchView("workspace");
    switchIntakeTab("ocr");
  });
  $("viewAllHistoryBtn").addEventListener("click", () => switchView("history"));

  $("notifBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    $("notifPopover").classList.toggle("open");
  });
  document.addEventListener("click", (e) => {
    if (!$("notifPopover").contains(e.target) && e.target !== $("notifBtn")) {
      $("notifPopover").classList.remove("open");
    }
  });

  document.querySelectorAll("[data-intake-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchIntakeTab(btn.dataset.intakeTab));
  });

  const drop = $("overviewDropzone");
  drop.addEventListener("click", () => $("overviewCsvInput").click());
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("dragover");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("dragover");
    handleDatasetFileUpload(e.dataTransfer.files[0]);
  });

  $("overviewCsvInput").addEventListener("change", (e) => handleDatasetFileUpload(e.target.files[0]));
  $("workspaceCsvInput").addEventListener("change", (e) => handleDatasetFileUpload(e.target.files[0]));
  $("workspaceSampleSelect").addEventListener("change", (e) => handleLoadSample(e.target.value, false));

  $("cfgXCol").addEventListener("change", () => {
    if (state.dataset) updateClaimItemOptions(state.dataset, $("cfgXCol").value);
  });
  $("runAnalysisBtn").addEventListener("click", executeAnalysis);

  $("historySearchInput").addEventListener("input", () => renderHistoryContainers(state.history));
  $("openStudioBtn").addEventListener("click", () => switchView("studio"));

  document.querySelectorAll("[data-studio-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.studioMode = btn.dataset.studioMode;
      document.querySelectorAll("[data-studio-mode]").forEach((b) =>
        b.classList.toggle("active", b.dataset.studioMode === state.studioMode)
      );
      renderStudio($("studioBody"), state.analysis, {
        mode: state.studioMode,
        projectorMode: state.projectorMode,
        animated: state.chartAnim,
      });
    });
  });

  $("downloadPdfReportBtn").addEventListener("click", () => downloadAnalysisPdf(state.analysis));
  $("solveAndCorrectBtn")?.addEventListener("click", handleSolveAndReport);
  $("downloadHtmlReportBtn").addEventListener("click", () => downloadAnalysisHtml(state.analysis));
  $("downloadJsonReportBtn").addEventListener("click", () => downloadAnalysisJson(state.analysis));
  $("reportDownloadPdfBtn").addEventListener("click", () => downloadAnalysisPdf(state.analysis));
  $("reportDownloadHtmlBtn").addEventListener("click", () => downloadAnalysisHtml(state.analysis));
  $("reportDownloadJsonBtn").addEventListener("click", () => downloadAnalysisJson(state.analysis));

  $("settingProjectorMode").addEventListener("change", (e) => {
    state.projectorMode = e.target.checked;
    document.body.classList.toggle("projector-mode", state.projectorMode);
    if (state.analysis) {
      drawAnalysisCharts(state.analysis);
      drawExplainabilityChart(state.analysis);
    }
  });
  $("settingChartAnim").addEventListener("change", (e) => {
    state.chartAnim = e.target.checked;
  });

  initOcrWorkspace(
    async (tablePayload) => {
      try {
        setTimelineStep("recognition");
        const preview = await api.submitTableDataset(tablePayload);
        applyDataset(preview);
        showAlert("Extracted OCR table validated and loaded. Click 'Run Full Audit' to inspect all 5 modules.", "success");
      } catch (err) {
        showAlert(err.message);
      }
    },
    (step) => setTimelineStep(step),
    async (imageFile, ocrText) => {
      try {
        const imgRes = await api.analyzeImage(imageFile, ocrText);
        state.imageAnalysis = imgRes;
        renderChartOnlyPanel(imgRes);
      } catch (err) {
        showAlert(err.message);
      }
    }
  );
}

async function init() {
  if (typeof lucide !== "undefined") {
    lucide.createIcons();
  }
  bindEvents();
  renderStaticCheckLimitsInSettings();
  try {
    const [samples, aiStatus] = await Promise.all([
      api.listSamples(),
      api.getAiStatus(),
      refreshDashboardData(),
    ]);
    renderSamples(samples);
    renderAiStatusInSettings(aiStatus);

    const params = new URLSearchParams(window.location.search);
    const extImageId = params.get("image_id");
    if (extImageId) {
      try {
        const imgRes = await api.getImageAnalysis(extImageId);
        state.imageAnalysis = imgRes;
        switchView("workspace");
        switchIntakeTab("ocr");
        renderChartOnlyPanel(imgRes);
        showAlert("Loaded webpage chart captured by VeriViz Browser Chart Auditor.", "success");
      } catch (imgErr) {
        showAlert(`Could not load captured image: ${imgErr.message}`);
      }
    }
  } catch (err) {
    showAlert(`Initialization warning: ${err.message}`);
  }
}

init();
