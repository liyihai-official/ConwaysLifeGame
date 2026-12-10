"""Load, clean and summarise the CSV files written by benchmark_script/conway_aurora.sh.

Layout of a results directory (e.g. results/Aurora/conway):
    runs_<job>_n<nodes>.csv    one row per timed run
    checks_<job>_n<nodes>.csv  one row per correctness check (tests/conway_correctness)
    meta_<job>.txt             job, settings, build, MPI, environment and node list
    logs/<job>/                full output of every run and check

Every timing is "Total evolving time": the per-rank sum of conway::evolve() wall times,
reduced with MPI_MAX, so it excludes initialisation and output.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# A series is a set of runs that differ only in the process count.
SERIES_KEYS = ["scaling", "dim", "size", "generations"]
POINT_KEYS = SERIES_KEYS + ["np"]


def shape_tuple(text: str) -> Tuple[int, ...]:
    """'32768x32768' -> (32768, 32768); 3D shapes are ZxYxX, 2D shapes YxX."""
    return tuple(int(x) for x in str(text).split("x"))


def cells(text: str) -> int:
    return math.prod(shape_tuple(text))


# ----------------------------------------------------------------------------- metadata
@dataclass
class JobMeta:
    """Contents of one meta_<job>.txt."""

    job: str
    date: str = ""
    queue: str = ""
    nodes: int = 0
    git: str = ""
    settings: Dict[str, str] = field(default_factory=dict)
    build: Dict[str, str] = field(default_factory=dict)
    mpich: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    hosts: List[str] = field(default_factory=list)


def parse_meta(path: Path) -> JobMeta:
    match = re.search(r"meta_(\d+)\.txt$", path.name)
    meta = JobMeta(job=match.group(1) if match else path.stem)
    section: Optional[str] = None
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("--- "):
            section = line[4:].split()[0].rstrip(":")
            continue
        if section is None:
            if line.startswith("date:"):
                meta.date = line.split(":", 1)[1].strip()
            elif line.startswith("job:"):
                found = re.search(r"queue:\s*(\S*)\s+nodes:\s*(\d+)", line)
                if found:
                    meta.queue, meta.nodes = found.group(1), int(found.group(2))
            elif line.startswith("git:"):
                meta.git = line.split(":", 1)[1].strip()
        elif section == "settings" and "=" in line:
            key, value = line.split("=", 1)
            meta.settings[key.strip()] = value.strip()
        elif section == "build" and "=" in line:
            key, value = line.split("=", 1)
            meta.build[key.split(":")[0]] = value.strip()
        elif section == "mpich" and line.strip():
            meta.mpich.append(line.strip())
        elif section == "env" and "=" in line:
            key, value = line.split("=", 1)
            meta.env[key] = value
        elif section == "nodes" and line.strip():
            meta.hosts.append(line.strip())
    return meta


# ----------------------------------------------------------------------------- campaign
@dataclass
class Campaign:
    """All results of one platform after de-duplication and series selection."""

    results_dir: Path
    runs: pd.DataFrame       # accepted runs, one row per run
    dropped: pd.DataFrame    # rows not used, with a 'reason' column
    checks: pd.DataFrame     # all correctness checks
    meta: Dict[str, JobMeta]
    ppn_max: int             # ranks per full node

    @property
    def platform(self) -> str:
        parts = self.results_dir.resolve().parts
        return parts[-2] if len(parts) >= 2 else str(self.results_dir)


def _read_csvs(paths: Iterable[Path]) -> pd.DataFrame:
    frames = []
    for path in paths:
        frame = pd.read_csv(path, dtype={"job": str})
        if not frame.empty:
            frames.append(frame.assign(source=path.name))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load_campaign(results_dir: Path,
                  exclude_jobs: Iterable[str] = (),
                  min_points: int = 2) -> Campaign:
    """Read every runs_/checks_/meta_ file of a results directory.

    Rows are dropped (and kept in Campaign.dropped with the reason) when
      * their key already appeared in an earlier file (the benchmark script resumes by key
        and its own `summary` keeps the first occurrence, in file-name order),
      * their job is in exclude_jobs,
      * their series has fewer than min_points process counts (e.g. pilot runs with a
        different generation count).
    """
    results_dir = Path(results_dir)
    raw = _read_csvs(sorted(results_dir.glob("runs_*.csv")))
    if raw.empty:
        raise SystemExit(f"no runs_*.csv in {results_dir}")
    exclude = {str(j) for j in exclude_jobs}

    raw["reason"] = ""
    raw.loc[raw.duplicated("key", keep="first"), "reason"] = "duplicate key"
    raw.loc[raw["job"].isin(exclude) & (raw["reason"] == ""), "reason"] = "excluded job"
    ok = raw["reason"] == ""
    counts = raw[ok].groupby(SERIES_KEYS)["np"].transform("nunique")
    raw.loc[counts[counts < min_points].index, "reason"] = f"series with < {min_points} process counts"

    meta = {m.job: m for m in map(parse_meta, sorted(results_dir.glob("meta_*.txt")))}
    raw["queue"] = raw["job"].map(lambda j: meta[j].queue if j in meta else "")

    runs = raw[raw["reason"] == ""].drop(columns="reason").reset_index(drop=True)
    dropped = raw[raw["reason"] != ""].reset_index(drop=True)
    checks = _read_csvs(sorted(results_dir.glob("checks_*.csv")))

    ppn_values = {int(m.settings["PPN_MAX"]) for m in meta.values() if "PPN_MAX" in m.settings}
    ppn_max = max(ppn_values) if ppn_values else int(runs["ppn"].max())
    return Campaign(results_dir, runs, dropped, checks, meta, ppn_max)


# ----------------------------------------------------------------------------- statistics
def point_stats(runs: pd.DataFrame) -> pd.DataFrame:
    """One row per (series, np): repetition statistics and throughput metrics."""
    grouped = runs.groupby(POINT_KEYS, sort=True)
    points = grouped.agg(
        nodes=("nodes", "first"),
        ppn=("ppn", "first"),
        shape=("shape", "first"),
        owned_rank0=("owned_rank0", "first"),
        reps=("evolve_s", "size"),
        t_median=("evolve_s", "median"),
        t_mean=("evolve_s", "mean"),
        t_min=("evolve_s", "min"),
        t_max=("evolve_s", "max"),
        t_std=("evolve_s", "std"),
        total_median=("total_s", "median"),
        jobs=("job", lambda s: " ".join(sorted(set(s)))),
        queues=("queue", lambda s: " ".join(sorted(set(s)))),
    ).reset_index()
    points["cv_pct"] = 100.0 * points["t_std"] / points["t_mean"]
    points["spread_pct"] = 100.0 * (points["t_max"] - points["t_min"]) / points["t_median"]
    points["cells"] = points["shape"].map(cells)
    points["cell_updates"] = points["cells"] * points["generations"]
    points["gcups"] = points["cell_updates"] / points["t_median"] / 1e9
    points["gcups_per_node"] = points["gcups"] / points["nodes"]
    points["ns_per_cell_gen_core"] = points["t_median"] * points["np"] / points["cell_updates"] * 1e9
    points["cells_per_rank"] = points["cells"] / points["np"]
    return add_scaling_metrics(points)


def add_scaling_metrics(points: pd.DataFrame) -> pd.DataFrame:
    """Speedup and efficiency relative to the smallest process count of each series.

    strong: S = t0 * p0 / t,           E = S / p
    weak:   E = t0 / t,                S = E * p / p0   (scaled speedup)
    The *_lo / *_hi columns use the slowest / fastest repetition of the point (the
    baseline stays at its median). karp_flatt is the experimentally determined serial
    fraction (1/S - 1/p) / (1 - 1/p), only for strong series that start at p = 1.
    """
    parts = []
    for (scaling, *_), grp in points.groupby(SERIES_KEYS, sort=False):
        grp = grp.sort_values("np").copy()
        p0, t0 = int(grp["np"].iloc[0]), float(grp["t_median"].iloc[0])
        p = grp["np"].astype(float)
        if scaling == "strong":
            grp["speedup"] = t0 * p0 / grp["t_median"]
            grp["speedup_lo"] = t0 * p0 / grp["t_max"]
            grp["speedup_hi"] = t0 * p0 / grp["t_min"]
            grp["efficiency"] = grp["speedup"] / p
            grp["efficiency_lo"] = grp["speedup_lo"] / p
            grp["efficiency_hi"] = grp["speedup_hi"] / p
        else:
            grp["efficiency"] = t0 / grp["t_median"]
            grp["efficiency_lo"] = t0 / grp["t_max"]
            grp["efficiency_hi"] = t0 / grp["t_min"]
            grp["speedup"] = grp["efficiency"] * p / p0
            grp["speedup_lo"] = grp["efficiency_lo"] * p / p0
            grp["speedup_hi"] = grp["efficiency_hi"] * p / p0
        grp["base_np"] = p0
        if scaling == "strong" and p0 == 1:
            s = grp["speedup"]
            with np.errstate(divide="ignore", invalid="ignore"):
                grp["karp_flatt"] = np.where(p > 1, (1.0 / s - 1.0 / p) / (1.0 - 1.0 / p), np.nan)
        else:
            grp["karp_flatt"] = np.nan
        parts.append(grp)
    out = pd.concat(parts)
    return add_node_decomposition(out).sort_values(POINT_KEYS).reset_index(drop=True)


def add_node_decomposition(points: pd.DataFrame) -> pd.DataFrame:
    """Split the efficiency of multi-node points into an intra- and an inter-node part.

    eff_intra: efficiency of the single-node run with the same ranks per node
    eff_inter: efficiency / eff_intra, i.e. how well N nodes at ppn ranks each scale
               compared with one node at ppn ranks
                 strong: t(1 node, ppn) / (N * t(N nodes, ppn))
                 weak:   t(1 node, ppn) / t(N nodes, ppn)
    Both are NaN when no single-node run at that ppn exists (e.g. 3 nodes x 86 ranks).
    """
    points = points.copy()
    points["eff_intra"] = np.nan
    points["eff_inter"] = np.nan
    for _, grp in points.groupby(SERIES_KEYS, sort=False):
        single = grp[grp["nodes"] == 1].set_index("ppn")
        for idx, row in grp.iterrows():
            if row["ppn"] in single.index:
                ref = single.loc[row["ppn"]]
                points.at[idx, "eff_intra"] = ref["efficiency"]
                points.at[idx, "eff_inter"] = row["efficiency"] / ref["efficiency"]
    return points


def node_scaling(points: pd.DataFrame) -> pd.DataFrame:
    """Rows that have an inter-node efficiency, i.e. multi-node runs plus their 1-node reference."""
    rows = points[points["eff_inter"].notna()]
    keep = rows.groupby(SERIES_KEYS + ["ppn"])["nodes"].transform("nunique") > 1
    return rows[keep].sort_values(SERIES_KEYS + ["ppn", "nodes"]).reset_index(drop=True)


def first_np_below(points: pd.DataFrame, threshold: float) -> Dict[Tuple, Optional[int]]:
    """For each series, the smallest np whose efficiency falls below the threshold."""
    out = {}
    for key, grp in points.groupby(SERIES_KEYS):
        below = grp[grp["efficiency"] < threshold]
        out[key] = int(below["np"].min()) if not below.empty else None
    return out


# ----------------------------------------------------------------------------- one node
def single_node(points: pd.DataFrame) -> pd.DataFrame:
    """Single-node points of every series with the throughput of the whole node.

    gcups_linear: the one-process throughput times the processes on the node
    fraction_linear: gcups_per_node / gcups_linear (the efficiency against one process)
    cost_vs_one: time per cell update per core relative to one process (1 / fraction_linear),
                 i.e. how much slower each core works when the node is shared
    """
    rows = []
    for _, grp in points[points["nodes"] == 1].groupby(SERIES_KEYS, sort=True):
        grp = grp.sort_values("ppn").copy()
        one = grp[grp["np"] == 1]
        if one.empty:
            continue
        rate = float(one["gcups"].iloc[0])
        grp["gcups_linear"] = rate * grp["ppn"]
        grp["fraction_linear"] = grp["gcups_per_node"] / grp["gcups_linear"]
        grp["cost_vs_one"] = 1.0 / grp["fraction_linear"]
        rows.append(grp)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


# ----------------------------------------------------------------------------- grain size
def grain_table(points: pd.DataFrame, ppn_full: int) -> pd.DataFrame:
    """Fully populated nodes of every series, indexed by the block each process owns.

    t_gen_ms: median time per generation
    cost_vs_node: ns per cell update per core relative to one full node of the same series
                  (= 1 / eff_inter); cost_vs_one: relative to one process
    Strong and weak runs meet on this axis: a strong run with N cells per process and a weak
    run with the same block should cost the same per generation.
    """
    rows = []
    for _, grp in points.groupby(SERIES_KEYS, sort=True):
        full = grp[grp["ppn"] == ppn_full].sort_values("np").copy()
        node = full[full["nodes"] == 1]
        if full.empty or node.empty:
            continue
        one = grp[grp["np"] == 1]
        full["t_gen_ms"] = 1e3 * full["t_median"] / full["generations"]
        full["cost_vs_node"] = full["ns_per_cell_gen_core"] / float(node["ns_per_cell_gen_core"].iloc[0])
        full["cost_vs_one"] = (full["ns_per_cell_gen_core"] / float(one["ns_per_cell_gen_core"].iloc[0])
                               if not one.empty else np.nan)
        rows.append(full)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def same_grain_pairs(points: pd.DataFrame, rtol: float = 0.01) -> pd.DataFrame:
    """Strong and weak points with the same dim, process layout and block per process."""
    keys = ["dim", "np", "nodes", "ppn"]
    cols = keys + ["cells_per_rank", "t_median", "generations"]
    strong = points[points["scaling"] == "strong"][cols]
    weak = points[points["scaling"] == "weak"][cols]
    pairs = strong.merge(weak, on=keys, suffixes=("_strong", "_weak"))
    pairs = pairs[np.isclose(pairs["cells_per_rank_strong"], pairs["cells_per_rank_weak"], rtol=rtol)]
    pairs = pairs.assign(
        t_gen_ms_strong=1e3 * pairs["t_median_strong"] / pairs["generations_strong"],
        t_gen_ms_weak=1e3 * pairs["t_median_weak"] / pairs["generations_weak"])
    pairs["diff_pct"] = 100 * (pairs["t_gen_ms_weak"] / pairs["t_gen_ms_strong"] - 1)
    return pairs.reset_index(drop=True)
