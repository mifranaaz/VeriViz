const JSON_HEADERS = { "Content-Type": "application/json" };

async function handleResponse(resp) {
  let payload = null;
  const contentType = resp.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    payload = await resp.json();
  } else {
    const text = await resp.text();
    if (!resp.ok) {
      throw new Error(text || `Request failed with status ${resp.status}`);
    }
    return text;
  }

  if (!resp.ok) {
    const detail =
      payload?.detail ||
      (Array.isArray(payload) ? payload.map((e) => e.msg).join("; ") : null) ||
      `Request failed (${resp.status})`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return payload;
}

export const api = {
  async getAiStatus() {
    const resp = await fetch("/api/ai-status");
    return handleResponse(resp);
  },

  async listSamples() {
    const resp = await fetch("/api/samples");
    return handleResponse(resp);
  },

  async loadSample(sampleId) {
    const resp = await fetch(`/api/samples/${encodeURIComponent(sampleId)}`, {
      method: "POST",
    });
    return handleResponse(resp);
  },

  async uploadDataset(file) {
    const form = new FormData();
    form.append("file", file);
    const resp = await fetch("/api/upload-dataset", {
      method: "POST",
      body: form,
    });
    return handleResponse(resp);
  },

  async uploadCsv(file) {
    return this.uploadDataset(file);
  },

  async analyzeImage(file, ocrText = "") {
    const form = new FormData();
    form.append("file", file);
    form.append("ocr_text", ocrText || "");
    const resp = await fetch("/api/analyze-image", {
      method: "POST",
      body: form,
    });
    return handleResponse(resp);
  },

  async submitTableDataset(payload) {
    const resp = await fetch("/api/dataset-from-table", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    });
    return handleResponse(resp);
  },

  async analyzeChart(payload) {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    });
    return handleResponse(resp);
  },

  async simulateChart(payload) {
    const resp = await fetch("/api/simulate", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(payload),
    });
    return handleResponse(resp);
  },

  async getRecommendations(datasetId) {
    const resp = await fetch(`/api/recommend/${encodeURIComponent(datasetId)}`, {
      method: "POST",
    });
    return handleResponse(resp);
  },

  async getUncertainty(datasetId, yColumn, xColumn = null) {
    const qs = new URLSearchParams({ y_column: yColumn });
    if (xColumn) qs.set("x_column", xColumn);
    const resp = await fetch(
      `/api/uncertainty/${encodeURIComponent(datasetId)}?${qs.toString()}`,
      { method: "POST" }
    );
    return handleResponse(resp);
  },

  async applyAccessibilityImprovements(analysisId) {
    const resp = await fetch(
      `/api/accessibility/improve/${encodeURIComponent(analysisId)}`,
      { method: "POST" }
    );
    return handleResponse(resp);
  },

  async solveAnalysis(analysisId) {
    const resp = await fetch(`/api/solve/${encodeURIComponent(analysisId)}`, {
      method: "POST",
    });
    return handleResponse(resp);
  },

  async repairCsv(file) {
    const form = new FormData();
    form.append("file", file);
    const resp = await fetch("/api/repair-csv", {
      method: "POST",
      body: form,
    });
    return handleResponse(resp);
  },

  async repairDataset(datasetId) {
    const resp = await fetch(`/api/repair-dataset/${encodeURIComponent(datasetId)}`, {
      method: "POST",
    });
    return handleResponse(resp);
  },

  async repairSample(sampleId) {
    const resp = await fetch(`/api/repair-sample/${encodeURIComponent(sampleId)}`, {
      method: "POST",
    });
    return handleResponse(resp);
  },

  async getRepair(repairId) {
    const resp = await fetch(`/api/repair/${encodeURIComponent(repairId)}`);
    return handleResponse(resp);
  },

  async getImageAnalysis(imageId) {
    const resp = await fetch(`/api/images/${encodeURIComponent(imageId)}`);
    return handleResponse(resp);
  },

  async getStats() {
    const resp = await fetch("/api/stats");
    return handleResponse(resp);
  },

  async getHistory() {
    const resp = await fetch("/api/history");
    return handleResponse(resp);
  },

  async getHistoryItem(analysisId) {
    const resp = await fetch(`/api/history/${encodeURIComponent(analysisId)}`);
    return handleResponse(resp);
  },

  async deleteHistoryItem(analysisId) {
    const resp = await fetch(`/api/history/${encodeURIComponent(analysisId)}`, {
      method: "DELETE",
    });
    return handleResponse(resp);
  },
};
