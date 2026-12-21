import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pyarrow.parquet as pq

from honda.evaluate import rank
from honda.phase3_cases import meter_cases, run_t18, t17_scheme
from honda.phase3_coverage import run_t17
from honda.quality_inputs import Checks
from honda.run import Run, read_json, sha256
from honda.source import BIN
from test_phase3_t17 import CONFIG_V3, _build_synthetic_upstream, _write_panel


class T18Tests(unittest.TestCase):
    def test_split_local_masks_truth_and_order(self):
        cfg = dict(gap_bins=[1, 4, 24, 96, 288], seed=42, cap_per_meter_per_duration=30,
                   context_each_side_bins=4)
        bounds = {s: (start * BIN, (start + 300) * BIN)
                  for s, start in (("fit", 0), ("val", 1000), ("test", 2000))}
        values = {slot: float(i - 20) for start, end in bounds.values()
                  for i, slot in enumerate(range(start - BIN, end + BIN, BIN)) if i != 1}
        values[5 * BIN] = None
        rows = [(slot, v is not None, "valid" if v is not None else "missing_minute", v)
                for slot, v in values.items()]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            _write_panel(path / "A.parquet", "A", rows)
            output = meter_cases(path, "A", bounds, cfg, {})
            random.Random(12).shuffle(rows)
            _write_panel(path / "A.parquet", "A", rows)
            self.assertEqual(output, meter_cases(path, "A", bounds, cfg, {}))
        cases, audit, masked, truth = output
        self.assertEqual(len(audit), 15)
        self.assertEqual({c[4] for c in cases}, set(cfg["gap_bins"]))
        self.assertTrue(any(w < 0 for _, _, w in truth))
        self.assertIn("missing", {r[3] for r in masked})
        observed = {(cid, slot): (w, state) for cid, slot, w, state in masked}
        references = {(cid, slot): w for cid, slot, w in truth}
        self.assertEqual(len(observed), len(masked))
        self.assertEqual(len(references), len(truth))
        expected_context = 0
        used = set()
        for cid, meter, _, first, n, split in cases:
            left, right = bounds[split]
            end = first + n * BIN
            self.assertEqual(cid, rank(42, meter, first, n))
            self.assertGreaterEqual(first - BIN, left)
            self.assertLess(end, right)
            for edge in (first - BIN, end):
                self.assertEqual(observed[cid, edge], (values[edge], "observed"))
            for slot in range(max(left, first - 4*BIN), min(right, end + 4*BIN), BIN):
                expected_context += 1
                if first <= slot < end:
                    self.assertNotIn((split, n, slot), used)
                    used.add((split, n, slot))
                    self.assertEqual(observed[cid, slot], (None, "hidden"))
                    self.assertEqual(references[cid, slot], values[slot])
                else:
                    self.assertNotIn((cid, slot), references)
                    v = values.get(slot)
                    self.assertEqual(observed[cid, slot], (v, "missing" if v is None else "observed"))
        self.assertEqual(len(used), len(references))
        self.assertEqual(expected_context, len(masked))

    def test_t17_to_t18_replay_and_lock(self):
        cfg = read_json(CONFIG_V3)
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            runs.mkdir()
            inv, full, lock, qmap, delivery, baseline = _build_synthetic_upstream(runs, cfg)
            args = SimpleNamespace(config=CONFIG_V3, full=full, inventory=inv, lock=lock, map=qmap,
                                   delivery=delivery, coverage=runs / "coverage")
            with Run(args.coverage, "T17") as run:
                run_t17(run, Checks(run.path / "checks.json"), args, expected_baseline=baseline)
            args.config = CONFIG_V3.with_name("evaluation_v3_1.json")
            for name in ("cases", "repeat"):
                with Run(runs / name, "T18") as run:
                    run_t18(run, Checks(run.path / "checks.json"), args)
            for name in ("cases.csv", "masked.parquet", "truth.parquet", "candidate_counts.csv", "summary.json"):
                self.assertEqual(sha256(runs / "cases" / name), sha256(runs / "repeat" / name))
            mask = pq.read_table(runs / "cases/masked.parquet")
            truth = pq.read_table(runs / "cases/truth.parquet")
            self.assertEqual(set(mask.column_names), {"case_id", "bin_us", "observed_w", "state"})
            self.assertEqual(truth.num_rows, Counter(mask["state"].to_pylist())["hidden"])
            with self.assertRaises(ValueError):
                t17_scheme(cfg, {**read_json(args.config), "seed": 43})
