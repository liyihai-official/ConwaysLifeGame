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


SINGLE_COLS = [
    Col("scaling", "scaling"), Col("dim", "dim"), Col("ppn", "ranks"),
    Col("t_median", "time (s)", "{:.4f}"), Col("gcups_per_node", "Gcell/s per node", "{:.1f}"),
    Col("gcups_linear", "linear Gcell/s", "{:.1f}"), Col("fraction_linear", "of linear", "{:.3f}"),
    Col("cost_vs_one", "time per cell vs 1 rank", "{:.3f}"),
]
GRAIN_COLS = [
    Col("scaling", "scaling"), Col("dim", "dim"), Col("nodes", "nodes"), Col("np", "ranks"),
    Col("cells_per_rank", "cells/rank", "{:,.0f}"), Col("t_gen_ms", "ms/generation", "{:.3f}"),
    Col("ns_per_cell_gen_core", "ns/cell/gen/core", "{:.3f}"),
    Col("cost_vs_node", "vs 1 full node", "{:.3f}"), Col("cost_vs_one", "vs 1 rank", "{:.3f}"),
]
WALL_COLS = [
    Col("scaling", "scaling"), Col("dim", "dim"), Col("nodes", "nodes"), Col("np", "ranks"),
    Col("global_gcells", "global Gcells", "{:.2f}"), Col("runs_timed", "runs"),
    Col("wall_s", "wall s/run", "{:.0f}"), Col("evolve_s", "evolve s", "{:.3f}"),
    Col("evolve_pct", "evolve %", "{:.2f}"), Col("outside_s", "outside s", "{:.1f}"),
    Col("outside_model_s", "model outside s", "{:.1f}"), Col("init_model_s", "model init s", "{:.1f}"),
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


def _single_node_bullets(single: pd.DataFrame) -> List[str]:
    if single is None or single.empty:
        return []
    out = []
    scaling = "weak" if "weak" in set(single["scaling"]) else "strong"
    data = single[single["scaling"] == scaling]
    ends = {}
    for dim, grp in data.groupby("dim"):
        grp = grp.sort_values("ppn")
        last = grp.iloc[-1]
        ends[dim] = last
        linear = grp[grp["fraction_linear"] >= 0.95]
        knee = linear.iloc[-1] if not linear.empty else grp.iloc[0]
        out.append(f"- {scaling} {dim}, one node: with {int(last['ppn'])} processes the node reaches "
                   f"{last['fraction_linear']:.3f} of linear throughput ({last['gcups_per_node']:.1f} of "
                   f"{last['gcups_linear']:.1f} Gcell/s); each core takes {last['cost_vs_one']:.3f}× as long "
                   f"per cell as one process alone. Throughput stays within 5 % of linear up to "
                   f"{int(knee['ppn'])} processes ({knee['gcups_per_node']:.1f} Gcell/s) and keeps rising "
                   f"after that, so fully populated nodes give the most cell updates per node-hour.")
    if {"2D", "3D"} <= set(ends):
        a, b = ends["2D"], ends["3D"]
        out.append(f"- The per-core slowdown is the same in 2D ({a['cost_vs_one']:.3f}×) and 3D "
                   f"({b['cost_vs_one']:.3f}×), although the full 3D node updates "
                   f"{a['gcups_per_node'] / b['gcups_per_node']:.1f}× fewer cells per second. With one-byte "
                   f"cells, an update reads about one byte and writes one in both cases (neighbouring rows "
                   f"or planes stay in cache), so 3D asks for roughly a third of the memory bandwidth of 2D: "
                   f"memory bandwidth alone does not explain the loss. Core frequency with every core busy "
                   f"and the shared caches are candidates; neither was measured in these runs.")
    return out


def _grain_bullets(grain: pd.DataFrame, pairs: pd.DataFrame) -> List[str]:
    out = []
    if pairs is not None:
        for _, r in pairs.iterrows():
            out.append(f"- Strong and weak runs with the same block agree: {r['dim']} np={int(r['np'])} "
                       f"({int(r['nodes'])}×{int(r['ppn'])}), {r['cells_per_rank_strong']:,.0f} cells per "
                       f"process: {r['t_gen_ms_strong']:.3f} ms (strong) vs {r['t_gen_ms_weak']:.3f} ms "
                       f"(weak) per generation ({r['diff_pct']:+.1f} %).")
    if grain is None or grain.empty:
        return out
    for (scaling, dim), grp in grain.groupby(["scaling", "dim"]):
        grp = grp.sort_values("cells_per_rank", ascending=False)
        if scaling == "strong":
            over = grp[grp["cost_vs_node"] > 1.15]
            within = grp if over.empty else grp[grp["cells_per_rank"] > over["cells_per_rank"].iloc[0]]
            small = grp.iloc[-1]
            text = (f"- strong {dim}: the cost per cell stays within 15 % of one full node down to "
                    f"{within['cells_per_rank'].iloc[-1]:,.0f} cells per process "
                    f"({int(within['nodes'].iloc[-1])} nodes); at the smallest block, "
                    f"{small['cells_per_rank']:,.0f} cells ({int(small['nodes'])} nodes), it is "
                    f"{small['cost_vs_node']:.2f}× one full node.")
            fastest = grp.loc[grp["t_gen_ms"].idxmin()]
            if int(fastest["nodes"]) != int(grp["nodes"].max()):
                after = grp[grp["nodes"] > fastest["nodes"]].sort_values("nodes")
                text += (f" The time per generation is lowest at {int(fastest['nodes'])} nodes "
                         f"({fastest['t_gen_ms']:.3f} ms) and does not fall with more nodes: "
                         + ", ".join(f"{int(n)} nodes {t:.3f} ms" for n, t in zip(after["nodes"], after["t_gen_ms"]))
                         + ".")
            out.append(text)
        else:
            multi = grp[grp["nodes"] > 1]
            if not multi.empty:
                out.append(f"- weak {dim}, fixed {grp['cells_per_rank'].iloc[0]:,.0f} cells per process: "
                           f"{multi['cost_vs_node'].min():.2f}–{multi['cost_vs_node'].max():.2f}× one full "
                           f"node from {int(multi['nodes'].min())} to {int(multi['nodes'].max())} nodes.")
    return out


def _wall_bullets(walls: pd.DataFrame, table: pd.DataFrame, fit) -> List[str]:
    if walls is None or table is None or table.empty:
        return []
    out = [f"- Wall time per run (end of the previous run of the same job to the end of this one, "
           f"1 s resolution) is known for {int(walls['wall_s'].notna().sum())} of {len(walls)} runs; "
           f"for the others the run before it failed or ran in another job. It includes the job-step launch, MPI "
           f"start-up, the initial state and teardown besides the timed loop."]
    for (scaling, dim), grp in table.groupby(["scaling", "dim"]):
        grp = grp.sort_values("nodes")
        first, last = grp.iloc[0], grp.iloc[-1]
        unit = "node" if int(first["nodes"]) == 1 else "nodes"
        out.append(f"- {scaling} {dim}: {first['wall_s']:.0f} s per run on {int(first['nodes'])} {unit} "
                   f"({first['global_gcells']:.2f} Gcells) → {last['wall_s']:.0f} s on {int(last['nodes'])} "
                   f"nodes ({last['global_gcells']:.2f} Gcells), of which {last['evolve_s']:.3f} s "
                   f"({last['evolve_pct']:.2f} %) is the timed evolve.")
    b = ", ".join(f"{1e9 * v:.2f} ns ({d})" for d, v in sorted(fit.b.items()))
    out.append(f"- Time outside the timed loop ≈ a + c·nodes + b·global cells with a = {fit.a:.2f} s, "
               f"c = {fit.c:.3f} s per node, b = {b} per global cell (R² = {fit.r2:.3f}, RMS residual "
               f"{fit.rms:.1f} s over {fit.runs} runs).")
    worst = table.loc[table["init_model_s"].idxmax()]
    out.append(f"- The b term is the initial state: every rank draws the random value of every global "
               f"cell and keeps only its own block (`conway2D.cc`, `conway3D.cc`), so it follows the "
               f"global grid, not the block per rank. It lies outside the timed loop and does not change "
               f"the scaling results, but it is about {worst['init_model_s']:.0f} s of each "
               f"{worst['wall_s']:.0f}-s {worst['scaling']} {worst['dim']} run on {int(worst['nodes'])} nodes.")
    return out


FURTHER_WORK = [
    "- **Split the evolve time into phases and report every rank, not only the slowest.** Each "
    "generation of `conway::evolve` posts the halo receives and sends, updates the interior while "
    "the messages are in flight, waits in `finish_halo_exchange` (`MPI_Waitall`) and then updates the "
    "boundary. Only the per-rank sum of the whole call, reduced with `MPI_MAX`, is logged now. "
    "Accumulate the four phases (post, interior, wait, boundary) per rank, reduce each with the minimum, "
    "mean and maximum over ranks (or write all ranks), and parse them in `conway_logs.py`.",
    "- Questions it answers: how much of the strong-scaling loss across nodes is waiting for halos "
    "rather than computing; why strong 2D stops getting faster at about 0.3 ms per generation from 32 "
    "nodes on; whether the 24-node 2D dip comes from a few slow ranks or nodes (maximum well above the "
    "mean) or is uniform; and how much of the halo exchange the interior update actually hides with one "
    "thread per rank.",
    "- Runs needed: the strong-scaling points at 1, 16, 24, 32, 48 and 64 nodes, 2D and 3D, three "
    "repetitions each. Strong-scaling runs take about 10 s each including start-up (see the wall-time "
    "section), so this costs little compared with the weak-scaling runs.",
]


def build_report(campaign: Campaign, points: pd.DataFrame, model: Optional[pd.DataFrame],
                 run_logs: Optional[pd.DataFrame], check_logs: Optional[pd.DataFrame],
                 log_vs_csv: Optional[pd.DataFrame], tables: Dict[str, str],
                 figures: Dict[str, object], out_dir: Path,
                 extra: Optional[Dict[str, object]] = None) -> str:
    """extra may hold 'single', 'grain', 'pairs', 'walls', 'wall_table' and 'fit' (see analyze.py)."""
    extra = extra or {}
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
        not_started = run_logs[~run_logs["started"].astype(bool)]
        started = run_logs[run_logs["started"].astype(bool)]
        checks = ["complete", "owned_match", "buffer_match", "one_thread_per_rank",
                  "pinned_single_core", "cores_unique_per_node", "reserved_cores_free",
                  "block_placement"]
        summary = ", ".join(f"{c} {int(started[c].fillna(False).astype(bool).sum())}/{len(started)}"
                            for c in checks if c in started)
        add(f"- Run logs of runs that started ({len(started)}): {summary}. `owned_match` and "
            f"`buffer_match` compare every rank's logged block and buffer size with the model in "
            f"`conway_comm.py`; `block_placement` means rank r ran on entry r % ppn of the bind list.")
        for _, row in not_started.iterrows():
            key = ["job", "scaling", "dim", "np", "rep"]
            in_csv = not campaign.runs.astype({"job": str}).merge(
                pd.DataFrame([row[key]]).astype({"job": str}), on=key).empty
            add(f"- Did not start: {row['scaling']} {row['dim']} np={int(row['np'])} repetition "
                f"{int(row['rep'])} (job {row['job']}): `{row['message']}`. "
                + ("It has a CSV row, check it." if in_csv else
                   "It has no CSV row, so that point uses the other repetitions."))
        uneven = started[started["socket_imbalance_ranks"] > 1]
        if not uneven.empty:
            cases = sorted(set(zip(uneven["np"], uneven["ppn"])))
            add("- Uneven socket split (> 1 rank) in: " +
                ", ".join(f"np={a} (ppn {b})" for a, b in cases) +
                " — the last node holds fewer than ppn ranks.")
    if log_vs_csv is not None:
        add(f"- CSV rows with a log: {int(log_vs_csv['log_found'].sum())}/{len(log_vs_csv)}; "
            f"CSV time equal to log time: {int(log_vs_csv['time_match'].sum())}/{len(log_vs_csv)}.")
    usual = int(points["reps"].mode().iloc[0])
    short = points[points["reps"] < usual]
    if not short.empty:
        add(f"- Points with fewer than {usual} repetitions: " + ", ".join(
            f"{r['scaling']} {r['dim']} np={int(r['np'])} ({int(r['reps'])})" for _, r in short.iterrows())
            + ".")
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

    if "single_node" in tables:
        add("## One node: where most of the efficiency goes")
        add("")
        add("Throughput of one node against the processes on it. `linear` is the one-process "
            "throughput times the processes; `time per cell vs 1 rank` = 1 / (of linear).")
        add("")
        lines.extend(_single_node_bullets(extra.get("single")))
        add("")
        add(tables["single_node"])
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

    if "grain_size" in tables:
        add("## Grain size: strong and weak scaling on one axis")
        add("")
        add(f"Fully populated nodes ({ppn} processes each), ordered by the block each process owns. "
            "`vs 1 full node` and `vs 1 rank` compare the ns per cell update per core with one full node "
            "and with one process of the same series (`vs 1 full node` = 1 / inter-node eff.).")
        add("")
        lines.extend(_grain_bullets(extra.get("grain"), extra.get("pairs")))
        add("")
        add(tables["grain_size"])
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

    if "wall_time" in tables:
        add("## Time to solution: wall time per run")
        add("")
        lines.extend(_wall_bullets(extra.get("walls"), extra.get("wall_table"), extra.get("fit")))
        add("")
        add(tables["wall_time"])
        add("")

    add("## Further work")
    add("")
    lines.extend(FURTHER_WORK)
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
