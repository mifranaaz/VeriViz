(() => {
  function findNearbyCaption(el) {
    const fig = el.closest("figure");
    if (fig) {
      const cap = fig.querySelector("figcaption");
      if (cap && cap.innerText.trim()) return cap.innerText.trim().slice(0, 280);
    }
    const parent = el.parentElement;
    if (parent) {
      const heading = parent.querySelector("h1, h2, h3, h4, .chart-title, .title");
      if (heading && heading.innerText.trim()) return heading.innerText.trim().slice(0, 280);
    }
    return el.getAttribute("aria-label") || el.getAttribute("alt") || "";
  }

  async function svgToPngDataUrl(svgEl, width, height) {
    const clone = svgEl.cloneNode(true);
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    const svgStr = new XMLSerializer().serializeToString(clone);
    const blob = new Blob([svgStr], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    try {
      const img = new Image();
      img.src = url;
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = reject;
      });
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(320, Math.min(1200, Math.round(width)));
      canvas.height = Math.max(200, Math.min(900, Math.round(height)));
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#FFFFFF";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/png");
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function imgToPngDataUrl(imgEl) {
    if (imgEl.src && imgEl.src.startsWith("data:image/")) {
      return imgEl.src;
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.min(1200, imgEl.naturalWidth || imgEl.width);
    canvas.height = Math.min(900, imgEl.naturalHeight || imgEl.height);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(imgEl, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png");
  }

  window.__verivizScanCharts = async function () {
    const detected = [];
    const seen = new Set();

    // 1. Canvas elements (Chart.js, ECharts, Highcharts canvas, etc.)
    document.querySelectorAll("canvas").forEach((canvas, idx) => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width < 160 || rect.height < 110) return;
      try {
        const dataUrl = canvas.toDataURL("image/png");
        if (!dataUrl || seen.has(dataUrl)) return;
        seen.add(dataUrl);
        detected.push({
          id: `canvas_${idx}`,
          kind: "canvas",
          width: Math.round(rect.width),
          height: Math.round(rect.height),
          caption: findNearbyCaption(canvas),
          dataUrl,
        });
      } catch (_e) {
        // Cross-origin tainted canvas skipped cleanly
      }
    });

    // 2. Large SVG charts (D3, Recharts, Vega, Plotly)
    const svgs = Array.from(document.querySelectorAll("svg"));
    for (let i = 0; i < svgs.length; i++) {
      const svg = svgs[i];
      const rect = svg.getBoundingClientRect();
      if (rect.width < 200 || rect.height < 130) continue;
      try {
        const dataUrl = await svgToPngDataUrl(svg, rect.width, rect.height);
        if (seen.has(dataUrl)) continue;
        seen.add(dataUrl);
        detected.push({
          id: `svg_${i}`,
          kind: "svg",
          width: Math.round(rect.width),
          height: Math.round(rect.height),
          caption: findNearbyCaption(svg),
          dataUrl,
        });
      } catch (_e) {
        // Skip unserializable external SVG references
      }
    }

    // 3. Raster chart images
    const imgs = Array.from(document.querySelectorAll("img"));
    for (let i = 0; i < imgs.length; i++) {
      const img = imgs[i];
      const rect = img.getBoundingClientRect();
      if (rect.width < 200 || rect.height < 130) continue;
      try {
        const dataUrl = await imgToPngDataUrl(img);
        if (seen.has(dataUrl)) continue;
        seen.add(dataUrl);
        detected.push({
          id: `img_${i}`,
          kind: "image",
          width: Math.round(rect.width),
          height: Math.round(rect.height),
          caption: findNearbyCaption(img),
          dataUrl,
        });
      } catch (_e) {
        // Cross-origin image without CORS skipped cleanly
      }
    }

    return {
      pageUrl: window.location.href,
      pageTitle: document.title,
      charts: detected.slice(0, 12),
    };
  };
})();
