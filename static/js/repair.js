function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function buildIntakeCard(activeDataset, callbacks) {
  const hasDataset = Boolean(activeDataset?.dataset_id);
  return `
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">AI Automatic CSV Correction &amp; File Generation</h2>
          <p class="card-subtitle">
            Upload a messy CSV to detect errors, auto-fix safe formatting/casing/dates/duplicates, isolate unrecoverable records, validate the output, and download cleaned deliverables.
          </p>
        </div>
        <span class="badge badge-pass">Pandas Validation Engine</span>
      </div>

      <div class="dropzone" id="repairPageDropzone">
        <input type="file" id="repairPageFileInput" accept=".csv,text/csv" class="hidden" />
        <div class="dropzone-icon"><i data-lucide="file-check-2"></i></div>
        <div style="font-weight:600;margin-bottom:4px;">Drop a faulty CSV here or click to auto-repair</div>
        <div style="font-size:12px;color:var(--text-secondary);">
          Generates <code>veriviz_cleaned_dataset.csv</code>, <code>veriviz_correction_report.pdf</code>, <code>veriviz_change_log.csv</code>, and <code>veriviz_review_required.csv</code>
        </div>
      </div>

      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px;">
        ${
          hasDataset
            ? `<button class="btn btn-primary" id="repairActiveSessionBtn" type="button">
                 <i data-lucide="shield-check"></i>
                 <span>Repair Active CSV (${escapeHtml(activeDataset.filename)})</span>
               </button>`
            : ""
        }
        <button class="btn ${hasDataset ? "btn-sage" : "btn-primary"}" id="repairRunTestCsvBtn" type="button">
          <i data-lucide="sparkles"></i>
          <span>Auto-Repair Test Dataset (veriviz_error_test_dataset.csv)</span>
        </button>
      </div>

      <div class="grid-3" style="margin-top:16px;">
        <div style="border:1px solid var(--border);border-radius:10px;padding:12px;background:var(--bg-main);">
          <div style="font-weight:600;font-size:12.5px;color:var(--accent-primary);margin-bottom:4px;">1. Safe Deterministic Repairs</div>
          <div style="font-size:12px;color:var(--text-secondary);">Standardizes casing (<code>north</code> → <code>North</code>), normalizes mixed dates to ISO <code>YYYY-MM-DD</code>, strips currency/commas, removes verified exact duplicates, and applies bounded numeric imputation.</div>
        </div>
        <div style="border:1px solid var(--border);border-radius:10px;padding:12px;background:var(--bg-main);">
          <div style="font-weight:600;font-size:12.5px;color:var(--accent-primary);margin-bottom:4px;">2. Honest Review Isolation</div>
          <div style="font-size:12px;color:var(--text-secondary);">Never fabricates numbers to fake 100% cleanliness. Invalid dates/text rows are isolated and statistical outliers, negatives, and &gt;100% values are exported to <code>veriviz_review_required.csv</code>.</div>
        </div>
        <div style="border:1px solid var(--border);border-radius:10px;padding:12px;background:var(--bg-main);">
          <div style="font-weight:600;font-size:12.5px;color:var(--accent-primary);margin-bottom:4px;">3. Zero Re-Upload Analytics</div>
          <div style="font-size:12px;color:var(--text-secondary);">Once repaired, <code>veriviz_cleaned_dataset.csv</code> automatically becomes the active dataset across Explainability, Truth Simulator, Chart Recommendations, Uncertainty &amp; WCAG Audit.</div>
        </div>
      </div>
    </div>
  `;
}

function renderValidationComparison(before, after) {
  const rows = [
    ["Missing Values", before.missing_values, after.missing_values, "Bounded imputation / isolation"],
    ["Exact Duplicate Rows", before.duplicate_rows, after.duplicate_rows, "Deduplicated keeping first occurrence"],
    ["Invalid Data Types", before.invalid_data_types, after.invalid_data_types, "Corrupted rows isolated for review"],
    ["Invalid Calendar Dates", before.invalid_dates, after.invalid_dates, "Unparseable dates isolated for review"],
    ["Inconsistent Categories", before.inconsistent_categories, after.inconsistent_categories, "Canonical casing applied"],
    ["Formatting Noise ($ / , / % / spaces)", before.formatting_inconsistencies, after.formatting_inconsistencies, "Stripped to clean numeric/text format"],
    ["Invalid Percentages (>100% or <0%)", before.invalid_percentages, after.invalid_percentages, "Preserved & flagged (never fabricated)"],
    ["Negative Values in Non-Negative Cols", before.negative_value_flags, after.negative_value_flags, "Preserved & flagged for review"],
    ["Extreme Statistical Outliers", before.extreme_outliers, after.extreme_outliers, "Flagged via MAD/IQR without silent alteration"],
    ["CSV Re-Parse Check", before.reopen_verified ? "Valid" : "Failed", after.reopen_verified ? "Verified" : "Failed", "Post-write CSV parser verification"],
  ];

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Validation Check</th>
            <th>Before Repair</th>
            <th>After Repair</th>
            <th>Outcome</th>
            <th>Method / Safeguard</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(([label, bVal, aVal, note]) => {
              let badge = `<span class="badge badge-pass">Clean</span>`;
              if (typeof bVal === "number" && typeof aVal === "number") {
                if (aVal === 0 && bVal > 0) badge = `<span class="badge badge-pass">Cleared (${bVal} → 0)</span>`;
                else if (aVal < bVal) badge = `<span class="badge badge-pass">Reduced (${bVal} → ${aVal})</span>`;
                else if (aVal > 0) badge = `<span class="badge badge-warning">Review Flagged (${aVal})</span>`;
              }
              return `
                <tr>
                  <td style="font-weight:600;">${escapeHtml(label)}</td>
                  <td class="tabular-nums">${escapeHtml(bVal)}</td>
                  <td class="tabular-nums"><strong>${escapeHtml(aVal)}</strong></td>
                  <td>${badge}</td>
                  <td style="font-size:12px;color:var(--text-secondary);">${escapeHtml(note)}</td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

export function renderDataRepairPage(container, repairResult, { activeDataset, onUploadFile, onRepairActive, onRepairSample, onAnalyzeCleaned }) {
  if (!container) return;

  if (!repairResult) {
    container.innerHTML = buildIntakeCard(activeDataset, {});
    bindIntakeEvents(container, { onUploadFile, onRepairActive, onRepairSample });
    if (typeof lucide !== "undefined") lucide.createIcons();
    return;
  }

  const r = repairResult;
  const f = r.files;

  const reviewDownloadCard = f.review_required_url
    ? `
      <div class="repair-download-card">
        <div>
          <span class="badge badge-warning" style="margin-bottom:6px;">Unresolved Review Items</span>
          <div style="font-weight:700;font-size:14px;">${escapeHtml(f.review_required_filename)}</div>
          <div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">${r.issues_requiring_review_count} uncertain or isolated record(s) exported for human verification.</div>
        </div>
        <a class="btn btn-sm" href="${escapeHtml(f.review_required_url)}" download="${escapeHtml(f.review_required_filename)}">
          <i data-lucide="alert-triangle"></i>
          <span>Download Review Required CSV</span>
        </a>
      </div>`
    : "";

  const previewHead = r.headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("");
  const previewRows = (r.cleaned_preview_rows || [])
    .slice(0, 25)
    .map((row) => `<tr>${row.map((c) => `<td>${escapeHtml(c)}</td>`).join("")}</tr>`)
    .join("");

  const changeRows = (r.change_log || []).length
    ? r.change_log
        .map(
          (entry) => `
          <tr>
            <td class="tabular-nums">${escapeHtml(entry.row_id)}</td>
            <td style="font-weight:600;">${escapeHtml(entry.column_name)}</td>
            <td style="color:var(--high-fg);text-decoration:line-through;font-size:12px;">${escapeHtml(entry.original_value)}</td>
            <td style="color:var(--accent-primary);font-weight:600;font-size:12px;">${escapeHtml(entry.new_value)}</td>
            <td><span class="badge badge-neutral">${escapeHtml(entry.issue_category)}</span></td>
            <td style="font-size:12px;color:var(--text-secondary);">${escapeHtml(entry.reason)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="6" style="text-align:center;color:var(--text-secondary);padding:16px;">No automated cell modifications were required.</td></tr>`;

  const reviewRows = (r.review_items || []).length
    ? r.review_items
        .map(
          (item) => `
          <tr>
            <td class="tabular-nums">Row ${item.original_row}</td>
            <td style="font-weight:600;">${escapeHtml(item.column_name)}</td>
            <td><span class="badge badge-high">${escapeHtml(item.flagged_value)}</span></td>
            <td><span class="badge badge-warning">${escapeHtml(item.issue_category)}</span></td>
            <td>
              <div style="font-size:12px;font-weight:600;">${escapeHtml(item.review_reason)}</div>
              <div style="font-size:11.5px;color:var(--text-secondary);margin-top:2px;">Suggested: ${escapeHtml(item.suggested_action)}</div>
              <div style="margin-top:4px;">
                <span class="badge ${item.isolated_from_cleaned ? "badge-neutral" : "badge-warning"}" style="font-size:10px;">
                  ${item.isolated_from_cleaned ? "Isolated from Cleaned CSV" : "Kept in Cleaned CSV (Flagged)"}
                </span>
              </div>
            </td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="5" style="text-align:center;color:var(--text-secondary);padding:16px;">No ambiguous or corrupted records required manual review.</td></tr>`;

  const issueBadges = (r.issue_summaries || [])
    .map(
      (s) => `
      <div style="border:1px solid var(--border);border-radius:10px;padding:10px 12px;background:var(--bg-main);display:flex;justify-content:space-between;align-items:center;gap:10px;">
        <div>
          <div style="font-weight:600;font-size:13px;">${escapeHtml(s.category)} <span style="color:var(--text-secondary);font-weight:500;">(${escapeHtml(s.column_name)})</span></div>
          <div style="font-size:12px;color:var(--text-secondary);">${escapeHtml(s.description)}</div>
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0;flex-wrap:wrap;">
          <span class="badge badge-neutral">${s.detected_count} detected</span>
          ${s.auto_fixed_count > 0 ? `<span class="badge badge-pass">${s.auto_fixed_count} fixed</span>` : ""}
          ${s.review_required_count > 0 ? `<span class="badge badge-warning">${s.review_required_count} review</span>` : ""}
        </div>
      </div>`
    )
    .join("");

  container.innerHTML = `
    <div class="repair-success-banner">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;">
        <div>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap;">
            <span class="badge badge-pass">Your cleaned dataset is ready!</span>
            <span class="badge badge-neutral">Job ID: ${escapeHtml(r.repair_id)}</span>
            <span class="badge ${r.validation_after.reopen_verified ? "badge-pass" : "badge-high"}">
              ${r.validation_after.reopen_verified ? "Re-parse Validation Passed" : "Validation Warning"}
            </span>
          </div>
          <h2 style="margin:0;font-size:20px;font-weight:700;color:var(--text-main);">
            ${escapeHtml(f.cleaned_csv_filename)} <span style="font-weight:500;color:var(--text-secondary);font-size:14px;">from ${escapeHtml(r.original_filename)}</span>
          </h2>
          <p style="margin:4px 0 0;font-size:13px;color:var(--text-secondary);">${escapeHtml(r.status_message)} Active automatically in your workbench — no second upload needed.</p>
        </div>

        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-primary" id="repairAnalyzeCleanedBtn" type="button">
            <i data-lucide="bar-chart-3"></i>
            <span>Analyze Cleaned Dataset in Workbench</span>
          </button>
          <button class="btn" id="repairUploadAnotherBtn" type="button">
            <i data-lucide="upload"></i>
            <span>Repair Another CSV</span>
          </button>
          <input type="file" id="repairPageFileInput" accept=".csv,text/csv" class="hidden" />
        </div>
      </div>

      <div class="repair-download-grid">
        <div class="repair-download-card primary">
          <div>
            <span class="badge badge-pass" style="margin-bottom:6px;">Primary Output</span>
            <div style="font-weight:700;font-size:14px;">${escapeHtml(f.cleaned_csv_filename)}</div>
            <div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">${r.corrected_record_count} validated records × ${r.column_count} columns with preserved schema.</div>
          </div>
          <a class="btn btn-primary btn-sm" href="${escapeHtml(f.cleaned_csv_url)}" download="${escapeHtml(f.cleaned_csv_filename)}">
            <i data-lucide="download"></i>
            <span>Download Cleaned CSV</span>
          </a>
        </div>

        <div class="repair-download-card">
          <div>
            <span class="badge badge-neutral" style="margin-bottom:6px;">PDF Audit Summary</span>
            <div style="font-weight:700;font-size:14px;">${escapeHtml(f.correction_report_filename)}</div>
            <div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">Before/after quality metrics, repair methods, unresolved flags &amp; limits.</div>
          </div>
          <a class="btn btn-sage btn-sm" href="${escapeHtml(f.correction_report_url)}" download="${escapeHtml(f.correction_report_filename)}">
            <i data-lucide="file-text"></i>
            <span>Download Correction Report</span>
          </a>
        </div>

        <div class="repair-download-card">
          <div>
            <span class="badge badge-neutral" style="margin-bottom:6px;">Audit Trail CSV</span>
            <div style="font-weight:700;font-size:14px;">${escapeHtml(f.change_log_filename)}</div>
            <div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">${r.change_log.length} logged cell-level &amp; row-level transformations.</div>
          </div>
          <a class="btn btn-sm" href="${escapeHtml(f.change_log_url)}" download="${escapeHtml(f.change_log_filename)}">
            <i data-lucide="list-checks"></i>
            <span>Download Change Log</span>
          </a>
        </div>

        ${reviewDownloadCard}
      </div>
    </div>

    <div class="repair-kpi-grid">
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Original Records</div>
        <div class="repair-kpi-value tabular-nums">${r.original_record_count}</div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Corrected Records</div>
        <div class="repair-kpi-value tabular-nums">${r.corrected_record_count}</div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Issues Detected</div>
        <div class="repair-kpi-value tabular-nums">${r.issues_detected_count}</div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Auto-Fixed</div>
        <div class="repair-kpi-value tabular-nums" style="color:var(--accent-primary);">${r.issues_auto_fixed_count}</div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Require Review</div>
        <div class="repair-kpi-value tabular-nums" style="color:var(--warn-fg);">${r.issues_requiring_review_count}</div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Quality Before</div>
        <div class="repair-kpi-value tabular-nums">${r.data_quality_before}%</div>
        <div class="repair-quality-track"><div class="repair-quality-fill" style="width:${r.data_quality_before}%;background:var(--warn-fg);"></div></div>
      </div>
      <div class="repair-kpi-card">
        <div class="repair-kpi-label">Quality After</div>
        <div class="repair-kpi-value tabular-nums" style="color:var(--accent-primary);">${r.data_quality_after}%</div>
        <div class="repair-quality-track"><div class="repair-quality-fill" style="width:${r.data_quality_after}%;"></div></div>
      </div>
    </div>

    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h3 class="card-title">Before-and-After Validation Comparison</h3>
          <p class="card-subtitle">${escapeHtml(r.quality_scoring_method)}</p>
        </div>
      </div>
      ${renderValidationComparison(r.validation_before, r.validation_after)}
    </div>

    <div class="card" style="margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h3 class="card-title">Cleaned Dataset Preview (${escapeHtml(f.cleaned_csv_filename)})</h3>
          <p class="card-subtitle">Showing ${Math.min(25, (r.cleaned_preview_rows || []).length)} of ${r.corrected_record_count} verified records · Automatically loaded in Workbench</p>
        </div>
        <button class="btn btn-sage btn-sm" id="repairOpenChartBuilderBtn" type="button">
          <i data-lucide="line-chart"></i>
          <span>Open in Chart &amp; AI Audit</span>
        </button>
      </div>
      <div class="table-wrap" style="max-height:280px;">
        <table class="data-table">
          <thead><tr>${previewHead}</tr></thead>
          <tbody>${previewRows}</tbody>
        </table>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:18px;">
      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Change Log (${r.change_log.length})</h3>
            <p class="card-subtitle">Every deterministic transformation recorded with before &amp; after values</p>
          </div>
        </div>
        <div class="table-wrap" style="max-height:310px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Row</th>
                <th>Column</th>
                <th>Original</th>
                <th>New</th>
                <th>Category</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>${changeRows}</tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Review Required (${r.review_items.length})</h3>
            <p class="card-subtitle">Uncertain or unrecoverable values preserved without guessing</p>
          </div>
        </div>
        <div class="table-wrap" style="max-height:310px;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Row</th>
                <th>Column</th>
                <th>Value</th>
                <th>Issue</th>
                <th>Details &amp; Action</th>
              </tr>
            </thead>
            <tbody>${reviewRows}</tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Detected Issue Categories</h3>
            <p class="card-subtitle">Column-level breakdown of detected, auto-fixed, and review counts</p>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px;">
          ${issueBadges || `<div class="alert-banner alert-success"><div>No structural or formatting issues found.</div></div>`}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Automated Repair Safeguards &amp; Limitations</h3>
            <p class="card-subtitle">Why VeriViz isolates ambiguous data instead of silencing errors</p>
          </div>
        </div>
        <ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--text-secondary);display:flex;flex-direction:column;gap:7px;">
          ${(r.limitations || []).map((l) => `<li>${escapeHtml(l)}</li>`).join("")}
        </ul>
      </div>
    </div>
  `;

  document.getElementById("repairAnalyzeCleanedBtn")?.addEventListener("click", () => onAnalyzeCleaned?.(r));
  document.getElementById("repairOpenChartBuilderBtn")?.addEventListener("click", () => onAnalyzeCleaned?.(r));
  const uploadInput = document.getElementById("repairPageFileInput");
  document.getElementById("repairUploadAnotherBtn")?.addEventListener("click", () => uploadInput?.click());
  uploadInput?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) onUploadFile?.(file);
  });

  if (typeof lucide !== "undefined") lucide.createIcons();
}

function bindIntakeEvents(container, { onUploadFile, onRepairActive, onRepairSample }) {
  const drop = document.getElementById("repairPageDropzone");
  const input = document.getElementById("repairPageFileInput");
  if (drop && input) {
    drop.addEventListener("click", () => input.click());
    drop.addEventListener("dragover", (e) => {
      e.preventDefault();
      drop.classList.add("dragover");
    });
    drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) onUploadFile?.(f);
    });
    input.addEventListener("change", (e) => {
      const f = e.target.files?.[0];
      if (f) onUploadFile?.(f);
    });
  }

  document.getElementById("repairActiveSessionBtn")?.addEventListener("click", () => onRepairActive?.());
  document.getElementById("repairRunTestCsvBtn")?.addEventListener("click", () => onRepairSample?.("veriviz_error_test_dataset.csv"));
}
