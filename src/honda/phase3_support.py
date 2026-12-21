"""Build fit-only residual support graphs and apply donor-loss scenarios to locked cases."""
from collections import Counter, defaultdict
from importlib.metadata import version
from itertools import combinations
from math import ceil
from shutil import copyfile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.stats import rankdata

from .phase3_cases import read_rows, write_batch
from .phase3_coverage import validate_v3_config
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows

SCALE_COLUMNS = ("meter_id", "valid_fit_bins", "scale_w", "scale_status", "eligible_donors",
                 "ranked_donors", "graph_status")
GRAPH_COLUMNS = ("meter_id", "rank", "donor_id", "spearman_rho", "common_fit_bins")
MASK_SCHEMA = pa.schema([
    ("case_id", pa.string()), ("split", pa.string()), ("meter_id", pa.string()), ("n_bins", pa.int32()),
    ("level_pct", pa.int8()), ("k", pa.int16()), ("available_donors", pa.list_(pa.string())),
    ("masked_donors", pa.list_(pa.string())), ("observed_cells", pa.int32()),
    ("removed_cells", pa.int32()), ("fraction_removed", pa.float64()), ("canonical_level_pct", pa.int8()),
    ("support_status", pa.string()),
])
BIN_SCHEMA = pa.schema([
    ("case_id", pa.string()), ("bin_us", pa.int64()), ("observed_ranks", pa.list_(pa.int16())),
    ("removed_at_0", pa.int16()), ("removed_at_50", pa.int16()), ("removed_at_100", pa.int16()),
])
PAIR_COLUMNS = ("split", "n_bins", "from_pct", "to_pct", "cases", "meters", "k_zero",
                "changed_cases", "changed_meters", "identical_cases")


def valid_panel(path, bounds, columns):
    start, end = bounds
    return pq.read_table(path, columns=columns, use_threads=False,
                         filters=[("bin_us", ">=", start), ("bin_us", "<", end), ("valid_ref", "=", True)])


def fit_residuals(path, bounds, floor_w):
    start, end = bounds
    table = valid_panel(path, bounds, ["bin_us", "power_w"])
    residuals = np.full((end - start) // BIN, np.nan)
    if not len(table):
        return residuals, 0, None
    slots = table["bin_us"].to_numpy() // BIN
    power = table["power_w"].to_numpy()
    # Epoch day zero was a Thursday. Group by weekday (Monday=0) and UTC quarter-hour.
    weekday_slot = ((slots // 96 + 3) % 7) * 96 + slots % 96
    order = np.lexsort((slots, weekday_slot))
    cuts = np.flatnonzero(np.diff(weekday_slot[order])) + 1
    for group in np.split(order, cuts):
        residuals[slots[group] - start // BIN] = power[group] - np.median(power[group])
    return residuals, len(power), max(floor_w, float(np.mean(np.abs(power[order]))))


def build_graph(panel, meters, bounds, cfg):
    residuals, stats = {}, {}
    candidates = defaultdict(list)
    min_common = cfg["support_graph"]["min_common_fit_bins"]
    max_donors = cfg["support_graph"]["max_donors"]
    with_common = Counter()
    for meter in meters:
        values, count, scale = fit_residuals(panel / f"{meter}.parquet", bounds, cfg["scale"]["floor_w"])
        if count >= min_common:
            residuals[meter] = values
        stats[meter] = count, scale
    for a, b in combinations(residuals, 2):
        x, y = residuals[a], residuals[b]
        common = np.isfinite(x) & np.isfinite(y)
        count = int(common.sum())
        if count < min_common:
            continue
        with_common.update((a, b))
        u, v = x[common], y[common]
        if np.ptp(u) == 0 or np.ptp(v) == 0:
            continue
        # Ties receive average ranks within this pair's common observations.
        rho = float(np.corrcoef(rankdata(u), rankdata(v))[0, 1])
        if np.isfinite(rho):
            candidates[a].append((b, rho, count))
            candidates[b].append((a, rho, count))

    scales, graph, donors = [], [], {}
    for meter in meters:
        ranked = sorted(candidates[meter], key=lambda row: (-abs(row[1]), row[0]))[:max_donors]
        graph.extend((meter, rank, *row) for rank, row in enumerate(ranked, 1))
        donors[meter] = [row[0] for row in ranked]
        count, scale = stats[meter]
        status = "ranked"
        if not ranked:
            if not count:
                status = "no_valid_fit"
            elif not with_common[meter]:
                status = "insufficient_common_fit"
            else:
                status = "undefined_correlation"
        scales.append((meter, count, scale, "ok" if count else "no_valid_fit",
                       len(candidates[meter]), len(ranked), status))
    return scales, graph, donors


def availability(panel, donors, bounds):
    # Scenarios need observation flags across the three splits. Read timestamps only.
    left, right = bounds["fit"][0], bounds["test"][1]
    flags = {}
    for meter in sorted({m for ranked in donors.values() for m in ranked}):
        table = valid_panel(panel / f"{meter}.parquet", (left, right), ["bin_us"])
        valid = np.zeros((right - left) // BIN, dtype=bool)
        valid[(table["bin_us"].to_numpy() - left) // BIN] = True
        flags[meter] = valid
    return flags


def mask_case(case, ranked, flags, origin, levels, graph_status):
    cid, target, split = case["case_id"], case["meter_id"], case["split"]
    start, n = int(case["start_us"]), int(case["n_bins"])
    offset = (start - origin) // BIN
    observed = np.zeros((len(ranked), n), dtype=bool)
    for i, donor in enumerate(ranked):
        observed[i] = flags[donor][offset:offset+n]
    available = np.flatnonzero(observed.any(axis=1))
    available_ids = [ranked[i] for i in available]
    k = len(available_ids)
    status = "available" if k else ("no_observed_ranked_donor" if ranked else graph_status)
    total = int(observed.sum())
    per_level, rows, canonical = {}, [], {}
    for level in levels:
        pct = round(level * 100)
        take = ceil(k * level)
        losses = observed[available[:take]].sum(axis=0)
        per_level[pct] = losses
        removed = int(losses.sum())
        # Each available donor adds at least one cell, so the prefix length identifies duplicates.
        first_level = canonical.setdefault(take, pct)
        rows.append((cid, split, target, n, pct, k, available_ids, available_ids[:take], total,
                     removed, removed / total if total else None, first_level, status))
    ticks = [(cid, start + j * BIN, (np.flatnonzero(observed[:, j]) + 1).tolist(),
              *(int(per_level[pct][j]) for pct in (0, 50, 100))) for j in range(n)]
    return rows, ticks


def export_masks(out, cases, donors, scales, flags, bounds, cfg):
    by_meter = defaultdict(list)
    for case in cases:
        by_meter[case["meter_id"]].append(case)
    statuses = {r[0]: r[-1] for r in scales}
    pair_counts, all_meters, changed_meters = defaultdict(Counter), defaultdict(set), defaultdict(set)
    total_ticks = 0
    levels = cfg["support_graph"]["mask_levels"]
    pairs = list(combinations((0, 50, 100), 2))
    with pq.ParquetWriter(out / "masks.parquet", MASK_SCHEMA) as mw, \
         pq.ParquetWriter(out / "mask_bins.parquet", BIN_SCHEMA) as bw:
        for target, group in sorted(by_meter.items()):
            masks, bins = [], []
            for case in group:
                split, n, start = case["split"], int(case["n_bins"]), int(case["start_us"])
                left, right = bounds[split]
                if n not in cfg["gap_bins"] or start % BIN or start - BIN < left or start + n * BIN >= right:
                    raise ValueError(f"Invalid T18 window {case['case_id']}")
                rows, ticks = mask_case(case, donors[target], flags, bounds["fit"][0], levels, statuses[target])
                masks.extend(rows)
                bins.extend(ticks)
                removed = {r[4]: r[9] for r in rows}
                for a, b in pairs:
                    key = split, n, a, b
                    counts = pair_counts[key]
                    counts["cases"] += 1
                    counts["k_zero"] += rows[0][5] == 0
                    all_meters[key].add(target)
                    if removed[b] > removed[a]:
                        counts["changed"] += 1
                        changed_meters[key].add(target)
            write_batch(mw, MASK_SCHEMA, masks)
            write_batch(bw, BIN_SCHEMA, bins)
            total_ticks += len(bins)
    pair_rows = []
    for split in bounds:
        for n in cfg["gap_bins"]:
            for a, b in pairs:
                key = split, n, a, b
                counts = pair_counts[key]
                pair_rows.append((*key, counts["cases"], len(all_meters[key]), counts["k_zero"],
                                  counts["changed"], len(changed_meters[key]), counts["cases"] - counts["changed"]))
    csv_rows(out / "pair_counts.csv", PAIR_COLUMNS, pair_rows)
    return total_ticks, sum(row[6] for row in pair_rows if row[2:4] == (0, 100))


def run_t19(run, checks, args):
    cases_dir = completed_input(run, args.cases, "T18",
                                ["cases.csv", "evaluation_config.json", "checks.json", "summary.json"])
    full = completed_input(run, args.full, "T14", ["panel"])
    source = read_json(cases_dir / "run_manifest.json")
    panel_digest = run.info["inputs"][str(full)]["manifest_sha256"]
    checks.check("panel lineage matches T18", True, any(x["manifest_sha256"] == panel_digest
                 for x in source["inputs"].values()), full)
    prior = read_json(cases_dir / "checks.json")
    checks.check("T18 checks passed", True, bool(prior) and all(c["status"] == "PASS" for c in prior), cases_dir)
    snapshot = run.path / "evaluation_config.json"
    copyfile(cases_dir / snapshot.name, snapshot)
    digest = sha256(snapshot)
    checks.check("same config as locked T18", digest, sha256(args.config), snapshot)
    cfg = read_json(snapshot)
    bounds = validate_v3_config(cfg)
    run.info.update(config_sha256=digest, packages={p: version(p) for p in ("numpy", "scipy", "pyarrow")})
    run.save()
    panel = full / "panel"
    meters = sorted(p.stem for p in panel.glob("*.parquet"))
    scales, graph, donors = build_graph(panel, meters, bounds["fit"], cfg)
    csv_rows(run.path / "scales.csv", SCALE_COLUMNS, scales)
    csv_rows(run.path / "support_graph.csv", GRAPH_COLUMNS, graph)
    checks.check("unique non-self donors", True, all(m not in ds and len(set(ds)) == len(ds)
                 for m, ds in donors.items()), "support_graph.csv")
    cases = read_rows(cases_dir / "cases.csv")
    summary = read_json(cases_dir / "summary.json")
    checks.check("unique T18 cases", [summary["cases"]]*2,
                 [len(cases), len({c["case_id"] for c in cases})], cases_dir)
    ticks, k_zero = export_masks(run.path, cases, donors, scales, availability(panel, donors, bounds), bounds, cfg)
    checks.check("all gap bins covered", summary["truth_rows"], ticks, "mask_bins.parquet")
    mask_count = pq.read_metadata(run.path / "masks.parquet").num_rows
    checks.check("three scenarios per case", 3 * len(cases), mask_count, "masks.parquet")
    write_json(run.path / "summary.json", dict(meters=len(meters), meters_with_scale=sum(r[2] is not None for r in scales),
               meters_with_graph=sum(bool(d) for d in donors.values()), directed_edges=len(graph), cases=len(cases),
               k_zero_cases=k_zero, scenarios=mask_count, gap_bins=ticks))
