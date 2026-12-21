"""Tests for Phase 3 T17 config validation, coverage counting, panel invariants, and upstream integrity checks."""
import copy
import csv
import math
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq

from honda.cases import select_cases
from honda.phase3_coverage import (
    COVERAGE_24_72_COLUMNS,
    COVERAGE_BY_METER_COLUMNS,
    build_24_72_table,
    compute_coverage,
    run_t17,
    split_bounds,
    validate_v3_config,
)
from honda.quality_audit import signature
from honda.quality_engine import Duck, build
from honda.quality_inputs import Checks
from honda.run import Run, read_json, write_json
from honda.source import BIN, csv_rows, micros, utc

CONFIG_V3 = Path(__file__).resolve().parents[1] / "configs/evaluation_v3.json"


def _panel_schema():
    return pa.schema(
        [
            ("meter_id", pa.string()),
            ("bin_us", pa.int64()),
            ("valid_ref", pa.bool_()),
            ("reason", pa.string()),
            ("power_w", pa.float64()),
        ]
    )


def _write_panel(path, meter, rows, shuffle_seed=None):
    recs = [
        {"meter_id": meter, "bin_us": b, "valid_ref": v, "reason": r, "power_w": w}
        for b, v, r, w in rows
    ]
    if shuffle_seed is not None:
        random.Random(shuffle_seed).shuffle(recs)
    pq.write_table(pa.Table.from_pylist(recs, schema=_panel_schema()), path)


def _build_synthetic_upstream(base, cfg):
    import duckdb

    inv = base / "t11"
    full = base / "t14"
    lock = base / "q01"
    qmap = base / "q03"
    qdel = base / "q05"

    fit_s = micros(cfg["splits"]["fit"]["start_utc"])
    test_s = micros(cfg["splits"]["test"]["start_utc"])
    test_e = micros(cfg["splits"]["test"]["end_utc"])
    # 2 meters, small valid windows in fit & test + 1 invalid bin each for Q03 episode support
    panel_rows = {
        "A": [(fit_s + i * BIN, True, "valid", float(i + 1)) for i in range(4)]
        + [(test_s + i * BIN, True, "valid", float(10 + i)) for i in range(8)]
        + [(test_s + 8 * BIN, False, "missing_minute", None)],
        "B": [(fit_s + i * BIN, True, "valid", float(i + 2)) for i in range(4)]
        + [(test_s + i * BIN, True, "valid", float(20 + i)) for i in range(6)]
        + [(test_s + 6 * BIN, False, "off_minute_grid", None)],
    }

    with Run(inv, "T11") as r:
        write_json(r.path / "sources.json", {"channels": {"A": {"intervals": []}, "B": {"intervals": []}}})

    with Run(full, "T14") as r:
        (r.path / "panel").mkdir()
        cov_rows = []
        values = {}
        for m, rows in panel_rows.items():
            _write_panel(r.path / f"panel/{m}.parquet", m, rows)
            for b, v, reason, w in rows:
                if v:
                    values[(m, b)] = w
            valid_n = sum(1 for _, v, _, _ in rows if v)
            inv_reason = next(reason for _, v, reason, _ in rows if not v)
            cov_rows.append((m, "2023-10", "valid", valid_n, 0))
            cov_rows.append((m, "2023-10", inv_reason, 1, 0))
        for m in ("A", "B"):
            for slot in range(test_s, test_e, BIN):
                values.setdefault((m, slot), None)

        eval_cfg = {
            "history_start_utc": cfg["splits"]["fit"]["start_utc"],
            "history_end_utc": cfg["splits"]["fit"]["end_utc"],
            "test_start_utc": cfg["splits"]["test"]["start_utc"],
            "test_end_utc": cfg["splits"]["test"]["end_utc"],
            "gap_bins": [1, 4, 24],
            "cap_per_meter_per_duration": 30,
            "seed": cfg["seed"],
            "context_each_side_bins": 4,
        }
        cases, _, _, _ = select_cases(values, ["A", "B"], eval_cfg)
        csv_rows(r.path / "coverage.csv", ("meter_id", "month_utc", "reason", "bins", "input_rows"), cov_rows)
        csv_rows(
            r.path / "cases.csv",
            ("case_id", "meter_id", "start_utc", "start_us", "n_bins", "split"),
            ((c["case_id"], c["meter_id"], utc(c["start_us"]), c["start_us"], c["n_bins"], c["split"]) for c in cases),
        )
        write_json(r.path / "evaluation_config.json", eval_cfg)

    with Run(lock, "Q01") as r:
        t11_in = r.path / "../t11"
        t14_in = r.path / "../t14"
        from honda.run import completed_input

        completed_input(r, t11_in, "T11", ["sources.json"])
        completed_input(r, t14_in, "T14", ["panel", "coverage.csv"])
        total_bins = sum(len(v) for v in panel_rows.values())
        write_json(r.path / "lock.json", {"levels": {"2": {"bins": total_bins}}})
        write_json(
            r.path / "quality_config.json",
            {"bins_by_reason": {"valid": total_bins - 2, "missing_minute": 1, "off_minute_grid": 1}},
        )
        write_json(r.path / "checks.json", [{"name": "ok", "status": "PASS"}])

    with Run(qmap, "Q03") as r:
        from honda.run import completed_input

        completed_input(r, inv, "T11", ["sources.json"])
        completed_input(r, full, "T14", ["panel", "coverage.csv"])
        (r.path / "scratch").mkdir()
        with duckdb.connect() as conn:
            build(
                Duck(conn, "snappy"),
                full / "panel",
                ["A", "B"],
                inv / "sources.json",
                r.path / "level_2/tables",
                r.path / "scratch",
            )
        sig = signature(r.path / "level_2/tables")
        write_json(
            r.path / "level_2/audit.json",
            {"signature": sig, "valid_bins": total_bins - 2, "invalid_bins": 2},
        )
        write_json(r.path / "summary.json", {})
        write_json(r.path / "checks.json", [{"name": "ok", "status": "PASS"}])

    with Run(qdel, "Q05") as r:
        from honda.run import completed_input

        completed_input(r, inv, "T11", ["sources.json"])
        completed_input(r, full, "T14", ["panel", "coverage.csv"])
        bt = r.path / "bundle/tables"
        bt.mkdir(parents=True)
        for p in (qmap / "level_2/tables").glob("*.parquet"):
            (bt / p.name).write_bytes(p.read_bytes())
        write_json(r.path / "reproduction.json", {"original": sig, "replay": sig})
        write_json(r.path / "bundle/bundle_manifest.json", {"table_hashes": sig})
        write_json(r.path / "checks.json", [{"name": "ok", "status": "PASS"}])
        (r.path / "report.md").write_text("ok", encoding="utf-8")

    return inv, full, lock, qmap, qdel, (2, total_bins, total_bins - 2)


class Phase3T17Tests(unittest.TestCase):
    def test_v3_config_valid_and_rejects_bad_buffers_alignment_and_sections(self):
        cfg = read_json(CONFIG_V3)
        bounds = validate_v3_config(cfg)
        self.assertEqual(set(bounds), {"fit", "val", "test"})

        bad_align = copy.deepcopy(cfg)
        bad_align["splits"]["val"]["start_utc"] = "2023-07-01T00:05:00Z"
        with self.assertRaises(ValueError):
            split_bounds(bad_align)

        bad_buf_overlap = copy.deepcopy(cfg)
        bad_buf_overlap["splits"]["val"]["start_utc"] = "2023-06-30T00:00:00Z"
        with self.assertRaises(ValueError):
            split_bounds(bad_buf_overlap)

        bad_buf_zero = copy.deepcopy(cfg)
        bad_buf_zero["splits"]["buffer_days"] = 0
        bad_buf_zero["splits"]["val"]["start_utc"] = bad_buf_zero["splits"]["fit"]["end_utc"]
        with self.assertRaises(ValueError):
            split_bounds(bad_buf_zero)

        bad_buf_six = copy.deepcopy(cfg)
        bad_buf_six["splits"]["buffer_days"] = 6
        with self.assertRaises(ValueError):
            validate_v3_config(bad_buf_six)

        bad_cases = [
            lambda c: c.__setitem__("gap_bins", [1, 4, 24]),
            lambda c: c.__setitem__("cap_per_meter_per_duration", 10),
            lambda c: c["tolerance"].__setitem__("relative", 0.0),
            lambda c: c["extratrees"].__setitem__("param_grid", []),
            lambda c: c["extratrees"]["param_grid"][0].__setitem__("n_estimators", 0),
            lambda c: c["extratrees"].__setitem__("min_fit_examples_per_meter", 99999),
            lambda c: c["support_graph"].__setitem__("mask_levels", [0.0, 1.0]),
            lambda c: c["blend"].__setitem__("alpha_grid", [0.25, 0.5]),
            lambda c: c["scale"].__setitem__("floor_w", 0.0),
            lambda c: c["budget"].__setitem__("threads", 0),
        ]
        for mutate in bad_cases:
            bad = copy.deepcopy(cfg)
            mutate(bad)
            with self.assertRaises(ValueError):
                validate_v3_config(bad)

    def test_hand_calculated_coverage_matches_select_cases_and_invariants(self):
        fit_s, fit_e = micros("2023-01-01T00:00:00Z"), micros("2023-01-05T00:00:00Z")
        val_s, val_e = micros("2023-01-12T00:00:00Z"), micros("2023-01-16T00:00:00Z")  # 384 bins (4 days)
        test_s, test_e = micros("2023-01-23T00:00:00Z"), micros("2023-01-25T00:00:00Z")  # 192 bins (2 days)
        bounds = {"fit": (fit_s, fit_e), "val": (val_s, val_e), "test": (test_s, test_e)}
        gap_bins = [1, 4, 24, 96, 288]
        meters = ["M_EXACT96", "M_INV", "M_OUT", "M_PARTIAL_VALID", "M_SHORT96"]

        panel_data = {
            "M_OUT": [(fit_s + i * BIN, True, "valid", float(i)) for i in range(10)]
            + [(test_s + i * BIN, True, "valid", float(i)) for i in range(6)],
            "M_INV": [(val_s + i * BIN, False, "off_minute_grid", None) for i in range(120)],
            # Partial valid slice (100 < 384 slots, all 100 valid): 96-bin succeeds, 288-bin fails with partial_out_of_scope.
            "M_PARTIAL_VALID": [(val_s + i * BIN, True, "valid", float(i)) for i in range(100)],
            # 97 contiguous valid bins: enough for 1/4/24, NOT enough for 96 (needs 98)!
            "M_SHORT96": [(val_s + i * BIN, True, "valid", float(i)) for i in range(97)],
            # Slot 0 invalid, slots 1..98 valid (98 consecutive valid bins -> 1 eligible 96-bin case at slot 2).
            "M_EXACT96": [(val_s, False, "missing_minute", None)]
            + [(val_s + i * BIN, True, "valid", float(i)) for i in range(1, 99)],
        }

        with tempfile.TemporaryDirectory() as tmp:
            p_orig = Path(tmp) / "orig"
            p_shuf = Path(tmp) / "shuf"
            p_orig.mkdir()
            p_shuf.mkdir()
            for idx_m, (m, rows) in enumerate(panel_data.items()):
                _write_panel(p_orig / f"{m}.parquet", m, rows)
                _write_panel(p_shuf / f"{m}.parquet", m, rows, shuffle_seed=123 + idx_m)

            by_m1, sum1, col1 = compute_coverage(
                p_orig, meters, bounds, gap_bins, cap=30, seed=42, collect_splits=("val", "test")
            )
            by_m2, sum2, col2 = compute_coverage(
                p_shuf, meters, bounds, gap_bins, cap=30, seed=42, collect_splits=("val", "test")
            )
            self.assertEqual(by_m1, by_m2)
            self.assertEqual(sum1, sum2)
            self.assertEqual(col1, col2)
            self.assertEqual(len(by_m1[0]), len(COVERAGE_BY_METER_COLUMNS))

            idx = {(r[0], r[1], r[2]): r for r in by_m1}
            self.assertEqual(idx[("val", "M_OUT", 96)][7], 0)
            self.assertEqual(idx[("val", "M_OUT", 96)][12], "out_of_scope")
            self.assertEqual(idx[("val", "M_OUT", 96)][13], "out_of_scope_in_split")
            self.assertEqual(idx[("val", "M_OUT", 96)][14], 384)
            self.assertEqual(idx[("val", "M_OUT", 96)][15], 384)

            self.assertEqual(idx[("val", "M_INV", 1)][12], "off_minute_grid")
            self.assertEqual(idx[("val", "M_INV", 1)][13], "no_valid_reference_in_split")
            self.assertEqual(idx[("val", "M_INV", 1)][15], 264)

            self.assertEqual(idx[("val", "M_PARTIAL_VALID", 288)][12], "partial_out_of_scope")
            self.assertEqual(idx[("val", "M_PARTIAL_VALID", 288)][13], "max_streak_shorter_than_gap_plus_edges")
            self.assertEqual(idx[("val", "M_PARTIAL_VALID", 288)][15], 284)

            self.assertGreater(idx[("val", "M_SHORT96", 24)][7], 0)
            self.assertEqual(idx[("val", "M_SHORT96", 96)][7], 0)
            self.assertEqual(idx[("val", "M_SHORT96", 96)][13], "max_streak_shorter_than_gap_plus_edges")

            self.assertEqual(idx[("val", "M_EXACT96", 96)][7], 1)
            self.assertEqual(idx[("val", "M_EXACT96", 96)][8], 1)
            self.assertEqual(idx[("val", "M_EXACT96", 96)][9], 1)
            self.assertEqual(idx[("val", "M_EXACT96", 96)][13], "insufficient_disjoint_windows_below_cap")
            self.assertEqual(idx[("val", "M_EXACT96", 288)][7], 0)

            values = {}
            for m, rows in panel_data.items():
                for b, v, _, w in rows:
                    if v:
                        values[(m, b)] = w
            for slot in range(val_s, val_e, BIN):
                for m in meters:
                    values.setdefault((m, slot), None)
            ref_cfg = {
                "history_start_utc": utc(fit_s),
                "history_end_utc": utc(fit_e),
                "test_start_utc": utc(val_s),
                "test_end_utc": utc(val_e),
                "gap_bins": gap_bins,
                "cap_per_meter_per_duration": 30,
                "seed": 42,
                "context_each_side_bins": 4,
            }
            cases, _, _, _ = select_cases(values, meters, ref_cfg)
            for m in meters:
                for g in gap_bins:
                    expected_ids = [c["case_id"] for c in cases if c["meter_id"] == m and c["n_bins"] == g]
                    self.assertEqual(col1[("val", m)][g], expected_ids)

            t24_72 = build_24_72_table(by_m1, meters)
            self.assertEqual(len(t24_72), len(meters))
            self.assertEqual(len(t24_72[0]), len(COVERAGE_24_72_COLUMNS))

            # Reject corrupt panel rows: duplicate bin_us, off-grid bin_us, meter_id mismatch, invalid flag, NaN power
            bad_rows_cases = [
                [(val_s, False, "missing_minute", None)] * 2,
                [(val_s + 60_000_000, True, "valid", 1.0)],
                [(val_s, True, "missing_minute", 1.0)],
                [(val_s, True, "valid", math.nan)],
                [(val_s, False, "missing_minute", 5.0)],
            ]
            for bad_rows in bad_rows_cases:
                _write_panel(p_orig / "M_INV.parquet", "M_INV", bad_rows)
                with self.assertRaises(ValueError):
                    compute_coverage(p_orig, meters, bounds, gap_bins, cap=30, seed=42)
            # Wrong meter_id inside M_INV.parquet
            _write_panel(p_orig / "M_INV.parquet", "WRONG", [(val_s, True, "valid", 1.0)])
            with self.assertRaises(ValueError):
                compute_coverage(p_orig, meters, bounds, gap_bins, cap=30, seed=42)

    def test_synthetic_end_to_end_and_tamper_detection(self):
        cfg = read_json(CONFIG_V3)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "runs"
            base.mkdir()
            inv, full, lock, qmap, qdel, baseline = _build_synthetic_upstream(base, cfg)
            args = SimpleNamespace(
                config=CONFIG_V3,
                inventory=inv,
                full=full,
                lock=lock,
                map=qmap,
                delivery=qdel,
            )

            # 1. Positive end-to-end synthetic run_t17
            t17_ok = base / "t17_ok"
            with Run(t17_ok, "T17") as r:
                run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            manifest_ok = read_json(t17_ok / "run_manifest.json")
            self.assertEqual(manifest_ok["status"], "OK")
            checks_ok = read_json(t17_ok / "checks.json")
            self.assertTrue(all(c["status"] == "PASS" for c in checks_ok))
            self.assertTrue((t17_ok / "coverage_24_72_by_meter.csv").is_file())
            self.assertTrue((t17_ok / "split_comparison.csv").is_file())
            with (t17_ok / "coverage_summary.csv").open(newline="", encoding="utf-8") as stream:
                sum_rows = {(r["split"], int(r["n_bins"])): r for r in csv.DictReader(stream)}
            self.assertEqual(int(sum_rows[("test", 1)]["total_selected_cap30"]), 10)
            self.assertEqual(int(sum_rows[("test", 4)]["total_selected_cap30"]), 2)

            # 2. Config with <7d buffer must FAIL and log FAIL in checks.json (not false PASS)
            bad_cfg_path = Path(tmp) / "bad_v3.json"
            bad_cfg = copy.deepcopy(cfg)
            bad_cfg["splits"]["buffer_days"] = 0
            bad_cfg["splits"]["val"]["start_utc"] = bad_cfg["splits"]["fit"]["end_utc"]
            write_json(bad_cfg_path, bad_cfg)
            t17_bad_cfg = base / "t17_bad_cfg"
            bad_args = SimpleNamespace(**{**vars(args), "config": bad_cfg_path})
            with self.assertRaises(ValueError):
                with Run(t17_bad_cfg, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), bad_args, expected_baseline=baseline)
            checks_bad_cfg = read_json(t17_bad_cfg / "checks.json")
            self.assertEqual(checks_bad_cfg[-1]["status"], "FAIL")
            self.assertEqual(checks_bad_cfg[-1]["name"], "v3 config valid")

            # 3. Tamper Q03 parquet table after manifest registration
            ep_path = qmap / "level_2/tables/episodes.parquet"
            saved_ep = ep_path.read_bytes()
            ep_path.write_bytes(saved_ep + b"x")
            t17_q03_fail = base / "t17_q03_fail"
            with self.assertRaises(ValueError):
                with Run(t17_q03_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            self.assertEqual(read_json(t17_q03_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_q03_fail / "checks.json")[-1]["name"], "registered upstream runs verified")
            ep_path.write_bytes(saved_ep)

            # 4. Tamper Q05 bundle parquet table after manifest registration
            bt_path = qdel / "bundle/tables/episodes.parquet"
            saved_bt = bt_path.read_bytes()
            bt_path.write_bytes(saved_bt + b"x")
            t17_q05_fail = base / "t17_q05_fail"
            with self.assertRaises(ValueError):
                with Run(t17_q05_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            self.assertEqual(read_json(t17_q05_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_q05_fail / "checks.json")[-1]["name"], "registered upstream runs verified")
            bt_path.write_bytes(saved_bt)

            # 5. Canonical baseline check rejects non-71 Q03/T14 synthetic fixture at upstream verification
            t17_base_fail = base / "t17_base_fail"
            with self.assertRaises(ValueError):
                with Run(t17_base_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args)  # expects level_71
            self.assertEqual(read_json(t17_base_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_base_fail / "checks.json")[-1]["name"], "registered upstream runs verified")

            # 6. Tamper T14 cases.csv + T14 manifest only -> caught by Q01 upstream T14 manifest/panel/coverage match T14
            from honda.run import sha256

            cases_path = full / "cases.csv"
            saved_cases_bytes = cases_path.read_bytes()
            lines = saved_cases_bytes.decode("utf-8").splitlines()
            first_cols = lines[1].split(",")
            first_cols[0] = "0" * 64
            lines[1] = ",".join(first_cols)
            cases_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            t14_man = read_json(full / "run_manifest.json")
            saved_man = copy.deepcopy(t14_man)
            t14_man["artifacts_sha256"]["cases.csv"] = sha256(cases_path)
            write_json(full / "run_manifest.json", t14_man)
            t17_q01_t14_fail = base / "t17_q01_t14_fail"
            with self.assertRaises(ValueError):
                with Run(t17_q01_t14_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            self.assertEqual(read_json(t17_q01_t14_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_q01_t14_fail / "checks.json")[-1]["name"], "Q01 upstream T14 manifest/panel/coverage match T14")

            # Propagate updated T14 manifest hash into Q01/Q03/Q05 -> caught by T14 cases.csv consistency check
            saved_up = {}
            new_t14_sha = sha256(full / "run_manifest.json")
            for d in (lock, qmap, qdel):
                m_path = d / "run_manifest.json"
                orig = read_json(m_path)
                saved_up[d] = copy.deepcopy(orig)
                for rec in orig["inputs"].values():
                    if "coverage.csv" in rec["artifacts_sha256"]:
                        rec["manifest_sha256"] = new_t14_sha
                write_json(m_path, orig)
            t17_cases_fail = base / "t17_cases_fail"
            with self.assertRaises(ValueError):
                with Run(t17_cases_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            self.assertEqual(read_json(t17_cases_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_cases_fail / "checks.json")[-1]["name"], "T14 cases.csv timestamps and case_ids consistent")
            cases_path.write_bytes(saved_cases_bytes)

            # 7. Bad T14 coverage count (with consistent manifest chain) -> caught by T14 coverage total grid cells
            cov_path = full / "coverage.csv"
            cov_lines = cov_path.read_text(encoding="utf-8").splitlines()
            cov_lines[1] = cov_lines[1].rsplit(",", 2)[0] + ",99,0"
            cov_path.write_text("\n".join(cov_lines) + "\n", encoding="utf-8")
            t14_man2 = copy.deepcopy(saved_man)
            t14_man2["artifacts_sha256"]["coverage.csv"] = sha256(cov_path)
            write_json(full / "run_manifest.json", t14_man2)
            new_t14_sha2 = sha256(full / "run_manifest.json")
            new_cov_sha = t14_man2["artifacts_sha256"]["coverage.csv"]
            for d in (lock, qmap, qdel):
                orig = copy.deepcopy(saved_up[d])
                for rec in orig["inputs"].values():
                    if "coverage.csv" in rec["artifacts_sha256"]:
                        rec["manifest_sha256"] = new_t14_sha2
                        rec["artifacts_sha256"]["coverage.csv"] = new_cov_sha
                write_json(d / "run_manifest.json", orig)
            t17_cov_fail = base / "t17_cov_fail"
            with self.assertRaises(ValueError):
                with Run(t17_cov_fail, "T17") as r:
                    run_t17(r, Checks(r.path / "checks.json"), args, expected_baseline=baseline)
            self.assertEqual(read_json(t17_cov_fail / "checks.json")[-1]["status"], "FAIL")
            self.assertEqual(read_json(t17_cov_fail / "checks.json")[-1]["name"], "T14 coverage total grid cells")

    def test_phase3_cli_help(self):
        import os
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env["PYTHONPATH"] = str(root / "src")
        proc = subprocess.run(
            [sys.executable, "-m", "honda.phase3", "--help"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("T17", proc.stdout)
