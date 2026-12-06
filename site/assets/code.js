// Code excerpts read from the copied sources (_site/code/), so the page always
// shows the code as committed, with line numbers that match GitHub.

import { t } from "./i18n.js";

const KEYWORDS = new Set(`template typename class struct namespace using typedef public private protected
  const constexpr static inline return if else for while do switch case break continue default new delete
  operator noexcept explicit friend virtual override this true false nullptr sizeof static_cast
  reinterpret_cast const_cast dynamic_cast static_assert try catch throw`.split(/\s+/));
const TYPES = new Set(`void int unsigned long short char bool double float auto size_t uint8_t uint16_t
  int64_t T NumD N MPI_Datatype MPI_Comm MPI_Request MPI_File MPI_Status std`.split(/\s+/));

const TOKEN = /(\/\*[\s\S]*?\*\/|\/\/[^\n]*)|("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(^[ \t]*#[^\n]*)|(\b0[xX][\da-fA-F']+\b|\b\d[\d']*(?:\.\d+)?(?:[eE][+-]?\d+)?[uUlLfFzZ]*)|([A-Za-z_]\w*)/gm;

function tokenize(text) {
  const tokens = [];
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > last) tokens.push(["", text.slice(last, m.index)]);
    let type = "";
    if (m[1]) type = "com";
    else if (m[2]) type = "str";
    else if (m[3]) type = "pre";
    else if (m[4]) type = "num";
    else if (KEYWORDS.has(m[5])) type = "kw";
    else if (TYPES.has(m[5])) type = "type";
    else if (/^\s*\(/.test(text.slice(m.index + m[0].length, m.index + m[0].length + 4))) type = "fn";
    tokens.push([type, m[0]]);
    last = m.index + m[0].length;
  }
  if (last < text.length) tokens.push(["", text.slice(last)]);
  return tokens;
}

/** Highlighted lines as DOM fragments (no innerHTML: source text stays text). */
function highlightLines(text) {
  const lines = [[]];
  for (const [type, value] of tokenize(text)) {
    value.split("\n").forEach((part, i) => {
      if (i > 0) lines.push([]);
      if (!part) return;
      if (!type) { lines[lines.length - 1].push(document.createTextNode(part)); return; }
      const span = document.createElement("span");
      span.className = "tok-" + type;
      span.textContent = part;
      lines[lines.length - 1].push(span);
    });
  }
  return lines;
}

function stripForBraces(line) {
  return line.replace(/\/\/.*$/, "").replace(/"(?:\\.|[^"\\])*"/g, '""').replace(/'(?:\\.|[^'\\])*'/g, "''");
}

/** [first, last] 0-based line range of a snippet spec, or null. */
export function locate(lines, spec) {
  const start = new RegExp(spec.start);
  const s = lines.findIndex(l => start.test(l));
  if (s < 0) return null;
  let e = -1;
  if (spec.end) {
    const end = new RegExp(spec.end);
    e = lines.findIndex((l, i) => i > s && end.test(l));
  } else {
    let depth = 0, opened = false;
    for (let i = s; i < lines.length && e < 0; i++) {
      for (const ch of stripForBraces(lines[i])) {
        if (ch === "{") { depth++; opened = true; } else if (ch === "}") depth--;
      }
      if (opened && depth <= 0) e = i;
    }
  }
  if (e < 0) return null;
  return [Math.max(0, s - (spec.before || 0)), e];
}

const fileCache = new Map();
function fetchSource(path) {
  if (!fileCache.has(path)) {
    fileCache.set(path, fetch("code/" + path).then(r => {
      if (!r.ok) throw new Error(r.status + " " + path);
      return r.text();
    }));
  }
  return fileCache.get(path);
}

function el(tag, attrs = {}, text) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * Fill a .code-card with an excerpt. Returns a handle for highlighting lines
 * (used by the evolve() walkthrough), or null if the source cannot be read.
 */
export async function renderSnippet(card, spec, meta) {
  card.textContent = "";
  const head = el("div", { class: "code-head" });
  const path = el("span", { class: "path", title: spec.file }, spec.file);
  const range = el("span", { class: "lines" });
  head.append(path, range, el("span", { class: "spacer" }));
  const pre = el("pre", { class: "code" + (spec.tall ? " tall" : ""), tabindex: "0" });
  pre.style.position = "relative";
  pre.append(el("div", { class: "loading" }, t("loading", { file: spec.file })));
  card.append(head, pre);

  let text;
  try {
    text = await fetchSource(spec.file);
  } catch (error) {
    pre.firstChild.textContent = t("noSource");
    return null;
  }
  const all = text.split("\n");
  const found = locate(all, spec);
  if (!found) {
    pre.firstChild.textContent = t("noExcerpt", { file: spec.file });
    return null;
  }
  const [first, last] = found;
  const body = all.slice(first, last + 1);
  // Strip the common indentation so excerpts start at the left edge.
  const indent = Math.min(...body.filter(l => l.trim()).map(l => l.match(/^ */)[0].length));
  const shown = body.map(l => l.slice(indent)).join("\n");

  const rows = highlightLines(shown).map((nodes, i) => {
    const row = el("span", { class: "ln", "data-n": String(first + i + 1) });
    row.append(...nodes, document.createTextNode("\n"));
    return row;
  });
  pre.textContent = "";
  pre.append(...rows);

  const commit = meta.commit || "master";
  range.textContent = `L${first + 1}–${last + 1}`;
  const link = el("a", { href: `${meta.repo}/blob/${commit}/${meta.project_dir}/${spec.file}#L${first + 1}-L${last + 1}` }, t("github"));
  const copy = el("button", { type: "button" }, t("copy"));
  copy.addEventListener("click", () => {
    navigator.clipboard?.writeText(body.join("\n")).then(() => {
      copy.textContent = t("copied");
      setTimeout(() => { copy.textContent = t("copy"); }, 1200);
    });
  });
  head.append(copy);
  // Link to the Doxygen page that documents this code.
  let api = null;
  if (spec.doc && meta.api !== false) {
    api = el("a", { href: "api/" + spec.doc, "data-api-link": "" }, t("apiDocs"));
    head.append(api);
  }
  head.append(link);
  document.addEventListener("langchange", () => {
    copy.textContent = t("copy");
    link.textContent = t("github");
    if (api) api.textContent = t("apiDocs");
  });

  return {
    pre,
    first: first + 1,
    lines: body,
    /** 1-based file line of the first line matching re at or after line `after`. */
    find(re, after = first + 1) {
      for (let i = Math.max(0, after - first - 1); i < body.length; i++) if (re.test(body[i])) return first + 1 + i;
      return -1;
    },
    highlight(from, to) {
      pre.classList.toggle("dim", from > 0);
      rows.forEach((row, i) => row.classList.toggle("hl", from > 0 && first + 1 + i >= from && first + 1 + i <= to));
      const target = rows[from - first - 1];
      if (target) pre.scrollTo({ top: Math.max(0, target.offsetTop - 48), behavior: "smooth" });
    },
  };
}
