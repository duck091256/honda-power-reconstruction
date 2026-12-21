"""Fit-only seasonal profiles and case-local prediction inputs for phase 3."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

import numpy as np
import pyarrow.parquet as pq

from .source import BIN


def calendar_slots(ticks):
    slots = ticks // BIN
    return (slots // 96 + 3) % 7, slots % 96


def fit_profile(ticks, power):
    weekday, quarter = calendar_slots(ticks)
    def medians(keys):
        order = np.argsort(keys, kind="stable")
        groups = np.split(order, np.flatnonzero(np.diff(keys[order])) + 1)
        return {str(int(keys[g[0]])): float(np.median(power[g])) for g in groups if len(g)}
    return dict(weekday_slot=medians(weekday * 96 + quarter), slot=medians(quarter),
                meter=float(np.median(power)) if len(power) else None)


def target_predictions(ticks, left, right, profile):
    n = len(ticks)
    pos = np.arange(1, n + 1)
    linear = ((n + 1 - pos) * left + pos * right) / (n + 1)
    weekday, quarter = calendar_slots(ticks)
    seasonal, source = [], []
    for day, slot in zip(weekday, quarter):
        key = str(int(day * 96 + slot))
        if key in profile["weekday_slot"]:
            value, level = profile["weekday_slot"][key], "weekday_slot"
        elif str(int(slot)) in profile["slot"]:
            value, level = profile["slot"][str(int(slot))], "slot"
        else:
            value = profile["meter"]
            level = "meter" if value is not None else "no_history"
        seasonal.append(value)
        source.append(level)
    return linear, np.array(seasonal, dtype=float), source


def blend_prediction(linear, seasonal, alpha):
    if alpha is None:
        return linear.copy()
    return np.where(np.isfinite(seasonal), alpha * linear + (1-alpha) * seasonal, linear)


@dataclass
class CaseInput:
    cid: str
    n: int
    start: int
    linear: np.ndarray
    seasonal: np.ndarray
    seasonal_source: list
    features: dict


def case_input(case, edges, donors, donor_series, origin, medians, masks, profile):
    cid, n, start = case["case_id"], int(case["n_bins"]), int(case["start_us"])
    ticks = start + np.arange(n) * BIN
    left, right = edges[cid][start-BIN], edges[cid][start+n*BIN]
    linear, seasonal, source = target_predictions(ticks, left, right, profile)
    weekday, quarter = calendar_slots(ticks)
    index = (ticks - origin) // BIN
    position = np.arange(1, n+1) / (n+1)
    fixed = np.column_stack((weekday, quarter, np.full(n, n), position, np.full(n, left), np.full(n, right)))
    features = {}
    for level in (0, 50, 100):
        columns = [fixed]
        for donor in donors:
            if donor == case["meter_id"]:
                raise ValueError("Target cannot supply its own donor feature")
            values = donor_series[donor][index]
            present = np.isfinite(values) & (donor not in masks[cid, level])
            columns += [np.where(present, values, medians[donor])[:, None], present[:, None]]
        features[level] = np.column_stack(columns).astype(np.float32)
    return CaseInput(cid, n, start, linear, seasonal, source, features)


def case_values(path, cases, value_col, edges_only=False):
    if not cases:
        return {}
    ids = [c["case_id"] for c in cases]
    # Each case_id already identifies one split-local T18 window. The predictor
    # needs every observed context row, including the outer three bins at either end.
    filters = [("case_id", "in", ids)]
    if edges_only:
        filters.append(("state", "=", "observed"))
    table = pq.read_table(path, columns=["case_id","bin_us",value_col], filters=filters, use_threads=False)
    values = defaultdict(dict)
    for cid, tick, value in zip(*(col.to_pylist() for col in table.columns)):
        if tick in values[cid] or not np.isfinite(value):
            raise ValueError(f"Invalid {value_col} row in {cid}")
        values[cid][tick] = value
    if edges_only:
        return values
    labels = {}
    for c in cases:
        cid, n, first = c["case_id"], int(c["n_bins"]), int(c["start_us"])
        if len(values[cid]) != n:
            raise ValueError(f"Incomplete truth for {cid}")
        labels[cid] = np.array([values[cid][first+i*BIN] for i in range(n)])
    return labels


def training_matrix(cases, labels, scale, cfg):
    # Each sampled tick contributes the three registered mask levels as a triplet.
    blocks, targets = [], []
    levels = [round(100*x) for x in cfg["training_mask_levels"]]
    per_case = cfg["max_examples_per_case"] // len(levels)
    per_meter = cfg["max_fit_examples_per_meter"] // len(levels)
    for case in sorted(cases, key=lambda c: c.cid):
        seed = int.from_bytes(sha256(f"{cfg['seed']}|{case.cid}".encode()).digest()[:8], "big")
        rng = np.random.default_rng(seed)
        idx = np.sort(rng.choice(case.n, min(case.n, per_case), replace=False))
        blocks.append(np.stack([case.features[level][idx] for level in levels], axis=1))
        targets.extend(labels[case.cid][idx])
    if not blocks or scale is None:
        return None, None
    data, targets = np.concatenate(blocks), np.asarray(targets) / scale
    idx = np.sort(np.random.default_rng(cfg["seed"]).choice(len(targets), min(len(targets), per_meter), replace=False))
    return data[idx].reshape(-1, data.shape[-1]), np.repeat(targets[idx], len(levels))


def tree_prediction(model, scale, features, linear):
    if model is None:
        return linear.copy()
    return model.predict(features) * scale
