function escapeAttr(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function parseOcrChartText(rawText) {
  const lines = String(rawText || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length >= 2);

  const extracted = [];
  const pairRegex = /^(.+?)[\s:|\-–]+([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?)$/;

  for (const line of lines) {
    const m = line.match(pairRegex);
    if (m) {
      const label = m[1].replace(/[:|\-–]+$/, "").trim();
      const val = m[2].trim();
      if (label && !/^\d+$/.test(label)) {
        extracted.push([label, val]);
        continue;
      }
    }
    const tokens = line.split(/\s+/);
    if (tokens.length >= 2) {
      const last = tokens[tokens.length - 1];
      if (/^[+-]?\d+(?:\.\d+)?%?$/.test(last)) {
        const label = tokens.slice(0, -1).join(" ").replace(/[:|\-–]+$/, "").trim();
        if (label && /[A-Za-z0-9]/.test(label)) {
          extracted.push([label, last]);
        }
      }
    }
  }

  return extracted;
}

function renderEditableRows(tbody, rows) {
  const data = rows.length ? rows : [["Item A", ""], ["Item B", ""]];
  tbody.innerHTML = data
    .map(
      ([lbl, val], idx) => `
      <tr>
        <td class="row-num-col">${idx + 1}</td>
        <td><input class="cell-input ocr-cell-x" value="${escapeAttr(lbl)}" /></td>
        <td><input class="cell-input ocr-cell-y" value="${escapeAttr(val)}" /></td>
        <td><button class="btn btn-sm ocr-del-row" type="button" title="Remove row">×</button></td>
      </tr>`
    )
    .join("");
  renumberRows(tbody);
}

function renumberRows(tbody) {
  tbody.querySelectorAll("tr").forEach((tr, idx) => {
    const numCell = tr.querySelector(".row-num-col");
    if (numCell) numCell.textContent = String(idx + 1);
  });
}

function createSampleChartPngFile() {
  return new Promise((resolve) => {
    const canvas = document.createElement("canvas");
    canvas.width = 560;
    canvas.height = 300;
    const ctx = canvas.getContext("2d");

    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.fillStyle = "#1E2927";
    ctx.font = "bold 22px Arial, sans-serif";
    ctx.fillText("Q1-Q4 Revenue Summary", 40, 36);

    const rows = [
      ["Q1", 50],
      ["Q2", 52],
      ["Q3", 53],
      ["Q4", 55],
    ];

    ctx.font = "bold 20px Arial, sans-serif";
    rows.forEach(([label, val], idx) => {
      const y = 92 + idx * 46;
      ctx.fillStyle = "#1E2927";
      ctx.fillText(`${label}  ${val}`, 54, y);
      ctx.fillStyle = "#477F78";
      ctx.fillRect(190, y - 18, (val - 45) * 26, 22);
    });

    canvas.toBlob((blob) => {
      resolve(new File([blob], "sample_ocr_chart.png", { type: "image/png" }));
    }, "image/png");
  });
}

export function initOcrWorkspace(onTableCommitted, onTimelineStep, onImageAnalyzed = null) {
  const dropzone = document.getElementById("ocrDropzone");
  const fileInput = document.getElementById("ocrImageInput");
  const progressWrap = document.getElementById("ocrProgressWrap");
  const progressBar = document.getElementById("ocrProgressBar");
  const statusLabel = document.getElementById("ocrStatusLabel");
  const percentLabel = document.getElementById("ocrPercentLabel");
  const previewImg = document.getElementById("ocrImagePreview");
  const rawDetails = document.getElementById("ocrRawTextDetails");
  const rawPre = document.getElementById("ocrRawText");
  const tbody = document.getElementById("ocrTableBody");
  const addRowBtn = document.getElementById("ocrAddRowBtn");
  const commitBtn = document.getElementById("ocrCommitTableBtn");
  const demoPngBtn = document.getElementById("ocrDemoPngBtn");
  const chartOnlyBtn = document.getElementById("ocrChartOnlyBtn");
  const headerX = document.getElementById("ocrHeaderX");
  const headerY = document.getElementById("ocrHeaderY");

  if (!dropzone || !tbody) return;

  let lastImageFile = null;
  let lastOcrText = "";

  async function processImageFile(file) {
    if (!file) return;
    lastImageFile = file;
    lastOcrText = "";
    if (onTimelineStep) onTimelineStep("recognition");

    const objectUrl = URL.createObjectURL(file);
    previewImg.src = objectUrl;
    previewImg.classList.remove("hidden");

    progressWrap.classList.remove("hidden");
    progressBar.style.width = "10%";
    statusLabel.textContent = "Loading Tesseract.js OCR...";
    percentLabel.textContent = "10%";

    let text = "";
    if (typeof Tesseract === "undefined") {
      statusLabel.textContent = "Tesseract.js CDN unavailable offline — running image pixel audit & manual table.";
      percentLabel.textContent = "—";
    } else {
      try {
        const result = await Tesseract.recognize(file, "eng", {
          logger: (m) => {
            if (m.status) statusLabel.textContent = m.status;
            if (typeof m.progress === "number") {
              const pct = Math.round(m.progress * 100);
              progressBar.style.width = `${pct}%`;
              percentLabel.textContent = `${pct}%`;
            }
          },
        });
        text = result?.data?.text || "";
        lastOcrText = text;
        rawPre.textContent = text || "(No text recognized)";
        rawDetails.classList.remove("hidden");

        const parsedRows = parseOcrChartText(text);
        if (parsedRows.length > 0) {
          renderEditableRows(tbody, parsedRows);
          statusLabel.textContent = `Extracted ${parsedRows.length} row(s). Correct any values or run Chart-Only Audit.`;
        } else {
          statusLabel.textContent = "No structured label/value pairs matched automatically — edit rows manually or run Chart-Only Audit.";
        }
        progressBar.style.width = "100%";
        percentLabel.textContent = "100%";
      } catch (err) {
        statusLabel.textContent = `OCR error: ${err?.message || err}. Running visual image audit.`;
      }
    }

    if (onImageAnalyzed) {
      await onImageAnalyzed(file, text);
    }
  }

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    processImageFile(e.dataTransfer.files[0]);
  });

  fileInput.addEventListener("change", (e) => processImageFile(e.target.files[0]));

  if (demoPngBtn) {
    demoPngBtn.addEventListener("click", async () => {
      const file = await createSampleChartPngFile();
      await processImageFile(file);
    });
  }

  if (chartOnlyBtn) {
    chartOnlyBtn.addEventListener("click", async () => {
      if (!lastImageFile) {
        const file = await createSampleChartPngFile();
        await processImageFile(file);
      } else if (onImageAnalyzed) {
        await onImageAnalyzed(lastImageFile, lastOcrText);
      }
    });
  }

  addRowBtn.addEventListener("click", () => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="row-num-col"></td>
      <td><input class="cell-input ocr-cell-x" value="" placeholder="Label" /></td>
      <td><input class="cell-input ocr-cell-y" value="" placeholder="Value" /></td>
      <td><button class="btn btn-sm ocr-del-row" type="button" title="Remove row">×</button></td>
    `;
    tbody.appendChild(tr);
    renumberRows(tbody);
  });

  tbody.addEventListener("click", (e) => {
    if (e.target.classList.contains("ocr-del-row")) {
      const rows = tbody.querySelectorAll("tr");
      if (rows.length > 1) {
        e.target.closest("tr").remove();
        renumberRows(tbody);
      }
    }
  });

  commitBtn.addEventListener("click", async () => {
    const rows = [];
    tbody.querySelectorAll("tr").forEach((tr) => {
      const inputs = tr.querySelectorAll("input");
      const xVal = (inputs[0]?.value || "").trim();
      const yVal = (inputs[1]?.value || "").trim();
      if (xVal !== "" || yVal !== "") {
        rows.push([xVal, yVal]);
      }
    });

    await onTableCommitted({
      filename: "ocr_corrected_chart.csv",
      headers: [headerX.value.trim() || "Label", headerY.value.trim() || "Value"],
      rows,
      source: "ocr_table",
    });
  });
}
