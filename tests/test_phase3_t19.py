import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

from honda.phase3_support import GRAPH_COLUMNS, SCALE_COLUMNS, build_graph, mask_case
from honda.run import sha256
from honda.source import BIN, csv_rows
from test_phase3_t17 import _write_panel


class T19Tests(unittest.TestCase):
    def test_fit_only_pairwise_residual_ranks_and_scale(self):
        week = 7 * 96 * BIN
        fit = (0, 6 * week)
        meters = ["A", "B", "C", "D", "empty", "flat"]
        cfg = {"support_graph": {"min_common_fit_bins": 5, "max_donors": 3}, "scale": {"floor_w": 1.0}}
        power = {"A": [0, 1, 1, 3, 4, 5], "B": [0, 1, 1, 3, 4, 5],
                 "C": [0, -1, -1, -3, -4, -5], "D": [None, 3, 1, 4, 0, 1],
                 "empty": [], "flat": [0]*6}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            results = []
            for attempt in range(2):
                for meter in meters:
                    rows = [(i*week + slot*BIN, True, "valid", x + (1000*slot if meter != "flat" else 0))
                            for i, x in enumerate(power[meter]) if x is not None for slot in (0, 1)]
                    # Both the exclusive fit boundary and a later test-period row change.
                    rows.extend((t, True, "valid", float((attempt+1)*1e15)) for t in (fit[1], 12*week))
                    _write_panel(path / f"{meter}.parquet", meter, rows, shuffle_seed=attempt)
                scales, graph, donors = build_graph(path, meters, fit, cfg)
                csv_rows(path / "scales", SCALE_COLUMNS, scales)
                csv_rows(path / "graph", GRAPH_COLUMNS, graph)
                results.append((sha256(path / "scales"), sha256(path / "graph")))
            self.assertEqual(results[0], results[1])
            sc = {r[0]: r for r in scales}
            self.assertEqual(sc["flat"][2], 1.0)
            self.assertEqual(sc["flat"][-1], "undefined_correlation")
            self.assertIsNone(sc["empty"][2])
            self.assertAlmostEqual(sc["C"][2], np.mean([abs(x+slot) for x in power["C"] for slot in (0,1000)]))
            self.assertEqual(donors["A"], ["B", "C", "D"])
            edges = {r[2]: r for r in graph if r[0] == "A"}
            self.assertEqual(edges["D"][4], 10)
            self.assertAlmostEqual(edges["B"][3], 1)
            self.assertAlmostEqual(edges["C"][3], -1)
            self.assertAlmostEqual(edges["D"][3], spearmanr(power["A"][1:], power["D"][1:]).statistic)
            self.assertTrue(all(m not in d for m, d in donors.items()))

    def test_rank_prefix_missing_donors_and_duplicate_masks(self):
        case = dict(case_id="fixture", meter_id="target", split="val", start_us=BIN, n_bins=4)
        flags = {m: np.array([True, *bits, True]) for m, bits in {
            "A": [0, 0, 0, 0], "B": [1, 0, 1, 0], "C": [0, 1, 0, 0], "D": [0, 1, 1, 1]
        }.items()}
        levels = [0, 0.5, 1]
        ranked = list(flags)
        rows, ticks = mask_case(case, ranked, flags, 0, levels, "ranked")
        self.assertEqual([r[7] for r in rows], [[], ["B","C"], ["B","C","D"]])
        self.assertEqual([r[9] for r in rows], [0,3,6])
        self.assertEqual([r[10] for r in rows], [0,0.5,1])
        self.assertEqual([r[2:] for r in ticks], [
            ([2],0,1,1), ([3,4],0,1,2), ([2,4],0,1,2), ([4],0,0,1)])
        for subset, expected, reason in ((["A"], [0,0,0], "no_observed_ranked_donor"),
                                         ([], [0,0,0], "no_valid_fit"), (["D"], [0,50,50], "available")):
            rows, _ = mask_case(case, subset, flags, 0, levels, "no_valid_fit" if not subset else "ranked")
            self.assertEqual([r[11] for r in rows], expected)
            self.assertEqual(rows[0][12], reason)
            if reason != "available":
                self.assertIsNone(rows[0][10])
