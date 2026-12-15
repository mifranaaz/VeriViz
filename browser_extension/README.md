# VeriViz Browser Chart Auditor Extension

Inspect `<canvas>`, `<svg>`, and `<img>` charts on any website and send them directly to your local VeriViz AI workbench.

## Installation (Chrome / Edge / Brave)

1. Start the VeriViz server (`python -m uvicorn main:app --reload --port 8000`).
2. Open `chrome://extensions` (or `edge://extensions`).
3. Enable **Developer mode**.
4. Click **Load unpacked** and select the `browser_extension/` folder inside VeriViz.
5. Navigate to any webpage containing charts, click the **VeriViz Browser Chart Auditor** extension icon, and click **Audit** on any discovered chart.
