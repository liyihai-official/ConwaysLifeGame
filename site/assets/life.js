// Live simulations: the 2D board split into simulated MPI ranks (hero) and a
// rotating 3D world with the Bays 4555 rule. Both use the same branch-free
// update as conway::update_row_2d / update_row_3d.

import { t } from "./i18n.js";

const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

/** MPI_Dims_create for 2 dimensions: the most balanced factors, non-increasing. */
export function dimsCreate(p) {
  let a = Math.floor(Math.sqrt(p));
  while (p % a) a--;
  return [p / a, a];
}

/** Block decomposition from mpi_topology::Cartesian (0-based start, size). */
export function decomp(n, parts, r) {
  const base = Math.floor(n / parts), remain = n % parts;
  return [r * base + Math.min(r, remain), base + (r < remain ? 1 : 0)];
}

function lcg(seed) {
  let s = seed >>> 0;
  return () => (s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296;
}

/** Pause animations that are off screen. */
function whenVisible(element, onChange) {
  if (!("IntersectionObserver" in window)) return onChange(true);
  new IntersectionObserver(entries => onChange(entries[0].isIntersecting), { threshold: 0.05 }).observe(element);
}

// ------------------------------------------------------------------ 2D
export function initLife2D(ids) {
  const canvas = document.getElementById(ids.canvas);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const W = 120, H = 80;
  let cur = new Uint8Array(W * H), nxt = new Uint8Array(W * H);
  let generation = 0, population = 0, playing = !reducedMotion, visible = true;
  let ranks = Number(document.getElementById(ids.ranks).value);
  let showHalo = document.getElementById(ids.halo).checked;
  let seed = 2027, history = [];
  let colors = {};
  const playBtn = document.getElementById(ids.play);
  const readout = document.getElementById(ids.readout);

  function readColors() {
    colors = { dead: css("--cell-dead"), live: css("--s1"), band: css("--s2-wash"), line: css("--axis"), ink: css("--ink-2") };
  }

  function reseed() {
    const rand = lcg(seed++);
    // conway2D.cc seeds every cell uniformly from {0, 1}.
    for (let i = 0; i < W * H; i++) cur[i] = rand() < 0.5 ? 1 : 0;
    generation = 0;
    history = [];
    count();
  }

  function count() {
    population = 0;
    for (let i = 0; i < W * H; i++) population += cur[i];
  }

  function step() {
    for (let y = 0; y < H; y++) {
      const above = ((y + H - 1) % H) * W, center = y * W, below = ((y + 1) % H) * W;
      for (let x = 0; x < W; x++) {
        const l = (x + W - 1) % W, r = (x + 1) % W;
        const n = cur[above + l] + cur[above + x] + cur[above + r] +
                  cur[center + l] + cur[center + r] +
                  cur[below + l] + cur[below + x] + cur[below + r];
        nxt[center + x] = (n === 3) | ((cur[center + x] === 1) & (n === 2));
      }
    }
    [cur, nxt] = [nxt, cur];
    generation++;
    count();
    history.push(population);
    if (history.length > 80) history.shift();
    // Settled into still lifes and blinkers: start again.
    if (history.length === 80 && new Set(history).size <= 3) reseed();
  }

  let cell = 6, dpr = 1;
  function resize() {
    dpr = window.devicePixelRatio || 1;
    const width = canvas.clientWidth || 600;
    cell = width / W;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(cell * H * dpr);
    draw();
  }

  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = colors.dead;
    ctx.fillRect(0, 0, W * cell, H * cell);
    const [py, px] = dimsCreate(ranks);
    const rowStarts = [...Array(py).keys()].map(r => decomp(H, py, r)[0]);
    const colStarts = [...Array(px).keys()].map(r => decomp(W, px, r)[0]);

    if (showHalo) {
      // Each boundary layer is sent to a neighbour and is that neighbour's halo.
      // The board is periodic, so the outer edges exchange too.
      ctx.fillStyle = colors.band;
      for (const s of colStarts) {
        ctx.fillRect(s * cell, 0, cell, H * cell);
        ctx.fillRect(((s + W - 1) % W) * cell, 0, cell, H * cell);
      }
      for (const s of rowStarts) {
        ctx.fillRect(0, s * cell, W * cell, cell);
        ctx.fillRect(0, ((s + H - 1) % H) * cell, W * cell, cell);
      }
    }

    ctx.fillStyle = colors.live;
    const inset = cell > 4 ? 0.6 : 0;
    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++)
        if (cur[y * W + x]) ctx.fillRect(x * cell + inset, y * cell + inset, cell - 2 * inset, cell - 2 * inset);

    if (ranks > 1 || showHalo) {
      ctx.strokeStyle = colors.line;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      for (const s of colStarts.slice(1)) { ctx.moveTo(s * cell, 0); ctx.lineTo(s * cell, H * cell); }
      for (const s of rowStarts.slice(1)) { ctx.moveTo(0, s * cell); ctx.lineTo(W * cell, s * cell); }
      ctx.stroke();
    }
    if (ranks > 1 && cell * W / px > 70) {
      ctx.font = "600 10px system-ui, sans-serif";
      ctx.fillStyle = colors.ink;
      rowStarts.forEach((ys, r) => colStarts.forEach((xs, c) => ctx.fillText(`(${r},${c})`, xs * cell + 5, ys * cell + 13)));
    }
    readout.textContent = t("readout2d", { g: generation, n: population.toLocaleString("en-US"), py, px });
  }

  let last = 0;
  function frame(t) {
    if (playing && visible && t - last > 90) {
      last = t;
      step();
      draw();
    }
    requestAnimationFrame(frame);
  }

  function setPlaying(on) {
    playing = on;
    playBtn.textContent = on ? t("pause") : t("play");
    playBtn.setAttribute("aria-pressed", String(on));
  }

  // Drawing with the pointer.
  let painting = false;
  function paint(event) {
    const box = canvas.getBoundingClientRect();
    const x = Math.floor((event.clientX - box.left) / box.width * W);
    const y = Math.floor((event.clientY - box.top) / box.height * H);
    if (x < 0 || y < 0 || x >= W || y >= H) return;
    cur[y * W + x] = 1;
    count();
    draw();
  }
  canvas.addEventListener("pointerdown", e => { painting = true; canvas.setPointerCapture(e.pointerId); paint(e); });
  canvas.addEventListener("pointermove", e => painting && paint(e));
  canvas.addEventListener("pointerup", () => { painting = false; });

  playBtn.addEventListener("click", () => setPlaying(!playing));
  document.getElementById(ids.step).addEventListener("click", () => { setPlaying(false); step(); draw(); });
  document.getElementById(ids.seed).addEventListener("click", () => { reseed(); draw(); });
  document.getElementById(ids.ranks).addEventListener("change", e => { ranks = Number(e.target.value); draw(); });
  document.getElementById(ids.halo).addEventListener("change", e => { showHalo = e.target.checked; draw(); });
  document.addEventListener("themechange", () => { readColors(); draw(); });
  document.addEventListener("langchange", () => { setPlaying(playing); draw(); });
  new ResizeObserver(resize).observe(canvas);
  whenVisible(canvas, v => { visible = v; });

  readColors();
  reseed();
  setPlaying(playing);
  resize();
  requestAnimationFrame(frame);
}

// ------------------------------------------------------------------ 3D
export function initLife3D(ids) {
  const canvas = document.getElementById(ids.canvas);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const N = 24, NN = N * N;
  let cur = new Uint8Array(N * NN), nxt = new Uint8Array(N * NN);
  let generation = 0, population = 0, seed = 2027, history = [];
  let playing = !reducedMotion, spin = !reducedMotion, visible = true;
  let angle = 0.6, colors = {};
  const playBtn = document.getElementById(ids.play);
  const readout = document.getElementById(ids.readout);
  const spinBox = document.getElementById(ids.spin);
  spinBox.checked = spin;

  function readColors() {
    colors = { live: css("--s2"), surface: css("--surface"), edge: css("--axis") };
  }

  function reseed() {
    const rand = lcg(seed++);
    // conway3D.cc: a cell starts alive with probability 20 %.
    population = 0;
    for (let i = 0; i < cur.length; i++) population += cur[i] = rand() < 0.2 ? 1 : 0;
    generation = 0;
    history = [];
  }

  function step() {
    population = 0;
    for (let z = 0; z < N; z++) {
      const zs = [(z + N - 1) % N, z, (z + 1) % N].map(v => v * NN);
      for (let y = 0; y < N; y++) {
        const ys = [(y + N - 1) % N, y, (y + 1) % N].map(v => v * N);
        for (let x = 0; x < N; x++) {
          const xs = [(x + N - 1) % N, x, (x + 1) % N];
          let n = 0;
          for (const a of zs) for (const b of ys) for (const c of xs) n += cur[a + b + c];
          const id = z * NN + y * N + x;
          n -= cur[id];
          const v = (n === 5) | ((cur[id] === 1) & (n === 4));
          nxt[id] = v;
          population += v;
        }
      }
    }
    [cur, nxt] = [nxt, cur];
    generation++;
    history.push(population);
    if (history.length > 40) history.shift();
    if (population < 30 || (history.length === 40 && new Set(history).size <= 2)) reseed();
  }

  let size = 500, dpr = 1;
  function resize() {
    dpr = window.devicePixelRatio || 1;
    size = canvas.clientWidth || 500;
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    draw();
  }

  const tilt = 0.5, cosT = Math.cos(tilt), sinT = Math.sin(tilt);
  function project(x, y, z, cosA, sinA, scale) {
    const xr = x * cosA - z * sinA, zr = x * sinA + z * cosA;
    const yr = y * cosT - zr * sinT, depth = y * sinT + zr * cosT;
    return [size / 2 + xr * scale, size / 2 + yr * scale, depth];
  }

  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    const scale = size / (N * 1.85), cosA = Math.cos(angle), sinA = Math.sin(angle), h = N / 2;

    // Bounding cube.
    const corners = [];
    for (const a of [-h, h]) for (const b of [-h, h]) for (const c of [-h, h]) corners.push(project(a, b, c, cosA, sinA, scale));
    ctx.strokeStyle = colors.edge;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = 0; i < 8; i++) for (const bit of [1, 2, 4]) if (!(i & bit)) {
      ctx.moveTo(corners[i][0], corners[i][1]);
      ctx.lineTo(corners[i | bit][0], corners[i | bit][1]);
    }
    ctx.stroke();

    const pts = [];
    for (let z = 0; z < N; z++) for (let y = 0; y < N; y++) for (let x = 0; x < N; x++)
      if (cur[z * NN + y * N + x]) pts.push(project(x - h + 0.5, y - h + 0.5, z - h + 0.5, cosA, sinA, scale));
    pts.sort((a, b) => b[2] - a[2]);
    const s = scale * 0.82;
    ctx.fillStyle = colors.live;
    ctx.strokeStyle = colors.surface;
    ctx.lineWidth = Math.max(0.5, scale * 0.08);
    for (const [px, py, depth] of pts) {
      const near = 1 - Math.min(1, Math.max(0, (depth + h * 1.75) / (h * 3.5)));
      ctx.globalAlpha = 0.3 + 0.7 * near;
      ctx.fillRect(px - s / 2, py - s / 2, s, s);
      ctx.strokeRect(px - s / 2, py - s / 2, s, s);
    }
    ctx.globalAlpha = 1;
    readout.textContent = t("readout3d", { g: generation, n: population.toLocaleString("en-US") });
  }

  let lastStep = 0, lastFrame = 0;
  function frame(t) {
    if (visible) {
      const dt = lastFrame ? Math.min(t - lastFrame, 50) : 16;
      let dirty = false;
      if (spin) { angle += dt * 0.00035; dirty = true; }
      if (playing && t - lastStep > 260) { lastStep = t; step(); dirty = true; }
      if (dirty) draw();
    }
    lastFrame = t;
    requestAnimationFrame(frame);
  }

  function setPlaying(on) {
    playing = on;
    playBtn.textContent = on ? t("pause") : t("play");
    playBtn.setAttribute("aria-pressed", String(on));
  }

  playBtn.addEventListener("click", () => setPlaying(!playing));
  document.getElementById(ids.seed).addEventListener("click", () => { reseed(); draw(); });
  spinBox.addEventListener("change", e => { spin = e.target.checked; });
  document.addEventListener("themechange", () => { readColors(); draw(); });
  document.addEventListener("langchange", () => { setPlaying(playing); draw(); });
  new ResizeObserver(resize).observe(canvas);
  whenVisible(canvas, v => { visible = v; });

  readColors();
  reseed();
  setPlaying(playing);
  resize();
  requestAnimationFrame(frame);
}
