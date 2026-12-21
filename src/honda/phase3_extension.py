"""E01. Fixed-method validation experiment after the phase 3 training lock."""
import argparse
from collections import defaultdict
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from shutil import copyfile
import sys
from time import perf_counter

import duckdb
import joblib
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.interpolate import PchipInterpolator
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .phase3_cases import read_rows
from .phase3_coverage import validate_v3_config
from .phase3_features import case_input, case_values, target_predictions, training_matrix
from .phase3_training import check_limits, fallback_reason, inputs, load_history, tree_name
from .quality_inputs import Checks
from .run import Run, completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows

LEVELS = (0, 50, 100)
NEW = ("PCHIP", "SeasonalAdjusted", "RidgeResidual", "BoostResidual")
PRED_SCHEMA = pa.schema([("case_id",pa.string()),("meter_id",pa.string()),("n_bins",pa.int32()),
                         ("bin_us",pa.int64()),("level_pct",pa.int32())] +
                        [(method,pa.float64()) for method in ("Linear", *NEW)])


def pchip(case, context):
    n, start = case.n, case.start
    if any(start <= t < start+n*BIN for t in context):
        raise ValueError("Hidden target appeared in interpolation context")
    if len(context) == 2:
        return case.linear.copy()
    times = sorted(context)
    x = (np.array(times) - start) // BIN
    return PchipInterpolator(x, [context[t] for t in times], extrapolate=False)(np.arange(n))


def seasonal_shape(case, profile):
    boundary = np.array([case.start-BIN, case.start+case.n*BIN])
    _, base, _ = target_predictions(boundary, 0., 0., profile)
    u = np.arange(1,case.n+1)/(case.n+1)
    return case.seasonal - ((1-u)*base[0] + u*base[1])


def residual_inputs(case, shape, scale, donors, medians, scales):
    # Omit the absolute target level. A common shift of both edges shifts only Linear.
    features = {}
    if scale is None:
        return case
    for level, original in case.features.items():
        weekday, quarter, n, position, left, right = original[:,:6].astype(float).T
        angle = 2*np.pi*quarter/96
        week = 2*np.pi*weekday/7
        cols = [np.sin(week), np.cos(week), np.sin(angle), np.cos(angle), np.log1p(n),
                position, (right-left)/scale, np.nan_to_num(shape/scale)]
        for i, donor in enumerate(donors):
            raw, observed = original[:,6+2*i:8+2*i].T
            cols.extend((np.where(observed,(raw.astype(float)-medians[donor])/scales[donor],0.),observed))
        features[level] = np.column_stack(cols)
    return replace(case,features=features)


def prepare(rows, contexts, ranked, series, origin, medians, masks, profiles, scales):
    cases, shapes = [], {}
    for row in rows:
        meter = row["meter_id"]
        c = case_input(row,contexts,ranked,series,origin,medians,masks,profiles[meter])
        shape = seasonal_shape(c,profiles[meter])
        cases.append(residual_inputs(c,shape,scales[meter],ranked,medians,scales))
        shapes[c.cid] = shape
    return cases, shapes


def write_predictions(writer, meter, val, contexts, shapes, models, scale):
    if not val:
        return
    cols = {"case_id": [c.cid for c in val for _ in range(c.n)],
            "meter_id": [meter]*sum(c.n for c in val),
            "n_bins": np.concatenate([np.full(c.n,c.n) for c in val]),
            "bin_us": np.concatenate([c.start+np.arange(c.n)*BIN for c in val]),
            "Linear": np.concatenate([c.linear for c in val]),
            "PCHIP": np.concatenate([pchip(c,contexts[c.cid]) for c in val]),
            "SeasonalAdjusted": np.concatenate([c.linear+np.nan_to_num(shapes[c.cid]) for c in val])}
    for level in LEVELS:
        x = np.concatenate([c.features[level] for c in val])
        cols["level_pct"] = np.full(len(x),level)
        for name in NEW[-2:]:
            cols[name] = cols["Linear"] if name not in models else cols["Linear"] + scale*models[name].predict(x)
        if not all(np.isfinite(cols[name]).all() for name in NEW):
            raise ValueError(f"Nonfinite predictions for {meter} level {level}")
        writer.write_table(pa.Table.from_pydict(cols,schema=PRED_SCHEMA))


def prediction_stage(run, cases_dir, support, panel, cfg, extension, train_run):
    bounds = validate_v3_config(cfg)
    scales = {r["meter_id"]:float(r["scale_w"]) if r["scale_w"] else None
              for r in read_rows(support/"scales.csv")}
    donors = defaultdict(list)
    for r in read_rows(support/"support_graph.csv"):
        donors[r["meter_id"]].append(r["donor_id"])
    catalog = defaultdict(list)
    for row in read_rows(cases_dir/"cases.csv"):
        if row["split"] in ("fit","val"):
            catalog[row["meter_id"],row["split"]].append(row)
    table = pq.read_table(support/"masks.parquet",columns=["case_id","level_pct","masked_donors"],
                          filters=[("split","in",["fit","val"])],use_threads=False)
    masks = {(r["case_id"],r["level_pct"]):set(r["masked_donors"]) for r in table.to_pylist()}
    series,profiles = load_history(panel,sorted(scales),bounds)
    if profiles != read_json(train_run/"profiles.json"):
        raise ValueError("Fit profiles disagree with the locked T20 profiles")
    medians = {m:p["meter"] for m,p in profiles.items()}
    pilots = cfg["extratrees"]["pilot_meters"]
    order = list(pilots)+sorted({m for m,s in catalog}-set(pilots))
    model_dir = run.path/"models"
    model_dir.mkdir()
    costs, index = [], {}
    with pq.ParquetWriter(run.path/"predictions.parquet",PRED_SCHEMA,compression="zstd") as writer:
        for i,m in enumerate(order,1):
            train_rows,val_rows = catalog[m,"fit"],catalog[m,"val"]
            contexts = case_values(cases_dir/"masked.parquet",train_rows+val_rows,"observed_w",True)
            shared = (contexts,donors[m],series,bounds["fit"][0],medians,masks,profiles,scales)
            fit,_ = prepare(train_rows,*shared)
            val,shapes = prepare(val_rows,*shared)
            truth = case_values(cases_dir/"truth.parquet",train_rows,"ref_w")
            residual = {c.cid:truth[c.cid]-c.linear for c in fit}
            x,y = training_matrix(fit,residual,scales[m],cfg["extratrees"])
            reason = fallback_reason(x,scales[m],cfg["extratrees"]["min_fit_examples_per_meter"])
            models = {}
            record = {"fit_examples":len(x) if x is not None else 0, "donors":donors[m],
                      "scale_w":scales[m], "fallback_reason":reason}
            fit_s = 0.
            if not reason:
                models = {"RidgeResidual":make_pipeline(StandardScaler(),Ridge(**extension["ridge"])),
                          "BoostResidual":HistGradientBoostingRegressor(**extension["boosting"])}
                for name,model in models.items():
                    start = perf_counter()
                    model.fit(x,y)
                    fit_s += perf_counter()-start
                    path = model_dir/f"{m}_{name}.joblib"
                    joblib.dump(model,path,compress=3)
                    record[name] = dict(file=str(path.relative_to(run.path)),sha256=sha256(path))
            index[m] = record
            start = perf_counter()
            write_predictions(writer,m,val,contexts,shapes,models,scales[m])
            costs.append((m,len(train_rows),len(val_rows),record["fit_examples"],reason,fit_s,perf_counter()-start))
            check_limits(cfg,fit_s)
            if i==len(pilots):
                write_json(run.path/"pilot.json",{"meters":pilots,"fit_seconds":[r[-2] for r in costs]})
    write_json(run.path/"model_index.json",index)
    csv_rows(run.path/"costs.csv",("meter_id","fit_cases","val_cases","fit_examples","fallback_reason","fit_s","predict_s"),costs)


def score_stage(run, checks, support, cases_dir, train_run, ext):
    con = duckdb.connect(config={"threads":2})
    try:
        con.read_parquet(str(run.path/"predictions.parquet")).create_view("p")
        con.read_csv(str(cases_dir/"cases.csv")).create_view("catalog")
        con.read_csv(str(support/"scales.csv")).create_view("scales")
        con.read_csv(str(train_run/"validation_cases.csv")).create_view("old")
        con.read_parquet(str(cases_dir/"truth.parquet")).create_view("raw_truth")
        con.execute("create view val as select * from catalog where split='val'")
        con.execute("create view truth as select t.* from raw_truth t join val using(case_id)")
        # A full key comparison verifies split, target, duration, level and all hidden ticks.
        con.execute(f"""create view expected as select c.case_id,c.meter_id,c.n_bins,t.bin_us,l.level_pct
                        from val c,lateral range(c.start_us,c.start_us+c.n_bins*{BIN},{BIN}) t(bin_us),
                        (values(0),(50),(100)) l(level_pct)""")
        keys = "case_id,meter_id,n_bins,bin_us,level_pct"
        mismatches = con.execute(f"""select count(*) from
            ((select {keys} from expected except all select {keys} from p) union all
             (select {keys} from p except all select {keys} from expected))""").fetchone()[0]
        checks.check("prediction keys exactly match T18 val and T19 levels",0,mismatches,"predictions.parquet")
        con.execute("""create temp table new_scores as
            select meter_id,case_id,n_bins,level_pct,method,avg(abs(pred_w-ref_w)) mae_w,
                   avg(abs(pred_w-ref_w))/any_value(scale_w) nmae,
                   abs(sum(pred_w-ref_w))*0.25/1000 abs_energy_kwh
            from (unpivot p on Linear,PCHIP,SeasonalAdjusted,RidgeResidual,BoostResidual into name method value pred_w)
            join truth using(case_id,bin_us) join scales using(meter_id)
            group by all""")
        delta=con.execute("""select max(abs(n.mae_w-o.mae_w)) from new_scores n join old o using(case_id)
                             where n.method='Linear' and o.candidate='Linear'""").fetchone()[0]
        checks.check("Linear reproduces T20 case MAE within 1e-8 W",True,delta<=1e-8,"validation_cases.csv")
        sel = read_json(train_run/"selection.json")
        blend = [(int(n),f"Blend_{a:g}") for n,a in sel["blend_alpha"].items()]
        con.execute("create temp table chosen(n_bins integer,candidate varchar)")
        con.executemany("insert into chosen values (?,?)",blend)
        con.execute("""create temp table scores as select meter_id,case_id,n_bins,level_pct,method,mae_w,nmae from new_scores
            union all select meter_id,case_id,n_bins,l.pct,'Seasonal',mae_w,nmae from old,(values(0),(50),(100)) l(pct)
                where candidate='Seasonal'
            union all select meter_id,case_id,n_bins,l.pct,'Blend',mae_w,nmae from old join chosen using(n_bins,candidate),
                (values(0),(50),(100)) l(pct)
            union all select meter_id,case_id,n_bins,level_pct,'ExtraTrees',mae_w,nmae from old where candidate=?""",
            [tree_name(sel["tree_params"])])
        missing = con.execute("""select count(*) from (select case_id,level_pct from scores group by all
                    having count(*)<>8 or count(distinct method)<>8 or count(nmae)<>8)""").fetchone()[0]
        checks.check("eight paired methods have finite scores",0,missing,"validation_groups.csv")
        con.execute("create temp table subsets(label varchar, omitted varchar)")
        con.executemany("insert into subsets values (?,?)",[("all",None)]+[("without_"+m,m) for m in ext["sensitivity_exclude_each"]])
        tolerance = read_json(support/"evaluation_config.json")["tolerance"]
        con.execute("""create temp table grouped as
            with per_meter as (
                select label,n_bins,level_pct,method,meter_id,count(*) cases,
                       avg(s.nmae) nmae,avg(s.mae_w) mae,avg(s.nmae-l.nmae) paired_delta,
                       count(*) filter(where l.mae_w-s.mae_w > ? + ? * abs(l.mae_w)) wins
                from scores s join (select case_id,level_pct,nmae,mae_w from scores where method='Linear') l
                using(case_id,level_pct) cross join subsets where omitted is null or meter_id<>omitted group by all)
            select label,n_bins,level_pct,method,sum(cases)::int cases,count(*) meters,avg(nmae) nmae,
                   avg(mae) mae_w,avg(paired_delta) paired_delta_nmae,sum(wins)::int wins
            from per_meter group by all""",[tolerance["absolute"],tolerance["relative"]])
        tables={"validation_cases":"select * from new_scores order by meter_id,case_id,level_pct,method",
                "validation_groups":"select * from grouped order by label,n_bins,level_pct,nmae,method",
                "comparison":"""select label,method,count(*) as duration_level_groups,avg(nmae) nmae,
                             avg(paired_delta_nmae) paired_delta_nmae from grouped group by all order by label,nmae,method"""}
        for name,query in tables.items():
            con.sql(query).write_csv(str(run.path/f"{name}.csv"),header=True)
        run.info.update(validation_cases=con.sql("select count(*) from val").fetchone()[0],
                        prediction_rows=con.sql("select count(*) from p").fetchone()[0],
                        max_linear_mae_disagreement_w=delta)
    finally:
        con.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",required=True,type=Path)
    parser.add_argument("--prior")
    for arg,path in {"config":"configs/evaluation_v3_1.json","experiment":"configs/extension_e01.json",
                     "support":"runs/t19_support","cases":"runs/t18_cases","full":"runs/t14_full",
                     "training":"runs/t20_training"}.items():
        parser.add_argument("--"+arg,type=Path,default=Path(path))
    args = parser.parse_args()
    with Run(args.run,"E01",prior=args.prior) as run, threadpool_limits(limits=1):
        run.info["command"] = [sys.executable,"-m","honda.phase3_extension",*sys.argv[1:]]
        checks = Checks(run.path/"checks.json")
        support,cases,panel,cfg = inputs(run,checks,args)
        training = completed_input(run,args.training,"T20",["model_lock.json","validation_cases.csv","selection.json","profiles.json"])
        lineage = {x["manifest_sha256"] for x in read_json(training/"run_manifest.json")["inputs"].values()}
        for p in (support,cases,panel.parent):
            checks.check(f"T20 upstream {p.name}",True,run.info["inputs"][str(p)]["manifest_sha256"] in lineage,p)
        path = run.path/"experiment.json"
        copyfile(args.experiment,path)
        ext = read_json(path)
        checks.check("v3.1 protocol pinned",ext["evaluation_config_sha256"],run.info["config_sha256"],path.name)
        checks.check("registered domains",["fit","val"],[ext["training_split"],ext["evaluation_split"]],path.name)
        run.info.update(experiment_sha256=sha256(path),scipy=version("scipy"))
        run.save()
        prediction_stage(run,cases,support,panel,cfg,ext,training)
        score_stage(run,checks,support,cases,training,ext)
        size = sum(p.stat().st_size for p in run.path.rglob("*") if p.is_file())
        checks.check("run artifacts within budget",True,size<=cfg["budget"]["artifact_cap_mib_per_run"]*2**20,"run_manifest.json")


if __name__ == "__main__":
    main()
