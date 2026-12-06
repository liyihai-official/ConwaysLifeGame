"""Tables (CSV / Markdown / LaTeX booktabs) and the Markdown report of one campaign."""
from __future__ import annotations

import datetime as _dt
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from conway_data import SERIES_KEYS, Campaign


# ----------------------------------------------------------------------------- tables
@dataclass
class Col:
    key: str
    header: str
    fmt: str = "{}"           # format applied to the value
    tex: Optional[str] = None  # LaTeX header (defaults to header)


def _cell(value, fmt: str) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "–"
    try:
        return fmt.format(value)
    except (ValueError, TypeError):
        return str(value)


def _numeric(df: pd.DataFrame, col: Col) -> bool:
    return col.key in df and pd.api.types.is_numeric_dtype(df[col.key])


def render_markdown(df: pd.DataFrame, cols: Sequence[Col]) -> str:
    head = "| " + " | ".join(c.header for c in cols) + " |"
    rule = "|" + "|".join("---:" if _numeric(df, c) else ":---" for c in cols) + "|"
    body = ["| " + " | ".join(_cell(row[c.key], c.fmt) for c in cols) + " |"
            for _, row in df.iterrows()]
    return "\n".join([head, rule] + body)


def _tex_escape(text: str) -> str:
    for a, b in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("_", r"\_"),
                 ("#", r"\#"), ("×", r"$\times$"), ("–", "--"), ("≥", r"$\geq$")):
        text = text.replace(a, b)
    return text


def render_latex(df: pd.DataFrame, cols: Sequence[Col], caption: str = "", label: str = "") -> str:
    align = "".join("r" if _numeric(df, c) else "l" for c in cols)
    lines = [r"\begin{table}[htbp]", r"\centering", r"\small", rf"\begin{{tabular}}{{{align}}}",
             r"\toprule",
             " & ".join(c.tex or _tex_escape(c.header) for c in cols) + r" \\", r"\midrule"]
    previous = None
    for _, row in df.iterrows():
        group = tuple(row[k] for k in ("scaling", "dim") if k in row)
        if previous is not None and group != previous:
            lines.append(r"\midrule")
        previous = group
        lines.append(" & ".join(_tex_escape(_cell(row[c.key], c.fmt)) for c in cols) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    if caption:
        lines.append(rf"\caption{{{_tex_escape(caption)}}}")
    if label:
        lines.append(rf"\label{{{label}}}")
    lines.append(r"\end{table}")
    return "\n".join(lines) + "\n"


def write_table(df: pd.DataFrame, cols: Sequence[Col], out_dir: Path, name: str,
                caption: str = "") -> str:
    """Write <name>.csv (full precision, all listed columns), .md and .tex; return the Markdown."""
    out_dir.mkdir(parents=True, exist_ok=True)
    df[[c.key for c in cols]].to_csv(out_dir / f"{name}.csv", index=False)
    markdown = render_markdown(df, cols)
    (out_dir / f"{name}.md").write_text(markdown + "\n")
    (out_dir / f"{name}.tex").write_text(render_latex(df, cols, caption, f"tab:{name}"))
    return markdown


STRONG_COLS = [
    Col("dim", "dim"), Col("np", "ranks"), Col("nodes", "nodes"), Col("ppn", "ranks/node"),
    Col("reps", "reps"), Col("t_median", "time (s)", "{:.4f}"), Col("cv_pct", "CV %", "{:.2f}"),
    Col("speedup", "speedup", "{:.1f}"), Col("efficiency", "efficiency", "{:.3f}"),
    Col("gcups", "Gcell/s", "{:.1f}"),
    Col("ns_per_cell_gen_core", "ns/cell/gen/core", "{:.3f}"),
    Col("karp_flatt", "Karp-Flatt e", "{:.4f}"),
]
WEAK_COLS = [
    Col("dim", "dim"), Col("np", "ranks"), Col("nodes", "nodes"), Col("ppn", "ranks/node"),
    Col("shape", "global grid"), Col("reps", "reps"), Col("t_median", "time (s)", "{:.4f}"),
    Col("cv_pct", "CV %", "{:.2f}"), Col("efficiency", "efficiency", "{:.3f}"),
    Col("speedup", "scaled speedup", "{:.1f}"), Col("gcups", "Gcell/s", "{:.1f}"),
    Col("ns_per_cell_gen_core", "ns/cell/gen/core", "{:.3f}"),
]
NODE_COLS = [
    Col("scaling", "scaling"), Col("dim", "dim"), Col("ppn", "ranks/node"), Col("nodes", "nodes"),
    Col("np", "ranks"), Col("t_median", "time (s)", "{:.4f}"),
    Col("efficiency", "efficiency", "{:.3f}"), Col("eff_intra", "intra-node eff.", "{:.3f}"),
    Col("eff_inter", "inter-node eff.", "{:.3f}"),
]
DECOMP_COLS = [
    Col("scaling", "scaling"), Col("dim", "dim"), Col("np", "ranks"), Col("ppn", "ranks/node"),
    Col("dims", "process grid"), Col("owned_max", "largest block"),
    Col("imbalance", "imbalance", "{:.4f}"), Col("x_extent_min", "min X row"),
    Col("halo_pct", "halo/owned %", "{:.3f}"), Col("buffer_MiB", "buffers MiB/rank", "{:.1f}"),
    Col("inter_pct", "inter-node bytes %", "{:.1f}"),
    Col("inter_KiB_node", "KiB/gen off busiest node", "{:.1f}"),
    Col("inter_msgs_node_max", "msgs/gen off busiest node"),
    Col("inter_node_MBps_max", "MB/s off busiest node", "{:.1f}"),
]


# ----------------------------------------------------------------------------- report
def _fmt_list(values) -> str:
    return ", ".join(str(v) for v in values)


def _jobs_table(campaign: Campaign) -> str:
    rows = []
    used = Counter(campaign.runs["job"])
    for job, meta in sorted(campaign.meta.items()):
        racks = Counter(h.split("c")[0] for h in meta.hosts)
        rows.append(dict(job=job, queue=meta.queue, nodes=meta.nodes, date=meta.date, git=meta.git,
                         nps=meta.settings.get("NPS", ""), reps=meta.settings.get("REPS", ""),
                         racks=" ".join(f"{r}×{n}" for r, n in sorted(racks.items())),
                         runs_used=used.get(job, 0)))
    df = pd.DataFrame(rows)
    cols = [Col("job", "job"), Col("queue", "queue"), Col("nodes", "nodes"), Col("nps", "NPS"),
            Col("reps", "REPS"), Col("runs_used", "runs used"), Col("racks", "racks"),
            Col("git", "git"), Col("date", "start (UTC)")]
    return render_markdown(df, cols)


def _settings_section(campaign: Campaign) -> List[str]:
    metas = list(campaign.meta.values())
    if not metas:
        return ["No meta_*.txt files found."]
    keys = sorted({k for m in metas for k in m.settings})
    common, varying = [], []
    for key in keys:
        values = {m.job: m.settings.get(key, "") for m in metas}
        (common if len(set(values.values())) == 1 else varying).append((key, values))
    out = ["Settings shared by every job: " +
           ", ".join(f"`{k}={next(iter(v.values()))}`" for k, v in common if k != "NPS") + "."]
    for key, values in varying:
        if key == "NPS":
            continue
        out.append(f"- `{key}` differs: " + "; ".join(f"{job}: `{v}`" for job, v in sorted(values.items())))
    build = metas[0].build
    flags = [f"`{k}={build[k]}`" for k in ("CMAKE_CXX_COMPILER", "CMAKE_BUILD_TYPE", "CMAKE_CXX_FLAGS",
                                          "CMAKE_CXX_FLAGS_RELEASE", "CONWAY_ENABLE_OPENMP",
                                          "DATA_TYPE") if k in build]
    if flags:
        out.append("")
        out.append("Build (from the first job's CMakeCache): " + ", ".join(flags) + ".")
    mpich = {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in metas[0].mpich)}
    if mpich:
        out.append(f"MPI: MPICH {mpich.get('MPICH Version', '?')}, device {mpich.get('MPICH Device', '?')}.")
    return out


def _series_name(key) -> str:
    scaling, dim, size, gens = key
    where = "global" if scaling == "strong" else "per rank"
    return f"{scaling} {dim} ({size.replace('x', '×')} {where}, {gens} generations)"


def _scaling_bullets(points: pd.DataFrame, scaling: str, ppn_full: int) -> List[str]:
    out = []
    for key, grp in points[points["scaling"] == scaling].groupby(SERIES_KEYS):
        grp = grp.sort_values("np")
        base, last = grp.iloc[0], grp.iloc[-1]
        good = grp[grp["efficiency"] >= 0.9]
        good_np = int(good["np"].max()) if not good.empty else None
        contiguous = grp[grp["np"] <= (good_np or 0)]
        holds = good_np is not None and (contiguous["efficiency"] >= 0.9).all()
        full = grp[(grp["nodes"] == 1) & (grp["ppn"] == ppn_full)]
        text = (f"**{_series_name(key)}**: {base['t_median']:.3f} s on {int(base['np'])} rank(s) → "
                f"{last['t_median']:.3f} s on {int(last['np'])} ranks / {int(last['nodes'])} nodes; ")
        if scaling == "strong":
            text += f"speedup {last['speedup']:.1f}, efficiency {last['efficiency']:.3f}"
        else:
            text += f"efficiency {last['efficiency']:.3f} (scaled speedup {last['speedup']:.1f})"
        text += f", {last['gcups']:.1f} Gcell/s."
        if good_np is not None:
            text += (f" Efficiency stays ≥ 0.9 up to {good_np} ranks" if holds
                     else f" Largest np with efficiency ≥ 0.9: {good_np}")
            text += "."
        if not full.empty:
            text += f" One full node ({ppn_full} ranks): efficiency {full['efficiency'].iloc[0]:.3f}."
        out.append("- " + text)
    return out


def _node_bullets(points: pd.DataFrame, ppn_full: int) -> List[str]:
    out = []
    data = points[(points["ppn"] == ppn_full) & points["eff_inter"].notna()]
    for key, grp in data.groupby(SERIES_KEYS):
        grp = grp.sort_values("nodes")
        if grp["nodes"].nunique() < 2:
            continue
        pairs = ", ".join(f"{int(n)} nodes {e:.3f}" for n, e in zip(grp["nodes"], grp["eff_inter"])
                          if n > 1)
        out.append(f"- {_series_name(key)}: inter-node efficiency vs 1 full node: {pairs}.")
    return out


def build_report(campaign: Campaign, points: pd.DataFrame, model: Optional[pd.DataFrame],
                 run_logs: Optional[pd.DataFrame], check_logs: Optional[pd.DataFrame],
                 log_vs_csv: Optional[pd.DataFrame], tables: Dict[str, str],
                 figures: Dict[str, object], out_dir: Path) -> str:
    ppn = campaign.ppn_max
    lines: List[str] = []
    add = lines.append
    add(f"# Conway scaling results: {campaign.platform}")
    add("")
    add(f"Generated {_dt.datetime.now().strftime('%Y-%m-%d %H:%M')} by `analysis/analyze.py` from "
        f"`{campaign.results_dir}`. Times are the MPI_MAX over ranks of the summed "
        f"`conway::evolve()` time (no initialisation, no output). Speedup and efficiency use the "
        f"median of the repetitions and the smallest process count of each series as the base.")
    add("")

    add("## Jobs")
    add("")
    add(_jobs_table(campaign))
    add("")
    lines.extend(_settings_section(campaign))
    add("")

    add("## Data quality")
    add("")
    add(f"- {len(campaign.runs)} runs used in {points.groupby(SERIES_KEYS).ngroups} series, "
        f"{len(points)} (series, np) points.")
    if not campaign.dropped.empty:
        for reason, grp in campaign.dropped.groupby("reason"):
            add(f"- Not used ({reason}): " + ", ".join(f"`{k}` (job {j})" for k, j in zip(grp['key'], grp['job'])))
    mixed = points[points["jobs"].str.contains(" ")]
    for _, row in mixed.iterrows():
        add(f"- {row['scaling']} {row['dim']} np={int(row['np'])} combines repetitions from jobs "
            f"{row['jobs']} (queues: {row['queues']}).")
    if not campaign.checks.empty:
        status = Counter(campaign.checks["status"])
        tested = sorted(campaign.checks["np"].unique())
        add(f"- Correctness checks (tests/conway_correctness): {dict(status)} for np = {_fmt_list(tested)}.")
        missing = sorted(set(points["np"]) - set(tested))
        if missing:
            add(f"- No correctness check recorded for np = {_fmt_list(missing)}.")
    if check_logs is not None and not check_logs.empty:
        counters = [c for c in check_logs.columns if c not in ("job", "np", "file")]
        totals = {c: int(check_logs[c].fillna(0).sum()) for c in counters}
        add(f"- Check logs: totals over {len(check_logs)} logs: " +
            ", ".join(f"{k} = {v}" for k, v in totals.items()) + ".")
    if run_logs is not None and not run_logs.empty:
        checks = ["complete", "owned_match", "buffer_match", "one_thread_per_rank",
                  "pinned_single_core", "cores_unique_per_node", "reserved_cores_free",
                  "block_placement"]
        summary = ", ".join(f"{c} {int(run_logs[c].fillna(False).astype(bool).sum())}/{len(run_logs)}"
                            for c in checks if c in run_logs)
        add(f"- Run logs ({len(run_logs)}): {summary}. `owned_match` and `buffer_match` compare every "
            f"rank's logged block and buffer size with the model in `conway_comm.py`; "
            f"`block_placement` means rank r ran on entry r % ppn of the bind list.")
        uneven = run_logs[run_logs["socket_imbalance_ranks"] > 1]
        if not uneven.empty:
            cases = sorted(set(zip(uneven["np"], uneven["ppn"])))
            add("- Uneven socket split (> 1 rank) in: " +
                ", ".join(f"np={a} (ppn {b})" for a, b in cases) +
                " — the last node holds fewer than ppn ranks.")
    if log_vs_csv is not None:
        add(f"- CSV rows with a log: {int(log_vs_csv['log_found'].sum())}/{len(log_vs_csv)}; "
            f"CSV time equal to log time: {int(log_vs_csv['time_match'].sum())}/{len(log_vs_csv)}.")
    add(f"- Run-to-run variability (coefficient of variation of the repetitions): median "
        f"{points['cv_pct'].median():.2f} %, max {points['cv_pct'].max():.2f} % "
        f"({points.loc[points['cv_pct'].idxmax(), 'scaling']} "
        f"{points.loc[points['cv_pct'].idxmax(), 'dim']} np={int(points.loc[points['cv_pct'].idxmax(), 'np'])}).")
    add("")

    for scaling, table in (("strong", "strong_scaling"), ("weak", "weak_scaling")):
        if table not in tables:
            continue
        add(f"## {scaling.capitalize()} scaling")
        add("")
        lines.extend(_scaling_bullets(points, scaling, ppn))
        add("")
        add(tables[table])
        add("")

    if "node_scaling" in tables:
        add("## Intra-node vs inter-node efficiency")
        add("")
        add("`intra-node eff.` is the efficiency of the single-node run with the same ranks per node; "
            "`inter-node eff.` = efficiency / intra-node eff., i.e. N nodes at that ppn compared "
            "with one node at that ppn.")
        add("")
        lines.extend(_node_bullets(points, ppn))
        add("")
        add(tables["node_scaling"])
        add("")

    if model is not None and "decomposition" in tables:
        add("## Decomposition and halo model")
        add("")
        strong = model[model["scaling"] == "strong"]
        if not strong.empty:
            worst = strong.loc[strong["halo_per_cell_max"].idxmax()]
            add(f"- Largest surface-to-volume ratio (strong): {100 * worst['halo_per_cell_max']:.3f} % "
                f"halo cells per owned cell ({worst['dim']}, np={int(worst['np'])}, grid {worst['dims']}).")
        multi = model[model["inter_bytes_node_max"] > 0]
        if not multi.empty:
            top = multi.loc[multi["inter_node_MBps_max"].idxmax()]
            add(f"- Highest modelled inter-node halo rate: {top['inter_node_MBps_max']:.0f} MB/s off "
                f"one node ({top['scaling']} {top['dim']}, np={int(top['np'])}), averaged over the evolve time.")
        add(f"- `imbalance` = largest owned block / mean block; `min X row` = shortest contiguous "
            f"(vectorised) row of any rank.")
        add("")
        add(tables["decomposition"])
        add("")

    if figures:
        add("## Figures")
        add("")
        add("Drawn at their printed width; `figures/figures.tex` holds the LaTeX figure "
            "environments with these captions.")
        add("")
        for number, (name, fig) in enumerate(figures.items(), 1):
            png = [p for p in fig.paths if p.suffix == ".png"]
            show = png[0] if png else fig.paths[0]
            add(f"![{name}]({show.relative_to(out_dir).as_posix()})")
            add("")
            add(f"*Figure {number}. {fig.caption_md}*")
            add("")
    return "\n".join(lines) + "\n"
