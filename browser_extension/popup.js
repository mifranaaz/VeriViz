const chartsListEl = document.getElementById("chartsList");
const pageDomainEl = document.getElementById("pageDomain");
const statusBoxEl = document.getElementById("statusBox");
const resultBoxEl = document.getElementById("resultBox");
const serverUrlInput = document.getElementById("serverUrlInput");
const rescanBtn = document.getElementById("rescanBtn");

function showStatus(msg) {
  statusBoxEl.textContent = msg;
  statusBoxEl.classList.remove("hidden");
}

function hideStatus() {
  statusBoxEl.classList.add("hidden");
}

function escapeHtml(txt) {
  return String(txt || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function scanActiveTab() {
  hideStatus();
  resultBoxEl.classList.add("hidden");
  chartsListEl.innerHTML = `<div class="status">Scanning active webpage for canvas, SVG, and image charts...</div>`;

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id) {
      chartsListEl.innerHTML = `<div class="status">No active browser tab found.</div>`;
      return;
    }
    pageDomainEl.textContent = tab.title || tab.url || "Active Tab";

    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content.js"],
    });

    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => (window.__verivizScanCharts ? window.__verivizScanCharts() : { charts: [] }),
    });

    const charts = result?.charts || [];
    if (!charts.length) {
      chartsListEl.innerHTML = `<div class="status">No canvas, SVG, or chart images >= 160px detected on this page.</div>`;
      return;
    }

    chartsListEl.innerHTML = charts
      .map(
        (c, i) => `
        <div class="chart-item">
          <img class="thumb" src="${c.dataUrl}" alt="Detected chart ${i + 1}" />
          <div class="meta">
            <div class="meta-title">${c.kind.toUpperCase()} · ${c.width}×${c.height} px</div>
            <div class="meta-cap">${escapeHtml(c.caption || result.pageTitle || "No caption detected")}</div>
          </div>
          <button class="btn btn-primary btn-sm send-btn" data-idx="${i}" type="button">Audit</button>
        </div>`
      )
      .join("");

    document.querySelectorAll(".send-btn").forEach((btn) => {
      btn.addEventListener("click", () => sendChartToVeriViz(charts[Number(btn.dataset.idx)], result));
    });
  } catch (err) {
    chartsListEl.innerHTML = `<div class="status">Could not scan this page (${escapeHtml(err.message)}). Restricted chrome:// pages cannot be scripted.</div>`;
  }
}

async function sendChartToVeriViz(chart, pageMeta) {
  const baseUrl = serverUrlInput.value.trim().replace(/\/+$/, "");
  chrome.storage?.local?.set({ verivizServerUrl: baseUrl });
  showStatus("Sending chart to VeriViz AI for visual & WCAG audit...");
  resultBoxEl.classList.add("hidden");

  try {
    const resp = await fetch(`${baseUrl}/api/extension/inspect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        image_data_url: chart.dataUrl,
        filename: `${chart.id}.png`,
        page_url: pageMeta.pageUrl || "",
        page_title: pageMeta.pageTitle || "",
        caption_text: chart.caption || "",
      }),
    });
    if (!resp.ok) {
      const errText = await resp.text();
      throw new Error(errText || `HTTP ${resp.status}`);
    }
    const data = await resp.json();
    hideStatus();
    const img = data.image_analysis;
    const acc = img.accessibility_preview?.accessibility_score ?? "—";
    const findingsCount = (img.image_findings || []).length;

    resultBoxEl.classList.remove("hidden");
    resultBoxEl.innerHTML = `
      <div style="font-weight:700;color:#477F78;margin-bottom:4px;">VeriViz Inspection Ready</div>
      <div style="margin-bottom:6px;">
        Resolution: <strong>${img.width}×${img.height}</strong> ·
        WCAG Preview: <strong>${acc}/100</strong> ·
        Findings: <strong>${findingsCount}</strong>
      </div>
      <div style="font-size:11px;color:#75827D;margin-bottom:8px;">
        ${escapeHtml(img.limitations)}
      </div>
      <button class="btn btn-primary" id="openWorkbenchBtn" type="button" style="width:100%;">
        Open Full VeriViz Workbench
      </button>
    `;

    document.getElementById("openWorkbenchBtn").addEventListener("click", () => {
      chrome.tabs.create({ url: `${baseUrl}${data.workbench_url}` });
    });
  } catch (err) {
    showStatus(`Failed to reach VeriViz at ${baseUrl}: ${err.message}. Ensure uvicorn is running.`);
  }
}

chrome.storage?.local?.get(["verivizServerUrl"], (res) => {
  if (res?.verivizServerUrl) serverUrlInput.value = res.verivizServerUrl;
  scanActiveTab();
});

rescanBtn.addEventListener("click", scanActiveTab);
