"""Replay E02 predictions with the local models."""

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
modelrun = R / "e01_methods_r3"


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
for k in ["evaluation_config"]:
    assert h(run / (k + ".json")) == h(
        Path("configs")
        / (
            {
                "experiment": "extension_e01.json",
                "evaluation_config": "evaluation_v3_1.json",
            }[k]
        )
    )
idx = j(modelrun / "model_index.json")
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
span = (bds["test"][1] - start) // BIN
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
            ("bin_us", "<", bds["test"][1]),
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
val = pd.read_csv(T / "cases.csv").query('split=="test"').set_index("case_id")


def load(file, cols, filters=None):
    return pq.read_table(file, columns=cols, filters=filters).to_pandas()


mask = (
    load(
        U / "masks.parquet",
        ["case_id", "level_pct", "masked_donors"],
        [("split", "=", "test")],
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
assert observed.bin_us.between(bds["test"][0], bds["test"][1] - BIN).all()
obs = (
    observed[observed.state == "observed"]
    .sort_values(["case_id", "bin_us"])
    .groupby("case_id")
)
import duckdb

with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as con:
    con.read_parquet(str(run / "predictions.parquet")).create_view("long")
    pred = con.sql("""select case_id,level_pct,bin_us,any_value(meter_id) meter_id,any_value(n_bins) n_bins,
 max(pred_w) filter(where method='Linear') as Linear,max(pred_w) filter(where method='PCHIP') as PCHIP,
 max(pred_w) filter(where method='SeasonalAdjusted') as SeasonalAdjusted,max(pred_w) filter(where method='RidgeResidual') as RidgeResidual,
 max(pred_w) filter(where method='BoostResidual') as BoostResidual from long group by case_id,level_pct,bin_us order by case_id,level_pct,bin_us""").df()
lookup = pred.groupby(["case_id", "level_pct"], sort=False).indices
models = {}
for meter in val.meter_id.unique():
    ms = {}
    for name in ["RidgeResidual", "BoostResidual"]:
        info = idx[meter][name]
        assert h(modelrun / info["file"]) == info["sha256"]
        ms[name] = joblib.load(modelrun / info["file"])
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

print(
    "meters",
    len(models),
    "cases",
    len(val),
    "rows",
    len(pred),
    "artifacts",
    len(manifest["artifacts_sha256"]),
    "upstream artifacts",
    sum(len(m["artifacts_sha256"]) for m in manifest["inputs"].values()),
)
