// Interactive SVG line charts for the Aurora measurements: 2px lines, ring-
// wrapped markers, hairline grid, a crosshair that snaps to the nearest process
// count, and a tooltip listing every series. Text uses ink colours only.

const SVG = "http://www.w3.org/2000/svg";

function svg(tag, attrs = {}, parent) {
  const node = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.append(node);
  return node;
}

export const fmt = {
  int: v => Math.round(v).toLocaleString("en-US"),
  ranks: v => (v >= 1000 ? (v / 1000).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "K" : String(v)),
  pct: v => (v * 100).toFixed(0) + "%",
  pct1: v => (v * 100).toFixed(1) + "%",
  sec: v => (v >= 10 ? v.toFixed(1) : v >= 1 ? v.toFixed(2) : v.toFixed(3)) + " s",
  speedup: v => (v >= 100 ? Math.round(v) : v.toFixed(1)) + "×",
  halo: v => (v >= 1 ? v.toFixed(1) : v >= 0.1 ? v.toFixed(2) : v.toFixed(3)) + " %",
};

function scale(domain, range, log) {
  const [d0, d1] = log ? domain.map(Math.log10) : domain;
  const f = v => range[0] + ((log ? Math.log10(v) : v) - d0) / (d1 - d0) * (range[1] - range[0]);
  return f;
}

/**
 * spec: { series: [{name, color, points: [{x, y, row}]}], x: {log, ticks, format, title, domain},
 *         y: {log, ticks, format, title, domain}, ideal?: x => y, idealLabel?, marker?: {x, label},
 *         head: (x, rows) => string, height }
 */
export function lineChart(container, spec) {
  container.textContent = "";
  const legend = document.createElement("div");
  legend.className = "chart-legend";
  for (const s of spec.series) {
    const item = document.createElement("span");
    const key = document.createElement("i");
    key.className = "key";
    key.style.background = s.color;
    item.append(key, document.createTextNode(s.name));
    legend.append(item);
  }
  if (spec.ideal) {
    const item = document.createElement("span");
    const key = document.createElement("i");
    key.className = "key";
    key.style.background = "var(--axis)";
    item.append(key, document.createTextNode(spec.idealLabel || "Ideal"));
    legend.append(item);
  }
  container.append(legend);

  const holder = document.createElement("div");
  holder.style.position = "relative";
  container.append(holder);
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("role", "status");
  holder.append(tip);

  function render() {
    holder.querySelector("svg")?.remove();
    const width = Math.max(320, holder.clientWidth || container.clientWidth || 600);
    const height = spec.height || 300;
    const m = { l: 56, r: 40, t: 14, b: 42 };
    const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, tabindex: "0",
      role: "img", "aria-label": spec.label || "chart" });
    holder.prepend(root);
    const xs = scale(spec.x.domain, [m.l, width - m.r], spec.x.log);
    const ys = scale(spec.y.domain, [height - m.b, m.t], spec.y.log);

    // Marker band (e.g. "one full node") under everything else.
    if (spec.marker) {
      const mx = xs(spec.marker.x);
      svg("rect", { class: "band", x: m.l, y: m.t, width: mx - m.l, height: height - m.t - m.b }, root);
      const t = svg("text", { class: "band-label", x: m.l + 6, y: m.t + 14 }, root);
      t.textContent = spec.marker.label;
    }
    for (const v of spec.y.ticks) {
      const y = ys(v);
      svg("line", { class: "gridline", x1: m.l, x2: width - m.r, y1: y, y2: y }, root);
      const t = svg("text", { class: "tick", x: m.l - 8, y: y + 4, "text-anchor": "end" }, root);
      t.textContent = spec.y.format(v);
    }
    svg("line", { class: "axisline", x1: m.l, x2: width - m.r, y1: height - m.b, y2: height - m.b }, root);
    for (const v of spec.x.ticks) {
      const x = xs(v);
      if (x > width - m.r + 1) continue;
      svg("line", { class: "axisline", x1: x, x2: x, y1: height - m.b, y2: height - m.b + 4 }, root);
      const t = svg("text", { class: "tick", x, y: height - m.b + 17, "text-anchor": "middle" }, root);
      t.textContent = spec.x.format(v);
    }
    const xt = svg("text", { class: "axis-title", x: (m.l + width - m.r) / 2, y: height - 6, "text-anchor": "middle" }, root);
    xt.textContent = spec.x.title;
    const yt = svg("text", { class: "axis-title", x: -(m.t + height - m.b) / 2, y: 14, transform: "rotate(-90)", "text-anchor": "middle" }, root);
    yt.textContent = spec.y.title;

    if (spec.ideal) {
      const steps = 40, [a, b] = spec.x.domain;
      let d = "";
      for (let i = 0; i <= steps; i++) {
        const xv = spec.x.log ? a * Math.pow(b / a, i / steps) : a + (b - a) * i / steps;
        const yv = spec.ideal(xv);
        if (yv < spec.y.domain[0] || yv > spec.y.domain[1]) continue;
        d += (d ? "L" : "M") + xs(xv).toFixed(1) + "," + ys(yv).toFixed(1);
      }
      svg("path", { class: "ideal", d }, root);
    }

    const allX = [...new Set(spec.series.flatMap(s => s.points.map(p => p.x)))].sort((a, b) => a - b);
    const ends = [];
    for (const s of spec.series) {
      const d = s.points.map((p, i) => (i ? "L" : "M") + xs(p.x).toFixed(1) + "," + ys(p.y).toFixed(1)).join("");
      svg("path", { class: "series", d, style: `stroke:${s.color}` }, root);
      const lastP = s.points[s.points.length - 1];
      svg("circle", { class: "dot", cx: xs(lastP.x), cy: ys(lastP.y), r: 4, style: `fill:${s.color}` }, root);
      ends.push({ name: s.name, y: ys(lastP.y), x: xs(lastP.x) });
    }
    // Direct end labels only when they do not collide; the legend covers the rest.
    const separated = ends.every((e, i) => ends.every((f, j) => i === j || Math.abs(e.y - f.y) >= 14));
    if (separated) for (const e of ends) {
      const t = svg("text", { class: "end-label", x: e.x + 8, y: e.y + 4 }, root);
      t.textContent = e.name;
    }

    // Hover layer.
    const cross = svg("line", { class: "crosshair", y1: m.t, y2: height - m.b, visibility: "hidden" }, root);
    const hoverDots = spec.series.map(s => svg("circle", { class: "dot", r: 5, style: `fill:${s.color}`, visibility: "hidden" }, root));
    const hit = svg("rect", { x: m.l, y: m.t, width: width - m.l - m.r, height: height - m.t - m.b, fill: "transparent" }, root);
    let index = -1;

    function show(i) {
      index = i;
      const xv = allX[i], x = xs(xv);
      cross.setAttribute("x1", x);
      cross.setAttribute("x2", x);
      cross.setAttribute("visibility", "visible");
      tip.textContent = "";
      const head = document.createElement("div");
      head.className = "tt-head";
      const rows = spec.series.map(s => s.points.find(p => p.x === xv));
      head.textContent = spec.head(xv, rows);
      tip.append(head);
      spec.series.forEach((s, k) => {
        const p = rows[k];
        if (!p) { hoverDots[k].setAttribute("visibility", "hidden"); return; }
        hoverDots[k].setAttribute("cx", x);
        hoverDots[k].setAttribute("cy", ys(p.y));
        hoverDots[k].setAttribute("visibility", "visible");
        const row = document.createElement("div");
        row.className = "tt-row";
        const key = document.createElement("i");
        key.className = "key";
        key.style.background = s.color;
        const value = document.createElement("b");
        value.textContent = spec.y.format(p.y, true);
        const name = document.createElement("span");
        name.textContent = s.name + (spec.extra ? " · " + spec.extra(p) : "");
        row.append(key, value, name);
        tip.append(row);
      });
      tip.classList.add("on");
      const box = holder.getBoundingClientRect(), scaleX = box.width / width;
      const px = x * scaleX, tw = tip.offsetWidth;
      tip.style.left = (px + 14 + tw > box.width ? px - 14 - tw : px + 14) + "px";
      tip.style.top = (m.t * scaleX + 4) + "px";
    }
    function hide() {
      index = -1;
      tip.classList.remove("on");
      cross.setAttribute("visibility", "hidden");
      hoverDots.forEach(d => d.setAttribute("visibility", "hidden"));
    }
    function nearest(clientX) {
      const box = root.getBoundingClientRect();
      const x = (clientX - box.left) * width / box.width;
      let best = 0;
      allX.forEach((v, i) => { if (Math.abs(xs(v) - x) < Math.abs(xs(allX[best]) - x)) best = i; });
      return best;
    }
    hit.addEventListener("pointermove", e => show(nearest(e.clientX)));
    hit.addEventListener("pointerleave", hide);
    root.addEventListener("keydown", e => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const step = e.key === "ArrowRight" ? 1 : -1;
        show(Math.min(allX.length - 1, Math.max(0, (index < 0 ? (step > 0 ? -1 : allX.length) : index) + step)));
      } else if (e.key === "Escape") hide();
    });
    root.addEventListener("blur", hide);
  }

  render();
  let lastWidth = holder.clientWidth;
  container._resize?.disconnect();  // redrawn charts (new metric or language) drop the old observer
  container._resize = new ResizeObserver(() => {
    if (Math.abs(holder.clientWidth - lastWidth) > 2) { lastWidth = holder.clientWidth; render(); }
  });
  container._resize.observe(holder);
  return { render };
}

/** Data table with text-only cells. columns: [{label, get, num}] */
export function dataTable(container, rows, columns) {
  container.textContent = "";
  const table = document.createElement("table");
  table.className = "plain";
  const head = table.createTHead().insertRow();
  for (const c of columns) {
    const th = document.createElement("th");
    th.textContent = c.label;
    if (c.num) th.className = "num";
    head.append(th);
  }
  const body = table.createTBody();
  for (const r of rows) {
    const tr = body.insertRow();
    for (const c of columns) {
      const td = tr.insertCell();
      td.textContent = c.get(r);
      if (c.num) td.className = "num";
    }
  }
  container.append(table);
}
