const PALETTE = {
  primary: "#477F78",
  primaryFill: "rgba(71, 127, 120, 0.78)",
  primarySoft: "rgba(71, 127, 120, 0.16)",
  secondary: "#7B9F99",
  secondaryFill: "rgba(184, 220, 212, 0.85)",
  slate: "#5B7470",
  amber: "#C98D32",
  coral: "#B84A39",
  coralFill: "rgba(184, 74, 57, 0.16)",
  pieColors: ["#477F78", "#7EA8A1", "#B8DCD4", "#91A39E", "#C98D32", "#B84A39", "#5C7672"],
};

const editorial3DPlugin = {
  id: "editorial3D",
  beforeDatasetsDraw(chart, _args, pluginOptions) {
    if (!pluginOptions || !pluginOptions.enabled) return;
    const { ctx, chartArea } = chart;
    if (!chartArea) return;
    const type = chart.config.type;

    if (type === "pie" || type === "doughnut") {
      const meta = chart.getDatasetMeta(0);
      if (!meta || !meta.data.length) return;
      ctx.save();
      const depth = 16;
      meta.data.forEach((arc) => {
        const props = arc.getProps(["x", "y", "startAngle", "endAngle", "outerRadius", "innerRadius"], true);
        for (let d = depth; d >= 1; d -= 2) {
          ctx.beginPath();
          ctx.arc(props.x, props.y + d, props.outerRadius, props.startAngle, props.endAngle);
          if (props.innerRadius > 0) {
            ctx.arc(props.x, props.y + d, props.innerRadius, props.endAngle, props.startAngle, true);
          } else {
            ctx.lineTo(props.x, props.y + d);
          }
          ctx.closePath();
          ctx.fillStyle = "rgba(39, 59, 57, 0.08)";
          ctx.fill();
        }
      });
      ctx.restore();
    }
  },
  afterDatasetsDraw(chart, _args, pluginOptions) {
    if (!pluginOptions || !pluginOptions.enabled) return;
    const { ctx } = chart;
    const type = chart.config.type;

    if (type === "bar") {
      const meta = chart.getDatasetMeta(0);
      if (!meta || !meta.data.length) return;
      const dx = 9;
      const dy = -7;
      ctx.save();
      meta.data.forEach((bar) => {
        const { x, y, base, width } = bar.getProps(["x", "y", "base", "width"], true);
        const left = x - width / 2;
        const right = x + width / 2;
        const top = Math.min(y, base);
        const bottom = Math.max(y, base);

        ctx.beginPath();
        ctx.moveTo(left, top);
        ctx.lineTo(left + dx, top + dy);
        ctx.lineTo(right + dx, top + dy);
        ctx.lineTo(right, top);
        ctx.closePath();
        ctx.fillStyle = "rgba(184, 220, 212, 0.85)";
        ctx.fill();
        ctx.strokeStyle = "rgba(39, 59, 57, 0.2)";
        ctx.stroke();

        ctx.beginPath();
        ctx.moveTo(right, top);
        ctx.lineTo(right + dx, top + dy);
        ctx.lineTo(right + dx, bottom + dy);
        ctx.lineTo(right, bottom);
        ctx.closePath();
        ctx.fillStyle = "rgba(39, 59, 57, 0.25)";
        ctx.fill();
      });
      ctx.restore();
    } else if (type === "line") {
      const { chartArea } = chart;
      if (!chartArea) return;
      ctx.save();
      ctx.strokeStyle = "rgba(184, 74, 57, 0.4)";
      ctx.strokeRect(chartArea.left + 8, chartArea.top - 6, chartArea.width, chartArea.height);
      ctx.restore();
    }
  },
};

const editorialHighlightPlugin = {
  id: "editorialHighlight",
  afterDatasetsDraw(chart, _args, pluginOptions) {
    const highlight = pluginOptions?.highlight;
    if (!highlight || highlight.kind === "none") return;
    const { ctx, chartArea, scales } = chart;
    if (!chartArea) return;

    ctx.save();
    const kind = highlight.kind;

    if (kind === "truncated_axis" || kind === "inverted_axis") {
      const xStart = Math.max(4, chartArea.left - 44);
      const width = chartArea.left - xStart + 6;
      ctx.fillStyle = "rgba(184, 74, 57, 0.14)";
      ctx.strokeStyle = "#B84A39";
      ctx.lineWidth = 1.8;
      ctx.fillRect(xStart, chartArea.top, width, chartArea.height);
      ctx.strokeRect(xStart, chartArea.top, width, chartArea.height);

      ctx.fillStyle = "rgba(184, 74, 57, 0.10)";
      ctx.fillRect(chartArea.left, chartArea.bottom - 14, chartArea.width, 14);
    } else if (kind === "dual_axis") {
      ctx.fillStyle = "rgba(201, 141, 50, 0.14)";
      ctx.strokeStyle = "#A86D20";
      ctx.lineWidth = 1.6;
      ctx.fillRect(Math.max(4, chartArea.left - 36), chartArea.top, 40, chartArea.height);
      ctx.strokeRect(Math.max(4, chartArea.left - 36), chartArea.top, 40, chartArea.height);
      ctx.fillRect(chartArea.right - 4, chartArea.top, 40, chartArea.height);
      ctx.strokeRect(chartArea.right - 4, chartArea.top, 40, chartArea.height);
    } else if (kind === "lie_factor" || kind === "claim_points") {
      const meta = chart.getDatasetMeta(0);
      const indices = highlight.indices || [];
      const points = [];
      indices.forEach((idx) => {
        const el = meta?.data?.[idx];
        if (!el) return;
        const props = el.getProps(["x", "y", "width", "base"], true);
        points.push(props);
        ctx.strokeStyle = "#B84A39";
        ctx.lineWidth = 2.5;
        ctx.fillStyle = "rgba(184, 74, 57, 0.18)";
        if (props.width) {
          const h = Math.abs((props.base ?? chartArea.bottom) - props.y);
          const top = Math.min(props.y, props.base ?? chartArea.bottom);
          ctx.fillRect(props.x - props.width / 2 - 3, top - 3, props.width + 6, h + 6);
          ctx.strokeRect(props.x - props.width / 2 - 3, top - 3, props.width + 6, h + 6);
        } else {
          ctx.beginPath();
          ctx.arc(props.x, props.y, 10, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        }
      });
      if (points.length === 2) {
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = "#B84A39";
        ctx.beginPath();
        ctx.moveTo(points[0].x, points[0].y);
        ctx.lineTo(points[1].x, points[1].y);
        ctx.stroke();
      }
    } else if (kind === "uneven_intervals") {
      if (scales?.x) {
        ctx.fillStyle = "rgba(201, 141, 50, 0.14)";
        ctx.strokeStyle = "#A86D20";
        ctx.lineWidth = 1.5;
        ctx.fillRect(chartArea.left, chartArea.bottom, chartArea.width, 28);
        ctx.strokeRect(chartArea.left, chartArea.bottom, chartArea.width, 28);
      }
    } else if (kind === "pie_slices") {
      const meta = chart.getDatasetMeta(0);
      const indices = highlight.indices?.length ? highlight.indices : meta.data.map((_, i) => i);
      indices.forEach((idx) => {
        const arc = meta?.data?.[idx];
        if (!arc) return;
        const p = arc.getProps(["x", "y", "startAngle", "endAngle", "outerRadius"], true);
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.arc(p.x, p.y, p.outerRadius + 4, p.startAngle, p.endAngle);
        ctx.closePath();
        ctx.strokeStyle = "#B84A39";
        ctx.lineWidth = 3;
        ctx.stroke();
      });
    } else if (kind === "effect_3d" || kind === "chosen_window" || kind === "missing_labels") {
      ctx.strokeStyle = kind === "effect_3d" ? "#A86D20" : "#B84A39";
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(chartArea.left + 2, chartArea.top + 2, chartArea.width - 4, chartArea.height - 4);
    }

    ctx.restore();
  },
};

const directDataLabelsPlugin = {
  id: "directDataLabels",
  afterDatasetsDraw(chart, _args, pluginOptions) {
    if (!pluginOptions || !pluginOptions.enabled) return;
    const { ctx } = chart;
    const type = chart.config.type;
    const ds = chart.data.datasets[0];
    const meta = chart.getDatasetMeta(0);
    if (!ds || !meta || !meta.data.length) return;

    ctx.save();
    ctx.font = "600 11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";

    meta.data.forEach((el, idx) => {
      const rawVal = ds.data[idx];
      const val = typeof rawVal === "object" && rawVal !== null ? rawVal.y : rawVal;
      if (val == null || Number.isNaN(val)) return;
      const text = Number.isInteger(val) ? String(val) : Number(val).toFixed(1);

      if (type === "pie" || type === "doughnut") {
        const p = el.getProps(["x", "y", "startAngle", "endAngle", "outerRadius", "innerRadius"], true);
        const mid = (p.startAngle + p.endAngle) / 2;
        const rad = p.innerRadius + (p.outerRadius - p.innerRadius) * 0.62;
        const tx = p.x + Math.cos(mid) * rad;
        const ty = p.y + Math.sin(mid) * rad;
        ctx.fillStyle = "#FFFFFF";
        ctx.fillText(text, tx, ty);
      } else {
        const p = el.getProps(["x", "y"], true);
        ctx.fillStyle = "#273B39";
        ctx.fillText(text, p.x, p.y - 10);
      }
    });
    ctx.restore();
  },
};

const boxWhiskerPlugin = {
  id: "boxWhisker",
  afterDatasetsDraw(chart, _args, pluginOptions) {
    const groups = pluginOptions?.groups;
    if (!Array.isArray(groups) || !groups.length) return;
    const { ctx, scales } = chart;
    const meta = chart.getDatasetMeta(0);
    const yScale = scales?.y;
    if (!yScale || !meta?.data?.length) return;

    ctx.save();
    ctx.strokeStyle = "#273B39";
    ctx.lineWidth = 2;

    meta.data.forEach((bar, idx) => {
      const g = groups[idx];
      if (!g) return;
      const p = bar.getProps(["x", "width"], true);
      const yMinPx = yScale.getPixelForValue(g.min);
      const yMaxPx = yScale.getPixelForValue(g.max);
      const yQ1Px = yScale.getPixelForValue(g.q1);
      const yQ3Px = yScale.getPixelForValue(g.q3);
      const yMedPx = yScale.getPixelForValue(g.median);
      const capW = Math.min(18, (p.width || 24) * 0.45);

      // Upper & lower whiskers
      ctx.beginPath();
      ctx.moveTo(p.x, yQ3Px);
      ctx.lineTo(p.x, yMaxPx);
      ctx.moveTo(p.x - capW, yMaxPx);
      ctx.lineTo(p.x + capW, yMaxPx);

      ctx.moveTo(p.x, yQ1Px);
      ctx.lineTo(p.x, yMinPx);
      ctx.moveTo(p.x - capW, yMinPx);
      ctx.lineTo(p.x + capW, yMinPx);
      ctx.stroke();

      // Median line
      ctx.strokeStyle = "#FFFFFF";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(p.x - (p.width || 24) / 2 + 2, yMedPx);
      ctx.lineTo(p.x + (p.width || 24) / 2 - 2, yMedPx);
      ctx.stroke();
      ctx.strokeStyle = "#273B39";
      ctx.lineWidth = 2;
    });
    ctx.restore();
  },
};

export function renderChart(canvas, payload, options = {}) {
  if (!canvas || typeof Chart === "undefined") return null;

  const existing = Chart.getChart(canvas);
  if (existing) {
    existing.destroy();
  }

  const projectorMode = Boolean(options.projectorMode);
  const animated = options.animated !== false;
  const highlight = options.highlight || { kind: "none" };
  const isPie = payload.chart_type === "pie";
  const isLinearX = !isPie && payload.x_scale_type === "linear" && Array.isArray(payload.x_numeric_or_time);

  const customPalette = Array.isArray(options.paletteOverride) && options.paletteOverride.length
    ? options.paletteOverride
    : null;
  const tickColor = options.tickColor || "#273B39";
  const fontSize = options.fontSizePx || (projectorMode ? 12 : 11);
  const directLabels = Boolean(options.directLabels);
  const distinctPatterns = Boolean(options.distinctPatterns);

  const datasets = [];
  if (isPie) {
    const sliceColors = customPalette || PALETTE.pieColors;
    datasets.push({
      label: payload.y_label,
      data: payload.values,
      backgroundColor: payload.values.map((_, i) => sliceColors[i % sliceColors.length]),
      borderColor: "#FFFFFF",
      borderWidth: 2,
    });
  } else {
    const primaryData = isLinearX
      ? payload.values.map((v, idx) => ({ x: payload.x_numeric_or_time[idx], y: v }))
      : payload.values;

    const isMisleadingStyle = Boolean(options.isOriginal);
    const primaryHex = customPalette ? customPalette[0] : (isMisleadingStyle ? "#4E6763" : PALETTE.primary);
    datasets.push({
      label: payload.y_label,
      data: primaryData,
      yAxisID: "y",
      backgroundColor:
        payload.chart_type === "bar"
          ? customPalette ? primaryHex : isMisleadingStyle ? "rgba(91, 116, 112, 0.85)" : PALETTE.primaryFill
          : PALETTE.primarySoft,
      borderColor: primaryHex,
      borderWidth: projectorMode ? 3 : 2,
      borderRadius: payload.chart_type === "bar" && !payload.is_3d ? 6 : 0,
      tension: 0.2,
      pointRadius: payload.chart_type === "line" ? (projectorMode ? 5 : 4) : 0,
      pointStyle: distinctPatterns ? "circle" : undefined,
      pointBackgroundColor: primaryHex,
    });

    if (payload.dual_axis && Array.isArray(payload.y2_values)) {
      const y2Data = isLinearX
        ? payload.y2_values.map((v, idx) => ({ x: payload.x_numeric_or_time[idx], y: v }))
        : payload.y2_values;
      const secHex = customPalette && customPalette[1] ? customPalette[1] : PALETTE.amber;
      datasets.push({
        label: payload.y2_label || "Secondary Series",
        data: y2Data,
        type: "line",
        yAxisID: "y1",
        borderColor: secHex,
        borderDash: distinctPatterns ? [6, 3] : undefined,
        backgroundColor: "rgba(201, 141, 50, 0.12)",
        borderWidth: 2,
        tension: 0.2,
        pointStyle: distinctPatterns ? "triangle" : "circle",
        pointRadius: 4,
      });
    }

    if (Array.isArray(payload.trendline_all)) {
      const trendData = isLinearX
        ? payload.trendline_all.map((v, idx) => ({ x: payload.x_numeric_or_time[idx], y: v }))
        : payload.trendline_all;
      datasets.push({
        label: "Full Dataset Trend",
        data: trendData,
        type: "line",
        yAxisID: "y",
        borderColor: "#B84A39",
        borderDash: [6, 4],
        borderWidth: 2,
        pointRadius: 0,
        fill: false,
      });
    }
  }

  const scales = {};
  if (!isPie) {
    scales.x = {
      type: isLinearX ? "linear" : "category",
      grid: { color: "rgba(229, 234, 229, 0.65)" },
      ticks: {
        color: tickColor,
        font: { size: fontSize },
        callback: isLinearX
          ? (val) => {
              const idx = payload.x_numeric_or_time.findIndex((num) => Math.abs(num - val) < 1e-6);
              if (idx >= 0) return payload.labels[idx];
              if (payload.x_origin_iso) {
                const originMs = Date.parse(`${payload.x_origin_iso}T00:00:00Z`);
                if (!Number.isNaN(originMs)) {
                  return new Date(originMs + val * 86400000).toISOString().slice(0, 10);
                }
              }
              return Number.isInteger(val) ? String(val) : Number(val).toFixed(1);
            }
          : undefined,
      },
    };
    scales.y = {
      type: "linear",
      position: "left",
      reverse: Boolean(payload.inverted_axis),
      beginAtZero: Boolean(payload.begin_at_zero) && payload.y_min == null,
      min: payload.y_min != null ? payload.y_min : undefined,
      max: payload.y_max != null ? payload.y_max : undefined,
      grid: { color: "rgba(229, 234, 229, 0.9)" },
      ticks: {
        color: tickColor,
        font: { size: fontSize },
        stepSize: options.stepSize || undefined,
      },
      title: {
        display: true,
        text: payload.y_label,
        color: tickColor,
        font: { size: Math.max(11, fontSize), weight: "600" },
      },
    };
    if (payload.dual_axis) {
      scales.y1 = {
        type: "linear",
        position: "right",
        grid: { drawOnChartArea: false },
        ticks: { color: customPalette?.[1] || "#A86D20", font: { size: fontSize } },
        title: {
          display: true,
          text: payload.y2_label || "Secondary Axis",
          color: customPalette?.[1] || "#A86D20",
          font: { size: Math.max(11, fontSize), weight: "600" },
        },
      };
    }
  }

  return new Chart(canvas, {
    type: payload.chart_type,
    data: {
      labels: isLinearX ? undefined : payload.labels,
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: animated ? { duration: 240 } : false,
      layout: {
        padding: payload.is_3d ? { top: 14, right: 16, bottom: 16, left: 6 } : { top: 18, right: 10, bottom: 6, left: 6 },
      },
      plugins: {
        title: options.chartTitle
          ? {
              display: true,
              text: options.chartTitle,
              color: "#273B39",
              font: { size: 14, weight: "700" },
            }
          : { display: false },
        legend: {
          display: options.legendVisible ?? (isPie || datasets.length > 1),
          position: "bottom",
          labels: { color: "#273B39", boxWidth: 12, font: { size: Math.max(11.5, fontSize) } },
        },
        tooltip: {
          backgroundColor: "#273B39",
          titleFont: { size: 12 },
          bodyFont: { size: 12 },
        },
        editorial3D: { enabled: Boolean(payload.is_3d) },
        editorialHighlight: { highlight },
        directDataLabels: { enabled: directLabels },
      },
      scales,
    },
    plugins: [editorial3DPlugin, editorialHighlightPlugin, directDataLabelsPlugin],
  });
}

export function renderExtendedChart(stageEl, spec) {
  if (!stageEl || !spec) return null;

  if (spec.chart_type === "heatmap") {
    const rows = spec.row_labels || [];
    const cols = spec.col_labels || [];
    const mat = spec.matrix || [];
    const flat = mat.flat().filter((v) => v != null);
    const minV = flat.length ? Math.min(...flat) : 0;
    const maxV = flat.length ? Math.max(...flat) : 1;
    const span = maxV - minV || 1;

    const head = cols.map((c) => `<th>${String(c)}</th>`).join("");
    const body = rows
      .map((rLabel, ri) => {
        const tds = cols
          .map((_, ci) => {
            const v = mat[ri]?.[ci];
            if (v == null) return `<td class="heatmap-cell" style="background:#F7F8F5;color:#93A09B;">—</td>`;
            const norm = (v - minV) / span;
            const alpha = (0.12 + norm * 0.68).toFixed(2);
            const fg = norm > 0.55 ? "#FFFFFF" : "#273B39";
            return `<td class="heatmap-cell" style="background:rgba(71,127,120,${alpha});color:${fg};">${v}</td>`;
          })
          .join("");
        return `<tr><th>${String(rLabel)}</th>${tds}</tr>`;
      })
      .join("");

    stageEl.innerHTML = `
      <div class="table-wrap" style="max-height:290px;">
        <table>
          <thead><tr><th>${spec.value_label || ""}</th>${head}</tr></thead>
          <tbody>${body}</tbody>
        </table>
      </div>
    `;
    return null;
  }

  stageEl.innerHTML = `<canvas></canvas>`;
  const canvas = stageEl.querySelector("canvas");
  if (!canvas || typeof Chart === "undefined") return null;

  const t = spec.chart_type;
  if (t === "scatter") {
    return new Chart(canvas, {
      type: "scatter",
      data: {
        datasets: [
          {
            label: `${spec.y_label} vs ${spec.x_label}`,
            data: spec.points || [],
            backgroundColor: "rgba(71, 127, 120, 0.78)",
            borderColor: "#1F4E48",
            pointRadius: 5,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom" },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const raw = ctx.raw || {};
                return `${raw.label || ""}: (${raw.x}, ${raw.y})`;
              },
            },
          },
        },
        scales: {
          x: { title: { display: true, text: spec.x_label, color: "#75827D" } },
          y: { title: { display: true, text: spec.y_label, color: "#75827D" } },
        },
      },
    });
  }

  if (t === "box") {
    const groups = spec.groups || [];
    return new Chart(canvas, {
      type: "bar",
      data: {
        labels: groups.map((g) => `${g.label} (n=${g.n})`),
        datasets: [
          {
            label: `${spec.y_label} IQR (Q1–Q3)`,
            data: groups.map((g) => [g.q1, g.q3]),
            backgroundColor: "rgba(71, 127, 120, 0.72)",
            borderColor: "#273B39",
            borderWidth: 1.5,
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom" },
          boxWhisker: { groups },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const g = groups[ctx.dataIndex];
                return `Min ${g.min} | Q1 ${g.q1} | Median ${g.median} | Q3 ${g.q3} | Max ${g.max}`;
              },
            },
          },
        },
        scales: {
          y: { title: { display: true, text: spec.y_label, color: "#75827D" } },
        },
      },
      plugins: [boxWhiskerPlugin],
    });
  }

  if (t === "donut") {
    return new Chart(canvas, {
      type: "doughnut",
      data: {
        labels: spec.labels || [],
        datasets: [
          {
            label: spec.y_label || "Share",
            data: spec.values || [],
            backgroundColor: ["#1F4E48", "#B84A39", "#2B5B84", "#8F5A00", "#5C4B8A", "#7EA8A1"],
            borderColor: "#FFFFFF",
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: "bottom" },
          directDataLabels: { enabled: true },
        },
      },
      plugins: [directDataLabelsPlugin],
    });
  }

  const isArea = t === "area";
  const chartType = t === "histogram" ? "bar" : isArea ? "line" : t;
  return new Chart(canvas, {
    type: chartType,
    data: {
      labels: spec.labels || [],
      datasets: [
        {
          label: spec.y_label || "Value",
          data: spec.values || [],
          backgroundColor: isArea ? "rgba(71, 127, 120, 0.24)" : "rgba(71, 127, 120, 0.80)",
          borderColor: "#477F78",
          borderWidth: 2,
          fill: isArea,
          tension: isArea || t === "line" ? 0.2 : 0,
          barPercentage: t === "histogram" ? 0.96 : 0.72,
          categoryPercentage: t === "histogram" ? 0.96 : 0.8,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom" } },
      scales: {
        y: {
          beginAtZero: true,
          title: { display: true, text: spec.y_label || "Value", color: "#75827D" },
        },
      },
    },
  });
}

export function renderUncertaintyChart(canvas, unc) {
  if (!canvas || !unc || typeof Chart === "undefined") return null;
  const existing = Chart.getChart(canvas);
  if (existing) existing.destroy();

  const labels = unc.labels || [];
  const vals = unc.values || [];
  const outlierRows = new Set((unc.outliers || []).map((o) => o.row_number - 1));

  const pointColors = vals.map((v, idx) =>
    outlierRows.has(idx) ? "#B84A39" : "#477F78"
  );
  const pointRadii = vals.map((v, idx) =>
    v == null ? 0 : outlierRows.has(idx) ? 7 : 4
  );

  const datasets = [
    {
      label: unc.column_name,
      data: vals,
      borderColor: "#477F78",
      backgroundColor: "rgba(71, 127, 120, 0.14)",
      pointBackgroundColor: pointColors,
      pointBorderColor: "#FFFFFF",
      pointBorderWidth: 1.5,
      pointRadius: pointRadii,
      tension: 0.15,
      spanGaps: false,
    },
  ];

  if (unc.mean != null) {
    datasets.push({
      label: `Mean (${unc.mean})`,
      data: labels.map(() => unc.mean),
      borderColor: "#273B39",
      borderDash: [5, 4],
      borderWidth: 1.5,
      pointRadius: 0,
      fill: false,
    });
  }

  if (unc.ci_95_lower != null && unc.ci_95_upper != null) {
    datasets.push({
      label: "95% CI Upper",
      data: labels.map(() => unc.ci_95_upper),
      borderColor: "rgba(71, 127, 120, 0.45)",
      borderWidth: 1,
      pointRadius: 0,
      fill: "+1",
      backgroundColor: "rgba(184, 220, 212, 0.35)",
    });
    datasets.push({
      label: "95% CI Lower",
      data: labels.map(() => unc.ci_95_lower),
      borderColor: "rgba(71, 127, 120, 0.45)",
      borderWidth: 1,
      pointRadius: 0,
      fill: false,
    });
  }

  return new Chart(canvas, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } },
      },
      scales: {
        y: {
          title: { display: true, text: unc.column_name, color: "#75827D" },
        },
      },
    },
  });
}

export function renderMiniSparklineSvg(values, chartType = "bar") {
  if (!Array.isArray(values) || values.length === 0) {
    return `<svg width="78" height="44" viewBox="0 0 78 44"></svg>`;
  }
  const w = 78;
  const h = 44;
  if (chartType === "pie" || chartType === "donut") {
    return `<svg width="78" height="44" viewBox="0 0 78 44" aria-hidden="true">
      <circle cx="39" cy="22" r="15" fill="#B8DCD4"/>
      <path d="M39 22 L39 7 A15 15 0 0 1 53 28 Z" fill="#477F78"/>
      <path d="M39 22 L53 28 A15 15 0 0 1 28 32 Z" fill="#75827D"/>
    </svg>`;
  }
  const min = Math.min(...values, 0);
  const max = Math.max(...values, 1);
  const span = max - min || 1;

  if (chartType === "bar" || chartType === "histogram" || chartType === "box") {
    const bw = Math.max(4, Math.floor((w - 12) / values.length) - 2);
    const bars = values
      .slice(0, 8)
      .map((v, idx) => {
        const bh = Math.max(3, ((v - min) / span) * (h - 10));
        const x = 6 + idx * (bw + 2);
        const y = h - 5 - bh;
        return `<rect x="${x}" y="${y.toFixed(1)}" width="${bw}" height="${bh.toFixed(1)}" rx="1.5" fill="#477F78" opacity="0.85"/>`;
      })
      .join("");
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">${bars}</svg>`;
  }

  const pts = values
    .slice(0, 12)
    .map((v, idx, arr) => {
      const x = 6 + (arr.length === 1 ? 30 : (idx / (arr.length - 1)) * (w - 12));
      const y = h - 6 - ((v - min) / span) * (h - 12);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
    <polyline fill="none" stroke="#477F78" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/>
  </svg>`;
}
