#!/usr/bin/env python3
"""Analyse the Conway scaling runs of one platform: tables, figures and a Markdown report.

    python analysis/analyze.py                                   # results/Aurora/conway
    python analysis/analyze.py --results results/Aurora/conway --out results/Aurora/analysis
    python analysis/analyze.py --exclude-job 9174611 --formats pdf

Outputs (under --out):
    report.md                 summary with the tables and figures below
    tables/points.csv         every (series, np) point with all metrics
    tables/strong_scaling.*   .csv (full precision), .md, .tex (booktabs)
    tables/weak_scaling.*
    tables/node_scaling.*     intra- vs inter-node efficiency
    tables/decomposition.*    process grid, imbalance, halo model
    tables/single_node.*      throughput of one node against the processes on it
    tables/grain_size.*       cost per cell update against the block per process (full nodes)
    tables/wall_time.*        wall time per run, time outside the timed loop and its model
    tables/wall_times.csv     every run with its wall time (from the result timestamps)
    tables/log_checks.csv     per-log consistency checks
    figures/*.pdf|png         strong_scaling, weak_scaling, efficiency_vs_ppn, single_node,
                              node_scaling, grain_size, halo_model, wall_time,
                              drawn at the printed width of an ACM or IEEE two-column paper
    figures/figures.tex       figure environments with captions, ready to \\input
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from conway_comm import model_table  # noqa: E402
from conway_data import (PROJECT_ROOT, grain_table, load_campaign, node_scaling,  # noqa: E402
                         point_stats, same_grain_pairs, single_node)
from conway_logs import compare_with_csv, scan_logs, split_failures  # noqa: E402
from conway_report import (DECOMP_COLS, GRAIN_COLS, NODE_COLS, SINGLE_COLS,  # noqa: E402
                           STRONG_COLS, WALL_COLS, WEAK_COLS, build_report, write_table)
from conway_walltime import fit_outside, run_wall_times, wall_table  # noqa: E402


def resolve(path: str) -> Path:
    """Relative paths are taken from the current directory if they exist there, else from
    the project root (the folder with CMakeLists.txt)."""
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    return PROJECT_ROOT / candidate


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--platform", default="Aurora",
                        help="platform folder under results/ (default: Aurora)")
    parser.add_argument("--results", help="results directory (default: results/<platform>/conway)")
    parser.add_argument("--out", help="output directory (default: results/<platform>/analysis)")
    parser.add_argument("--exclude-job", action="append", default=[], metavar="JOB",
                        help="ignore the runs of this PBS job id (repeatable)")
    parser.add_argument("--min-points", type=int, default=2,
                        help="drop series with fewer process counts than this (default: 2)")
    parser.add_argument("--formats", nargs="+", default=["pdf", "png"], help="figure formats")
    parser.add_argument("--paper", choices=["acm", "ieee"], default="acm",
                        help="page geometry of the figures: ACM sigconf (HPDC) or IEEE conference "
                             "(default: acm)")
    parser.add_argument("--usetex", action="store_true",
                        help="typeset figure text with LaTeX in the venue's fonts (needs latex)")
    parser.add_argument("--skip-logs", action="store_true", help="do not parse the per-run logs")
    parser.add_argument("--skip-figures", action="store_true", help="tables and report only")
    args = parser.parse_args(argv)

    results = resolve(args.results or f"results/{args.platform}/conway")
    out = resolve(args.out) if args.out else PROJECT_ROOT / "results" / args.platform / "analysis"
    tables_dir, figures_dir = out / "tables", out / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)

    campaign = load_campaign(results, exclude_jobs=args.exclude_job, min_points=args.min_points)
    points = point_stats(campaign.runs)
    model = model_table(points)
    model["halo_pct"] = 100 * model["halo_per_cell_max"]
    model["buffer_MiB"] = model["buffer_bytes_max"] / 2 ** 20
    model["inter_pct"] = 100 * model["inter_fraction"]
    model["inter_KiB_node"] = model["inter_bytes_node_max"] / 1024
    points.to_csv(tables_dir / "points.csv", index=False)
    model.to_csv(tables_dir / "halo_model.csv", index=False)

    tables = {}
    strong = points[points["scaling"] == "strong"]
    weak = points[points["scaling"] == "weak"]
    if not strong.empty:
        tables["strong_scaling"] = write_table(strong, STRONG_COLS, tables_dir, "strong_scaling",
                                               "Strong scaling (median evolve time)")
    if not weak.empty:
        tables["weak_scaling"] = write_table(weak, WEAK_COLS, tables_dir, "weak_scaling",
                                             "Weak scaling (median evolve time)")
    nodes = node_scaling(points)
    if not nodes.empty:
        tables["node_scaling"] = write_table(nodes, NODE_COLS, tables_dir, "node_scaling",
                                             "Intra- and inter-node efficiency")
    tables["decomposition"] = write_table(model, DECOMP_COLS, tables_dir, "decomposition",
                                          "Decomposition and modelled halo traffic")

    single = single_node(points)
    if not single.empty:
        tables["single_node"] = write_table(single, SINGLE_COLS, tables_dir, "single_node",
                                            "Throughput of one node against the processes on it")
    grain = grain_table(points, campaign.ppn_max)
    if not grain.empty:
        tables["grain_size"] = write_table(grain, GRAIN_COLS, tables_dir, "grain_size",
                                           "Cost per cell update against the block per process")
    walls = run_wall_times(campaign)
    fit = walls_table = None
    if walls["wall_s"].notna().sum() >= 4:
        fit = fit_outside(walls)
        walls_table = wall_table(walls, fit, campaign.ppn_max)
        walls.to_csv(tables_dir / "wall_times.csv", index=False)
        tables["wall_time"] = write_table(walls_table, WALL_COLS, tables_dir, "wall_time",
                                          "Wall time per run and time outside the timed loop")
    extra = dict(single=single, grain=grain, pairs=same_grain_pairs(points), walls=walls,
                 wall_table=walls_table, fit=fit)

    run_logs = check_logs = log_vs_csv = None
    if not args.skip_logs and (results / "logs").is_dir():
        run_logs, check_logs = scan_logs(results)
        if not run_logs.empty:
            run_logs.to_csv(tables_dir / "log_checks.csv", index=False)
            log_vs_csv = compare_with_csv(run_logs, campaign.runs)

    figures = {}
    if not args.skip_figures:
        from conway_plots import make_all
        figures = make_all(points, model, campaign.platform, campaign.ppn_max, figures_dir,
                           args.formats, paper=args.paper, usetex=args.usetex,
                           single=single, grain=grain, walls=walls_table, fit=fit)

    report = build_report(campaign, points, model, run_logs, check_logs, log_vs_csv, tables,
                          figures, out, extra)
    (out / "report.md").write_text(report)

    print(f"{len(campaign.runs)} runs, {len(points)} points"
          + (f", {len(campaign.dropped)} rows not used" if len(campaign.dropped) else ""))
    if run_logs is not None and not run_logs.empty:
        bad, not_started = split_failures(run_logs)
        print(f"logs: {len(run_logs) - len(not_started)} runs checked, {len(bad)} with a failed check"
              + (": " + ", ".join(bad["file"]) if len(bad) else ""))
        for _, row in not_started.iterrows():
            print(f"logs: {row['job']}/{row['file']} did not start: {row['message']}")
    if log_vs_csv is not None and not log_vs_csv["time_match"].all():
        print("WARNING: CSV evolve time differs from its log for "
              f"{int((~log_vs_csv['time_match']).sum())} runs")
    print(f"wrote {out / 'report.md'}, {tables_dir}, "
          + (f"{figures_dir} ({sum(len(f.paths) for f in figures.values())} files, {args.paper} "
             f"page geometry)" if figures else "no figures"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
