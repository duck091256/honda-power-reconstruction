"""Replay validation predictions with the local E01 models."""

import json
import sys
from collections import Counter
from hashlib import file_digest
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.interpolate import PchipInterpolator
from threadpoolctl import threadpool_limits

BIN = 900_000_000
R = Path("runs")
T = R / "t18_cases"
U = R / "t19_support"
base = R / "t20_training"
run = R / sys.argv[1]
cfg = json.loads((run / "evaluation_config.json").read_text())
exp = json.loads((run / "experiment.json").read_text())


def j(p):
    return json.loads(p.read_text())


def h(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


manifest = j(run / "run_manifest.json")
assert manifest["status"] == "OK"
for k, v in manifest["artifacts_sha256"].items():
    assert h(run / k) == v
for key, item in manifest["inputs"].items():
    p = R / Path(key).name
    assert h(p / "run_manifest.json") == item["manifest_sha256"]
    for key, v in item["artifacts_sha256"].items():
        assert h(p / key) == v
for k in ["experiment", "evaluation_config"]:
    assert h(run / (k + ".json")) == h(
        Path("configs")
        / (
            {
                "experiment": "extension_e01.json",
                "evaluation_config": "evaluation_v3_1.json",
            }[k]
        )
    )
idx = j(run / "model_index.json")
source = j(base / "profiles.json")
scales = (
    pd.read_csv(U / "scales.csv", float_precision="round_trip")
    .set_index("meter_id")
    .scale_w.to_dict()
)


def tick(s):
    return int(pd.Timestamp(s).value // 1000)


bds = {
    k: (tick(x["start_utc"]), tick(x["end_utc"]))
    for k, x in cfg["splits"].items()
    if isinstance(x, dict)
}
start = bds["fit"][0]
span = (bds["val"][1] - start) // BIN
donors = (
    pd.read_csv(U / "support_graph.csv")
    .sort_values("rank")
    .groupby("meter_id")
    .donor_id.agg(list)
    .to_dict()
)
panel = {}
medians = {}
prof = {}
for meter in sorted(scales):
    table = pq.read_table(
        R / "t14_full/panel" / f"{meter}.parquet",
        columns=["bin_us", "power_w"],
        filters=[
            ("valid_ref", "=", True),
            ("bin_us", ">=", start),
            ("bin_us", "<", bds["val"][1]),
        ],
    ).to_pandas()
    arr = np.full(span, np.nan)
    arr[(table.bin_us.values - start) // BIN] = table.power_w.values
    panel[meter] = arr
    fit = table[table.bin_us < bds["fit"][1]].copy()
    medians[meter] = fit.power_w.median()
    if len(fit):
        np.testing.assert_allclose(
            scales[meter], max(1.0, fit.power_w.abs().mean()), rtol=1e-12, atol=1e-8
        )
        fit["q"] = fit.bin_us // BIN % 96
        fit["day"] = pd.to_datetime(fit.bin_us, unit="us", utc=True).dt.dayofweek
        prof[meter] = (
            fit.groupby(["day", "q"]).power_w.median().to_dict(),
            fit.groupby("q").power_w.median().to_dict(),
        )
        assert source[meter]["weekday_slot"] == {
            str(d * 96 + q): float(w) for (d, q), w in prof[meter][0].items()
        }
val = pd.read_csv(T / "cases.csv").query('split=="val"').set_index("case_id")


def load(file, cols, filters=None):
    return pq.read_table(file, columns=cols, filters=filters).to_pandas()


mask = (
    load(
        U / "masks.parquet",
        ["case_id", "level_pct", "masked_donors"],
        [("split", "=", "val")],
    )
    .set_index(["case_id", "level_pct"])
    .masked_donors
)
observed = load(
    T / "masked.parquet", ["case_id", "state", "bin_us", "observed_w"]
).merge(val[["meter_id", "start_us", "n_bins"]], on="case_id", validate="many_to_one")
gap = (observed.bin_us >= observed.start_us) & (
    observed.bin_us < observed.start_us + observed.n_bins * BIN
)
assert observed[gap].observed_w.isna().all() and observed[gap].state.nunique() == 1
assert observed.bin_us.between(bds["val"][0], bds["val"][1] - BIN).all()
obs = (
    observed[observed.state == "observed"]
    .sort_values(["case_id", "bin_us"])
    .groupby("case_id")
)
pred = load(run / "predictions.parquet", None).sort_values(
    ["case_id", "level_pct", "bin_us"]
)
lookup = pred.groupby(["case_id", "level_pct"], sort=False).indices
models = {}
for meter in val.meter_id.unique():
    ms = {}
    for name in ["RidgeResidual", "BoostResidual"]:
        info = idx[meter][name]
        assert h(run / info["file"]) == info["sha256"]
        ms[name] = joblib.load(run / info["file"])
    models[meter] = ms
names = ["Linear", "SeasonalAdjusted", "PCHIP", "RidgeResidual", "BoostResidual"]
count = {name: 0 for name in names}
maxerr = {name: 0.0 for name in names}
mismatchcase = set()


def check(name, y, actual, cid):
    d = abs(y - actual)
    viol = np.count_nonzero(d > 1e-8 + 1e-12 * np.abs(y))
    count[name] += int(viol)
    maxerr[name] = max(maxerr[name], float(d.max()))
    if viol:
        mismatchcase.add((name, cid))


with threadpool_limits(limits=1):
    for meter, cat in val.groupby("meter_id"):
        mscale = scales[meter]
        graph = donors[meter]
        assert graph == idx[meter]["donors"] and meter not in graph
        mprof, qprof = prof[meter]

        def season(t, mprof=mprof, qprof=qprof, meter=meter):
            day = pd.Timestamp(t, unit="us", tz="UTC").dayofweek
            q = (t // BIN) % 96
            return mprof.get((day, q), qprof.get(q, medians[meter]))

        allx = []
        alllin = []
        allrows = []
        for cid, c in cat.iterrows():
            s, n = int(c.start_us), int(c.n_bins)
            u = np.arange(1, n + 1) / (n + 1)
            ticks = s + np.arange(n) * BIN
            a = obs.get_group(cid)
            assert ((a.bin_us < s) | (a.bin_us >= s + n * BIN)).all()
            left, right = (
                a[a.bin_us == s - BIN].observed_w.item(),
                a[a.bin_us == s + n * BIN].observed_w.item(),
            )
            lin = (
                (n + 1 - np.arange(1, n + 1)) * left + np.arange(1, n + 1) * right
            ) / (n + 1)
            xs = (a.bin_us.values - s) // BIN
            pc = (
                PchipInterpolator(xs, a.observed_w.values)(np.arange(n))
                if len(xs) > 2
                else lin
            )
            shape = np.array([season(int(t)) for t in ticks]) - (
                (1 - u) * season(s - BIN) + u * season(s + n * BIN)
            )
            q = ticks // BIN % 96
            days = pd.to_datetime(ticks, unit="us", utc=True).dayofweek.values
            vpanel = {d: panel[d][(ticks - start) // BIN] for d in graph}
            avail = [d for d in graph if np.isfinite(vpanel[d]).any()]
            for lv in (0, 50, 100):
                ix = lookup[cid, lv]
                part = pred.iloc[ix]
                assert (
                    len(ix) == n
                    and np.array_equal(part.bin_us.values, ticks)
                    and set(part.meter_id) == {meter}
                    and set(part.n_bins) == {n}
                )
                hidden = set(avail[: int(np.ceil(len(avail) * lv / 100))])
                assert hidden == set(mask.at[(cid, lv)])
                A = 2 * np.pi * q / 96
                W = 2 * np.pi * days / 7
                cols = [
                    np.sin(W),
                    np.cos(W),
                    np.sin(A),
                    np.cos(A),
                    np.full(n, np.log1p(n)),
                    u.astype(np.float32).astype(float),
                    np.full(
                        n, (float(np.float32(right)) - float(np.float32(left))) / mscale
                    ),
                    shape / mscale,
                ]
                for d in graph:
                    raw = vpanel[d]
                    yes = np.isfinite(raw) & (d not in hidden)
                    cols += [
                        np.where(
                            yes,
                            (raw.astype(np.float32).astype(float) - medians[d])
                            / scales[d],
                            0,
                        ),
                        yes,
                    ]
                allx.append(np.column_stack(cols))
                alllin.append(lin)
                allrows.append(ix)
                for name, y in [
                    ("Linear", lin),
                    ("PCHIP", pc),
                    ("SeasonalAdjusted", lin + shape),
                ]:
                    check(name, y, part[name].values, cid)
        x = np.concatenate(allx)
        ix = np.concatenate(allrows)
        lin = np.concatenate(alllin)
        part = pred.iloc[ix]
        for name in ["RidgeResidual", "BoostResidual"]:
            y = models[meter][name].predict(x) * mscale + lin
            check(name, y, part[name].values, meter)
print(
    "replay model/temporal counts",
    count,
    "max_diff_W",
    maxerr,
    "affected_case/meter",
    Counter(x[0] for x in mismatchcase),
    flush=True,
)
assert not any(count.values()), count
assert len(pred) == 3 * val.n_bins.sum() and len(lookup) == 3 * len(val)
truth = load(T / "truth.parquet", ["case_id", "bin_us", "ref_w"]).merge(
    val[["meter_id"]], on="case_id", validate="many_to_one"
)
p = pred.merge(
    truth[["case_id", "bin_us", "ref_w"]],
    on=["case_id", "bin_us"],
    validate="many_to_one",
)
assert len(p) == len(pred) and np.isfinite(p[names + ["ref_w"]]).all().all()
mkeys = ["meter_id", "case_id", "n_bins", "level_pct", "method"]
scores = []
for name in names:
    v = p[["meter_id", "case_id", "n_bins", "level_pct"]].copy()
    v["method"] = name
    err = p[name] - p.ref_w
    v["mae_w"] = err.abs()
    v["signed"] = err
    tmp = v.groupby(mkeys, as_index=False).agg(
        mae_w=("mae_w", "mean"), signed=("signed", "sum")
    )
    tmp["abs_energy_kwh"] = tmp.signed.abs() / 4000
    tmp["nmae"] = tmp.mae_w / tmp.meter_id.map(scales)
    scores.append(tmp)
s = pd.concat(scores)
official = pd.read_csv(run / "validation_cases.csv")
join = s.merge(official, on=mkeys, validate="one_to_one", suffixes=("", "_o"))
assert len(join) == len(s) == len(official)
for name in ["abs_energy_kwh", "mae_w", "nmae"]:
    a, b = join[name], join[name + "_o"]
    print(name, "replay max delta", (a - b).abs().max())
    np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-8)
t20 = pd.read_csv(base / "validation_cases.csv")
x = t20[t20.candidate.eq("ET_100_2")].copy()
x["method"] = "ExtraTrees"
more = [x]
for old, new in [("Seasonal", "Seasonal"), ("Blend_1", "Blend")]:
    x = t20[t20.candidate == old].copy()
    x["method"] = new
    more += [x.assign(level_pct=l) for l in (0, 50, 100)]
ss = pd.concat([s, *more])[mkeys + ["mae_w", "nmae"]]
l = s[s.method == "Linear"][["case_id", "level_pct", "mae_w", "nmae"]].rename(
    columns={"mae_w": "lin", "nmae": "norm"}
)
ss = ss.merge(l, on=["case_id", "level_pct"], validate="many_to_one")
ss["wins"] = ss.lin - ss.mae_w > 1e-8 + 1e-12 * ss.lin.abs()
ss["paired_delta_nmae"] = ss.nmae - ss.norm
assert len(ss) == len(val) * 3 * 8 and not ss.duplicated(mkeys).any()
gg = []
for label, sub in [
    ("all", ss),
    ("without_H1.Z20", ss[ss.meter_id != "H1.Z20"]),
    ("without_H2.Z62", ss[ss.meter_id != "H2.Z62"]),
]:
    ggkeys = ["n_bins", "level_pct", "method"]
    pm = sub.groupby(ggkeys + ["meter_id"], as_index=False).agg(
        wins=("wins", "sum"),
        cases=("case_id", "size"),
        mae_w=("mae_w", "mean"),
        nmae=("nmae", "mean"),
        paired_delta_nmae=("paired_delta_nmae", "mean"),
    )
    g = pm.groupby(ggkeys, as_index=False).agg(
        wins=("wins", "sum"),
        cases=("cases", "sum"),
        meters=("meter_id", "size"),
        mae_w=("mae_w", "mean"),
        nmae=("nmae", "mean"),
        paired_delta_nmae=("paired_delta_nmae", "mean"),
    )
    g["label"] = label
    gg.append(g)
gg = pd.concat(gg)
officialg = pd.read_csv(run / "validation_groups.csv")
keys = ["label", *ggkeys]
both = gg.merge(officialg, on=keys, validate="one_to_one", suffixes=("", "_o"))
assert len(both) == len(gg) == len(officialg)
for metric in ["mae_w", "nmae", "paired_delta_nmae", "meters", "cases", "wins"]:
    np.testing.assert_allclose(both[metric], both[metric + "_o"], rtol=1e-12, atol=1e-8)
comp = gg.groupby(["label", "method"])[["nmae", "paired_delta_nmae"]].mean()
of = pd.read_csv(run / "comparison.csv").set_index(["label", "method"]).sort_index()
np.testing.assert_allclose(
    comp.to_numpy(), of[comp.columns].to_numpy(), rtol=1e-12, atol=1e-8
)
print(
    "groups",
    len(both),
    "comparison",
    len(comp),
    "all models",
    len(models),
    "cases",
    len(val),
    "ticks",
    len(pred),
    "scores",
    len(join),
    len(ss),
    "input artifacts",
    sum(len(m["artifacts_sha256"]) for m in manifest["inputs"].values()),
    "output artifacts",
    len(manifest["artifacts_sha256"]),
)
print(comp.loc["all"].to_string())
