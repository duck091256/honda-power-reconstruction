"""Recompute T21 or E02 scores from the saved predictions and Q4 references."""

import argparse
import json
from hashlib import file_digest
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("run", help="Q4 run name under runs/")
parser.add_argument(
    "--scores-only",
    action="store_true",
    help="Verify recorded model hashes against parent manifests when local .joblib files are absent.",
)
args = parser.parse_args()
R = Path("runs")
T = R / "t18_cases"
U = R / "t19_support"
run = R / args.run
B = 900000000


def h(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def rd(p):
    return pd.read_csv(p, float_precision="round_trip", low_memory=False)


man = json.loads((run / "run_manifest.json").read_text())
assert man["status"] == "OK"
for name, d in man["artifacts_sha256"].items():
    assert h(run / name) == d
for path, v in man["inputs"].items():
    path = R / Path(path).name
    parent = path / "run_manifest.json"
    assert h(parent) == v["manifest_sha256"]
    recorded = json.loads(parent.read_text())["artifacts_sha256"]
    for name, d in v["artifacts_sha256"].items():
        if args.scores_only and name.endswith(".joblib") and not (path / name).exists():
            assert recorded[name] == d, name
        else:
            assert h(path / name) == d, name
if args.scores_only:
    print("Scores only. Missing model binaries are checked by manifest reference only.")
cat = rd(T / "cases.csv").query('split=="test"')
assert cat.case_id.is_unique
sc = rd(U / "scales.csv").set_index("meter_id").scale_w
masks = pd.read_parquet(U / "masks.parquet", filters=[("split", "=", "test")])[
    ["case_id", "level_pct", "removed_cells"]
]
assert not masks.duplicated(["case_id", "level_pct"]).any()
truth = pd.read_parquet(T / "truth.parquet").merge(
    cat, on="case_id", validate="many_to_one"
)
assert not truth.duplicated(["case_id", "bin_us"]).any()
assert (
    truth.bin_us.between(truth.start_us, truth.start_us + (truth.n_bins - 1) * B)
    & ((truth.bin_us - truth.start_us) % B == 0)
).all()
assert len(truth) == sum(cat.n_bins)
for m, g in truth.groupby("meter_id"):
    panel = pd.read_parquet(
        R / "t14_full/panel" / f"{m}.parquet",
        columns=["bin_us", "power_w", "valid_ref"],
    ).set_index("bin_us")
    assert panel.index.is_unique
    p = panel.reindex(g.bin_us)
    assert p.valid_ref.all() and np.array_equal(p.power_w, g.ref_w)
assert (
    sorted(masks.level_pct.unique()) == [0, 50, 100]
    and len(masks) == 3 * len(cat)
    and set(masks.case_id) == set(cat.case_id)
)
methods = man["methods"]
keys = ["meter_id", "case_id", "n_bins", "level_pct", "method"]
ks = ["scope", "n_bins", "level_pct", "method"]


def reconcile(name, local, join, metrics):
    o = rd(run / (name + ".csv"))
    v = o.merge(local, on=join, validate="one_to_one", suffixes=("_o", ""))
    assert len(local) == len(o) == len(v), (name, len(local), len(o), len(v))
    mx = {}
    for k in metrics:
        x = v[k + "_o"].to_numpy()
        y = v[k].to_numpy()
        if x.dtype == object or y.dtype == object:
            assert pd.Series(x).fillna("").equals(pd.Series(y).fillna(""))
        else:
            np.testing.assert_allclose(x, y, atol=1e-8, rtol=1e-12, equal_nan=True)
            if x.dtype != bool:
                mx[k] = float(np.nanmax(abs(x - y)))
    print(name, len(v), mx, flush=True)


ss = []
for method in methods:
    p = pq.read_table(
        run / "predictions.parquet",
        filters=[("method", "=", method)],
        columns=[
            "case_id",
            "meter_id",
            "bin_us",
            "n_bins",
            "level_pct",
            "pred_w",
            "fallback",
            "missing_reason",
        ],
    ).to_pandas()
    assert (
        np.isfinite(p.pred_w).all()
        and (p.missing_reason == "").all()
        and not p.duplicated(["case_id", "level_pct", "bin_us"]).any()
        and len(p) == 3 * len(truth)
        and set(p.level_pct) == {0, 50, 100}
    )
    p = p.merge(
        truth[["case_id", "meter_id", "n_bins", "bin_us", "ref_w"]],
        on=["case_id", "meter_id", "n_bins", "bin_us"],
        validate="many_to_one",
    )
    assert len(p) == 3 * len(truth)
    p["method"] = method
    p["err"] = p.pred_w - p.ref_w
    p["abs"] = p.err.abs()
    p["fb"] = p.fallback != ""
    missing = sorted(set(p.fallback) - {""})
    s = p.groupby(keys, as_index=False).agg(
        mae_w=("abs", "mean"),
        signed=("err", "sum"),
        cnt=("pred_w", "count"),
        fallback_bins=("fb", "sum"),
    )
    if missing:
        f = (
            p[p.fb]
            .groupby(keys, as_index=False)
            .fallback.agg(lambda v: ",".join(sorted(set(v))))
        )
        s = s.merge(f, on=keys, how="left", validate="one_to_one")
    else:
        s["fallback"] = None
    s["complete"] = s.n_bins == s.cnt
    s["abs_energy_kwh"] = abs(s.signed) / 4000
    s["scale_w"] = s.meter_id.map(sc)
    s["nmae"] = s.mae_w / s.scale_w
    s["missing_reason"] = None
    ss.append(s)
s = pd.concat(ss)
s["paired"] = s.groupby(["case_id", "level_pct"]).complete.transform("all")
s["fbcase"] = s.fallback_bins > 0
assert len(s) == len(cat) * 3 * len(methods) and s.complete.all() and s.paired.all()
reconcile(
    "case_scores",
    s,
    keys,
    [
        "complete",
        "paired",
        "mae_w",
        "nmae",
        "scale_w",
        "abs_energy_kwh",
        "fallback_bins",
        "fallback",
        "missing_reason",
    ],
)
s = s.merge(masks, on=["case_id", "level_pct"], validate="many_to_one")
s = s.merge(
    s.query("level_pct==0")[["case_id", "method", "nmae"]].rename(
        columns={"nmae": "zero"}
    ),
    on=["case_id", "method"],
    validate="many_to_one",
)
s = s.merge(
    s.query('method=="Linear"')[["case_id", "level_pct", "nmae"]].rename(
        columns={"nmae": "lin"}
    ),
    on=["case_id", "level_pct"],
    validate="many_to_one",
)
s["changed"] = s.removed_cells > 0
s["both_predicted"] = True
s["delta_mask_nmae"] = (s.nmae - s.zero).where(s.changed)
s["delta_linear_nmae"] = s.nmae - s.lin
reconcile(
    "mask_deltas",
    s,
    keys,
    [
        "changed",
        "both_predicted",
        "fallback_bins",
        "delta_mask_nmae",
        "delta_linear_nmae",
    ],
)
scopes = {"all": s, "without_H1.Z20": s[s.meter_id != "H1.Z20"]}
if man["task"] == "E02":
    scopes["without_H2.Z62"] = s[s.meter_id != "H2.Z62"]
a = pd.concat([ss.assign(scope=key) for key, ss in scopes.items()])
base_metrics = ["mae_w", "nmae", "abs_energy_kwh"]
meter = a.groupby(ks + ["meter_id"], as_index=False).agg(
    cases=("case_id", "size"),
    predicted=("complete", "sum"),
    paired_cases=("paired", "sum"),
    nmae_cases=("nmae", "count"),
    fallback_cases=("fbcase", "sum"),
    fallback_bins=("fallback_bins", "sum"),
    **{m: (m, "mean") for m in base_metrics},
)
reconcile(
    "by_meter",
    meter,
    ks + ["meter_id"],
    [
        "cases",
        "predicted",
        "paired_cases",
        "nmae_cases",
        "fallback_cases",
        "fallback_bins",
        *base_metrics,
    ],
)
totals = meter.groupby(ks, as_index=False).agg(
    cases=("cases", "sum"),
    meters=("meter_id", "nunique"),
    predicted=("predicted", "sum"),
    paired_cases=("paired_cases", "sum"),
    paired_meters=("meter_id", "nunique"),
    nmae_cases=("nmae_cases", "sum"),
    fallback_cases=("fallback_cases", "sum"),
    fallback_bins=("fallback_bins", "sum"),
    **{"meter_" + m: (m, "mean") for m in base_metrics},
)
totals = totals.merge(
    a.groupby(ks, as_index=False).agg(
        **{"case_" + m: (m, "mean") for m in base_metrics}
    ),
    on=ks,
    validate="one_to_one",
)
totals["prediction_rate"] = totals.predicted / totals.cases
reconcile("summary", totals, ks, [m for m in totals if m not in ks])
comp = totals.groupby(["scope", "method"], as_index=False).agg(
    scored_groups=("meter_nmae", "count"), equal_group_nmae=("meter_nmae", "mean")
)
reconcile(
    "comparison", comp, ["scope", "method"], ["scored_groups", "equal_group_nmae"]
)
changed = a.query("level_pct>0")
pm = changed.groupby(ks + ["meter_id"], as_index=False).delta_mask_nmae.mean()
eff = (
    changed.groupby(ks, as_index=False)
    .agg(
        cases=("case_id", "size"),
        changed_cases=("changed", "sum"),
        scored_pairs=("delta_mask_nmae", "count"),
        case_delta_nmae=("delta_mask_nmae", "mean"),
    )
    .merge(
        pm.groupby(ks, as_index=False).agg(
            scored_meters=("delta_mask_nmae", "count"),
            meter_delta_nmae=("delta_mask_nmae", "mean"),
        ),
        on=ks,
        validate="one_to_one",
    )
)
reconcile(
    "mask_effect",
    eff,
    ks,
    [
        "cases",
        "changed_cases",
        "scored_pairs",
        "scored_meters",
        "case_delta_nmae",
        "meter_delta_nmae",
    ],
)
print(comp.to_string(index=False))
print(
    "by length",
    cat.groupby("n_bins")
    .agg(cases=("case_id", "size"), meters=("meter_id", "nunique"))
    .to_dict("index"),
    flush=True,
)
print(
    "counts",
    len(cat),
    cat.meter_id.nunique(),
    len(truth),
    len(truth) * 3 * len(methods),
    len(s),
    "all_fallback",
    s.groupby("method").fbcase.sum().to_dict(),
    len(man["artifacts_sha256"]),
    sum(len(i["artifacts_sha256"]) for i in man["inputs"].values()),
)
print(
    "nmae_delta_mask",
    eff[eff.scope.eq("all")]
    .groupby(["method", "level_pct"])
    .meter_delta_nmae.mean()
    .to_dict(),
)
