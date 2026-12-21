"""Evaluate locked T20 or E01 methods on the Q4 case catalog, without fitting."""
from collections import defaultdict
from importlib.metadata import version
from shutil import copyfile
from time import perf_counter

import duckdb
import joblib
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits

from .phase3_cases import read_rows
from .phase3_coverage import validate_v3_config
from .phase3_extension import LEVELS, NEW, pchip, residual_inputs, seasonal_shape
from .phase3_features import blend_prediction, case_input, case_values, tree_prediction
from .phase3_support import valid_panel
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows

PRED = pa.schema([("case_id",pa.string()), ("meter_id",pa.string()), ("n_bins",pa.int32()),
                  ("level_pct",pa.int8()), ("method",pa.string()), ("bin_us",pa.int64()),
                  ("pred_w",pa.float64()), ("fallback",pa.string()), ("missing_reason",pa.string())])


def verify_inputs(run, checks, args, extension):
    cases = completed_input(run,args.cases,"T18",["cases.csv","masked.parquet","truth.parquet"])
    support = completed_input(run,args.support,"T19",["masks.parquet","scales.csv","support_graph.csv"])
    full = completed_input(run,args.full,"T14",["panel","predictions.csv"])
    names = ["model_lock.json","profiles.json","selection.json","evaluation_config.json","model_index.json","models"]
    train = completed_input(run,args.training,"T20",names)
    lock = read_json(train/"model_lock.json")
    upstream = {v["manifest_sha256"] for v in lock["inputs"].values()}
    for p in (cases,support,full):
        checks.check("T20 lineage "+p.name,True,run.info["inputs"][str(p)]["manifest_sha256"] in upstream,p)
    for name,h in lock["files"].items():
        checks.check("T20 lock "+name,h,sha256(train/name),name)
    checks.check("T20 environment",lock["packages"],{p:version(p) for p in lock["packages"]},train)
    model_run = train
    if extension:
        model_run = completed_input(run,args.extension,"E01",["experiment.json","model_index.json","models","checks.json"])
        manifest = read_json(model_run/"run_manifest.json")
        copyfile(args.test_protocol,run.path/"transfer_protocol.json")
        protocol = read_json(run.path/"transfer_protocol.json")
        checks.check("registered E02 parents and methods",
                     [protocol["e01_manifest_sha256"],protocol["t20_lock_sha256"],protocol["methods"],protocol["split"],protocol["sensitivity_exclude_each"]],
                     [sha256(model_run/"run_manifest.json"),sha256(train/"model_lock.json"),["Linear",*NEW],"test",["H1.Z20","H2.Z62"]],"transfer_protocol.json")
        run.info["transfer_protocol_sha256"] = sha256(run.path/"transfer_protocol.json")
        parents = {v["manifest_sha256"] for v in manifest["inputs"].values()}
        checks.check("E01/T20 lineage",True,run.info["inputs"][str(train)]["manifest_sha256"] in parents,model_run)
        checks.check("E01 config",manifest["experiment_sha256"],sha256(model_run/"experiment.json"),model_run)
        checks.check("E01 validation checks",True,all(c["status"]=="PASS" for c in read_json(model_run/"checks.json")),model_run)
    snapshot = run.path/"evaluation_config.json"
    copyfile(train/snapshot.name,snapshot)
    checks.check("evaluation config",sha256(snapshot),sha256(args.config),snapshot.name)
    cfg = read_json(snapshot)
    methods = ["Linear",*NEW] if extension else cfg["methods"]
    run.info.update(config_sha256=sha256(snapshot),packages=lock["packages"],methods=methods,split="test")
    run.save()
    return cases,support,full,train,model_run,cfg,methods


def load_model(folder, entry):
    path = folder/entry["file"]
    if sha256(path) != entry["sha256"]:
        raise ValueError(f"Model index checksum mismatch: {path}")
    return joblib.load(path)


def predict_meter(writer, rows, ranked, series, masks, snapshot, profiles, scales, alphas, folder, extension, costs, contexts, origin):
    m = rows[0]["meter_id"]
    medians = {d:profiles[d]["meter"] for d in ranked}
    views = [case_input(r,contexts,ranked,series,origin,medians,masks,profiles[m]) for r in rows]
    linear = np.concatenate([v.linear for v in views])
    names = np.repeat([v.cid for v in views],[v.n for v in views])
    lengths = np.repeat([v.n for v in views],[v.n for v in views])
    times = np.concatenate([v.start+np.arange(v.n)*BIN for v in views])
    size = len(times)
    base = dict(case_id=names,meter_id=[m]*size,n_bins=lengths,bin_us=times)
    def emit(method, level, values, reasons, missing="no_history"):
        present = np.isfinite(values)
        data = dict(base,method=[method]*size,level_pct=np.full(size,level),
                    pred_w=pa.array(values,mask=~present),fallback=reasons,
                    missing_reason=np.where(present,"",missing))
        writer.write_table(pa.Table.from_pydict(data,schema=PRED))

    clear = [""]*size
    temporal = {"Linear":(linear,clear)}
    if extension:
        shapes = [seasonal_shape(v,profiles[m]) for v in views]
        adjusted = np.concatenate(shapes)
        temporal["PCHIP"] = (np.concatenate([pchip(v,contexts[v.cid]) for v in views]),
                             np.repeat(["only_two_edges" if len(contexts[v.cid])==2 else "" for v in views],[v.n for v in views]))
        temporal["SeasonalAdjusted"] = (linear+np.nan_to_num(adjusted),np.where(np.isfinite(adjusted),"","no_history"))
        views = [residual_inputs(v,s,scales[m],ranked,medians,scales) for v,s in zip(views,shapes)]
        methods = {name:snapshot.get(name) for name in NEW[-2:]}
    else:
        seasonal = np.concatenate([v.seasonal for v in views])
        levels = np.concatenate([v.seasonal_source for v in views])
        temporal["Seasonal"] = (seasonal,np.where(np.isin(levels,["slot","meter"]),levels,""))
        temporal["Blend"] = (np.concatenate([blend_prediction(v.linear,v.seasonal,alphas[str(v.n)]) for v in views]),
                             np.concatenate([np.where(np.ones(v.n,bool),"no_val_weight","") if alphas[str(v.n)] is None
                                             else np.where(np.isfinite(v.seasonal),"","no_seasonal") for v in views]))
        methods = {"ExtraTrees":snapshot if "file" in snapshot else None}
    for method,(values,reasons) in temporal.items():
        for level in LEVELS:
            emit(method,level,values,reasons)
    for name,entry in methods.items():
        model = load_model(folder,entry) if entry else None
        reason = "" if entry else snapshot.get("reason") or snapshot.get("fallback_reason") or "no_fit_cases"
        for level in LEVELS:
            x = np.concatenate([v.features[level] for v in views])
            start = perf_counter()
            values = tree_prediction(model,scales[m],x,linear)
            if extension and model is not None:
                values += linear
            costs.append((m,name,level,size,perf_counter()-start))
            emit(name,level,values,[reason]*size)


def predict(run,cases,support,panel,train,folder,cfg,extension):
    start,end = validate_v3_config(cfg)["test"]
    profiles = read_json(train/"profiles.json")
    alphas = read_json(train/"selection.json")["blend_alpha"]
    index = read_json(folder/"model_index.json")
    scales = {r["meter_id"]:float(r["scale_w"]) if r["scale_w"] else None for r in read_rows(support/"scales.csv")}
    ranked = defaultdict(list)
    for r in read_rows(support/"support_graph.csv"):
        ranked[r["meter_id"]].append(r["donor_id"])
    catalog = defaultdict(list)
    for r in read_rows(cases/"cases.csv"):
        if r["split"]=="test":
            catalog[r["meter_id"]].append(r)
    table = pq.read_table(support/"masks.parquet",columns=["case_id","level_pct","masked_donors"],
                          filters=[("split","=","test")])
    masks = {(r["case_id"],r["level_pct"]):set(r["masked_donors"]) for r in table.to_pylist()}
    series = {}
    for donor in sorted({d for m in catalog for d in ranked[m]}):
        values = np.full((end-start)//BIN,np.nan)
        ticks,power = (c.to_numpy() for c in valid_panel(panel/f"{donor}.parquet",(start,end),["bin_us","power_w"]).columns)
        values[(ticks-start)//BIN] = power
        series[donor] = values
    costs = []
    with pq.ParquetWriter(run.path/"predictions.parquet",PRED,compression="zstd") as writer:
        for m,rows in sorted(catalog.items()):
            entry = index.get(m,{"reason":"no_fit_cases"})
            if entry.get("donors",ranked[m])!=ranked[m] or entry.get("scale_w",scales[m])!=scales[m]:
                raise ValueError(f"Mismatch in locked features for {m}")
            contexts = case_values(cases/"masked.parquet",rows,"observed_w",True)
            donor_inputs = {d:series[d] for d in ranked[m]}
            predict_meter(writer,rows,ranked[m],donor_inputs,masks,entry,profiles,scales,alphas,folder,extension,costs,contexts,start)
    csv_rows(run.path/"inference_cost.csv",("meter_id","model","level_pct","bins","predict_seconds"),costs)


def case_scores(con):
    con.execute("""create temp table cases_scored as
        with errors as (
            select p.*,sc.scale_w,t.ref_w,p.pred_w-t.ref_w err
            from pred p join truth t using(case_id,bin_us) join scales sc using(meter_id)
        ), c as (
            select meter_id,case_id,n_bins,level_pct,method,
              count(err)=n_bins as complete,
              case when count(err)=n_bins then avg(abs(err)) end mae_w,
              case when count(err)=n_bins then abs(sum(err))*.25/1000 end abs_energy_kwh,
              any_value(scale_w) scale_w, count(*) filter(where fallback<>'') fallback_bins,
              string_agg(distinct nullif(fallback,''),',' order by nullif(fallback,'')) fallback,
              string_agg(distinct nullif(missing_reason,''),',' order by nullif(missing_reason,'')) missing_reason
            from errors group by meter_id,case_id,n_bins,level_pct,method)
        select *,mae_w/scale_w nmae,bool_and(complete) over(partition by case_id,level_pct) paired from c""")


def aggregate_tables(con, lengths, methods, excluded):
    con.execute("create temp table sample(scope varchar,omit varchar)")
    con.executemany("insert into sample values (?,?)",[("all",None)]+[("without_"+m,m) for m in excluded])
    con.execute("create temp table grid(n_bins int,level_pct int,method varchar)")
    con.executemany("insert into grid values (?,?,?)",[(n,l,m) for n in lengths for l in LEVELS for m in methods])
    con.execute("""create temp view by_meter as select scope,n_bins,level_pct,method,meter_id,
        count(*) cases,count(*) filter(where complete) predicted,count(*) filter(where paired) paired_cases,
        count(nmae) filter(where paired) nmae_cases,count(*) filter(where fallback_bins>0) fallback_cases,
        sum(fallback_bins) fallback_bins,avg(mae_w) filter(where paired) mae_w,
        avg(nmae) filter(where paired) nmae,avg(abs_energy_kwh) filter(where paired) abs_energy_kwh
        from cases_scored cross join sample where omit is null or meter_id<>omit group by all""")
    con.execute("""create temp view totals as select s.scope,g.*,coalesce(sum(cases),0)::int cases,count(b.meter_id) meters,
        coalesce(sum(predicted),0)::int predicted,coalesce(sum(paired_cases),0)::int paired_cases,
        count(*) filter(where paired_cases>0) paired_meters,coalesce(sum(nmae_cases),0)::int nmae_cases,
        coalesce(sum(fallback_cases),0)::int fallback_cases,coalesce(sum(fallback_bins),0)::int fallback_bins,
        sum(predicted)/nullif(sum(cases),0) prediction_rate,avg(mae_w) meter_mae_w,avg(nmae) meter_nmae,
        avg(abs_energy_kwh) meter_abs_energy_kwh,sum(mae_w*paired_cases)/nullif(sum(paired_cases),0) case_mae_w,
        sum(nmae*nmae_cases)/nullif(sum(nmae_cases),0) case_nmae,
        sum(abs_energy_kwh*paired_cases)/nullif(sum(paired_cases),0) case_abs_energy_kwh,
        case when count(b.meter_id)=0 then 'no_selected_cases' when sum(paired_cases)=0 then 'no_common_scores' end reason
        from grid g cross join sample s left join by_meter b on b.scope=s.scope and b.n_bins=g.n_bins
        and b.level_pct=g.level_pct and b.method=g.method group by all""")
    con.execute("""create temp view deltas as select c.meter_id,c.case_id,c.n_bins,c.level_pct,c.method,
        m.removed_cells>0 changed,c.complete and b.complete both_predicted,c.fallback_bins,
        case when m.removed_cells>0 and c.paired and b.paired then c.nmae-b.nmae end delta_mask_nmae,
        case when c.paired then c.nmae-l.nmae end delta_linear_nmae
        from cases_scored c join cases_scored b on b.case_id=c.case_id and b.method=c.method and b.level_pct=0
        join cases_scored l on l.case_id=c.case_id and l.method='Linear' and l.level_pct=c.level_pct
        join masks m on m.case_id=c.case_id and m.level_pct=c.level_pct""")
    con.execute("""create temp view effects as with m as (
        select scope,n_bins,level_pct,method,meter_id,count(*) total,count(*) filter(where changed) changed_cases,
        count(delta_mask_nmae) scored_pairs,avg(delta_mask_nmae) delta
        from deltas cross join sample where level_pct>0 and (omit is null or meter_id<>omit) group by all)
        select s.scope,g.*,coalesce(sum(total),0)::int cases,coalesce(sum(changed_cases),0)::int changed_cases,
        coalesce(sum(scored_pairs),0)::int scored_pairs,count(delta) scored_meters,avg(delta) meter_delta_nmae,
        sum(delta*scored_pairs)/nullif(sum(scored_pairs),0) case_delta_nmae
        from grid g cross join sample s left join m on m.scope=s.scope and m.n_bins=g.n_bins and m.method=g.method
        and m.level_pct=g.level_pct where g.level_pct>0 group by all""")


def score(run,checks,cases,support,full,cfg,methods,extension):
    with duckdb.connect(config={"threads":2,"memory_limit":"1GB"}) as con:
        con.read_parquet(str(run.path/"predictions.parquet")).create_view("pred")
        con.read_csv(str(cases/"cases.csv")).create_view("catalog")
        con.read_parquet(str(cases/"truth.parquet")).create_view("all_truth")
        con.read_parquet(str(support/"masks.parquet")).create_view("all_masks")
        con.read_csv(str(support/"scales.csv")).create_view("scales")
        con.execute("create temp view test as select * from catalog where split='test'")
        con.execute("create temp view masks as select * from all_masks where split='test'")
        con.execute("create temp view truth as select t.* from all_truth t join test using(case_id)")
        con.execute("create table methods(method varchar primary key)")
        con.executemany("insert into methods values (?)",[(m,) for m in methods])
        con.execute(f"""create temp view ticks as select case_id,meter_id,n_bins,i.bin_us
            from test,lateral range(start_us,start_us+n_bins*{BIN},{BIN}) i(bin_us)""")
        def check_set(name, query1, query2):
            count = con.sql(f"select count(*) from (({query1} except all {query2}) union all ({query2} except all {query1}))").fetchone()[0]
            checks.check(name,0,count,"predictions.parquet")
        check_set("exact truth keys", "select case_id,bin_us from truth","select case_id,bin_us from ticks")
        check_set("exact mask keys","select case_id,level_pct from masks",
                  "select case_id,l from test,(values(0),(50),(100)) levels(l)")
        cols = "case_id,meter_id,n_bins,bin_us,method,level_pct"
        check_set("exact prediction keys",f"select {cols} from pred",
                  f"select {cols} from ticks cross join methods join masks using(case_id,meter_id,n_bins)")
        invalid = con.sql("""select count(*) from pred where (pred_w is null and missing_reason='')
                             or (pred_w is not null and (not isfinite(pred_w) or missing_reason<>''))""").fetchone()[0]
        checks.check("finite predictions or explained missing",0,invalid,"predictions.parquet")
        checks.check("finite scoring truth",0,con.sql("select count(*) from truth where ref_w is null or not isfinite(ref_w)").fetchone()[0],"truth.parquet")
        case_scores(con)
        temporal = ["Linear","PCHIP","SeasonalAdjusted"] if extension else ["Linear","Seasonal","Blend"]
        for method in temporal:
            changed = con.execute("""select count(*) from pred p join pred b using(case_id,bin_us,method)
                where b.level_pct=0 and p.method=? and p.pred_w is distinct from b.pred_w""",[method]).fetchone()[0]
            checks.check(method+" invariant by mask",0,changed,"predictions.parquet")
        con.read_csv(str(full/"predictions.csv")).create_view("legacy")
        old = "select case_id,bin_us,pred_w from legacy where method='Linear'"
        cur = "select case_id,bin_us,pred_w from pred where method='Linear' and level_pct=0 and n_bins in (1,4,24)"
        check_set("T14 Linear keys",f"select case_id,bin_us from ({old})",f"select case_id,bin_us from ({cur})")
        discrepancy = con.sql(f"select max(abs(a.pred_w-b.pred_w)) from ({old}) a join ({cur}) b using(case_id,bin_us)").fetchone()[0]
        checks.check("T14 Linear matches within W tolerance",True,discrepancy<=cfg["tolerance"]["absolute"],"predictions.parquet")
        aggregate_tables(con,cfg["gap_bins"],methods,["H1.Z20","H2.Z62"] if extension else ["H1.Z20"])
        for file,table in (("case_scores","cases_scored"),("mask_deltas","deltas"),("by_meter","by_meter"),
                           ("summary","totals"),("mask_effect","effects")):
            con.sql(f"select * from {table} order by all").write_csv(str(run.path/(file+".csv")),header=True)
        con.sql("""select scope,method,count(meter_nmae) as scored_groups,avg(meter_nmae) equal_group_nmae
                   from totals group by all order by scope,equal_group_nmae,method""").write_csv(str(run.path/"comparison.csv"),header=True)
        run.info.update(test_cases=con.sql("select count(*) from test").fetchone()[0],
                        test_meters=con.sql("select count(distinct meter_id) from test").fetchone()[0],
                        prediction_rows=con.sql("select count(*) from pred").fetchone()[0],max_t14_linear_delta_w=discrepancy)


def run_test(run,checks,args):
    extension = args.task=="E02"
    cases,support,full,train,model_run,cfg,methods = verify_inputs(run,checks,args,extension)
    with threadpool_limits(limits=1):
        predict(run,cases,support,full/"panel",train,model_run,cfg,extension)
    score(run,checks,cases,support,full,cfg,methods,extension)
