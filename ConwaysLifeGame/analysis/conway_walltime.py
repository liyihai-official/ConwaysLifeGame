"""Wall time per run from the timestamps of the result files, and a model of the time spent
outside the timed region (job-step launch, initialisation, MPI start-up and teardown).

benchmark_script/conway_aurora.sh appends a CSV row right after each run or correctness
check finishes, so `date` is an end time. Within one job a process count is checked (once)
and then timed: for each scaling, dim and repetition in order. The wall time of a run is the
gap to the previous event of its job when that event is its predecessor in this order: the
previous repetition of the same point, or for repetition 1 the check or the last repetition
(REPS) of the point before. Other gaps are left out: they also contain a run that failed or
was skipped, or the first run of a resumed job. Timestamps have a resolution of one second.

The time outside the timed region (wall - total_s) is fitted as
    outside = a + c * nodes + b[dim] * global cells
where b is the cost of the initial state: every rank draws the random value of every global
cell and keeps only its own block (conway2D.cc / conway3D.cc), so it grows with the global
grid, not with the block per rank.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict

import numpy as np
import pandas as pd

from conway_data import POINT_KEYS, Campaign, cells


@dataclass
class OutsideFit:
    """outside_s = a + c * nodes + b[dim] * global_cells (b in seconds per cell)."""

    a: float
    c: float
    b: Dict[str, float] = field(default_factory=dict)
    r2: float = float("nan")
    rms: float = float("nan")
    runs: int = 0

    def predict(self, nodes, dims, global_cells) -> np.ndarray:
        b = np.array([self.b.get(d, np.nan) for d in dims])
        return self.a + self.c * np.asarray(nodes, float) + b * np.asarray(global_cells, float)


def run_wall_times(campaign: Campaign) -> pd.DataFrame:
    """The accepted runs with wall_s (NaN when the gap cannot be attributed to the run),
    global_cells and outside_s = wall_s - total_s."""
    runs = campaign.runs.copy()
    runs["_row"] = np.arange(len(runs))
    dropped = campaign.dropped.drop(columns="reason", errors="ignore").assign(_row=-1)
    events = pd.concat([runs.assign(kind="run"), dropped.assign(kind="run"),
                        campaign.checks.assign(kind="check", _row=-1)], ignore_index=True)
    events["end"] = pd.to_datetime(events["date"], utc=True)
    # a check finishes before the first run of its process count, even within the same second
    events["order"] = (events["kind"] == "run").astype(int)
    events = events.sort_values(["job", "end", "order"], kind="stable").reset_index(drop=True)
    reps = {job: int(m.settings["REPS"]) for job, m in campaign.meta.items() if "REPS" in m.settings}
    events["reps_job"] = events["job"].map(reps)

    prev = events.groupby("job").shift(1)
    gap = (events["end"] - prev["end"]).dt.total_seconds()
    is_run, prev_run = events["kind"] == "run", prev["kind"] == "run"
    same_point = prev_run & (prev["scaling"] == events["scaling"]) & (prev["dim"] == events["dim"]) \
        & (prev["np"] == events["np"]) & (prev["generations"] == events["generations"])
    follows = same_point & (prev["rep"] == events["rep"] - 1)
    starts = (events["rep"] == 1) & ((prev["kind"] == "check")
                                     | (prev_run & (prev["rep"] == events["reps_job"])))
    events["wall_s"] = gap.where(is_run & (follows | starts))

    walls = events[events["_row"] >= 0].set_index("_row")["wall_s"]
    runs["wall_s"] = runs["_row"].map(walls)
    runs["global_cells"] = runs["shape"].map(cells).astype(float)
    runs["outside_s"] = runs["wall_s"] - runs["total_s"]
    return runs.drop(columns="_row")


def fit_outside(walls: pd.DataFrame) -> OutsideFit:
    """Least-squares fit of outside_s = a + c * nodes + b[dim] * global_cells."""
    data = walls.dropna(subset=["outside_s"])
    dims = sorted(data["dim"].unique())
    columns = [np.ones(len(data)), data["nodes"].to_numpy(float)]
    columns += [((data["dim"] == d) * data["global_cells"]).to_numpy(float) for d in dims]
    x, y = np.column_stack(columns), data["outside_s"].to_numpy(float)
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    residual = y - x @ coef
    return OutsideFit(a=float(coef[0]), c=float(coef[1]),
                      b={d: float(v) for d, v in zip(dims, coef[2:])},
                      r2=float(1 - residual.var() / y.var()), rms=float(np.sqrt((residual ** 2).mean())),
                      runs=len(data))


def wall_table(walls: pd.DataFrame, fit: OutsideFit, ppn_full: int) -> pd.DataFrame:
    """One row per fully populated (series, np) point: median wall time per run, the timed
    evolve time, its share of the wall time, and the modelled time outside the timed region."""
    data = walls[(walls["ppn"] == ppn_full) & walls["wall_s"].notna()]
    table = data.groupby(POINT_KEYS).agg(
        nodes=("nodes", "first"), shape=("shape", "first"), global_cells=("global_cells", "first"),
        runs_timed=("wall_s", "size"), wall_s=("wall_s", "median"), evolve_s=("evolve_s", "median"),
        outside_s=("outside_s", "median")).reset_index()
    table["evolve_pct"] = 100 * table["evolve_s"] / table["wall_s"]
    table["global_gcells"] = table["global_cells"] / 1e9
    table["outside_model_s"] = fit.predict(table["nodes"], table["dim"], table["global_cells"])
    table["init_model_s"] = [fit.b.get(d, np.nan) * g for d, g in zip(table["dim"], table["global_cells"])]
    return table.sort_values(["scaling", "dim", "np"]).reset_index(drop=True)
