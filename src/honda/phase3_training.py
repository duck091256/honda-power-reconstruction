"""T20 model selection on chronological validation cases and pre-test model lock."""
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path
import resource
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import perf_counter

import joblib
import numpy as np
import pyarrow.parquet as pq
from sklearn.ensemble import ExtraTreesRegressor
from threadpoolctl import threadpool_limits

from .phase3_cases import read_rows
from .phase3_coverage import validate_v3_config
from .phase3_features import (
    blend_prediction, case_input, case_values, fit_profile, training_matrix, tree_prediction,
)
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows

SCORE_COLUMNS = ("meter_id", "case_id", "n_bins", "level_pct", "candidate", "mae_w", "nmae", "reason")
COST_COLUMNS = ("meter_id", "stage", "fit_examples", "fit_s", "validation_predict_s", "process_peak_rss_bytes")


def tree_name(params):
    return f"ET_{params['n_estimators']}_{params['min_samples_leaf']}"


def blend_name(alpha):
    return f"Blend_{alpha:g}"


def inputs(run, checks, args):
    support = completed_input(run, args.support, "T19", ["evaluation_config.json", "checks.json",
                              "support_graph.csv", "scales.csv", "masks.parquet"])
    cases = completed_input(run, args.cases, "T18", ["cases.csv", "masked.parquet", "truth.parquet",
                            "evaluation_config.json"])
    full = completed_input(run, args.full, "T14", ["panel"])
    lineage = {x["manifest_sha256"] for x in read_json(support/"run_manifest.json")["inputs"].values()}
    for p in (full, cases):
        checks.check(f"locked upstream {p.name}", True, run.info["inputs"][str(p)]["manifest_sha256"] in lineage, p)
    prior = read_json(support/"checks.json")
    checks.check("T19 checks passed", True, bool(prior) and all(r["status"] == "PASS" for r in prior), support)
    snapshot = run.path/"evaluation_config.json"
    copyfile(support/snapshot.name, snapshot)
    digest = sha256(snapshot)
    checks.check("configuration agrees across stages", [digest]*2,
                 [sha256(args.config),sha256(cases/snapshot.name)], snapshot.name)
    run.info.update(config_sha256=digest, packages={p: version(p) for p in ("numpy","scikit-learn","joblib","pyarrow")})
    run.save()
    return support, cases, full/"panel", read_json(snapshot)


def load_history(panel, meters, bounds):
    origin, end = bounds["fit"][0], bounds["val"][1]
    series, profiles = {}, {}
    for meter in meters:
        arr = np.full((end-origin)//BIN, np.nan)
        for split in ("fit", "val"):
            lo, hi = bounds[split]
            table = pq.read_table(panel/f"{meter}.parquet", columns=["bin_us","power_w"], use_threads=False,
                                  filters=[("valid_ref","=",True),("bin_us",">=",lo),("bin_us","<",hi)])
            ticks, power = (col.to_numpy() for col in table.columns)
            arr[(ticks-origin)//BIN] = power
            if split == "fit":
                profiles[meter] = fit_profile(ticks, power)
        series[meter] = arr
    return series, profiles


def fit_model(x, y, params, cfg, previous=None):
    if previous is None:
        model = ExtraTreesRegressor(**params, random_state=cfg["extratrees"]["seed"],
                                    n_jobs=cfg["budget"]["threads"], warm_start=True)
    else:
        model = previous.set_params(n_estimators=params["n_estimators"], n_jobs=cfg["budget"]["threads"])
    return model.fit(x,y)


def fallback_reason(x, scale, minimum):
    if scale is None:
        return "no_fit_scale"
    if x is None or len(x) < minimum:
        return "insufficient_fit_examples"
    return ""


def meter_tuning(meter, val, x, y, scale, scratch, config, cases_dir, val_catalog, reason, costs):
    begin = perf_counter()
    offsets = np.cumsum([0]+[c.n for c in val])
    n_validation_bins = offsets[-1]
    linear = np.concatenate([c.linear for c in val]) if val else np.empty(0)
    seasonal = np.concatenate([c.seasonal for c in val]) if val else np.empty(0)
    predictions = {}
    def store(name, level, values):
        path = scratch/f"{name}_{level}.npy"
        np.save(path, values)
        predictions[name,level] = path
    store("Linear",0,linear)
    store("Seasonal",0,seasonal)
    for alpha in config["blend"]["alpha_grid"]:
        store(blend_name(alpha),0,blend_prediction(linear,seasonal,alpha))
    costs.append((meter,"temporal_validation",0,0,perf_counter()-begin,rss()))
    features = {level: np.concatenate([c.features[level] for c in val]) for level in (0,50,100)} if val else {}
    all_features = np.concatenate(list(features.values())) if features else None
    grid = sorted(config["extratrees"]["param_grid"],key=lambda p:(p["min_samples_leaf"],p["n_estimators"]))
    last_leaf, model, fit_seconds = None, None, 0
    for params in grid:
        name = tree_name(params)
        start = perf_counter()
        if not reason and val:
            if params["min_samples_leaf"] != last_leaf:
                model = None
            model = fit_model(x,y,params,config,model)
            last_leaf = params["min_samples_leaf"]
        elapsed = perf_counter()-start
        fit_seconds += elapsed
        start = perf_counter()
        if val:
            if model is not None:
                model.n_jobs = 1
            est = tree_prediction(model,scale,all_features,np.tile(linear,3))
            for i, level in enumerate((0,50,100)):
                store(name,level,est[i*n_validation_bins:(i+1)*n_validation_bins])
        costs.append((meter,name,0 if x is None else len(x),elapsed,perf_counter()-start,rss()))
        check_limits(config,fit_seconds)
    # Predictions now exist on disk. Only the scoring step reads validation labels.
    refs = case_values(cases_dir/"truth.parquet", val_catalog,"ref_w")
    scores = []
    for (name,level), path in predictions.items():
        values = np.load(path)
        for i,c in enumerate(val):
            pred = values[offsets[i]:offsets[i+1]]
            mae = float(np.mean(np.abs(pred - refs[c.cid]))) if np.isfinite(pred).all() else None
            missing = reason if name.startswith("ET_") else ""
            if name == "Seasonal" and mae is None:
                missing = "no_history"
            if name.startswith("Blend_") and not np.isfinite(c.seasonal).all():
                missing = "linear_no_seasonal"
            scores.append((meter,c.cid,c.n,level,name,mae,mae/scale if mae is not None and scale else None,missing))
        path.unlink()
    return scores, fit_seconds


def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def check_limits(cfg, seconds):
    budget = cfg["budget"]
    if seconds > budget["fit_seconds_per_meter_limit"] or rss() > budget["tree_rss_limit_bytes"]:
        raise RuntimeError(f"Training budget exceeded: fit={seconds:.3f}s process peak RSS={rss()}")


def aggregate(scores):
    by_meter = defaultdict(list)
    for meter, _, n, level, candidate, _, error, _ in scores:
        if error is not None:
            by_meter[candidate,n,level,meter].append(error)
    groups = defaultdict(list)
    for (candidate,n,level,meter), values in by_meter.items():
        groups[candidate,n,level].append((float(np.mean(values)),len(values)))
    return {key: (float(np.mean([v[0] for v in group])),len(group),sum(v[1] for v in group))
            for key,group in groups.items()}


def select(scores, cfg):
    groups = aggregate(scores)
    alphas = {}
    for n in cfg["gap_bins"]:
        options = [(groups[blend_name(a),n,0][0], -a) for a in cfg["blend"]["alpha_grid"]
                   if (blend_name(a),n,0) in groups]
        alphas[str(n)] = -min(options)[1] if options else None
    grid = cfg["extratrees"]["param_grid"]
    group_sets = [{(n,level) for name,n,level in groups if name==tree_name(p)} for p in grid]
    if any(s != group_sets[0] for s in group_sets):
        raise ValueError("ExtraTrees validation candidate coverage differs")
    if not group_sets[0]:
        raise ValueError("No scored validation group for ExtraTrees selection")
    objectives = {tree_name(p): float(np.mean([groups[tree_name(p),n,level][0]
                  for n,level in sorted(group_sets[0])])) for p in grid}
    best = min(grid,key=lambda p:(objectives[tree_name(p)],p["n_estimators"],-p["min_samples_leaf"]))
    return alphas,best,objectives,groups


def fit_and_lock(run, checks, support, cases_dir, panel, cfg, scratch):
    bounds = validate_v3_config(cfg)
    scale_rows = read_rows(support/"scales.csv")
    scales = {r["meter_id"]: float(r["scale_w"]) if r["scale_w"] else None for r in scale_rows}
    donors = defaultdict(list)
    for row in read_rows(support/"support_graph.csv"):
        donors[row["meter_id"]].append(row["donor_id"])
    catalog = defaultdict(list)
    for c in read_rows(cases_dir/"cases.csv"):
        if c["split"] in ("fit","val"):
            catalog[c["meter_id"],c["split"]].append(c)
    mask_table = pq.read_table(support/"masks.parquet",columns=["case_id","level_pct","masked_donors"],
                               filters=[("split","in",["fit","val"])],use_threads=False)
    masks = {(r["case_id"],r["level_pct"]):set(r["masked_donors"]) for r in mask_table.to_pylist()}
    series,profiles = load_history(panel,sorted(scales),bounds)
    medians = {m:p["meter"] for m,p in profiles.items()}
    write_json(run.path/"profiles.json",profiles)
    pilots = cfg["extratrees"]["pilot_meters"]
    eligible = {m for m,_ in catalog}
    order = list(pilots) + sorted(eligible-set(pilots))
    if not set(pilots) <= eligible:
        raise ValueError("Pilot meters absent from cases")
    scores, costs, seasonal_usage, examples, fit_times, reasons = [], [], Counter(), {}, {}, {}
    for i,m in enumerate(order):
        train_rows,val_rows = catalog[m,"fit"],catalog[m,"val"]
        edges = case_values(cases_dir/"masked.parquet",train_rows+val_rows,"observed_w",True)
        def prepare(rows):
            return [case_input(c,edges,donors[m],series,bounds["fit"][0],medians,masks,profiles[m]) for c in rows]
        train,val = prepare(train_rows),prepare(val_rows)
        for c in val:
            seasonal_usage.update((m,c.n,v) for v in c.seasonal_source)
        labels = case_values(cases_dir/"truth.parquet",train_rows,"ref_w")
        x,y = training_matrix(train,labels,scales[m],cfg["extratrees"])
        reason = fallback_reason(x,scales[m],cfg["extratrees"]["min_fit_examples_per_meter"])
        reasons[m] = reason
        examples[m] = 0 if x is None else len(x)
        if not reason:
            np.savez(scratch/f"{m}.npz",x=x,y=y)
        rows,fit_times[m] = meter_tuning(m,val,x,y,scales[m],scratch,cfg,cases_dir,val_rows,reason,costs)
        scores.extend(rows)
        print(f"{i+1}/{len(order)} {m} examples={examples[m]} val={len(val)} fit={fit_times[m]:.2f}s",flush=True)
        if i+1 == len(pilots):
            checks.check("four pilots trained and validated", True, all(not reasons[m] and catalog[m,"val"] for m in pilots), "pilot.json")
            write_json(run.path/"pilot.json",dict(meters=pilots,fit_seconds=dict(fit_times),
                       peak_rss_bytes=rss(),examples=dict(examples),status="PASS"))
        if sum(p.stat().st_size for p in scratch.iterdir()) > cfg["budget"]["scratch_limit_bytes"]:
            raise RuntimeError("T20 scratch budget exceeded")
    alphas,best,objectives,groups = select(scores,cfg)
    csv_rows(run.path/"validation_cases.csv",SCORE_COLUMNS,scores)
    csv_rows(run.path/"validation_groups.csv",("candidate","n_bins","level_pct","equal_meter_nmae","meters","cases"),
             ((*key,*values) for key,values in sorted(groups.items())))
    csv_rows(run.path/"seasonal_usage.csv",("meter_id","n_bins","source","validation_bins"),
             ((*k,v) for k,v in sorted(seasonal_usage.items())))
    write_json(run.path/"selection.json",dict(blend_alpha=alphas,tree_params=best,tree_validation_nmae=objectives,
               blend_missing_val=[n for n,a in alphas.items() if a is None]))
    models = run.path/"models"
    models.mkdir()
    model_index = {}
    for m in sorted(scales):
        reason = reasons.get(m,"no_fit_cases")
        if reason:
            model_index[m] = dict(fallback="Linear",reason=reason)
            continue
        with np.load(scratch/f"{m}.npz") as data:
            start = perf_counter()
            model = fit_model(data["x"],data["y"],best,cfg)
            seconds = perf_counter()-start
        check_limits(cfg,fit_times[m]+seconds)
        model.set_params(n_jobs=1,warm_start=False)
        path = models/f"{m}.joblib"
        joblib.dump(model,path,compress=3)
        model_index[m] = dict(file=str(path.relative_to(run.path)),sha256=sha256(path),
                              donors=donors[m],scale_w=scales[m],fit_examples=examples[m])
        costs.append((m,"selected_refit",examples[m],seconds,0,rss()))
        size = sum(p.stat().st_size for p in run.path.rglob("*") if p.is_file() and scratch not in p.parents)
        if size > cfg["budget"]["artifact_cap_mib_per_run"] * 2**20:
            raise RuntimeError(f"T20 artifact budget exceeded at {m}: {size} bytes")
    csv_rows(run.path/"costs.csv",COST_COLUMNS,costs)
    write_json(run.path/"model_index.json",model_index)
    files = ["profiles.json","selection.json","model_index.json","evaluation_config.json"]
    write_json(run.path/"model_lock.json",dict(files={n:sha256(run.path/n) for n in files},
               inputs=run.info["inputs"],packages=run.info["packages"],features=["weekday_utc","quarter_utc",
               "n_bins","fraction_between_edges","left_w","right_w","(donor_w, observed) in ranked donor order"],
               examples_sampling="seeded uniform ticks within case; seeded uniform ticks per meter; three levels per tick",
               scored_split="val"))
    checks.check("indexed models reload",True,all(
        joblib.load(run.path/v["file"]).n_features_in_ == 6+2*len(v["donors"]) for v in model_index.values() if "file" in v),
        "model_index.json")
    run.info.update(trained_meters=sum("file" in v for v in model_index.values()),pilot_meters=pilots,
                    validation_cases=sum(len(group) for (meter,s),group in catalog.items() if s=="val"),
                    process_peak_rss_bytes=rss())


def run_t20(run, checks, args):
    support,cases,panel,cfg = inputs(run,checks,args)
    with TemporaryDirectory(dir=run.path,prefix="scratch-") as temp, threadpool_limits(limits=1):
        fit_and_lock(run,checks,support,cases,panel,cfg,Path(temp))
