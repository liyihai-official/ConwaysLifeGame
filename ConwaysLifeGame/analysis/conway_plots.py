"""Figures in the style of SC / HPDC conference papers (matplotlib, vector PDF + PNG preview).

Conventions
  * Figures are drawn at the final printed size of an ACM (sigconf) or IEEE (IEEEtran
    conference) two-column page, so 7-8 pt text stays 7-8 pt in the paper: include them with
    width=\\columnwidth or width=\\textwidth and they are not rescaled.
  * Serif text (Times New Roman, STIX fallback); with usetex=True the venue's own fonts
    (Libertine for ACM, newtx Times for IEEE).
  * Boxed axes, inward ticks on all sides, light solid major grid.
  * No title inside the image: sub-captions "(a) ..." under the panels; the figure caption
    goes in LaTeX (FigureOut.caption_tex, written to figures.tex).
  * Every series has its own colour, line style and marker, so the figures survive
    black-and-white printing. 2D/3D use the colour-blind-safe Okabe-Ito blue (#0072B2) and
    orange (#E69F00); every value is also in the tables.
  * Node counts are marked by grey bands that alternate between neighbouring node counts of
    the whole campaign, so every panel shades the same node counts.
  * PDF fonts are embedded as TrueType (Type 42), never Type 3.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, LogLocator, NullLocator  # noqa: E402

TEX_PT = 72.27  # TeX points per inch


@dataclass(frozen=True)
class Paper:
    name: str
    column: float      # \columnwidth in inches
    text: float        # \textwidth in inches
    preamble: str      # fonts for usetex


PAPERS = {
    "acm": Paper("acm", 241.14749 / TEX_PT, 506.295 / TEX_PT,
                 r"\usepackage[T1]{fontenc}\usepackage{libertine}\usepackage[libertine]{newtxmath}"),
    "ieee": Paper("ieee", 252.0 / TEX_PT, 516.0 / TEX_PT,
                  r"\usepackage[T1]{fontenc}\usepackage{newtxtext}\usepackage{newtxmath}"),
}

INK = "#000000"
GRID = "#dcdcdc"
BAND = "#ededed"
DIM_STYLE = {
    "2D": dict(color="#0072B2", marker="o", linestyle="-"),     # Okabe-Ito blue
    "3D": dict(color="#E69F00", marker="s", linestyle=(0, (4, 1.5))),  # Okabe-Ito orange
}
REF_STYLE = dict(color=INK, linewidth=0.8, linestyle=(0, (2, 1.5)), zorder=2)

_STATE = {"paper": PAPERS["acm"], "usetex": False, "nodes": []}


@dataclass
class FigureOut:
    name: str
    span: str                       # "text" (figure*) or "column" (figure)
    paths: List[Path] = field(default_factory=list)
    caption_tex: str = ""
    caption_md: str = ""


def apply_style(paper: str = "acm", usetex: bool = False) -> Paper:
    preset = PAPERS[paper]
    _STATE.update(paper=preset, usetex=usetex)
    plt.rcdefaults()
    plt.rcParams.update({
        "text.usetex": usetex,
        "text.latex.preamble": preset.preamble,
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "STIXGeneral", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.titlesize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.linewidth": 0.6,
        "axes.edgecolor": INK,
        "axes.labelcolor": INK,
        "axes.labelpad": 2.0,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.4,
        "grid.linestyle": "-",
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.minor.visible": False,
        "ytick.minor.visible": False,
        "xtick.major.pad": 2.5,
        "ytick.major.pad": 2.0,
        "xtick.color": INK,
        "ytick.color": INK,
        "lines.linewidth": 1.0,
        "lines.markersize": 3.5,
        "errorbar.capsize": 1.5,
        "legend.frameon": False,
        "legend.handlelength": 2.4,
        "legend.handletextpad": 0.5,
        "legend.columnspacing": 1.4,
        "legend.borderaxespad": 0.2,
        "figure.dpi": 100,
        "savefig.dpi": 300,
        "savefig.bbox": None,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })
    return preset


# ----------------------------------------------------------------------------- text helpers
def _pct(value: float) -> str:
    return f"{value:g}\\%" if _STATE["usetex"] else f"{value:g}%"


def size_text(shape: str, latex: bool = True) -> str:
    """'32768x32768' -> '$32768^2$' (or '32768²'); unequal extents -> 'a×b×c'."""
    dims = shape.split("x")
    if len(set(dims)) == 1:
        if latex:
            return f"${dims[0]}^{len(dims)}$"
        return dims[0] + {2: "²", 3: "³"}.get(len(dims), f"^{len(dims)}")
    return ("$" + r"\times".join(dims) + "$") if latex else "×".join(dims)


def _series_label(grp: pd.DataFrame) -> str:
    row = grp.iloc[0]
    per = " cells/process" if row["scaling"] == "weak" else " cells"
    return f"{row['dim']}, {size_text(row['size'])}{per}"


def _series_caption(grp: pd.DataFrame, latex: bool) -> str:
    row = grp.iloc[0]
    per = " cells per process" if row["scaling"] == "weak" else " cells"
    return f"{row['dim']}: {size_text(row['size'], latex)}{per}, {int(row['generations'])} generations"


def _reps(points: pd.DataFrame) -> str:
    reps = sorted(points["reps"].unique())
    return str(reps[0]) if len(reps) == 1 else f"{reps[0]}-{reps[-1]}"


# ----------------------------------------------------------------------------- drawing helpers
def _log2_axis(ax, values, axis: str = "x", ticks: Sequence[float] = None, step: int = 1,
               minor: Sequence[float] = ()) -> None:
    """Log2 axis labelled at powers of 2 (every `step`-th one) unless `ticks` is given;
    `minor` adds unlabelled ticks, e.g. at node counts that are not powers of 2."""
    values = [float(v) for v in values if v > 0]
    lo, hi = min(values), max(values)
    if ticks is None:
        ticks = [2 ** k for k in range(0, 13, step) if lo / 1.5 <= 2 ** k <= hi * 1.5]
    target = ax.xaxis if axis == "x" else ax.yaxis
    (ax.set_xscale if axis == "x" else ax.set_yscale)("log", base=2)
    target.set_major_locator(FixedLocator(ticks))
    target.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    extra = [m for m in minor if m not in ticks]
    target.set_minor_locator(FixedLocator(extra) if extra else NullLocator())


def _np_axis(ax, data: pd.DataFrame, label: str = "MPI processes") -> None:
    nps = sorted(data["np"].unique())
    _log2_axis(ax, nps)
    ax.set_xlim(nps[0] / 1.3, nps[-1] * 1.3)
    ax.set_xlabel(label)


def node_bands(ax, points: pd.DataFrame, label: bool = True) -> None:
    """Grey bands per node count, labelled inside the top of the axes. Every second node count
    of the campaign (_STATE["nodes"]) is shaded, so panels that start at different node counts
    agree and neighbouring counts never merge into one band."""
    by_nodes = points.groupby("nodes")["np"].agg(["min", "max"]).sort_index()
    if len(by_nodes) < 2:
        return
    nodes = list(by_nodes.index)
    order = _STATE["nodes"] or nodes
    edges = [by_nodes["min"].iloc[0] / 1.3]
    for a, b in zip(nodes[:-1], nodes[1:]):
        edges.append(float(np.sqrt(by_nodes.loc[a, "max"] * by_nodes.loc[b, "min"])))
    edges.append(by_nodes["max"].iloc[-1] * 1.3)
    for i, n in enumerate(nodes):
        if order.index(n) % 2 == 1:
            ax.axvspan(edges[i], edges[i + 1], color=BAND, zorder=0, linewidth=0)
        if label:
            text = (f"{n} node" + ("s" if n > 1 else "")) if i == 0 else f"{n}"
            ax.text(np.sqrt(edges[i] * edges[i + 1]), 0.975, text, transform=ax.get_xaxis_transform(),
                    ha="center", va="top", fontsize=6.5, color=INK, zorder=1)


def series(ax, x, y, dim: str, lo=None, hi=None, label: Optional[str] = None) -> None:
    style = DIM_STYLE[dim]
    x, y = np.asarray(x, float), np.asarray(y, float)
    if lo is not None and hi is not None:
        yerr = np.clip(np.vstack([y - np.asarray(lo, float), np.asarray(hi, float) - y]), 0, None)
        ax.errorbar(x, y, yerr=yerr, fmt="none", ecolor=style["color"], elinewidth=0.6,
                    capthick=0.6, zorder=3)
    ax.plot(x, y, color=style["color"], linestyle=style["linestyle"], marker=style["marker"],
            markeredgecolor=style["color"], label=label or dim, zorder=4)


def subcaption(ax, text: str) -> None:
    """'(a) ...' centred under the x-axis label."""
    ax.annotate(text, xy=(0.5, 0.0), xycoords=ax.xaxis.label, xytext=(0, -3),
                textcoords="offset points", ha="center", va="top", fontsize=8)


def _shared_handles(ax, with_ideal: bool = True) -> List:
    handles, labels = ax.get_legend_handles_labels()
    out = [h for h, lab in zip(handles, labels) if not lab.startswith("_")]
    if with_ideal:
        style = {k: v for k, v in REF_STYLE.items() if k != "zorder"}
        out.append(Line2D([], [], label="Ideal", **style))
    return out


def finish(fig, handles=None, ncol: Optional[int] = None, w_pad: float = 1.2,
           h_pad: float = 0.6) -> None:
    """Fixed-size layout with an optional shared legend in a strip along the top."""
    _, height = fig.get_size_inches()
    top = 1.0 - (0.2 / height if handles else 0.02 / height)
    fig.tight_layout(pad=0.25, w_pad=w_pad, h_pad=h_pad, rect=(0, 0, 1, top))
    if handles:
        fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 1.0),
                   ncol=ncol or len(handles))


def save(fig, out_dir: Path, name: str, formats: Sequence[str]) -> List[Path]:
    paths = []
    for fmt in formats:
        path = Path(out_dir) / f"{name}.{fmt}"
        meta = {"CreationDate": None} if fmt == "pdf" else None  # reproducible PDFs
        fig.savefig(path, metadata=meta)
        paths.append(path)
    plt.close(fig)
    return paths


def _both_captions(out: FigureOut, build) -> FigureOut:
    out.caption_tex, out.caption_md = build(True), build(False)
    return out


# ----------------------------------------------------------------------------- figures
def fig_strong(points: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
               formats) -> Optional[FigureOut]:
    data = points[points["scaling"] == "strong"].sort_values("np")
    if data.empty:
        return None
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(_STATE["paper"].text, 2.2))
    nps = sorted(data["np"].unique())
    for ax in (ax1, ax2):
        node_bands(ax, data)
        _np_axis(ax, data)
    ideal = np.array([nps[0], nps[-1]], float)
    ax1.plot(ideal, ideal, **REF_STYLE)
    ax2.axhline(1.0, **REF_STYLE)
    for dim, grp in data.groupby("dim"):
        label = _series_label(grp)
        series(ax1, grp["np"], grp["speedup"], dim, grp["speedup_lo"], grp["speedup_hi"], label)
        series(ax2, grp["np"], grp["efficiency"], dim, grp["efficiency_lo"], grp["efficiency_hi"],
               label)
    _log2_axis(ax1, list(nps) + list(data["speedup"]), axis="y", step=2)
    ax1.set_ylim(nps[0] / 1.3, nps[-1] * 3)
    ax1.set_ylabel("Speedup")
    ax2.set_ylim(0, 1.15)
    ax2.set_ylabel("Parallel efficiency")
    subcaption(ax1, "(a) Speedup over one process")
    subcaption(ax2, "(b) Parallel efficiency")
    finish(fig, _shared_handles(ax1))
    out = FigureOut("strong_scaling", "text", save(fig, out_dir, "strong_scaling", formats))
    return _both_captions(out, lambda latex: (
        f"Strong scaling on {platform} ("
        + "; ".join(_series_caption(g, latex) for _, g in data.groupby("dim"))
        + f"). Points are medians of {_reps(data)} runs; error bars span the fastest and slowest "
        f"run. Shading marks the number of nodes (up to {ppn} processes per node, one per core)."))


def fig_weak(points: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
             formats) -> Optional[FigureOut]:
    data = points[points["scaling"] == "weak"].sort_values("np")
    if data.empty:
        return None
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(_STATE["paper"].text, 2.2))
    for ax in (ax1, ax2):
        node_bands(ax, data)
        _np_axis(ax, data)
    ax2.axhline(1.0, **REF_STYLE)
    for dim, grp in data.groupby("dim"):
        label = _series_label(grp)
        series(ax1, grp["np"], grp["t_median"], dim, grp["t_min"], grp["t_max"], label)
        series(ax2, grp["np"], grp["efficiency"], dim, grp["efficiency_lo"], grp["efficiency_hi"],
               label)
    ax1.set_ylim(0, data["t_max"].max() * 1.2)
    ax1.set_ylabel("Time (s)")
    ax2.set_ylim(0, 1.15)
    ax2.set_ylabel("Weak-scaling efficiency")
    subcaption(ax1, "(a) Time to solution")
    subcaption(ax2, r"(b) Efficiency $t_1/t_p$")
    finish(fig, _shared_handles(ax2))
    out = FigureOut("weak_scaling", "text", save(fig, out_dir, "weak_scaling", formats))
    return _both_captions(out, lambda latex: (
        f"Weak scaling on {platform} with a fixed block per process ("
        + "; ".join(_series_caption(g, latex) for _, g in data.groupby("dim"))
        + f"). Points are medians of {_reps(data)} runs; error bars span the fastest and slowest "
        f"run. Shading marks the number of nodes (up to {ppn} processes per node)."))


def fig_ppn(points: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
            formats) -> Optional[FigureOut]:
    """Efficiency against processes per node: one node as lines, plus the multi-node runs that
    leave cores idle (fewer than ppn processes per node) as open markers. Fully populated
    multi-node runs are in fig_node_scaling."""
    single = points[points["nodes"] == 1]
    scalings = [s for s in ("strong", "weak")
                if single[single["scaling"] == s]["ppn"].nunique() > 1]
    if not scalings:
        return None
    partial = points[(points["nodes"] > 1) & (points["ppn"] < ppn)
                     & points["scaling"].isin(scalings)]
    layouts = sorted({(int(n), int(p)) for n, p in zip(partial["nodes"], partial["ppn"])})
    fig, axes = plt.subplots(1, len(scalings), figsize=(_STATE["paper"].text, 2.2), sharey=True,
                             squeeze=False)
    axes = axes[0]
    top = int(points["ppn"].max())
    ticks = sorted({2 ** k for k in range(0, 12) if 2 ** k < top * 0.8} | {top})
    for i, (ax, scaling) in enumerate(zip(axes, scalings)):
        ax.axhline(1.0, **REF_STYLE)
        for dim, grp in single[single["scaling"] == scaling].groupby("dim"):
            grp = grp.sort_values("ppn")
            series(ax, grp["ppn"], grp["efficiency"], dim, grp["efficiency_lo"],
                   grp["efficiency_hi"], label=f"{dim}, one node")
        for dim, grp in partial[partial["scaling"] == scaling].groupby("dim"):
            style = DIM_STYLE[dim]
            ax.plot(grp["ppn"], grp["efficiency"], linestyle="none", marker=style["marker"],
                    markersize=6, markerfacecolor="none", markeredgecolor=style["color"],
                    markeredgewidth=0.8, zorder=5)
        _log2_axis(ax, points["ppn"], ticks=ticks)
        ax.set_xlim(0.75, top * 1.3)
        ax.set_ylim(0, 1.15)
        ax.set_xlabel("Processes per node")
        subcaption(ax, f"({'ab'[i]}) {scaling.capitalize()} scaling")
    axes[0].set_ylabel("Parallel efficiency")
    handles = _shared_handles(axes[0], with_ideal=False)
    layout_text = ", ".join(f"${n}\\times{p}$" for n, p in layouts)  # math: safe with usetex
    if layouts:
        handles.append(Line2D([], [], linestyle="none", marker="o", markersize=6,
                              markerfacecolor="none", markeredgecolor=INK, markeredgewidth=0.8,
                              label=f"Multi-node ({layout_text})"))
    handles.append(Line2D([], [], label="Ideal", **{k: v for k, v in REF_STYLE.items()
                                                    if k != "zorder"}))
    finish(fig, handles)
    out = FigureOut("efficiency_vs_ppn", "text", save(fig, out_dir, "efficiency_vs_ppn", formats))

    full = points[(points["nodes"] > 1) & (points["ppn"] == ppn)]

    def caption(latex: bool) -> str:
        times = r"$\times$" if latex else "×"
        text = (f"Parallel efficiency against processes per node on {platform}, relative to one "
                f"process. Lines: one node; error bars span the fastest and slowest run.")
        if layouts:
            runs = ", ".join(f"{n} {times} {p}" for n, p in layouts)
            text += (f" Open markers: runs on several nodes with fewer than {ppn} processes per "
                     f"node (nodes {times} processes per node: {runs}).")
        if not full.empty:
            ref = r"Fig.~\ref{fig:node_scaling}" if latex else "the node_scaling figure"
            text += f" Runs on fully populated nodes are in {ref}."
        return text
    return _both_captions(out, caption)


def fig_node_scaling(points: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
                     formats) -> Optional[FigureOut]:
    data = points[(points["ppn"] == ppn) & points["eff_inter"].notna()]
    data = data[data.groupby(["scaling", "dim"])["nodes"].transform("nunique") > 1]
    if data.empty:
        return None
    scalings = [s for s in ("strong", "weak") if s in set(data["scaling"])]
    fig, axes = plt.subplots(1, len(scalings), figsize=(_STATE["paper"].column, 2.0), sharey=True,
                             squeeze=False)
    axes = axes[0]
    lo = min(0.8, data["eff_inter"].min() - 0.03)
    hi = max(1.08, data["eff_inter"].max() + 0.03)
    nodes = sorted(data["nodes"].unique())
    for i, (ax, scaling) in enumerate(zip(axes, scalings)):
        ax.axhline(1.0, **REF_STYLE)
        for dim, grp in data[data["scaling"] == scaling].groupby("dim"):
            grp = grp.sort_values("nodes")
            series(ax, grp["nodes"], grp["eff_inter"], dim, label=dim)
        _log2_axis(ax, nodes, minor=nodes)
        ax.set_xlim(nodes[0] / 1.25, nodes[-1] * 1.25)
        ax.set_ylim(lo, hi)
        ax.set_xlabel("Nodes")
        subcaption(ax, f"({'ab'[i]}) {scaling.capitalize()} scaling")
    axes[0].set_ylabel("Efficiency vs. one node")
    finish(fig, _shared_handles(axes[0]), w_pad=0.8)
    out = FigureOut("node_scaling", "column", save(fig, out_dir, "node_scaling", formats))
    return _both_captions(out, lambda latex: (
        f"Inter-node efficiency on {platform} with fully populated nodes ({ppn} processes each), "
        "relative to one node: "
        + (r"strong $t_1/(N\,t_N)$, weak $t_1/t_N$." if latex else "strong t1/(N·tN), weak t1/tN.")))


def fig_halo(model: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
             formats) -> Optional[FigureOut]:
    data = model[model["scaling"] == "strong"].sort_values("np")
    if data.empty:
        return None
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(_STATE["paper"].text, 2.2))
    for dim, grp in data.groupby("dim"):
        label = _series_label(grp)
        series(ax1, grp["np"], 100 * grp["halo_per_cell_max"], dim, label=label)
        remote = grp[grp["inter_bytes_node_max"] > 0]
        if not remote.empty:
            series(ax2, remote["np"], remote["inter_node_MBps_max"], dim, label=label)
    node_bands(ax1, data)
    _np_axis(ax1, data)
    ax1.set_yscale("log")
    ax1.yaxis.set_major_locator(LogLocator(base=10))
    ax1.yaxis.set_minor_locator(NullLocator())
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _pct(v)))
    ratio = 100 * data["halo_per_cell_max"]
    ax1.set_ylim(ratio.min() / 2, ratio.max() * 4)
    ax1.set_ylabel("Halo / owned cells")
    multi = data[data["nodes"] > 1]
    if not multi.empty:
        node_bands(ax2, multi)
        _log2_axis(ax2, multi["np"])
        ax2.set_xlim(multi["np"].min() / 1.15, multi["np"].max() * 1.15)
        rate = multi["inter_node_MBps_max"]
        ax2.set_ylim(rate.min() / 2, rate.max() * 3)
    ax2.set_xlabel("MPI processes")
    ax2.set_yscale("log")
    ax2.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax2.yaxis.set_minor_locator(NullLocator())
    ax2.set_ylabel("Off-node halo traffic (MB/s)")
    subcaption(ax1, "(a) Surface-to-volume ratio, busiest process")
    subcaption(ax2, "(b) Inter-node halo traffic, busiest node")
    finish(fig, _shared_handles(ax1, with_ideal=False))
    out = FigureOut("halo_model", "text", save(fig, out_dir, "halo_model", formats))
    return _both_captions(out, lambda latex: (
        "Halo-exchange model for strong scaling, computed from the logged domain decomposition: "
        "(a) halo cells sent per owned cell by the busiest process; (b) bytes per second leaving "
        "the busiest node, averaged over the evolve time, with processes placed on nodes in "
        f"consecutive blocks of {ppn}."))


def _marks(ax, x, y, dim: str, filled: bool = True, line: bool = True,
           label: Optional[str] = None, zorder: int = 4) -> None:
    """A dim-styled series; open markers (filled=False) set weak scaling apart from strong."""
    style = DIM_STYLE[dim]
    ax.plot(np.asarray(x, float), np.asarray(y, float), color=style["color"],
            linestyle=style["linestyle"] if line else "none", marker=style["marker"],
            markeredgecolor=style["color"], markerfacecolor=style["color"] if filled else "white",
            markeredgewidth=0.8, label=label or dim, zorder=zorder)


def _log10_axis(axis, fmt=lambda k: f"$10^{{{k}}}$") -> None:
    axis.set_major_locator(LogLocator(base=10))
    axis.set_major_formatter(FuncFormatter(lambda v, _: fmt(int(round(np.log10(v))))))
    axis.set_minor_locator(NullLocator())


def fig_single_node(single: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
                    formats) -> Optional[FigureOut]:
    """Throughput of one node against the processes on it (weak scaling: fixed block per
    process), with the linear extrapolation of one process."""
    if single is None or single.empty:
        return None
    scaling = "weak" if "weak" in set(single["scaling"]) else "strong"
    data = single[single["scaling"] == scaling]
    fig, ax = plt.subplots(figsize=(_STATE["paper"].column, 2.2))
    top = int(data["ppn"].max())
    ends = {}
    for dim, grp in data.groupby("dim"):
        grp = grp.sort_values("ppn")
        ax.plot(grp["ppn"], grp["gcups_linear"], **REF_STYLE)
        series(ax, grp["ppn"], grp["gcups_per_node"], dim, label=_series_label(grp))
        ends[dim] = grp.iloc[-1]
    note = [f"{top} processes:"] + [f"{dim}: {row['fraction_linear']:.2f} of linear"
                                    for dim, row in sorted(ends.items())]
    ax.text(0.97, 0.05, "\n".join(note), transform=ax.transAxes, ha="right", va="bottom",
            fontsize=6.5, color=INK, linespacing=1.3)
    ticks = sorted({2 ** k for k in range(0, 12) if 2 ** k < top * 0.8} | {top})
    _log2_axis(ax, data["ppn"], ticks=ticks)
    ax.set_xlim(0.75, top * 1.3)
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_locator(NullLocator())
    lo = data[["gcups_per_node", "gcups_linear"]].min().min()
    hi = data[["gcups_per_node", "gcups_linear"]].max().max()
    ax.set_ylim(lo / 1.5, hi * 1.5)
    ax.set_xlabel("Processes on the node")
    ax.set_ylabel("Node throughput (Gcell/s)")
    handles = _shared_handles(ax, with_ideal=False)
    handles.append(Line2D([], [], label="Linear", **{k: v for k, v in REF_STYLE.items() if k != "zorder"}))
    finish(fig, handles)
    out = FigureOut("single_node", "column", save(fig, out_dir, "single_node", formats))

    def caption(latex: bool) -> str:
        text = (f"{scaling.capitalize()} scaling on one {platform} node: cell updates per second of "
                f"the whole node against the processes on it ("
                + "; ".join(_series_caption(g, latex) for _, g in data.groupby("dim"))
                + "). Dotted: one process times the number of processes.")
        if {"2D", "3D"} <= set(ends):
            a, b = ends["2D"], ends["3D"]
            text += (f" With {int(a['ppn'])} processes each core works {a['cost_vs_one']:.2f}"
                     + (r"$\times$" if latex else "×") + f" (2D) and {b['cost_vs_one']:.2f}"
                     + (r"$\times$" if latex else "×") + " (3D) slower than alone, although the 3D "
                     f"node updates {a['gcups_per_node'] / b['gcups_per_node']:.1f}"
                     + (r"$\times$" if latex else "×") + " fewer cells per second.")
        return text
    return _both_captions(out, caption)


def fig_grain(grain: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
              formats) -> Optional[FigureOut]:
    """Cost per cell update per core against the block per process, strong and weak scaling
    on fully populated nodes."""
    if grain is None or grain.empty:
        return None
    dims = sorted(grain["dim"].unique())
    fig, axes = plt.subplots(1, len(dims), figsize=(_STATE["paper"].text, 2.2), squeeze=False)
    axes = axes[0]
    for i, (ax, dim) in enumerate(zip(axes, dims)):
        grp = grain[grain["dim"] == dim]
        strong = grp[grp["scaling"] == "strong"].sort_values("cells_per_rank")
        weak = grp[grp["scaling"] == "weak"]
        ref = strong if not strong.empty else weak
        node_ns = float((ref["ns_per_cell_gen_core"] / ref["cost_vs_node"]).iloc[0])
        one_ns = float((ref["ns_per_cell_gen_core"] / ref["cost_vs_one"]).iloc[0])
        ax.axhline(one_ns, **REF_STYLE)
        ax.axhline(node_ns, color=INK, linewidth=0.8, linestyle=(0, (5, 1.5, 1, 1.5)), zorder=2)
        if not strong.empty:
            _marks(ax, strong["cells_per_rank"], strong["ns_per_cell_gen_core"], dim, label="strong")
            for _, row in strong.iterrows():
                ax.annotate(f"{int(row['nodes'])}", (row["cells_per_rank"], row["ns_per_cell_gen_core"]),
                            xytext=(0, 5), textcoords="offset points", ha="center", va="bottom",
                            fontsize=6, color=INK)
        if not weak.empty:
            _marks(ax, weak["cells_per_rank"], weak["ns_per_cell_gen_core"], dim, filled=False,
                   line=False, label="weak", zorder=5)
        ax.set_xscale("log")
        _log10_axis(ax.xaxis)
        x = grp["cells_per_rank"]
        ax.set_xlim(x.min() / 1.6, x.max() * 1.6)
        ax.set_ylim(0, grp["ns_per_cell_gen_core"].max() * 1.18)
        ax.set_xlabel("Cells per process")
        if i == 0:
            ax.set_ylabel("ns per cell update per core")
        sizes = []
        if not strong.empty:
            sizes.append(f"{size_text(strong['shape'].iloc[0])} global")
        if not weak.empty:
            sizes.append(f"{size_text(weak['size'].iloc[0])} per process")
        subcaption(ax, f"({'ab'[i]}) {dim}: " + ", ".join(sizes))
    marker = dict(marker="o", markersize=4, markeredgecolor=INK, markeredgewidth=0.8)
    handles = [Line2D([], [], color=INK, linestyle="-", markerfacecolor=INK,
                      label="Strong scaling (labels: nodes)", **marker),
               Line2D([], [], color=INK, linestyle="none", markerfacecolor="white",
                      label="Weak scaling, 1 to %d nodes" % int(grain["nodes"].max()), **marker),
               Line2D([], [], label="One process", **{k: v for k, v in REF_STYLE.items() if k != "zorder"}),
               Line2D([], [], color=INK, linewidth=0.8, linestyle=(0, (5, 1.5, 1, 1.5)),
                      label=f"One full node ({ppn} processes)")]
    finish(fig, handles)
    out = FigureOut("grain_size", "text", save(fig, out_dir, "grain_size", formats))
    return _both_captions(out, lambda latex: (
        f"Cost of one cell update per core against the block each process owns, on fully "
        f"populated {platform} nodes ({ppn} processes each). Strong scaling (filled, labelled with "
        f"the number of nodes) shrinks the block as nodes are added; weak scaling (open) keeps it "
        f"fixed. Dotted: one process; dash-dotted: one full node. Medians of {_reps(grain)} runs."))


def fig_wall(table: pd.DataFrame, fit, platform: str, ppn: int, out_dir: Path,
             formats) -> Optional[FigureOut]:
    """Wall time per run against the number of nodes, and the share spent in the timed loop."""
    if table is None or table.empty:
        return None
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(_STATE["paper"].text, 2.2))
    model_style = dict(color="#7a7a7a", linewidth=0.8, linestyle=(0, (1, 1.2)), zorder=3)
    for (scaling, dim), grp in table.groupby(["scaling", "dim"]):
        grp = grp.sort_values("nodes")
        label = f"{scaling.capitalize()} {dim}"
        filled = scaling == "strong"
        _marks(ax1, grp["nodes"], grp["wall_s"], dim, filled=filled, label=label)
        ax1.plot(grp["nodes"], grp["outside_model_s"] + grp["evolve_s"], **model_style)
        _marks(ax2, grp["nodes"], grp["evolve_pct"], dim, filled=filled, label=label)
    nodes = sorted(table["nodes"].unique())
    for ax in (ax1, ax2):
        _log2_axis(ax, nodes, minor=nodes)
        ax.set_xlim(nodes[0] / 1.25, nodes[-1] * 1.25)
        ax.set_xlabel("Nodes")
        ax.set_yscale("log")
        ax.yaxis.set_minor_locator(NullLocator())
    ax1.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax1.set_ylim(table["wall_s"].min() / 1.6, table["wall_s"].max() * 1.6)
    ax1.set_ylabel("Wall time per run (s)")
    ax2.yaxis.set_major_locator(LogLocator(base=10))
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _pct(v)))
    ax2.set_ylim(table["evolve_pct"].min() / 2, 100)
    ax2.set_ylabel("Timed evolve / wall time")
    subcaption(ax1, "(a) Wall time per run")
    subcaption(ax2, "(b) Share of the wall time in the timed loop")
    handles = _shared_handles(ax1, with_ideal=False)
    handles.append(Line2D([], [], label="Model", **{k: v for k, v in model_style.items() if k != "zorder"}))
    finish(fig, handles)
    out = FigureOut("wall_time", "text", save(fig, out_dir, "wall_time", formats))

    def caption(latex: bool) -> str:
        times, cdot = (r"$\times$", r"$\cdot$") if latex else ("×", "·")
        b = ", ".join(f"{1e9 * v:.1f} ns ({d})" for d, v in sorted(fit.b.items()))
        return (f"Wall time per run on fully populated {platform} nodes: the time from the end of the "
                f"previous run of the same job to the end of this one (timestamps of 1 s), so it holds "
                f"the job-step launch, MPI start-up, the initial state and teardown besides the timed "
                f"loop. Filled: strong scaling; open: weak scaling. (a) Dotted: timed loop plus the "
                f"fitted time outside it, a + c{cdot}nodes + b{cdot}global cells, with a = {fit.a:.1f} s, "
                f"c = {fit.c:.3f} s per node and b = {b} per global cell. (b) Timed evolve time as a "
                f"share of the wall time.")
    return _both_captions(out, caption)


def latex_snippets(figures: Sequence[FigureOut], paper: str) -> str:
    """figure / figure* environments ready to \\input; set \\graphicspath to the figures folder."""
    lines = [f"% Generated by analysis/analyze.py (paper preset: {paper}).",
             "% Figures are drawn at their printed width; add \\graphicspath{{<path to figures>/}}.",
             ""]
    for fig in figures:
        env = "figure*" if fig.span == "text" else "figure"
        width = r"\textwidth" if fig.span == "text" else r"\columnwidth"
        lines += [rf"\begin{{{env}}}[t]", r"  \centering",
                  rf"  \includegraphics[width={width}]{{{fig.name}}}",
                  rf"  \caption{{{fig.caption_tex}}}", rf"  \label{{fig:{fig.name}}}",
                  rf"\end{{{env}}}", ""]
    return "\n".join(lines)


def make_all(points: pd.DataFrame, model: pd.DataFrame, platform: str, ppn: int, out_dir: Path,
             formats: Sequence[str], paper: str = "acm", usetex: bool = False,
             single: Optional[pd.DataFrame] = None, grain: Optional[pd.DataFrame] = None,
             walls: Optional[pd.DataFrame] = None, fit=None) -> Dict[str, FigureOut]:
    apply_style(paper, usetex)
    _STATE["nodes"] = sorted(int(n) for n in points["nodes"].unique())
    out_dir.mkdir(parents=True, exist_ok=True)
    results = [
        fig_strong(points, platform, ppn, out_dir, formats),
        fig_weak(points, platform, ppn, out_dir, formats),
        fig_ppn(points, platform, ppn, out_dir, formats),
        fig_single_node(single, platform, ppn, out_dir, formats),
        fig_node_scaling(points, platform, ppn, out_dir, formats),
        fig_grain(grain, platform, ppn, out_dir, formats),
        fig_halo(model, platform, ppn, out_dir, formats),
        fig_wall(walls, fit, platform, ppn, out_dir, formats) if fit is not None else None,
    ]
    figures = {f.name: f for f in results if f is not None}
    (out_dir / "figures.tex").write_text(latex_snippets(list(figures.values()), paper))
    return figures
