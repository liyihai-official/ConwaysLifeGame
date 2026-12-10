"""Tests of the analysis helpers; they never need MPI or matplotlib.

    python -m unittest discover analysis/tests
    python -m pytest analysis/tests
"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from conway_comm import block_extents, dims_create, halo_model  # noqa: E402
from conway_data import (PROJECT_ROOT, Campaign, JobMeta, load_campaign, parse_meta,  # noqa: E402
                         point_stats, same_grain_pairs, single_node)
from conway_logs import parse_cores, scan_logs, split_failures  # noqa: E402
from conway_walltime import fit_outside, run_wall_times  # noqa: E402

AURORA = PROJECT_ROOT / "results" / "Aurora" / "conway"


class Decomposition(unittest.TestCase):
    def test_dims_match_grids_seen_in_aurora_logs(self):
        seen = {(1, 2): (1, 1), (102, 2): (17, 6), (204, 2): (17, 12), (408, 2): (24, 17),
                (8, 3): (2, 2, 2), (102, 3): (17, 3, 2), (256, 3): (8, 8, 4), (408, 3): (17, 6, 4)}
        for (n, d), dims in seen.items():
            self.assertEqual(dims_create(n, d), dims, (n, d))

    def test_block_extents_give_remainder_to_first_coordinates(self):
        ext = block_extents(32768, 17)
        self.assertEqual(ext.sum(), 32768)
        self.assertEqual(ext.max(), 1928)
        self.assertEqual(ext.min(), 1927)
        self.assertTrue(np.all(np.diff(ext) <= 0))

    def test_halo_model_counts_faces_corners_and_node_crossings(self):
        # 4x4 grid on a 2x2 process grid, 2 ranks per node: node 0 holds process row 0.
        model = halo_model((4, 4), 4, ppn=2)
        self.assertEqual(model.dims, (2, 2))
        self.assertEqual(model.messages_per_rank, 8)
        self.assertEqual(model.halo_bytes_total, 4 * (2 * 2 + 2 * 2 + 4))
        # every message with a vertical component (2 faces of 2 cells, 4 corners) leaves the node
        self.assertEqual(model.inter_bytes_total, 4 * (2 * 2 + 4))
        self.assertEqual(model.inter_bytes_node_max, 2 * (2 * 2 + 4))
        self.assertEqual(model.inter_msgs_node_max, 2 * 6)
        self.assertAlmostEqual(model.halo_per_cell_max, 12 / 4)

    def test_single_node_has_no_inter_node_traffic(self):
        model = halo_model((64, 64, 64), 8, ppn=8)
        self.assertEqual(model.messages_per_rank, 26)
        self.assertEqual(model.inter_bytes_total, 0)
        self.assertEqual(model.buffer_bytes_max, 2 * 34 ** 3)


class Statistics(unittest.TestCase):
    @staticmethod
    def runs(scaling, times):
        rows = []
        for np_, ts in times.items():
            for rep, t in enumerate(ts, 1):
                rows.append(dict(key=f"{scaling}:{np_}:{rep}", scaling=scaling, dim="2D", np=np_,
                                 nodes=1, ppn=np_, size="64x64", shape="64x64", generations=10,
                                 rep=rep, evolve_s=t, total_s=t, owned_rank0="64x64", job="1",
                                 queue="q"))
        return pd.DataFrame(rows)

    def test_strong_speedup_and_karp_flatt(self):
        points = point_stats(self.runs("strong", {1: [10, 10, 11], 2: [5, 6, 5], 4: [3, 3, 3]}))
        p4 = points[points["np"] == 4].iloc[0]
        self.assertAlmostEqual(p4["speedup"], 10 / 3)
        self.assertAlmostEqual(p4["efficiency"], 10 / 12)
        self.assertAlmostEqual(p4["karp_flatt"], (0.3 - 0.25) / 0.75)
        self.assertEqual(int(points[points["np"] == 2].iloc[0]["reps"]), 3)

    def test_weak_efficiency_and_scaled_speedup(self):
        points = point_stats(self.runs("weak", {1: [1.0], 4: [1.25]}))
        p4 = points[points["np"] == 4].iloc[0]
        self.assertAlmostEqual(p4["efficiency"], 0.8)
        self.assertAlmostEqual(p4["speedup"], 3.2)
        self.assertTrue(np.isnan(p4["karp_flatt"]))

    def test_single_node_fraction_of_linear_is_the_efficiency(self):
        runs = self.runs("weak", {1: [1.0], 2: [1.0], 4: [1.25]})
        runs["shape"] = runs["np"].map(lambda n: f"{64 * n}x64")  # weak: the global grid grows
        single = single_node(point_stats(runs)).set_index("ppn")
        self.assertAlmostEqual(single.loc[4, "fraction_linear"], 0.8)
        self.assertAlmostEqual(single.loc[4, "cost_vs_one"], 1.25)
        self.assertAlmostEqual(single.loc[4, "gcups_linear"], 4 * single.loc[1, "gcups_per_node"])

    def test_same_grain_pairs_match_strong_and_weak_blocks(self):
        strong = self.runs("strong", {4: [1.0]}).assign(size="128x128", shape="128x128")
        weak = self.runs("weak", {4: [8.0]}).assign(size="64x64", shape="128x128", generations=80)
        pairs = same_grain_pairs(point_stats(pd.concat([strong, weak], ignore_index=True)))
        self.assertEqual(len(pairs), 1)
        self.assertAlmostEqual(pairs["t_gen_ms_strong"].iloc[0], 100.0)
        self.assertAlmostEqual(pairs["t_gen_ms_weak"].iloc[0], 100.0)


class WallTimes(unittest.TestCase):
    @staticmethod
    def campaign():
        def run(scaling, dim, rep, end):
            return dict(key=f"{scaling}:{dim}:2:{rep}", scaling=scaling, dim=dim, np=2, nodes=1, ppn=2,
                        size="8x8", shape="8x8", generations=10, rep=rep, evolve_s=1.0, total_s=1.0,
                        owned_rank0="8x4", job="1", queue="q", date=f"2026-01-01T00:00:{end:02d}+0000")
        # REPS=2: weak 2D repetition 2 failed, so the gap before strong 3D repetition 1 also holds it
        runs = pd.DataFrame([run("strong", "2D", 1, 15), run("strong", "2D", 2, 22),
                             run("weak", "2D", 1, 30), run("strong", "3D", 1, 50)])
        checks = pd.DataFrame([dict(np=2, nodes=1, ppn=2, status="pass", mismatches=0, job="1",
                                    date="2026-01-01T00:00:10+0000")])
        meta = {"1": JobMeta(job="1", settings={"REPS": "2"})}
        return Campaign(Path("."), runs, runs.iloc[:0].assign(reason=""), checks, meta, ppn_max=2)

    def test_wall_time_is_the_gap_to_the_run_before_in_script_order(self):
        walls = run_wall_times(self.campaign()).set_index("key")["wall_s"]
        self.assertEqual(walls["strong:2D:2:1"], 5.0)   # after the check
        self.assertEqual(walls["strong:2D:2:2"], 7.0)   # after repetition 1
        self.assertEqual(walls["weak:2D:2:1"], 8.0)     # after the last repetition of a point
        self.assertTrue(np.isnan(walls["strong:3D:2:1"]))  # follows a missing repetition

    def test_fit_recovers_launch_node_and_per_cell_terms(self):
        rows = [dict(nodes=n, dim=d, global_cells=g, outside_s=2 + 0.1 * n + b * g)
                for n in (1, 4, 16) for d, b in (("2D", 5e-9), ("3D", 3e-9)) for g in (1e8, 1e9, 1e10)]
        fit = fit_outside(pd.DataFrame(rows))
        self.assertAlmostEqual(fit.a, 2.0, places=6)
        self.assertAlmostEqual(fit.c, 0.1, places=6)
        self.assertAlmostEqual(fit.b["2D"], 5e-9, places=15)
        self.assertAlmostEqual(fit.b["3D"], 3e-9, places=15)
        self.assertGreater(fit.r2, 0.999999)


class Parsing(unittest.TestCase):
    def test_parse_cores(self):
        self.assertEqual(parse_cores("1-3,8,"), [1, 2, 3, 8])
        self.assertEqual(parse_cores("unavailable"), [])

    def test_parse_meta(self):
        text = ("date: 2026-01-01\njob: 42.pbs queue: debug nodes: 2\ngit: abc\n--- settings:\n"
                "REPS=3\n--- build:\nDATA_TYPE:STRING=uint8_t\n--- nodes:\nh1\nh2\n")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "meta_42.txt"
            path.write_text(text)
            meta = parse_meta(path)
        self.assertEqual((meta.job, meta.queue, meta.nodes, meta.git), ("42", "debug", 2, "abc"))
        self.assertEqual(meta.settings, {"REPS": "3"})
        self.assertEqual(meta.build, {"DATA_TYPE": "uint8_t"})
        self.assertEqual(meta.hosts, ["h1", "h2"])


@unittest.skipUnless((AURORA / "logs").is_dir(), "no Aurora results in this checkout")
class AuroraResults(unittest.TestCase):
    def test_every_log_matches_the_decomposition_model(self):
        run_logs, check_logs = scan_logs(AURORA)
        failed, not_started = split_failures(run_logs)
        self.assertTrue(failed.empty, list(failed["file"]))
        self.assertEqual(int(check_logs["Scalar reference mismatches"].sum()), 0)
        # a run the launcher could not start must not have left a row in the CSV files
        key = ["job", "scaling", "dim", "np", "rep"]
        runs = load_campaign(AURORA).runs.astype({"job": str})
        self.assertTrue(runs.merge(not_started[key].astype({"job": str}), on=key).empty)

    def test_points_agree_with_the_shell_summary(self):
        # summary.csv is written by `conway_aurora.sh summary` and may predate the latest jobs,
        # so check the points it lists: each one of a series kept here must match.
        campaign = load_campaign(AURORA)
        points = point_stats(campaign.runs)
        summary = pd.read_csv(AURORA / "summary.csv")
        keys = ["scaling", "dim", "size", "generations"]
        listed = summary.merge(points[keys].drop_duplicates(), on=keys)
        merged = listed.merge(points, on=keys + ["np"], suffixes=("_shell", ""))
        self.assertGreater(len(merged), 0)
        self.assertEqual(len(merged), len(listed))
        self.assertLess((merged["efficiency_shell"] - merged["efficiency"]).abs().max(), 1e-4)


if __name__ == "__main__":
    unittest.main()
