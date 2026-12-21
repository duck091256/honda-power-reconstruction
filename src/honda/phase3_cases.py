"""T18 retrospective cases, split-local masked target context, and scoring truth."""
import csv
from collections import Counter, defaultdict
from contextlib import ExitStack
from shutil import copyfile

import pyarrow as pa
import pyarrow.parquet as pq

from .cases import CASE_COLUMNS, TRUTH_COLUMNS
from .evaluate import window
from .phase3_coverage import (
    COVERAGE_BY_METER_COLUMNS, analyze_split_meter, load_meter_panel_stats, validate_v3_config,
)
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows, utc

MASK_COLUMNS = ("case_id", "bin_us", "observed_w", "state")
COUNT_COLUMNS = (*COVERAGE_BY_METER_COLUMNS, "outside_split_edges", "invalid_gap_or_edge",
                 "overlap_before_cap", "cap_reached")
MASK_SCHEMA = pa.schema(zip(MASK_COLUMNS, (pa.string(), pa.int64(), pa.float64(), pa.string())))
TRUTH_SCHEMA = pa.schema(zip(TRUTH_COLUMNS, (pa.string(), pa.int64(), pa.float64())))


def read_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def t17_scheme(locked, cfg):
    if cfg == locked:
        return "v3_spec_q3_val"
    expanded = {**locked, "version": "v3.1", "splits": {
        **locked["splits"],
        "fit": {**locked["splits"]["fit"], "end_utc": "2023-03-25T00:00:00Z"},
        "val": {**locked["splits"]["val"], "start_utc": "2023-04-01T00:00:00Z"},
    }}
    if cfg != expanded:
        raise ValueError("T18 config differs from both schemes evaluated at T17")
    return "alt_q2_q3_val"


def meter_cases(panel, meter, bounds, cfg, utc_cache):
    left, right = bounds["fit"][0], bounds["test"][1]
    valid, reasons = load_meter_panel_stats(panel, [meter], left, right)
    table = pq.read_table(panel / f"{meter}.parquet", columns=["bin_us", "power_w"],
                          filters=[("bin_us", ">=", left), ("bin_us", "<", right), ("valid_ref", "=", True)])
    values = defaultdict(lambda: None, {
        (meter, slot): watts for slot, watts in zip(table["bin_us"].to_pylist(), table["power_w"].to_pylist())
    })
    cases, counts, masked, truth = [], [], [], []
    for split, (start, end) in bounds.items():
        selection = {}
        rows, _ = analyze_split_meter(meter, valid[meter], reasons[meter], start, end,
                                      cfg["gap_bins"], cfg["cap_per_meter_per_duration"],
                                      cfg["seed"], utc_cache, selection_details=selection)
        for row in rows:
            n_bins = row[1]
            group = dict(zip(COVERAGE_BY_METER_COLUMNS, (split, *row)))
            windows, overlap, capped = selection[n_bins]
            slots = group["split_slots"]
            interior = max(0, slots - n_bins - 1)
            counts.append((split, *row, slots - interior, interior - group["eligible_starts"], overlap, capped))
            for cid, first in windows:
                case, refs = window(meter, first, n_bins, start, end, values, cid,
                                    cfg["context_each_side_bins"])
                cases.append((cid, meter, utc(first), first, n_bins, split))
                masked.extend((cid, *entry) for entry in case["context"])
                truth.extend(refs)
    return cases, counts, masked, truth


def write_batch(writer, schema, rows):
    if rows:
        columns = [pa.array(values, type=field.type) for field, values in zip(schema, zip(*rows))]
        writer.write_table(pa.Table.from_arrays(columns, schema=schema))


def run_t18(run, checks, args):
    coverage = completed_input(run, args.coverage, "T17", [
        "checks.json", "evaluation_config_v3.json", "split_comparison.csv",
    ])
    previous_checks = read_json(coverage / "checks.json")
    checks.check("T17 checks passed", True,
                 bool(previous_checks) and all(c["status"] == "PASS" for c in previous_checks), coverage)
    full = completed_input(run, args.full, "T14", ["panel", "cases.csv"])
    upstream = read_json(coverage / "run_manifest.json")
    # Compare the manifest digest so relocating an intact run is supported.
    t14_manifest = run.info["inputs"][str(full)]["manifest_sha256"]
    checks.check("T14 is the input verified by T17", True,
                 any(entry["manifest_sha256"] == t14_manifest for entry in upstream["inputs"].values()), full)

    snapshot = run.path / "evaluation_config.json"
    copyfile(args.config, snapshot)
    cfg = read_json(snapshot)
    bounds = validate_v3_config(cfg)
    scheme = t17_scheme(read_json(coverage / "evaluation_config_v3.json"), cfg)
    run.info.update(config_sha256=sha256(snapshot), scheme=scheme, seed=cfg["seed"])
    run.save()

    panel = full / "panel"
    meters = sorted(path.stem for path in panel.glob("*.parquet"))
    cases, counts, utc_cache = [], [], {}
    truth_count = mask_count = 0
    with ExitStack() as stack:
        mask_writer = stack.enter_context(pq.ParquetWriter(run.path / "masked.parquet", MASK_SCHEMA))
        truth_writer = stack.enter_context(pq.ParquetWriter(run.path / "truth.parquet", TRUTH_SCHEMA))
        for meter in meters:
            catalog, audit, masked, truth = meter_cases(panel, meter, bounds, cfg, utc_cache)
            write_batch(mask_writer, MASK_SCHEMA, masked)
            write_batch(truth_writer, TRUTH_SCHEMA, truth)
            cases.extend(catalog)
            counts.extend(audit)
            truth_count += len(truth)
            mask_count += len(masked)
    csv_rows(run.path / "cases.csv", CASE_COLUMNS, cases)
    csv_rows(run.path / "candidate_counts.csv", COUNT_COLUMNS, counts)

    n_by_group = Counter((row[5], row[4]) for row in cases)
    groups = read_rows(coverage / "split_comparison.csv")
    expected = {(row["split"], int(row["n_bins"])): int(row["total_selected_cap30"])
                for row in groups if row["scheme"] == scheme}
    observed = {(split, n): n_by_group[split, n] for split in bounds for n in cfg["gap_bins"]}
    checks.check("counts match T17 by split and length", True, expected == observed, coverage)
    checks.check("candidate reasons account for every start", True,
                 all(row[9] + sum(row[-4:]) == row[14] for row in counts), "candidate_counts.csv")
    checks.check("case ids unique", len(cases), len({row[0] for row in cases}), "cases.csv")
    legacy = sorted((r["case_id"], r["meter_id"], int(r["start_us"]), int(r["n_bins"]))
                    for r in read_rows(full / "cases.csv"))
    matched = sorted((cid, meter, first, n)
                     for cid, meter, _, first, n, split in cases if split == "test" and n in (1, 4, 24))
    checks.check("test case keys match T14", True, legacy == matched, full / "cases.csv")
    checks.check("one truth value per hidden bin", sum(row[4] for row in cases), truth_count, "truth.parquet")
    summary = dict(scheme=scheme, meters=len(meters), cases=len(cases), truth_rows=truth_count,
                   masked_context_rows=mask_count, matched_t14_cases=len(matched),
                   by_split={s: {str(n): observed[s, n] for n in cfg["gap_bins"]} for s in bounds})
    write_json(run.path / "summary.json", summary)
    run.info.update(case_count=len(cases), truth_rows=truth_count, context_rows=mask_count)
