"""Model of the domain decomposition and halo traffic of the Conway executables.

It mirrors include/mpi/topology_Cartesian.inl:
  * MPI_Dims_create(np, ndims) -> balanced process grid, non-increasing extents
  * MPI_Cart_create with periodic boundaries and reorder = 0, so rank r has the
    row-major coordinates of r in that grid
  * block decomposition: the first (n % p) coordinates own one extra cell
and the full Moore-neighbourhood exchange (8 messages in 2D, 26 in 3D per rank and
generation; a message carries the sender's boundary face, edge or corner).

Ranks are assumed to be placed on nodes in blocks of `ppn` consecutive ranks
(rank // ppn = node), the default of `mpiexec -ppn` under PALS. The run logs record each
rank's cores but not its host, so this placement is an assumption of the model.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

import numpy as np


def _factorizations(n: int, d: int):
    if d == 1:
        yield (n,)
        return
    for f in range(1, n + 1):
        if n % f == 0:
            for rest in _factorizations(n // f, d - 1):
                yield (f,) + rest


def dims_create(n: int, ndims: int) -> Tuple[int, ...]:
    """Balanced process grid like MPI_Dims_create (largest extent first).

    Same rule as global_shape() in benchmark_script/conway_aurora.sh: minimise the largest
    extent, then the sum of squares. validate against the logged owned shapes
    (conway_logs.validate_run_log) before trusting it for an unusual np.
    """
    best = min(_factorizations(n, ndims), key=lambda t: (max(t), sum(x * x for x in t)))
    return tuple(sorted(best, reverse=True))


def block_extents(n: int, p: int) -> np.ndarray:
    """Cells owned by each of the p coordinates along an axis of n cells."""
    base, remain = divmod(n, p)
    return base + (np.arange(p) < remain).astype(np.int64)


def owned_shapes(global_shape: Sequence[int], np_: int) -> Tuple[Tuple[int, ...], np.ndarray]:
    """Process grid and the owned (halo-free) shape of every rank, shape (np, ndims)."""
    dims = dims_create(np_, len(global_shape))
    coords = np.array(np.unravel_index(np.arange(np_), dims)).T
    extents = [block_extents(g, p) for g, p in zip(global_shape, dims)]
    owned = np.stack([extents[d][coords[:, d]] for d in range(len(dims))], axis=1)
    return dims, owned


@dataclass
class HaloModel:
    dims: Tuple[int, ...]
    owned_max: Tuple[int, ...]          # largest owned extent along each axis
    owned_min: Tuple[int, ...]
    imbalance: float                    # max owned cells / mean owned cells
    x_extent_min: int                   # shortest contiguous (X) row of any rank
    halo_per_cell_max: float            # max over ranks of (halo cells sent / owned cells)
    buffer_bytes_max: int               # 2 state buffers incl. halos, largest rank
    messages_per_rank: int
    halo_bytes_total: int               # all ranks, one generation
    inter_bytes_total: int              # part that crosses a node boundary
    inter_bytes_node_max: int           # largest per-node outgoing inter-node volume
    inter_msgs_node_max: int            # largest per-node outgoing inter-node message count
    neighbor_nodes_max: int             # most distinct remote nodes any node sends to

    @property
    def inter_fraction(self) -> float:
        return self.inter_bytes_total / self.halo_bytes_total if self.halo_bytes_total else 0.0

    def as_dict(self) -> Dict[str, object]:
        out = dict(self.__dict__)
        out["dims"] = "x".join(map(str, self.dims))
        out["owned_max"] = "x".join(map(str, self.owned_max))
        out["owned_min"] = "x".join(map(str, self.owned_min))
        out["inter_fraction"] = self.inter_fraction
        return out


def halo_model(global_shape: Sequence[int], np_: int, ppn: int, elem_bytes: int = 1) -> HaloModel:
    dims, owned = owned_shapes(global_shape, np_)
    nd = len(dims)
    coords = np.array(np.unravel_index(np.arange(np_), dims)).T
    node = np.arange(np_) // ppn
    n_nodes = int(node.max()) + 1
    dims_arr = np.array(dims)

    sent = np.zeros(np_, dtype=np.int64)
    inter_bytes = np.zeros(n_nodes, dtype=np.int64)
    inter_msgs = np.zeros(n_nodes, dtype=np.int64)
    remote_pairs = set()
    offsets = [o for o in itertools.product((-1, 0, 1), repeat=nd) if any(o)]
    for offset in offsets:
        offset = np.array(offset)
        size = np.prod(np.where(offset == 0, owned, 1), axis=1) * elem_bytes
        neighbour = np.ravel_multi_index(((coords + offset) % dims_arr).T, dims)
        remote = node[neighbour] != node
        sent += size
        inter_bytes += np.bincount(node, weights=size * remote, minlength=n_nodes).astype(np.int64)
        inter_msgs += np.bincount(node, weights=remote, minlength=n_nodes).astype(np.int64)
        remote_pairs.update(zip(node[remote].tolist(), node[neighbour][remote].tolist()))

    owned_cells = owned.prod(axis=1)
    remote_count = np.zeros(n_nodes, dtype=np.int64)
    for src, _ in remote_pairs:
        remote_count[src] += 1
    return HaloModel(
        dims=dims,
        owned_max=tuple(int(x) for x in owned.max(axis=0)),
        owned_min=tuple(int(x) for x in owned.min(axis=0)),
        imbalance=float(owned_cells.max() / owned_cells.mean()),
        x_extent_min=int(owned[:, -1].min()),
        halo_per_cell_max=float((sent / elem_bytes / owned_cells).max()),
        buffer_bytes_max=int(2 * (owned + 2).prod(axis=1).max() * elem_bytes),
        messages_per_rank=len(offsets),
        halo_bytes_total=int(sent.sum()),
        inter_bytes_total=int(inter_bytes.sum()),
        inter_bytes_node_max=int(inter_bytes.max()),
        inter_msgs_node_max=int(inter_msgs.max()),
        neighbor_nodes_max=int(remote_count.max()),
    )


def model_table(points, elem_bytes: int = 1):
    """Halo model for every (dim, shape, np, ppn) point of a point_stats() frame."""
    import pandas as pd

    from conway_data import shape_tuple

    rows: List[Dict[str, object]] = []
    configs = points[["scaling", "dim", "size", "generations", "np", "nodes", "ppn", "shape",
                      "t_median"]]
    cache: Dict[Tuple, HaloModel] = {}
    for row in configs.itertuples(index=False):
        key = (row.shape, row.np, row.ppn)
        if key not in cache:
            cache[key] = halo_model(shape_tuple(row.shape), int(row.np), int(row.ppn), elem_bytes)
        model = cache[key]
        entry = row._asdict()
        entry.update(model.as_dict())
        # average rate at which each node pushes halo bytes off-node during the evolve time
        entry["inter_node_MBps_max"] = (model.inter_bytes_node_max * row.generations
                                        / row.t_median / 1e6)
        rows.append(entry)
    return pd.DataFrame(rows)
