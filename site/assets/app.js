import { renderSnippet } from "./code.js";
import { initLife2D, initLife3D } from "./life.js";
import { lineChart, dataTable, fmt } from "./charts.js";
import { t, getLang, setLang, applyStatic } from "./i18n.js";

const $ = (sel, root = document) => root.querySelector(sel);
const SVGNS = "http://www.w3.org/2000/svg";
const minus = v => (v > 0 ? "+" + v : v < 0 ? "−" + -v : "0");
const onLang = fn => document.addEventListener("langchange", fn);

function svgEl(tag, attrs = {}, parent, text) {
  const node = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.append(node);
  return node;
}
function htmlEl(tag, attrs = {}, text) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

// Excerpts: file + a regex for the first line; the excerpt runs to the matching
// closing brace unless `end` is given. `before` adds lines above (template<>).
// `doc` is the Doxygen page (under api/) that documents the code.
const SNIPPETS = {
  decomp: { file: "include/mpi/topology_Cartesian.inl", start: "auto Decomp = \\[\\]\\(", doc: "structmpi__topology_1_1_cartesian.html" },
  datatypes: { file: "include/mpi/topology_Cartesian_exhange.inl", start: "::commit_neighborhood_mpi_datatypes\\(\\)\\s*$", before: 1, doc: "classmpi__array_1_1array__cartesian.html" },
  exchange: { file: "include/mpi/topology_Cartesian_exhange.inl", start: "::begin_halo_exchange\\(\\)\\s*$", before: 1, doc: "classmpi__array_1_1array__cartesian.html" },
  evolve2d: { file: "include/conway/evolve.hpp", start: "void evolve\\(mpi_array::array_cartesian<T, 2>& grid\\)", before: 1, tall: true, doc: "namespaceconway.html" },
  row2d: { file: "include/conway/evolve.hpp", start: "inline void update_row_2d\\(", before: 1, doc: "namespaceconway.html" },
  io: { file: "src/mpi/io_Cartesian.cc", start: "void write_array_Cartesian_io_binary\\(", before: 1, doc: "namespacempi__io.html" },
  test: { file: "tests/conway_correctness.cc", start: "for \\(int generation = 0; generation < 12; \\+\\+generation\\)", doc: "conway__correctness_8cc.html" },
};

// ------------------------------------------------------------------ theme, language, nav
function setupTheme() {
  const button = $("#theme-toggle");
  const apply = dark => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.dispatchEvent(new Event("themechange"));
  };
  button.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme !== "dark";
    try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) { /* private mode */ }
    apply(dark);
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", e => {
    let stored = null;
    try { stored = localStorage.getItem("theme"); } catch (err) { /* ignore */ }
    if (!stored) apply(e.matches);
  });
}

function setupLang() {
  $("#lang-toggle").addEventListener("click", () => setLang(getLang() === "zh" ? "en" : "zh"));
}

/** Point every API link at the reference in the current language (api/ or api/zh/). */
function updateApiLinks() {
  for (const a of document.querySelectorAll("a[data-api-link]")) {
    a.dataset.apiHref ??= a.getAttribute("href");
    a.setAttribute("href", getLang() === "zh" ? a.dataset.apiHref.replace(/^api\//, "api/zh/") : a.dataset.apiHref);
  }
}

function setupNav() {
  const links = [...document.querySelectorAll(".nav-links a[href^='#']")];
  const byId = new Map(links.map(a => [a.getAttribute("href").slice(1), a]));
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) if (entry.isIntersecting) {
      links.forEach(a => a.classList.remove("active"));
      byId.get(entry.target.id)?.classList.add("active");
    }
  }, { rootMargin: "-45% 0px -50% 0px" });
  document.querySelectorAll("section[id]").forEach(s => observer.observe(s));
}

function setupCopy() {
  const buttons = [...document.querySelectorAll("[data-copy]")];
  const label = () => buttons.forEach(b => { b.textContent = t("copy"); });
  for (const button of buttons) {
    button.addEventListener("click", () => {
      navigator.clipboard?.writeText($("#" + button.dataset.copy).textContent).then(() => {
        button.textContent = t("copied");
        setTimeout(() => { button.textContent = t("copy"); }, 1200);
      });
    });
  }
  label();
  onLang(label);
}

// ------------------------------------------------------------------ halo explorer (2D)
const NAMES = { "-1,0": "N", "1,0": "S", "0,-1": "W", "0,1": "E", "-1,-1": "NW", "-1,1": "NE", "1,-1": "SW", "1,1": "SE" };
const dirName = (dy, dx) => t(NAMES[`${dy},${dx}`]);
const OWNED = 6;  // owned cells per side in the drawing; local extent is OWNED + 2

function offsets(code, dims) {
  const o = [];
  for (let d = 0; d < dims; d++) { o.push(code % 3 - 1); code = Math.floor(code / 3); }
  return o;
}
const codeOf = o => o.reduce((sum, v, d) => sum + (v + 1) * 3 ** d, 0);
const indexOf = (code, dims) => (code < (3 ** dims - 1) / 2 ? code : code - 1);

/** Same formulas as commit_neighborhood_mpi_datatypes(). */
function subarray(o, owned) {
  return {
    subsizes: o.map(v => (v === 0 ? owned : 1)),
    send: o.map(v => (v > 0 ? owned : 1)),
    recv: o.map(v => (v < 0 ? 0 : v > 0 ? owned + 1 : 1)),
  };
}

function setupHalo() {
  const root = $("#halo-svg"), info = $("#halo-info"), allBtn = $("#halo-all");
  if (!root) return;
  const C = 26, B0 = 156, EXT = OWNED + 2;
  const tilePos = v => [24, 212, 400][v + 1];
  const codes = [0, 1, 2, 3, 5, 6, 7, 8];
  let selected = 6, showAll = false, selected3 = 5;

  const defs = svgEl("defs", {}, root);
  for (const [id, color] of [["arrow-send", "--s1"], ["arrow-recv", "--s2"]]) {
    const marker = svgEl("marker", { id, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" }, defs);
    svgEl("path", { d: "M0,0 L10,5 L0,10 z", style: `fill: var(${color})` }, marker);
  }

  // Neighbour tiles.
  const tiles = new Map();
  for (const code of codes) {
    const [dy, dx] = offsets(code, 2);
    const g = svgEl("g", { tabindex: 0, role: "button", style: "cursor: pointer" }, root);
    const rect = svgEl("rect", { x: tilePos(dx), y: tilePos(dy), width: 96, height: 96, rx: 10,
      style: "fill: var(--surface-2); stroke: var(--border); stroke-width: 1" }, g);
    const name = svgEl("text", { x: tilePos(dx) + 48, y: tilePos(dy) + 40, "text-anchor": "middle",
      style: "fill: var(--ink); font: 600 12px var(--sans)" }, g);
    svgEl("text", { x: tilePos(dx) + 48, y: tilePos(dy) + 58, "text-anchor": "middle",
      style: "fill: var(--ink-2); font: 11px var(--mono)" }, g, `(${minus(dy)}, ${minus(dx)})`);
    svgEl("text", { x: tilePos(dx) + 48, y: tilePos(dy) + 74, "text-anchor": "middle",
      style: "fill: var(--ink-2); font: 11px var(--mono)" }, g, `code ${code}`);
    g.addEventListener("click", () => select(code));
    g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(code); } });
    tiles.set(code, { rect, name, g, dy, dx });
  }

  // The local block: halo ring + owned cells.
  const cells = [];
  for (let i = 0; i < EXT; i++) for (let j = 0; j < EXT; j++) {
    const halo = i === 0 || j === 0 || i === EXT - 1 || j === EXT - 1;
    cells.push({ i, j, halo, node: svgEl("rect", { x: B0 + j * C + 1, y: B0 + i * C + 1, width: C - 2, height: C - 2, rx: 3 }, root) });
  }
  const blockLabel = svgEl("text", { x: 260, y: B0 - 8, "text-anchor": "middle", style: "fill: var(--ink-2); font: 11px var(--sans)" }, root);
  const arrows = svgEl("g", {}, root);

  const inRegion = (cell, starts, sizes) =>
    cell.i >= starts[0] && cell.i < starts[0] + sizes[0] && cell.j >= starts[1] && cell.j < starts[1] + sizes[1];

  function regionCenter(starts, sizes) {
    return [B0 + (starts[1] + sizes[1] / 2) * C, B0 + (starts[0] + sizes[0] / 2) * C];
  }

  function arrow(from, to, cls, shift) {
    const dx = to[0] - from[0], dy = to[1] - from[1], len = Math.hypot(dx, dy);
    const ux = dx / len, uy = dy / len, px = -uy * shift, py = ux * shift;
    svgEl("line", {
      x1: from[0] + px, y1: from[1] + py, x2: to[0] - ux * 4 + px, y2: to[1] - uy * 4 + py,
      style: `stroke: var(${cls === "send" ? "--s1" : "--s2"}); stroke-width: 2.5`,
      "marker-end": `url(#arrow-${cls})`,
    }, arrows);
  }

  function labels() {
    for (const [code, tile] of tiles) {
      tile.name.textContent = dirName(tile.dy, tile.dx);
      tile.g.setAttribute("aria-label", t("tileLabel", { name: dirName(tile.dy, tile.dx), code }));
    }
    blockLabel.textContent = t("blockLabel");
  }

  function draw() {
    const active = showAll ? codes : [selected];
    const regions = active.map(code => subarray(offsets(code, 2), OWNED));
    for (const cell of cells) {
      let fill = cell.halo ? "var(--halo)" : "var(--s1-wash)";
      if (regions.some(r => inRegion(cell, r.recv, r.subsizes))) fill = "var(--s2)";
      if (regions.some(r => inRegion(cell, r.send, r.subsizes))) fill = "var(--s1)";
      cell.node.setAttribute("style", `fill: ${fill}`);
    }
    for (const [code, { rect }] of tiles) {
      const on = active.includes(code);
      rect.setAttribute("style", `fill: var(--surface-2); stroke: ${on ? "var(--ink)" : "var(--border)"}; stroke-width: ${on ? 2 : 1}`);
    }
    arrows.textContent = "";
    if (!showAll) {
      const [dy, dx] = offsets(selected, 2), r = regions[0];
      const tileCenter = [tilePos(dx) + 48, tilePos(dy) + 48];
      const len = Math.hypot(dx, dy), stop = 54 * (len > 1 ? 1.25 : 1);
      const toTile = from => {
        const vx = tileCenter[0] - from[0], vy = tileCenter[1] - from[1], l = Math.hypot(vx, vy);
        return [tileCenter[0] - vx / l * stop, tileCenter[1] - vy / l * stop];
      };
      const sendC = regionCenter(r.send, r.subsizes), recvC = regionCenter(r.recv, r.subsizes);
      arrow(sendC, toTile(sendC), "send", 9);
      arrow(toTile(recvC), recvC, "recv", 9);
    }
    renderInfo();
  }

  function renderInfo() {
    info.textContent = "";
    if (showAll) {
      info.append(htmlEl("div", { class: "dir-title" }, t("allTitle")));
      info.append(htmlEl("p", { class: "small muted" }, t("allText")));
      const wrap = htmlEl("div", { class: "table-scroll" });
      const table = htmlEl("table", { class: "plain" });
      const head = table.createTHead().insertRow();
      for (const h of ["n", t("offset"), t("sendTag"), t("recvTag"), "subsizes"]) head.append(htmlEl("th", {}, h));
      const body = table.createTBody();
      for (const code of codes) {
        const o = offsets(code, 2), s = subarray(o, OWNED);
        const tr = body.insertRow();
        for (const v of [indexOf(code, 2), `(${o.map(minus).join(", ")})`, code, 8 - code, `{${s.subsizes.join(", ")}}`])
          tr.insertCell().textContent = String(v);
      }
      table.querySelectorAll("td").forEach(td => { td.style.fontFamily = "var(--mono)"; td.style.fontSize = "0.8rem"; });
      wrap.append(table);
      info.append(wrap);
      return;
    }
    const o = offsets(selected, 2), [dy, dx] = o, n = indexOf(selected, 2), s = subarray(o, OWNED);
    const kind = t(dy && dx ? "corner" : "face");
    const opposite = codeOf(o.map(v => -v));
    info.append(htmlEl("div", { class: "dir-title" }, t("neighbour", { name: dirName(dy, dx), kind })));
    info.append(htmlEl("p", { class: "small muted", style: "margin: 0" },
      t("offsetLine", { o: `${minus(dy)}, ${minus(dx)}`, n, c: selected })));
    const dl = htmlEl("dl", { class: "kv" });
    const rows = [
      ["subsizes", `{${s.subsizes.join(", ")}}`],
      ["send_starts", `{${s.send.join(", ")}}  ${t("sendStarts")}`],
      ["recv_starts", `{${s.recv.join(", ")}}  ${t("recvStarts")}`],
      [t("sendTag"), `code(o) = ${selected}`],
      [t("recvTag"), `8 − code(o) = ${8 - selected} = code(−o)`],
    ];
    for (const [k, v] of rows) dl.append(htmlEl("dt", {}, k), htmlEl("dd", {}, v));
    info.append(dl);
    info.append(htmlEl("div", { class: "call" },
      `MPI_Irecv(base, 1, recv_types_[${n}],\n          neighbor_ranks_[${n}], /*tag*/ ${8 - selected}, ...);\n` +
      `MPI_Isend(base, 1, send_types_[${n}],\n          neighbor_ranks_[${n}], /*tag*/ ${selected}, ...);`));
    info.append(htmlEl("p", { class: "small muted", style: "margin: 12px 0 0" }, t("pairText", {
      o: `${minus(dy)}, ${minus(dx)}`, mo: `${minus(-dy)}, ${minus(-dx)}`, kind, opp: opposite, c: selected })));
  }

  function select(code) {
    selected = code;
    showAll = false;
    allBtn.setAttribute("aria-pressed", "false");
    markCodeGrid2D(code);
    draw();
  }
  allBtn.addEventListener("click", () => {
    showAll = !showAll;
    allBtn.setAttribute("aria-pressed", String(showAll));
    draw();
  });

  // Code grids (2D drives the explorer; 3D shows the 26 codes and their pairs).
  const grids = $("#code-grids");
  const grid2 = [], grid3 = [], selfButtons = [];
  function makeGrid(caption, codeAt, onPick, store) {
    const fig = htmlEl("figure");
    const g = htmlEl("div", { class: "code-grid" });
    for (let r = -1; r <= 1; r++) for (let c = -1; c <= 1; c++) {
      const code = codeAt(r, c);
      const self = code === -1;
      const b = htmlEl("button", { type: "button" }, self ? "·" : String(code));
      if (self) { b.className = "self"; b.disabled = true; selfButtons.push(b); }
      else b.addEventListener("click", () => onPick(code));
      b.dataset.code = String(code);
      store.push(b);
      g.append(b);
    }
    fig.append(g, htmlEl("figcaption", {}, caption));
    grids.append(fig);
  }
  makeGrid("2D (dy, dx)", (dy, dx) => (dy || dx ? codeOf([dy, dx]) : -1), select, grid2);
  const note = htmlEl("p", { class: "small", style: "flex-basis: 100%; margin: 0" });
  function pick3(code) {
    selected3 = code;
    const o = offsets(code, 3), pair = 26 - code;
    for (const b of grid3) {
      b.classList.toggle("sel", Number(b.dataset.code) === code);
      b.classList.toggle("pair", Number(b.dataset.code) === pair);
    }
    const kind = t(["", "face", "edge", "corner"][o.filter(Boolean).length]);
    note.textContent = t("note3d", { c: code, o: o.map(minus).join(", "), kind, p: pair });
  }
  for (const dz of [-1, 0, 1])
    makeGrid(`3D, dz = ${minus(dz)}`, (dy, dx) => (dz || dy || dx ? codeOf([dz, dy, dx]) : -1), pick3, grid3);
  grids.append(note);

  function markCodeGrid2D(code) {
    for (const b of grid2) {
      b.classList.toggle("sel", Number(b.dataset.code) === code);
      b.classList.toggle("pair", Number(b.dataset.code) === 8 - code);
    }
  }

  function refresh() {
    labels();
    selfButtons.forEach(b => { b.title = t("self"); });
    pick3(selected3);
    draw();
  }
  onLang(refresh);
  markCodeGrid2D(selected);
  refresh();
}

// ------------------------------------------------------------------ evolve() walkthrough
const PHASES = [
  { from: /grid\.begin_halo_exchange\(\);/ },
  { from: /#pragma omp parallel\s*$/, to: /stride, 2, nx\);/ },
  { from: /#pragma omp master/, to: /^\s*\}\s*$/ },
  { from: /#pragma omp barrier/, to: /stride, nx, nx \+ 1\);/, extra: 2 },
  { from: /grid\.current_data\.swap\(grid\.next_data\);/ },
];

// Timeline segments: [phase, lane (0 = master), t0, t1, kind, label key]
const SEGMENTS = [
  [0, 0, 0, 12, "mpi", "segPost"],
  [1, 0, 12, 60, "compute", "segInterior"], [1, 1, 12, 60, "compute", "segInterior"],
  [1, 2, 12, 60, "compute", "segInterior"], [1, 3, 12, 60, "compute", "segInterior"],
  [2, 0, 60, 73, "mpi", "segWait"], [2, 1, 60, 73, "idle", ""], [2, 2, 60, 73, "idle", ""], [2, 3, 60, 73, "idle", ""],
  [3, 0, 73, 91, "compute", "segRing"], [3, 1, 73, 91, "compute", "segRing"],
  [3, 2, 73, 91, "compute", "segRing"], [3, 3, 73, 91, "compute", "segRing"],
  [4, 0, 91, 100, "done", "segSwap"],
];

function setupWalkthrough(snippet) {
  const steps = $("#steps"), text = $("#step-text"), block = $("#block-svg"), timeline = $("#timeline");
  if (!steps) return;

  // Resolve each phase to file lines, in order.
  let after = snippet ? snippet.first : 0;
  const ranges = PHASES.map(p => {
    if (!snippet) return null;
    const a = snippet.find(p.from, after);
    if (a < 0) return null;
    let b = p.to ? snippet.find(p.to, a) : a;
    if (b < 0) b = a;
    b += p.extra || 0;
    after = b + 1;
    return [a, b];
  });

  // Local block: halo ring, boundary layer, interior (10×10 owned).
  const E = 12, C = 24, cells = [];
  for (let i = 0; i < E; i++) for (let j = 0; j < E; j++) {
    const halo = i === 0 || j === 0 || i === E - 1 || j === E - 1;
    const ring = !halo && (i === 1 || j === 1 || i === E - 2 || j === E - 2);
    cells.push({ kind: halo ? "halo" : ring ? "ring" : "interior",
      node: svgEl("rect", { x: 6 + j * C + 1, y: 6 + i * C + 1, width: C - 2, height: C - 2, rx: 3 }, block) });
  }
  const STATE = [
    { halo: "var(--s2-wash)", ring: "var(--s1-wash)", interior: "var(--s1-wash)" },
    { halo: "var(--s2-wash)", ring: "var(--s1-wash)", interior: "var(--s1)" },
    { halo: "var(--s2)", ring: "var(--s1-wash)", interior: "var(--s3)" },
    { halo: "var(--s2)", ring: "var(--s1)", interior: "var(--s3)" },
    { halo: "var(--halo)", ring: "var(--s3)", interior: "var(--s3)" },
  ];

  // Thread timeline.
  const L = 66, R = 452, lane = i => 10 + i * 30, tx = x => L + (R - L) * x / 100;
  const laneLabels = [0, 1, 2, 3].map(i =>
    svgEl("text", { x: 0, y: lane(i) + 15, style: "fill: var(--ink-2); font: 11px var(--sans)" }, timeline));
  const FILL = { mpi: "var(--s2)", compute: "var(--s1)", idle: "var(--surface-2)", done: "var(--s3)" };
  const segs = SEGMENTS.map(([phase, ln, t0, t1, kind, key]) => {
    const g = svgEl("g", {}, timeline);
    svgEl("rect", { x: tx(t0) + 1, y: lane(ln), width: tx(t1) - tx(t0) - 2, height: 22, rx: 4,
      style: `fill: ${FILL[kind]}${kind === "idle" ? "; stroke: var(--border)" : ""}` }, g);
    const label = key && tx(t1) - tx(t0) > 30
      ? svgEl("text", { x: (tx(t0) + tx(t1)) / 2, y: lane(ln) + 15, "text-anchor": "middle",
        style: "fill: #fff; font: 600 10.5px var(--sans)" }, g)
      : null;
    return { phase, g, label, key };
  });
  const timeLabel = svgEl("text", { x: R, y: 146, "text-anchor": "end", style: "fill: var(--ink-2); font: 11px var(--sans)" }, timeline);

  const buttons = PHASES.map((p, i) => {
    const b = htmlEl("button", { type: "button", "aria-pressed": "false" });
    b.addEventListener("click", () => show(i));
    steps.append(b);
    return b;
  });
  steps.addEventListener("keydown", e => {
    const i = buttons.indexOf(document.activeElement);
    if (i < 0) return;
    if (e.key === "ArrowRight" && i < buttons.length - 1) { buttons[i + 1].focus(); show(i + 1); }
    if (e.key === "ArrowLeft" && i > 0) { buttons[i - 1].focus(); show(i - 1); }
  });

  let current = 0;
  function labels() {
    const phases = t("phases"), lanes = t("lanes");
    buttons.forEach((b, i) => {
      b.textContent = "";
      b.append(htmlEl("b", {}, String(i + 1)), document.createTextNode(phases[i][0]));
    });
    laneLabels.forEach((node, i) => { node.textContent = lanes[i]; });
    for (const s of segs) if (s.label) s.label.textContent = t(s.key);
    timeLabel.textContent = t("time");
  }
  function show(i) {
    current = i;
    const phase = t("phases")[i];
    buttons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    text.textContent = "";
    text.append(htmlEl("h3", {}, phase[1]), htmlEl("p", { class: "muted", style: "margin: 0" }, phase[2]));
    for (const c of cells) c.node.setAttribute("style", `fill: ${STATE[i][c.kind]}`);
    for (const s of segs) s.g.setAttribute("opacity", s.phase === i ? 1 : s.phase < i ? 0.45 : 0.15);
    if (snippet && ranges[i]) snippet.highlight(ranges[i][0], ranges[i][1]);
  }
  onLang(() => { labels(); show(current); });
  labels();
  show(0);
}

// ------------------------------------------------------------------ MPI-IO picture
function drawIO() {
  const root = $("#io-svg");
  if (!root) return;
  root.textContent = "";
  const colors = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)"];
  const C = 13, OW = 4, EXT = OW + 2;
  const label = (x, y, text, anchor = "start") =>
    svgEl("text", { x, y, "text-anchor": anchor, style: "fill: var(--ink-2); font: 11px var(--sans)" }, root, text);
  const defs = svgEl("defs", {}, root);
  const marker = svgEl("marker", { id: "io-arrow", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto" }, defs);
  svgEl("path", { d: "M0,0 L10,5 L0,10 z", style: "fill: var(--ink-2)" }, marker);

  label(10, 18, t("ioMemory"));
  for (let r = 0; r < 2; r++) for (let c = 0; c < 2; c++) {
    const rank = r * 2 + c, x0 = 14 + c * 112, y0 = 44 + r * 124;
    label(x0, y0 - 8, t("ioRank", { n: rank, r, c }));
    for (let i = 0; i < EXT; i++) for (let j = 0; j < EXT; j++) {
      const halo = i === 0 || j === 0 || i === EXT - 1 || j === EXT - 1;
      svgEl("rect", { x: x0 + j * C + 1, y: y0 + i * C + 1, width: C - 2, height: C - 2, rx: 2,
        style: `fill: ${halo ? "var(--halo)" : colors[rank]}` }, root);
    }
  }
  svgEl("line", { x1: 250, y1: 150, x2: 300, y2: 150, style: "stroke: var(--ink-2); stroke-width: 2", "marker-end": "url(#io-arrow)" }, root);
  label(275, 136, "write_all", "middle");
  label(275, 172, t("ioCollective"), "middle");
  const F = 22, x0 = 318, y0 = 62;
  label(x0, 18, t("ioFile"));
  label(x0, 34, t("ioView"));
  for (let i = 0; i < 2 * OW; i++) for (let j = 0; j < 2 * OW; j++) {
    const rank = Math.floor(i / OW) * 2 + Math.floor(j / OW);
    svgEl("rect", { x: x0 + j * F + 1, y: y0 + i * F + 1, width: F - 2, height: F - 2, rx: 3, style: `fill: ${colors[rank]}` }, root);
  }
}

// ------------------------------------------------------------------ data-driven parts
function setStat(name, value) {
  document.querySelectorAll(`[data-stat="${name}"]`).forEach(n => { n.textContent = value; });
}

function setupStats(data) {
  const strong = data.strong;
  setStat("np-max", fmt.int(Math.max(...strong.map(r => r.np))));
  setStat("nodes-max", String(Math.max(...strong.map(r => r.nodes))));
  for (const dim of ["2D", "3D"]) {
    const rows = strong.filter(r => r.dim === dim).sort((a, b) => a.np - b.np);
    const first = rows[0], last = rows[rows.length - 1];
    const key = "strong" + dim.toLowerCase();
    setStat(key + "-speedup", Math.round(last.speedup) + "×");
    setStat(key + "-note", t("strongNote", { t1: fmt.sec(first.t_median), tn: fmt.sec(last.t_median), np: fmt.int(last.np) }));
  }
  const { jobs, runs, reps, cv_median } = data.campaign;
  setStat("jobs", String(jobs));
  setStat("runs", fmt.int(runs));
  setStat("reps", String(reps));
  setStat("cv", cv_median.toFixed(2));
  const weak2 = data.weak.filter(r => r.dim === "2D").sort((a, b) => a.np - b.np).pop();
  setStat("weak2d-gcups", (weak2.gcups / 1000).toFixed(2) + " T");
  const { passed, total, np } = data.checks;
  setStat("checks", `${passed} / ${total}`);
  setStat("checks-note", t("checksNote", { a: np[0], b: fmt.int(np[np.length - 1]) }));
  setStat("checks-long", passed === total ? t("checksLong", { n: total }) : t("checksSome", { p: passed, n: total }));

  const pills = $("#check-pills");
  pills.textContent = "";
  for (const n of np) {
    const pill = htmlEl("span", { class: "pill" });
    pill.innerHTML = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true"><path d="M3 8.5l3 3 7-7"/></svg>';
    pill.append(document.createTextNode("np " + n));
    pills.append(pill);
  }
}

let strongMetric = "speedup";

function setupCharts(data) {
  const series = (rows, key) => ["2D", "3D"].map((dim, i) => ({
    name: dim,
    color: i ? "var(--s2)" : "var(--s1)",
    points: rows.filter(r => r.dim === dim).sort((a, b) => a.np - b.np).map(r => ({ x: r.np, y: r[key], row: r })),
  }));
  // Axis ranges follow the data, so a larger campaign needs no edit here.
  const npMax = Math.max(...data.strong.map(r => r.np), ...data.weak.map(r => r.np));
  const powers = (base, lo, hi) => {
    const out = [];
    for (let v = base ** Math.ceil(Math.log(lo) / Math.log(base) - 1e-9); v <= hi * (1 + 1e-9); v *= base) out.push(v);
    return out;
  };
  const logAxis = (values, below, above) => {
    const domain = [Math.min(...values) / below, Math.max(...values) * above];
    return { log: true, domain, ticks: powers(10, ...domain) };
  };
  const ranksAxis = { log: true, domain: [0.8, npMax * 1.5], ticks: powers(4, 1, npMax), format: fmt.int, title: t("xRanks") };
  const marker = { x: 102, label: t("oneNode") };
  const head = (x, rows) => {
    const r = rows.find(Boolean)?.row;
    return t("head", { x: fmt.int(x), n: r.nodes, s: r.nodes > 1 ? "s" : "" });
  };
  const pctAxis = title => ({ log: false, domain: [0, 1.1], ticks: [0, 0.25, 0.5, 0.75, 1],
    format: (v, tip) => (tip ? fmt.pct1(v) : fmt.pct(v)), title });

  const METRICS = {
    speedup: { y: { log: true, domain: [0.8, npMax * 1.3], ticks: powers(10, 1, npMax * 1.3), format: (v, tip) => (tip ? fmt.speedup(v) : fmt.int(v) + "×"), title: t("ySpeedup") },
      ideal: x => x, idealLabel: t("idealLinear") },
    efficiency: { y: pctAxis(t("yEff")), ideal: () => 1, idealLabel: t("ideal") },
    t_median: { y: { ...logAxis(data.strong.map(r => r.t_median), 1.6, 1.8), format: (v, tip) => (tip ? fmt.sec(v) : v + " s"), title: t("yTime") } },
  };
  const strongEl = $("#chart-strong");
  const drawStrong = () => {
    const m = METRICS[strongMetric];
    lineChart(strongEl, { label: t("ariaStrong"), height: 340, series: series(data.strong, strongMetric),
      x: ranksAxis, y: m.y, ideal: m.ideal, idealLabel: m.idealLabel, marker, head });
  };
  document.querySelectorAll("#strong-metric button").forEach(b => {
    b.setAttribute("aria-pressed", String(b.dataset.metric === strongMetric));
    b.onclick = () => {
      strongMetric = b.dataset.metric;
      document.querySelectorAll("#strong-metric button").forEach(o => o.setAttribute("aria-pressed", String(o === b)));
      drawStrong();
    };
  });
  drawStrong();

  lineChart($("#chart-weak"), { label: t("ariaWeak"), height: 280, series: series(data.weak, "efficiency"),
    x: ranksAxis, marker, head, ideal: () => 1, idealLabel: t("ideal"), y: pctAxis(t("yWeak")),
    extra: p => p.row.shape.replaceAll("x", "×") });

  const strongDecomp = data.decomposition.filter(r => r.scaling === "strong");
  const withNodes = strongDecomp.map(r => ({ ...r, nodes: data.strong.find(s => s.dim === r.dim && s.np === r.np)?.nodes ?? 1 }));
  lineChart($("#chart-halo"), { label: t("ariaHalo"), height: 280, series: series(withNodes, "halo_pct"),
    x: ranksAxis, marker, head,
    y: { ...logAxis(strongDecomp.map(r => r.halo_pct), 2, 1.6), format: (v, tip) => (tip ? fmt.halo(v) : v + "%"), title: t("yHalo") },
    extra: p => t("grid", { d: String(p.row.dims).replaceAll("x", "×") }) });

  const sortRows = rows => [...rows].sort((a, b) => a.dim.localeCompare(b.dim) || a.np - b.np);
  dataTable($("#table-strong"), sortRows(data.strong), [
    { label: t("colDim"), get: r => r.dim }, { label: t("colRanks"), get: r => fmt.int(r.np), num: true },
    { label: t("colNodes"), get: r => r.nodes, num: true }, { label: t("colTime"), get: r => r.t_median.toFixed(4), num: true },
    { label: t("colCV"), get: r => r.cv_pct.toFixed(2), num: true }, { label: t("colSpeedup"), get: r => r.speedup.toFixed(1), num: true },
    { label: t("colEff"), get: r => r.efficiency.toFixed(3), num: true }, { label: t("colGcups"), get: r => r.gcups.toFixed(1), num: true },
  ]);
  dataTable($("#table-weak"), sortRows(data.weak), [
    { label: t("colDim"), get: r => r.dim }, { label: t("colRanks"), get: r => fmt.int(r.np), num: true },
    { label: t("colGlobal"), get: r => r.shape.replaceAll("x", "×") }, { label: t("colTime"), get: r => r.t_median.toFixed(4), num: true },
    { label: t("colEff"), get: r => r.efficiency.toFixed(3), num: true }, { label: t("colGcups"), get: r => r.gcups.toFixed(1), num: true },
  ]);
  dataTable($("#table-halo"), sortRows(strongDecomp), [
    { label: t("colDim"), get: r => r.dim }, { label: t("colRanks"), get: r => fmt.int(r.np), num: true },
    { label: t("colGrid"), get: r => String(r.dims).replaceAll("x", "×") }, { label: t("colBlock"), get: r => String(r.owned_max).replaceAll("x", "×") },
    { label: t("colHalo"), get: r => r.halo_pct.toFixed(3), num: true },
  ]);

  // Efficiency split at the largest node count.
  const maxNodes = Math.max(...data.nodes.map(r => r.nodes));
  const split = data.nodes.filter(r => r.ppn === 102 && r.nodes === maxNodes)
    .sort((a, b) => b.scaling.localeCompare(a.scaling) || a.dim.localeCompare(b.dim));
  const seriesName = r => `${t(r.scaling)} ${r.dim}`;
  dataTable($("#table-split"), split, [
    { label: t("colSeries"), get: seriesName },
    { label: t("colIntra"), get: r => fmt.pct(r.eff_intra), num: true },
    { label: t("colInter", { n: maxNodes }), get: r => fmt.pct(r.eff_inter), num: true },
    { label: t("colTotal", { np: fmt.int(102 * maxNodes) }), get: r => fmt.pct(r.efficiency), num: true },
  ]);
  const lossIntra = split.map(r => Math.round((1 - r.eff_intra) * 100));
  const inter = scaling => split.filter(r => r.scaling === scaling).map(r => r.eff_inter);
  const range = values => `${Math.round(100 * Math.min(...values))}–${Math.round(100 * Math.max(...values))}`;
  const block = dim => String(strongDecomp.find(r => r.dim === dim && r.np === 102 * maxNodes)?.owned_max ?? "?").replaceAll("x", "×");
  $("#split-note").textContent = t("splitNote", {
    lo: Math.min(...lossIntra), hi: Math.max(...lossIntra), n: maxNodes, np: fmt.int(102 * maxNodes),
    weak: range(inter("weak")), strong: range(inter("strong")), b2: block("2D"), b3: block("3D") });
}

// ------------------------------------------------------------------ start
async function main() {
  applyStatic();
  setupTheme();
  setupLang();
  setupNav();
  setupCopy();
  initLife2D({ canvas: "life2d", play: "sim-play", step: "sim-step", seed: "sim-seed", ranks: "sim-ranks", halo: "sim-halo", readout: "sim-readout" });
  initLife3D({ canvas: "life3d", play: "sim3-play", seed: "sim3-seed", ranks: "sim3-ranks", halo: "sim3-halo",
              spin: "sim3-spin", readout: "sim3-readout" });
  setupHalo();
  drawIO();
  onLang(drawIO);

  const meta = await fetch("data/meta.json").then(r => r.json()).catch(() => ({}));
  meta.repo ||= "https://github.com/liyihai-official/ConwaysLifeGame";
  meta.project_dir ||= "ConwaysLifeGame";
  if (meta.commit) {
    const info = $("#build-info");
    const render = () => {
      info.textContent = t("built", { date: meta.built });
      info.append(htmlEl("a", { href: `${meta.repo}/commit/${meta.commit}` }, meta.commit.slice(0, 7)));
    };
    render();
    onLang(render);
  }

  const snippets = {};
  await Promise.all([...document.querySelectorAll("[data-snippet]")].map(async card => {
    const name = card.dataset.snippet;
    snippets[name] = await renderSnippet(card, SNIPPETS[name], meta);
  }));
  setupWalkthrough(snippets.evolve2d);
  updateApiLinks();
  onLang(updateApiLinks);
  if (meta.api === false) {
    document.querySelectorAll("[data-api-link]").forEach(a => { a.hidden = true; });
    $("#docs").hidden = true;
  }

  try {
    const data = await fetch("data/aurora.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    setupStats(data);
    setupCharts(data);
    onLang(() => { setupStats(data); setupCharts(data); });
  } catch (error) {
    const fail = () => document.querySelectorAll(".chart").forEach(c => { c.textContent = t("noData"); });
    fail();
    onLang(fail);
  }
}

main();
