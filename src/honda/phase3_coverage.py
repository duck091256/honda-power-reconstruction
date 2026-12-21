"""T17 input verification, configuration validation, and multi-split coverage audit."""
import csv
import heapq
import importlib.util
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
from collections import Counter
from hashlib import sha256 as hash_sha256
from importlib.metadata import version
from pathlib import Path
from shutil import copyfile, disk_usage

import psutil
import pyarrow.parquet as pq

from .quality_audit import signature
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows, micros, utc

DAY_US = 86_400_000_000
ROOT = Path(__file__).resolve().parents[2]
CANONICAL_T14_BASELINE = (71, 11_906_542, 4_717_365)

COVERAGE_BY_METER_COLUMNS = (
    "split",
    "meter_id",
    "n_bins",
    "duration_hours",
    "panel_bins",
    "valid_bins",
    "longest_valid_streak_bins",
    "eligible_starts",
    "max_disjoint_possible",
    "selected_cap30",
    "cap",
    "below_cap",
    "dominant_invalid_reason",
    "status_or_reason",
    "split_slots",
    "out_of_scope_bins",
)

COVERAGE_SUMMARY_COLUMNS = (
    "split",
    "n_bins",
    "duration_hours",
    "meters_in_scope",
    "meters_with_valid",
    "meters_with_eligible",
    "meters_at_cap",
    "total_eligible_starts",
    "total_max_disjoint",
    "total_selected_cap30",
)

COVERAGE_24_72_COLUMNS = (
    "meter_id",
    "fit_valid_bins",
    "fit_24h_elig",
    "fit_24h_sel",
    "fit_72h_elig",
    "fit_72h_sel",
    "val_valid_bins",
    "val_24h_elig",
    "val_24h_sel",
    "val_24h_reason",
    "val_72h_elig",
    "val_72h_sel",
    "val_72h_reason",
    "test_valid_bins",
    "test_24h_elig",
    "test_24h_sel",
    "test_24h_reason",
    "test_72h_elig",
    "test_72h_sel",
    "test_72h_reason",
)


def _is_pos_int(value):
    return type(value) is int and value > 0


def _is_pos_num(value):
    return isinstance(value, (int, float)) and type(value) is not bool and math.isfinite(value) and value > 0


def split_bounds(cfg, min_buffer_days=7):
    splits = cfg["splits"]
    buffer_days = splits["buffer_days"]
    if type(buffer_days) is not int or buffer_days < min_buffer_days:
        raise ValueError(f"splits.buffer_days must be an integer >= {min_buffer_days}")
    buffer_us = buffer_days * DAY_US
    parsed = {}
    for name in ("fit", "val", "test"):
        entry = splits[name]
        start_us = micros(entry["start_utc"])
        end_us = micros(entry["end_utc"])
        if not start_us < end_us or start_us % BIN or end_us % BIN:
            raise ValueError(f"Split {name} must be non-empty and 15-minute UTC aligned")
        parsed[name] = (start_us, end_us)
    if parsed["fit"][1] + buffer_us > parsed["val"][0]:
        raise ValueError("Insufficient buffer between fit and val splits")
    if parsed["val"][1] + buffer_us > parsed["test"][0]:
        raise ValueError("Insufficient buffer between val and test splits")
    return parsed


def validate_v3_config(cfg):
    bounds = split_bounds(cfg, min_buffer_days=7)
    if cfg.get("gap_bins") != [1, 4, 24, 96, 288]:
        raise ValueError("Expected gap_bins [1, 4, 24, 96, 288] for Phase 3")
    if cfg.get("cap_per_meter_per_duration") != 30 or type(cfg.get("cap_per_meter_per_duration")) is not int:
        raise ValueError("cap_per_meter_per_duration must be integer 30")
    if type(cfg.get("seed")) is not int:
        raise ValueError("seed must be an integer")
    if not _is_pos_int(cfg.get("context_each_side_bins")):
        raise ValueError("context_each_side_bins must be a positive integer")
    if cfg.get("methods") != ["Linear", "Seasonal", "Blend", "ExtraTrees"]:
        raise ValueError("Expected methods ['Linear', 'Seasonal', 'Blend', 'ExtraTrees']")
    if cfg.get("seasonal_fallback") != ["weekday_slot", "slot", "meter"]:
        raise ValueError("Unexpected seasonal_fallback order")

    support = cfg.get("support_graph", {})
    if support.get("residual_baseline") != "fit_weekday_quarter_median":
        raise ValueError("Unexpected support_graph.residual_baseline")
    if not _is_pos_int(support.get("min_common_fit_bins")) or not _is_pos_int(support.get("max_donors")):
        raise ValueError("Invalid support_graph configuration")
    if support.get("mask_levels") != [0.0, 0.5, 1.0]:
        raise ValueError("Expected mask_levels [0.0, 0.5, 1.0]")
    if not support.get("ranking") or not support.get("mask_rule"):
        raise ValueError("support_graph.ranking and support_graph.mask_rule are required")

    blend = cfg.get("blend", {})
    alphas = blend.get("alpha_grid")
    if (
        not isinstance(alphas, list)
        or not alphas
        or any(not isinstance(a, (int, float)) or type(a) is bool or not 0.0 <= a <= 1.0 for a in alphas)
        or 0.0 not in alphas
        or 1.0 not in alphas
    ):
        raise ValueError("blend.alpha_grid must be a non-empty list in [0, 1] containing 0.0 and 1.0")
    if blend.get("selection_mask_level") != 0.0 or blend.get("tie_break") != "largest_alpha":
        raise ValueError("Invalid blend selection_mask_level or tie_break")
    if blend.get("selection_metric") != "equal_meter_mean_nmae":
        raise ValueError("Invalid blend.selection_metric")

    et = cfg.get("extratrees", {})
    grid = et.get("param_grid")
    if not isinstance(grid, list) or not grid:
        raise ValueError("Expected non-empty extratrees.param_grid")
    for item in grid:
        if not isinstance(item, dict) or not _is_pos_int(item.get("n_estimators")) or not _is_pos_int(item.get("min_samples_leaf")):
            raise ValueError("Each extratrees.param_grid entry requires positive integer n_estimators and min_samples_leaf")
    if type(et.get("seed")) is not int:
        raise ValueError("extratrees.seed must be an integer")
    if et.get("training_mask_levels") != [0.0, 0.5, 1.0]:
        raise ValueError("Expected extratrees.training_mask_levels [0.0, 0.5, 1.0]")
    for key in (
        "max_fit_cases_per_meter_per_duration",
        "max_examples_per_case",
        "max_fit_examples_per_meter",
        "min_fit_examples_per_meter",
    ):
        if not _is_pos_int(et.get(key)):
            raise ValueError(f"extratrees.{key} must be a positive integer")
    if et["min_fit_examples_per_meter"] > et["max_fit_examples_per_meter"]:
        raise ValueError("extratrees.min_fit_examples_per_meter cannot exceed max_fit_examples_per_meter")
    pilots = et.get("pilot_meters")
    if not isinstance(pilots, list) or not pilots or any(not isinstance(m, str) or not m for m in pilots):
        raise ValueError("extratrees.pilot_meters must be a non-empty list of meter IDs")

    scale = cfg.get("scale", {})
    if not _is_pos_num(scale.get("floor_w")):
        raise ValueError("Expected positive scale.floor_w")

    tol = cfg.get("tolerance", {})
    if not _is_pos_num(tol.get("relative")) or not _is_pos_num(tol.get("absolute")):
        raise ValueError("Expected positive tolerances")

    budget = cfg.get("budget", {})
    for key in (
        "threads",
        "driver_heap_mib",
        "tree_rss_limit_bytes",
        "scratch_limit_bytes",
        "artifact_cap_mib_per_run",
        "fit_seconds_per_meter_limit",
    ):
        if not _is_pos_int(budget.get(key)):
            raise ValueError(f"budget.{key} must be a positive integer")
    return bounds


def _find_java():
    candidates = []
    if "JAVA_HOME" in os.environ:
        candidates.append(Path(os.environ["JAVA_HOME"]) / "bin/java")
    candidates.extend(sorted(ROOT.glob(".runtime/jdk-*/bin/java")))
    which = shutil.which("java")
    if which:
        candidates.append(Path(which))
    for path in candidates:
        if path.is_file():
            return path
    return None


def machine_info(run_path):
    java_bin = _find_java()
    java_ver = None
    if java_bin is not None:
        try:
            java_ver = subprocess.check_output(
                [str(java_bin), "-version"], stderr=subprocess.STDOUT, text=True
            ).splitlines()
        except OSError:
            java_ver = None
    cpu_model = next(
        (
            line.split(":", 1)[1].strip()
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines()
            if line.startswith("model name")
        ),
        platform.processor(),
    )
    packages = {}
    for pkg in ("pyspark", "duckdb", "pyarrow", "numpy", "pandas", "psutil", "streamlit", "PyYAML"):
        packages[pkg] = version(pkg) if importlib.util.find_spec(
            "yaml" if pkg == "PyYAML" else pkg
        ) is not None else None
    sklearn_spec = importlib.util.find_spec("sklearn")
    packages["scikit-learn"] = version("scikit-learn") if sklearn_spec is not None else None
    vm = psutil.virtual_memory()
    return {
        "host": socket.gethostname(),
        "cpu": cpu_model,
        "logical_cpus": os.cpu_count(),
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "platform": platform.platform(),
        "ram_total_bytes": vm.total,
        "ram_available_bytes": vm.available,
        "free_workspace_disk_bytes": disk_usage(run_path).free,
        "python": sys.version,
        "java_path": str(java_bin) if java_bin else None,
        "java_version": java_ver,
        "packages": packages,
    }


def verify_phase3_inputs(run, checks, args, cfg, expected_baseline=CANONICAL_T14_BASELINE):
    expected_channels, expected_total_bins, expected_valid_bins = expected_baseline
    level_key = str(expected_channels)
    try:
        inventory = completed_input(run, args.inventory, "T11", ["sources.json"])
        full = completed_input(run, args.full, "T14", ["panel", "coverage.csv", "cases.csv", "evaluation_config.json"])
        lock_dir = completed_input(run, args.lock, "Q01", ["lock.json", "quality_config.json", "checks.json"])
        qmap_dir = completed_input(
            run, args.map, "Q03", ["summary.json", "checks.json", f"level_{level_key}/audit.json", f"level_{level_key}/tables"]
        )
        qdelivery_dir = completed_input(
            run,
            args.delivery,
            "Q05",
            ["reproduction.json", "bundle/bundle_manifest.json", "bundle/tables", "checks.json", "report.md"],
        )
    except (ValueError, OSError, KeyError, TypeError) as exc:
        checks.check(
            "registered upstream runs verified",
            "verified",
            str(exc),
            [str(args.inventory), str(args.full), str(args.lock), str(args.map), str(args.delivery)],
        )
    checks.check("registered upstream runs verified", "verified", "verified", "run_manifest.json")

    for name, dir_path in (("Q01", lock_dir), ("Q03", qmap_dir), ("Q05", qdelivery_dir)):
        up_checks = read_json(dir_path / "checks.json")
        all_pass = bool(up_checks) and all(item.get("status") == "PASS" for item in up_checks)
        checks.check(f"{name} upstream checks all PASS", True, all_pass, dir_path / "checks.json")

    catalog = read_json(inventory / "sources.json")["channels"]
    panel_files = {p.stem: p for p in (full / "panel").glob("*.parquet")}
    checks.check("T14 panel matches T11 registered channels", sorted(catalog), sorted(panel_files), full / "panel")
    checks.check("T14 registered channel count", expected_channels, len(panel_files), full / "panel")

    t14_eval = read_json(full / "evaluation_config.json")
    t14_eval_match = {
        "test_start_utc": t14_eval.get("test_start_utc"),
        "test_end_utc": t14_eval.get("test_end_utc"),
        "seed": t14_eval.get("seed"),
        "cap_per_meter_per_duration": t14_eval.get("cap_per_meter_per_duration"),
        "gap_bins": t14_eval.get("gap_bins"),
    }
    v3_test_match = {
        "test_start_utc": cfg["splits"]["test"]["start_utc"],
        "test_end_utc": cfg["splits"]["test"]["end_utc"],
        "seed": cfg["seed"],
        "cap_per_meter_per_duration": cfg["cap_per_meter_per_duration"],
        "gap_bins": [1, 4, 24],
    }
    checks.check(
        "T14 evaluation_config test scope matches v3",
        v3_test_match,
        t14_eval_match,
        full / "evaluation_config.json",
    )

    with (full / "coverage.csv").open(newline="", encoding="utf-8") as stream:
        cov_rows = list(csv.DictReader(stream))
    cov_by_reason = Counter()
    for row in cov_rows:
        cov_by_reason[row["reason"]] += int(row["bins"])
    total_bins = sum(cov_by_reason.values())
    checks.check("T14 coverage total grid cells", expected_total_bins, total_bins, full / "coverage.csv")
    checks.check("T14 coverage valid cells", expected_valid_bins, cov_by_reason["valid"], full / "coverage.csv")

    q01_cfg = read_json(lock_dir / "quality_config.json")
    q01_lock = read_json(lock_dir / "lock.json")
    checks.check("Q01 lock bins_by_reason matches T14 coverage", q01_cfg["bins_by_reason"], dict(cov_by_reason), lock_dir / "quality_config.json")
    level_key = str(expected_channels)
    q01_level = q01_lock["levels"].get(level_key, {})
    checks.check(f"Q01 lock level {level_key} total bins", total_bins, q01_level.get("bins"), lock_dir / "lock.json")

    q03_audit = read_json(qmap_dir / f"level_{level_key}/audit.json")
    q03_computed = signature(qmap_dir / f"level_{level_key}/tables")
    checks.check(f"Q03 level {level_key} tables match Q03 audit signature", q03_audit["signature"], q03_computed, qmap_dir / f"level_{level_key}/tables")
    checks.check("Q03 valid plus invalid equals T14 total bins", total_bins, q03_audit["valid_bins"] + q03_audit["invalid_bins"], qmap_dir / f"level_{level_key}/audit.json")

    q05_repro = read_json(qdelivery_dir / "reproduction.json")
    q05_bundle = read_json(qdelivery_dir / "bundle/bundle_manifest.json")
    q05_bundle_tables = signature(qdelivery_dir / "bundle/tables")
    checks.check("Q05 reproduction original matches Q03 signature", q03_computed, q05_repro["original"], qdelivery_dir / "reproduction.json")
    checks.check("Q05 reproduction replay matches Q03 signature", q03_computed, q05_repro["replay"], qdelivery_dir / "reproduction.json")
    checks.check("Q05 bundle manifest table hashes match Q03 signature", q03_computed, q05_bundle["table_hashes"], qdelivery_dir / "bundle/bundle_manifest.json")
    checks.check("Q05 bundle parquet tables match Q03 signature", q03_computed, q05_bundle_tables, qdelivery_dir / "bundle/tables")

    full_input_rec = run.info["inputs"][str(full)]
    full_panel_cov_hashes = {
        k: v
        for k, v in full_input_rec["artifacts_sha256"].items()
        if k == "coverage.csv" or k.startswith("panel/")
    }
    expected_inputs = {
        "T11": run.info["inputs"][str(inventory)],
        "T14_panel_cov": {
            "manifest_sha256": full_input_rec["manifest_sha256"],
            "artifacts_sha256": full_panel_cov_hashes,
        },
    }
    for name, dir_path in (("Q01", lock_dir), ("Q03", qmap_dir), ("Q05", qdelivery_dir)):
        up_inputs = read_json(dir_path / "run_manifest.json")["inputs"]
        t11_rec = next((r for r in up_inputs.values() if "sources.json" in r["artifacts_sha256"]), None)
        t14_rec = next((r for r in up_inputs.values() if "coverage.csv" in r["artifacts_sha256"]), None)
        checks.check(f"{name} upstream T11 matches T11", expected_inputs["T11"], t11_rec, dir_path / "run_manifest.json")
        t14_panel_match = (
            t14_rec is not None
            and t14_rec["manifest_sha256"] == expected_inputs["T14_panel_cov"]["manifest_sha256"]
            and {
                k: v
                for k, v in t14_rec["artifacts_sha256"].items()
                if k == "coverage.csv" or k.startswith("panel/")
            }
            == expected_inputs["T14_panel_cov"]["artifacts_sha256"]
        )
        checks.check(f"{name} upstream T14 manifest/panel/coverage match T14", True, t14_panel_match, dir_path / "run_manifest.json")

    return inventory, full, lock_dir, qmap_dir, qdelivery_dir, sorted(catalog), q03_audit


def load_meter_panel_stats(panel_dir, meters, start_us, end_us):
    valid_sets = {}
    split_reasons = {}
    for meter in meters:
        table = pq.read_table(
            panel_dir / f"{meter}.parquet",
            columns=["meter_id", "bin_us", "valid_ref", "reason", "power_w"],
            filters=[("bin_us", ">=", start_us), ("bin_us", "<", end_us)],
        )
        meter_ids = table["meter_id"].to_pylist()
        bins = table["bin_us"].to_pylist()
        valids = table["valid_ref"].to_pylist()
        reasons = table["reason"].to_pylist()
        powers = table["power_w"].to_pylist()
        seen = set()
        valid_bins = set()
        reason_pairs = []
        for row_meter, bin_us, valid, reason, power in zip(meter_ids, bins, valids, reasons, powers):
            if row_meter != meter:
                raise ValueError(f"Mismatched meter_id {row_meter!r} inside panel for {meter}")
            if type(bin_us) is not int or bin_us % BIN != 0:
                raise ValueError(f"Unaligned or invalid bin_us {bin_us!r} in panel for {meter}")
            if bin_us in seen:
                raise ValueError(f"Duplicate bin_us keys in panel for {meter}")
            seen.add(bin_us)
            if type(valid) is not bool or not isinstance(reason, str) or valid != (reason == "valid"):
                raise ValueError(f"Inconsistent valid_ref/reason at {bin_us} for {meter}")
            if valid:
                if power is None or not math.isfinite(power):
                    raise ValueError(f"Non-finite or missing power_w for valid bin {bin_us} in {meter}")
                valid_bins.add(bin_us)
            elif power is not None:
                raise ValueError(f"Non-null power_w on invalid bin {bin_us} in {meter}")
            reason_pairs.append((bin_us, reason))
        valid_sets[meter] = valid_bins
        split_reasons[meter] = reason_pairs
    return valid_sets, split_reasons


def analyze_split_meter(
    meter,
    valid_set,
    reason_pairs,
    start_us,
    end_us,
    gap_bins,
    cap,
    seed,
    utc_cache,
    collect_ids=False,
    cid_cache=None,
    selection_details=None,
):
    n_slots = (end_us - start_us) // BIN
    panel_bins = 0
    invalid_counts = Counter()
    for bin_us, reason in reason_pairs:
        if start_us <= bin_us < end_us:
            panel_bins += 1
            if reason != "valid":
                invalid_counts[reason] += 1
    out_of_scope_bins = n_slots - panel_bins

    arr = [(start_us + i * BIN) in valid_set for i in range(n_slots)]
    valid_bins = sum(arr)
    run_len = [0] * n_slots
    cur = 0
    longest_streak = 0
    for i in range(n_slots - 1, -1, -1):
        cur = cur + 1 if arr[i] else 0
        run_len[i] = cur
        if cur > longest_streak:
            longest_streak = cur

    if panel_bins == 0:
        dominant_reason = "out_of_scope"
    elif invalid_counts:
        dominant_reason = min(invalid_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    elif out_of_scope_bins > 0:
        dominant_reason = "partial_out_of_scope"
    else:
        dominant_reason = "none"

    rows = []
    selected_ids = {}
    for n_bins in gap_bins:
        elig_indices = [i for i in range(1, n_slots - n_bins) if run_len[i - 1] >= n_bins + 2]
        max_disjoint = 0
        idx = 1
        limit = n_slots - n_bins
        while idx < limit:
            if run_len[idx - 1] >= n_bins + 2:
                max_disjoint += 1
                idx += n_bins
            else:
                idx += 1

        sel_count = 0
        chosen_ids = []
        selected_windows = []
        examined = 0
        if elig_indices:
            heap = []
            for i in elig_indices:
                st = start_us + i * BIN
                ckey = (meter, n_bins, st)
                cid = cid_cache.get(ckey) if cid_cache is not None else None
                if cid is None:
                    stamp = utc_cache.get(st)
                    if stamp is None:
                        stamp = utc(st)
                        utc_cache[st] = stamp
                    cid = hash_sha256(f"{seed}|{meter}|{stamp}|{n_bins}".encode()).hexdigest()
                    if cid_cache is not None:
                        cid_cache[ckey] = cid
                heap.append((cid, i))
            heapq.heapify(heap)
            used = bytearray(n_slots)
            while heap and sel_count < cap:
                cid, i = heapq.heappop(heap)
                examined += 1
                if not any(used[i : i + n_bins]):
                    used[i : i + n_bins] = b"\x01" * n_bins
                    sel_count += 1
                    if selection_details is not None:
                        selected_windows.append((cid, start_us + i * BIN))
                    if collect_ids:
                        chosen_ids.append(cid)

        if selection_details is not None:
            selection_details[n_bins] = (selected_windows, examined - sel_count, len(elig_indices) - examined)

        if sel_count >= cap:
            status = "at_cap"
        elif panel_bins == 0:
            status = "out_of_scope_in_split"
        elif valid_bins == 0:
            status = "no_valid_reference_in_split"
        elif not elig_indices:
            status = "max_streak_shorter_than_gap_plus_edges"
        else:
            status = "insufficient_disjoint_windows_below_cap"

        rows.append(
            (
                meter,
                n_bins,
                n_bins * 0.25,
                panel_bins,
                valid_bins,
                longest_streak,
                len(elig_indices),
                max_disjoint,
                sel_count,
                cap,
                cap - sel_count,
                dominant_reason,
                status,
                n_slots,
                out_of_scope_bins,
            )
        )
        if collect_ids:
            selected_ids[n_bins] = chosen_ids
    return rows, selected_ids


def compute_coverage(
    panel_dir,
    meters,
    bounds,
    gap_bins,
    cap,
    seed,
    collect_splits=(),
    panel_stats=None,
    utc_cache=None,
    cid_cache=None,
):
    if panel_stats is None:
        min_start = min(s for s, _ in bounds.values())
        max_end = max(e for _, e in bounds.values())
        valid_sets, split_reasons = load_meter_panel_stats(panel_dir, meters, min_start, max_end)
    else:
        valid_sets, split_reasons = panel_stats
    if utc_cache is None:
        utc_cache = {}
    if cid_cache is None:
        cid_cache = {}
    by_meter_rows = []
    summary_rows = []
    collected = {}

    for split_name in ("fit", "val", "test"):
        start_us, end_us = bounds[split_name]
        collect_ids = split_name in collect_splits
        group_acc = {
            g: dict(
                meters_in_scope=0,
                meters_with_valid=0,
                meters_with_eligible=0,
                meters_at_cap=0,
                total_eligible_starts=0,
                total_max_disjoint=0,
                total_selected_cap30=0,
            )
            for g in gap_bins
        }
        for meter in meters:
            rows, chosen = analyze_split_meter(
                meter,
                valid_sets[meter],
                split_reasons[meter],
                start_us,
                end_us,
                gap_bins,
                cap,
                seed,
                utc_cache,
                collect_ids=collect_ids,
                cid_cache=cid_cache,
            )
            if collect_ids:
                collected[(split_name, meter)] = chosen
            for row in rows:
                by_meter_rows.append((split_name, *row))
                (_, n_bins, _, p_bins, v_bins, _, elig, max_d, sel, _, _, _, _, _, _) = row
                acc = group_acc[n_bins]
                if p_bins > 0:
                    acc["meters_in_scope"] += 1
                if v_bins > 0:
                    acc["meters_with_valid"] += 1
                if elig > 0:
                    acc["meters_with_eligible"] += 1
                if sel >= cap:
                    acc["meters_at_cap"] += 1
                acc["total_eligible_starts"] += elig
                acc["total_max_disjoint"] += max_d
                acc["total_selected_cap30"] += sel

        for g in gap_bins:
            acc = group_acc[g]
            summary_rows.append(
                (
                    split_name,
                    g,
                    g * 0.25,
                    acc["meters_in_scope"],
                    acc["meters_with_valid"],
                    acc["meters_with_eligible"],
                    acc["meters_at_cap"],
                    acc["total_eligible_starts"],
                    acc["total_max_disjoint"],
                    acc["total_selected_cap30"],
                )
            )
    return by_meter_rows, summary_rows, collected


def build_24_72_table(by_meter_rows, meters):
    index = {(split, meter, n_bins): row for row in by_meter_rows for split, meter, n_bins in [row[:3]]}
    rows = []
    for meter in meters:
        f24 = index[("fit", meter, 96)]
        f72 = index[("fit", meter, 288)]
        v24 = index[("val", meter, 96)]
        v72 = index[("val", meter, 288)]
        t24 = index[("test", meter, 96)]
        t72 = index[("test", meter, 288)]
        rows.append(
            (
                meter,
                f24[5],
                f24[7],
                f24[9],
                f72[7],
                f72[9],
                v24[5],
                v24[7],
                v24[9],
                v24[13],
                v72[7],
                v72[9],
                v72[13],
                t24[5],
                t24[7],
                t24[9],
                t24[13],
                t72[7],
                t72[9],
                t72[13],
            )
        )
    return rows


def _ids_digest(ids_by_meter):
    canonical = [[m, ids_by_meter[m]] for m in sorted(ids_by_meter)]
    payload = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return {
        "meters": len(ids_by_meter),
        "cases": sum(len(v) for v in ids_by_meter.values()),
        "sha256": hash_sha256(payload).hexdigest(),
    }


def run_t17(run, checks, args, expected_baseline=CANONICAL_T14_BASELINE):
    config_path = args.config
    cfg = read_json(config_path)
    snapshot = Path(copyfile(config_path, run.path / "evaluation_config_v3.json"))
    cfg_sha = sha256(snapshot)
    run.info["config_sha256"] = cfg_sha
    checks.check("v3 config snapshot saved", cfg_sha, sha256(config_path), snapshot)

    try:
        bounds = validate_v3_config(cfg)
    except (ValueError, KeyError, TypeError) as exc:
        checks.check("v3 config valid", "valid", str(exc), snapshot)
    checks.check("v3 config valid", "valid", "valid", snapshot)
    has_7d_buffers = (
        cfg["splits"]["buffer_days"] >= 7
        and bounds["val"][0] - bounds["fit"][1] >= 7 * DAY_US
        and bounds["test"][0] - bounds["val"][1] >= 7 * DAY_US
    )
    checks.check(
        "v3 splits disjoint, aligned, with >=7d buffers",
        True,
        has_7d_buffers,
        {k: [utc(v[0]), utc(v[1])] for k, v in bounds.items()},
    )

    _, full, _, _, _, meters, _ = verify_phase3_inputs(run, checks, args, cfg, expected_baseline=expected_baseline)

    env = machine_info(run.path)
    write_json(run.path / "environment.json", env)
    budget = cfg["budget"]
    checks.check(
        "machine capacity meets tree RSS and scratch budget",
        [True, True],
        [
            env["ram_available_bytes"] >= budget["tree_rss_limit_bytes"],
            env["free_workspace_disk_bytes"] >= budget["scratch_limit_bytes"],
        ],
        run.path / "environment.json",
    )
    checks.check(
        "Java and Spark runtime available",
        True,
        env["java_path"] is not None and env["packages"]["pyspark"] is not None,
        run.path / "environment.json",
    )

    alt_bounds = {
        "fit": (micros("2020-04-01T00:00:00Z"), micros("2023-03-25T00:00:00Z")),
        "val": (micros("2023-04-01T00:00:00Z"), micros("2023-09-24T00:00:00Z")),
        "test": bounds["test"],
    }
    min_start = min(s for b in (bounds, alt_bounds) for s, _ in b.values())
    max_end = max(e for b in (bounds, alt_bounds) for _, e in b.values())
    panel_stats = load_meter_panel_stats(full / "panel", meters, min_start, max_end)

    gap_bins = cfg["gap_bins"]
    cap = cfg["cap_per_meter_per_duration"]
    seed = cfg["seed"]
    utc_cache = {}
    cid_cache = {}
    by_meter_rows, summary_rows, collected = compute_coverage(
        full / "panel",
        meters,
        bounds,
        gap_bins,
        cap,
        seed,
        collect_splits=("test",),
        panel_stats=panel_stats,
        utc_cache=utc_cache,
        cid_cache=cid_cache,
    )

    csv_rows(run.path / "coverage_by_meter.csv", COVERAGE_BY_METER_COLUMNS, by_meter_rows)
    csv_rows(run.path / "coverage_summary.csv", COVERAGE_SUMMARY_COLUMNS, summary_rows)
    summary_dicts = [dict(zip(COVERAGE_SUMMARY_COLUMNS, r)) for r in summary_rows]
    write_json(run.path / "coverage_summary.json", summary_dicts)
    csv_rows(
        run.path / "coverage_24_72_by_meter.csv",
        COVERAGE_24_72_COLUMNS,
        build_24_72_table(by_meter_rows, meters),
    )

    t14_cases = {}
    unexpected_t14_gaps = set()
    invalid_t14_rows = []
    with (full / "cases.csv").open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            nb = int(row["n_bins"])
            if nb not in (1, 4, 24):
                unexpected_t14_gaps.add(nb)
            start_us = int(row["start_us"])
            expected_cid = hash_sha256(f"{seed}|{row['meter_id']}|{row['start_utc']}|{nb}".encode()).hexdigest()
            if utc(start_us) != row["start_utc"] or expected_cid != row["case_id"]:
                invalid_t14_rows.append(row["case_id"])
            t14_cases.setdefault((row["meter_id"], nb), []).append(row["case_id"])
    checks.check("T14 cases.csv only contains expected [1, 4, 24] durations", [], sorted(unexpected_t14_gaps), full / "cases.csv")
    checks.check("T14 cases.csv timestamps and case_ids consistent", [], invalid_t14_rows, full / "cases.csv")
    for n_bins in (1, 4, 24):
        v3_ids = {m: collected[("test", m)][n_bins] for m in meters if collected[("test", m)][n_bins]}
        t14_ids = {m: t14_cases[(m, n_bins)] for m in meters if (m, n_bins) in t14_cases}
        if v3_ids != t14_ids:
            diff_m = next(
                (m for m in sorted(set(v3_ids) | set(t14_ids)) if v3_ids.get(m) != t14_ids.get(m)),
                None,
            )
            write_json(
                run.path / "first_mismatch.json",
                {
                    "n_bins": n_bins,
                    "meter_id": diff_m,
                    "expected": t14_ids.get(diff_m),
                    "actual": v3_ids.get(diff_m),
                },
            )
        checks.check(
            f"test gap={n_bins} case_ids match T14 exactly",
            _ids_digest(t14_ids),
            _ids_digest(v3_ids),
            full / "cases.csv",
        )

    _, alt_summary_rows, _ = compute_coverage(
        full / "panel",
        meters,
        alt_bounds,
        gap_bins,
        cap,
        seed,
        panel_stats=panel_stats,
        utc_cache=utc_cache,
        cid_cache=cid_cache,
    )
    comp_rows = [
        ("v3_spec_q3_val", *r) for r in summary_rows
    ] + [
        ("alt_q2_q3_val", *r) for r in alt_summary_rows
    ]
    comp_cols = ("scheme", *COVERAGE_SUMMARY_COLUMNS)
    csv_rows(run.path / "split_comparison.csv", comp_cols, comp_rows)
    write_json(run.path / "split_comparison.json", [dict(zip(comp_cols, r)) for r in comp_rows])

    write_json(
        run.path / "t17_summary.json",
        {
            "config_sha256": cfg_sha,
            "channels": len(meters),
            "scikit_learn_installed": env["packages"]["scikit-learn"] is not None,
            "summary": summary_dicts,
            "alt_val_q2_q3_summary": [dict(zip(COVERAGE_SUMMARY_COLUMNS, r)) for r in alt_summary_rows],
        },
    )
    run.info.update(
        channels=len(meters),
        scikit_learn_installed=env["packages"]["scikit-learn"] is not None,
        coverage_groups=len(by_meter_rows),
    )
