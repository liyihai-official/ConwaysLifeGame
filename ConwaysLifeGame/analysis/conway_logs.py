"""Parse the per-run logs in <results>/logs/<job>/ and cross-check them.

A run log starts with the mpiexec command ('+ mpiexec -n .. -ppn .. --cpu-bind list:..'),
then every rank prints its OpenMP team size, state-buffer bytes, owned shape and the
cores each thread may run on; rank 0 adds the world shape and the reduced times.
A check log (check_np<N>.log) ends with the mismatch counters of tests/conway_correctness.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from conway_comm import owned_shapes

RUN_NAME = re.compile(r"^(strong|weak)_(\dD)_np(\d+)_rep(\d+)\.log$")
CHECK_NAME = re.compile(r"^check_np(\d+)\.log$")
PER_RANK = re.compile(r"^(OpenMP actual threads|State buffers bytes|Owned shape) rank (\d+):\s*(.*)$")
AFFINITY = re.compile(r"^Thread affinity rank (\d+) thread (\d+):\s*(.*)$")
GLOBAL_FIELDS = {
    "World shape": "world",
    "Total evolving time": "evolve_s",
    "Total simulation time (including I/O)": "total_s",
    "Generations": "generations",
    "MPI ranks": "ranks",
    "OpenMP max threads per rank": "omp_max_threads",
    "CPU target": "cpu_target",
}
CHECK_FIELDS = ("Scalar reference mismatches", "Halo exchange mismatches",
                "multi_array assignment failures")
# checks every run that started must pass
RUN_CHECKS = ("complete", "owned_match", "buffer_match", "cores_unique_per_node",
              "reserved_cores_free", "block_placement")


def parse_cores(text: str) -> List[int]:
    """'1,' or '1-3,8,' -> [1, 2, 3, 8]."""
    cores: List[int] = []
    for part in text.replace(" ", "").split(","):
        if not part or not part[0].isdigit():
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            cores.extend(range(int(lo), int(hi) + 1))
        else:
            cores.append(int(part))
    return cores


@dataclass
class RunLog:
    path: Path
    job: str
    scaling: str
    dim: str
    np: int
    rep: int
    command: str = ""
    ppn: Optional[int] = None
    fields: Dict[str, str] = field(default_factory=dict)
    threads: Dict[int, int] = field(default_factory=dict)
    buffer_bytes: Dict[int, int] = field(default_factory=dict)
    owned: Dict[int, tuple] = field(default_factory=dict)
    cores: Dict[int, List[int]] = field(default_factory=dict)   # rank -> cores of thread 0..n
    other: List[str] = field(default_factory=list)              # lines not recognised above


def parse_run_log(path: Path) -> Optional[RunLog]:
    match = RUN_NAME.match(path.name)
    if not match:
        return None
    log = RunLog(path, path.parent.name, match.group(1), match.group(2),
                 int(match.group(3)), int(match.group(4)))
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("+ "):
            log.command = line[2:]
            ppn = re.search(r"-ppn\s+(\d+)", line)
            log.ppn = int(ppn.group(1)) if ppn else None
            continue
        per_rank = PER_RANK.match(line)
        if per_rank:
            what, rank, value = per_rank.group(1), int(per_rank.group(2)), per_rank.group(3)
            if what.startswith("OpenMP"):
                log.threads[rank] = int(value)
            elif what.startswith("State"):
                log.buffer_bytes[rank] = int(value)
            else:
                log.owned[rank] = tuple(int(x) for x in value.split())
            continue
        affinity = AFFINITY.match(line)
        if affinity:
            log.cores.setdefault(int(affinity.group(1)), []).extend(parse_cores(affinity.group(3)))
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            if key in GLOBAL_FIELDS:
                log.fields[GLOBAL_FIELDS[key]] = value.strip()
                continue
        if line.strip():
            log.other.append(line.strip())
    return log


def validate_run_log(log: RunLog, elem_bytes: int = 1, reserved=(0, 52)) -> Dict[str, object]:
    """Summary row of one run log with consistency checks against the decomposition model."""
    world = tuple(int(x) for x in log.fields.get("world", "").split())
    ranks = int(log.fields.get("ranks", -1))
    ppn = log.ppn or log.np
    row: Dict[str, object] = dict(
        job=log.job, scaling=log.scaling, dim=log.dim, np=log.np, rep=log.rep, ppn=ppn,
        file=str(log.path.name), world="x".join(map(str, world)),
        evolve_s_log=float(log.fields["evolve_s"]) if "evolve_s" in log.fields else np.nan,
        ranks_reported=ranks, ranks_seen=len(log.owned),
        # a run that never started (e.g. the launcher lost a node) prints no rank output
        started=bool(log.owned or log.threads or "evolve_s" in log.fields),
    )
    complete = ranks == log.np and len(log.owned) == log.np and bool(world)
    row["complete"] = complete
    # last line nothing above recognised, e.g. the launcher's error, for runs that did not finish
    row["message"] = "" if complete or not log.other else log.other[-1]

    if complete:
        dims, model = owned_shapes(world, log.np)
        seen = np.array([log.owned[r] for r in range(log.np)])
        row["dims"] = "x".join(map(str, dims))
        row["owned_match"] = bool(np.array_equal(seen, model))
        expected_buf = 2 * (model + 2).prod(axis=1) * elem_bytes
        buffers = np.array([log.buffer_bytes.get(r, -1) for r in range(log.np)])
        row["buffer_match"] = bool(np.array_equal(buffers, expected_buf))
        row["buffer_bytes_max"] = int(buffers.max())
        row["buffer_bytes_total"] = int(buffers.sum())
    else:
        row.update(dims="", owned_match=False, buffer_match=False,
                   buffer_bytes_max=np.nan, buffer_bytes_total=np.nan)

    # affinity: one thread per rank, one distinct core per rank within a node,
    # reserved cores untouched, ranks split evenly over the two sockets
    threads_ok = all(t == 1 for t in log.threads.values()) and len(log.threads) == log.np
    pinned = all(len(c) == 1 for c in log.cores.values()) and len(log.cores) == log.np
    unique = reserved_free = True
    socket_gap = 0
    if pinned:
        for start in range(0, log.np, ppn):
            node_cores = [log.cores[r][0] for r in range(start, min(start + ppn, log.np))]
            unique &= len(set(node_cores)) == len(node_cores)
            reserved_free &= not set(node_cores) & set(reserved)
            socket0 = sum(c < 52 for c in node_cores)
            socket_gap = max(socket_gap, abs(socket0 - (len(node_cores) - socket0)))
    # Block placement leaves rank r at position r % ppn of its node, so it gets entry
    # r % ppn of the --cpu-bind list; round-robin placement would not.
    bind = re.search(r"--cpu-bind\s+list:([\d:]+)", log.command)
    block = None
    if pinned and bind:
        bind_list = [int(c) for c in bind.group(1).split(":")]
        block = all(log.cores[r][0] == bind_list[r % ppn] for r in range(log.np))
    row.update(one_thread_per_rank=threads_ok, pinned_single_core=pinned,
               cores_unique_per_node=pinned and unique, reserved_cores_free=pinned and reserved_free,
               socket_imbalance_ranks=socket_gap if pinned else np.nan,
               block_placement=block)
    return row


def split_failures(run_logs: pd.DataFrame):
    """(logs of started runs that fail a check, logs of runs that never started)."""
    started = run_logs["started"].astype(bool)
    passed = run_logs[list(RUN_CHECKS)].fillna(False).astype(bool).all(axis=1)
    return run_logs[started & ~passed], run_logs[~started]


def parse_check_log(path: Path) -> Optional[Dict[str, object]]:
    match = CHECK_NAME.match(path.name)
    if not match:
        return None
    row: Dict[str, object] = dict(job=path.parent.name, np=int(match.group(1)), file=path.name)
    text = path.read_text(errors="replace")
    for name in CHECK_FIELDS:
        found = re.search(rf"^{re.escape(name)}:\s*(\d+)", text, re.M)
        row[name] = int(found.group(1)) if found else np.nan
    return row


def scan_logs(results_dir: Path):
    """(run log table, check log table) for every log under results_dir/logs."""
    run_rows, check_rows = [], []
    for path in sorted((Path(results_dir) / "logs").glob("*/*.log")):
        log = parse_run_log(path)
        if log is not None:
            run_rows.append(validate_run_log(log))
            continue
        check = parse_check_log(path)
        if check is not None:
            check_rows.append(check)
    return pd.DataFrame(run_rows), pd.DataFrame(check_rows)


def compare_with_csv(run_logs: pd.DataFrame, runs: pd.DataFrame, rtol: float = 1e-4) -> pd.DataFrame:
    """Join the log table onto the CSV rows; flags runs whose CSV time differs from the log."""
    keys = ["job", "scaling", "dim", "np", "rep"]
    merged = runs.merge(run_logs, on=keys, how="left", suffixes=("", "_log"), indicator=True)
    merged["log_found"] = merged["_merge"] == "both"
    merged["time_match"] = np.isclose(merged["evolve_s"], merged["evolve_s_log"], rtol=rtol)
    return merged.drop(columns="_merge")
