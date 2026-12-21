"""T22 end-to-end Phase 3 reproduction, independent score audit, and resource consolidation."""
import argparse
from collections import defaultdict
from datetime import datetime
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import resource
from shutil import copyfile
import signal
import socket
import subprocess
import sys
from time import monotonic, perf_counter, sleep

import duckdb
import joblib
import numpy as np
import pandas as pd
import psutil
import pyarrow.parquet as pq
from threadpoolctl import threadpool_limits

from .phase3_cases import read_rows
from .phase3_coverage import validate_v3_config
from .phase3_extension import LEVELS, NEW, pchip, residual_inputs, seasonal_shape
from .phase3_features import blend_prediction, case_input, case_values, tree_prediction
from .phase3_support import valid_panel
from .quality_workflow import tree_rss
from .run import completed_input, read_json, sha256, write_json
from .source import BIN, csv_rows

CORE_METHODS = ("Linear", "Seasonal", "Blend", "ExtraTrees")
ALL_METHODS = (*CORE_METHODS, *NEW)
T21_KEYS = {
    "case_scores.csv": ["meter_id", "case_id", "n_bins", "level_pct", "method"],
    "mask_deltas.csv": ["meter_id", "case_id", "n_bins", "level_pct", "method"],
    "by_meter.csv": ["scope", "n_bins", "level_pct", "method", "meter_id"],
    "summary.csv": ["scope", "n_bins", "level_pct", "method"],
    "mask_effect.csv": ["scope", "n_bins", "level_pct", "method"],
    "comparison.csv": ["scope", "method"],
}
T20_VAL_KEYS = {
    "validation_cases.csv": ["meter_id", "case_id", "n_bins", "level_pct", "candidate"],
    "validation_groups.csv": ["candidate", "n_bins", "level_pct"],
}
E01_VAL_KEYS = {
    "validation_cases.csv": ["meter_id", "case_id", "n_bins", "level_pct", "method"],
    "validation_groups.csv": ["label", "n_bins", "level_pct", "method"],
    "comparison.csv": ["label", "method"],
}


def host_info():
    cpu = platform.processor()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    packages = {}
    for name in ("numpy", "pandas", "scipy", "scikit-learn", "joblib", "pyarrow", "duckdb", "psutil", "streamlit"):
        try:
            packages[name] = version(name)
        except Exception:
            packages[name] = None
    return {
        "host": socket.gethostname(),
        "cpu": cpu,
        "logical_cpus": os.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "platform": platform.platform(),
        "python": sys.version,
        "packages": packages,
    }


def dir_stats(path):
    files = [p for p in Path(path).rglob("*") if p.is_file() and "scratch" not in p.relative_to(path).parts]
    return len(files), sum(p.stat().st_size for p in files)


def manifest_wall_seconds(path):
    manifest = read_json(Path(path) / "run_manifest.json")
    return (datetime.fromisoformat(manifest["ended_utc"]) - datetime.fromisoformat(manifest["started_utc"])).total_seconds()


def run_monitored(command, log_path, rss_limit_bytes, sample_s=0.1, cwd=None):
    env = os.environ.copy()
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    src_path = str(Path(__file__).resolve().parents[1])
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src_path if not existing else f"{src_path}:{existing}"
    started = monotonic()
    peak_rss = 0
    samples = 0
    budget_hit = None
    with Path(log_path).open("wb") as log:
        child = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT,
            cwd=cwd, env=env, start_new_session=True,
        )
        proc = psutil.Process(child.pid)
        try:
            while child.poll() is None:
                rss = tree_rss(proc)
                peak_rss = max(peak_rss, rss)
                samples += 1
                if rss_limit_bytes and rss > rss_limit_bytes:
                    budget_hit = {
                        "resource": "tree_rss_bytes",
                        "observed": rss,
                        "limit": rss_limit_bytes,
                    }
                    os.killpg(child.pid, signal.SIGKILL)
                    break
                sleep(sample_s)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
            exit_code = child.wait()
    wall = monotonic() - started
    return {
        "command": command,
        "wall_seconds": wall,
        "peak_tree_rss_bytes": peak_rss,
        "samples": samples,
        "exit_code": exit_code,
        "budget_hit": budget_hit,
        "log_file": str(log_path),
    }


def compare_csv(path_a, path_b, key_cols, tol, label):
    df_a = pd.read_csv(path_a, float_precision="round_trip", keep_default_na=True, low_memory=False)
    df_b = pd.read_csv(path_b, float_precision="round_trip", keep_default_na=True, low_memory=False)
    if list(df_a.columns) != list(df_b.columns):
        return {
            "artifact": label, "comparison_type": "csv_tolerance",
            "rows_baseline": len(df_a), "rows_repro": len(df_b),
            "exact_match": False, "within_tolerance": False,
            "max_abs_diff": None, "max_rel_diff": None,
            "notes": f"columns differ: {list(df_a.columns)} vs {list(df_b.columns)}",
        }
    exact_sha = sha256(path_a) == sha256(path_b)
    if exact_sha:
        return {
            "artifact": label, "comparison_type": "csv_exact_sha256",
            "rows_baseline": len(df_a), "rows_repro": len(df_b),
            "exact_match": True, "within_tolerance": True,
            "max_abs_diff": 0.0, "max_rel_diff": 0.0, "notes": "exact SHA-256 match",
        }
    if len(df_a) != len(df_b):
        return {
            "artifact": label, "comparison_type": "csv_tolerance",
            "rows_baseline": len(df_a), "rows_repro": len(df_b),
            "exact_match": False, "within_tolerance": False,
            "max_abs_diff": None, "max_rel_diff": None,
            "notes": f"row count mismatch: {len(df_a)} vs {len(df_b)}",
        }
    for k in key_cols:
        if df_a[k].dtype == object or df_b[k].dtype == object:
            df_a[k] = df_a[k].fillna("").astype(str)
            df_b[k] = df_b[k].fillna("").astype(str)
    merged = df_a.merge(df_b, on=key_cols, how="outer", suffixes=("_a", "_b"), indicator=True)
    unmatched = int((merged["_merge"] != "both").sum())
    if unmatched or len(merged) != len(df_a):
        return {
            "artifact": label, "comparison_type": "csv_tolerance",
            "rows_baseline": len(df_a), "rows_repro": len(df_b),
            "exact_match": False, "within_tolerance": False,
            "max_abs_diff": None, "max_rel_diff": None,
            "notes": f"key mismatch: unmatched={unmatched}, merged={len(merged)}",
        }
    max_abs, max_rel = 0.0, 0.0
    violations = []
    for col in df_a.columns:
        if col in key_cols:
            continue
        sa, sb = merged[f"{col}_a"], merged[f"{col}_b"]
        if pd.api.types.is_bool_dtype(sa) and pd.api.types.is_bool_dtype(sb):
            if not sa.equals(sb):
                violations.append(f"{col}:bool_diff")
        elif pd.api.types.is_numeric_dtype(sa) and pd.api.types.is_numeric_dtype(sb):
            va, vb = sa.to_numpy(dtype=float), sb.to_numpy(dtype=float)
            ok = np.isclose(va, vb, rtol=tol["relative"], atol=tol["absolute"], equal_nan=True)
            if not ok.all():
                violations.append(f"{col}:n={int((~ok).sum())}")
            both = np.isfinite(va) & np.isfinite(vb)
            if both.any():
                diff = np.abs(va[both] - vb[both])
                max_abs = max(max_abs, float(diff.max()))
                denom = np.maximum(np.abs(va[both]), np.abs(vb[both]))
                nz = denom > 0
                if nz.any():
                    max_rel = max(max_rel, float((diff[nz] / denom[nz]).max()))
        else:
            fa = sa.fillna("").astype(str)
            fb = sb.fillna("").astype(str)
            if not fa.equals(fb):
                violations.append(f"{col}:str_diff")
    return {
        "artifact": label, "comparison_type": "csv_tolerance",
        "rows_baseline": len(df_a), "rows_repro": len(df_b),
        "exact_match": (not violations) and max_abs == 0.0,
        "within_tolerance": not violations,
        "max_abs_diff": max_abs, "max_rel_diff": max_rel,
        "notes": "exact values (CSV formatting differs)" if not violations and max_abs == 0.0
        else ("within tolerance" if not violations else "; ".join(violations)),
    }


def compare_long_predictions(path_a, path_b, tol, label):
    """Compare long-format predictions.parquet (T21 or E02) across every key and method."""
    with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as con:
        con.read_parquet(str(path_a)).create_view("a")
        con.read_parquet(str(path_b)).create_view("b")
        na = con.sql("select count(*) from a").fetchone()[0]
        nb = con.sql("select count(*) from b").fetchone()[0]
        unmatched = con.sql("""
            select count(*) from a full outer join b
            using (case_id, meter_id, n_bins, level_pct, method, bin_us)
            where a.case_id is null or b.case_id is null
        """).fetchone()[0]
        meta_diff = con.sql("""
            select count(*) from a join b
            using (case_id, meter_id, n_bins, level_pct, method, bin_us)
            where coalesce(a.fallback,'') <> coalesce(b.fallback,'')
               or coalesce(a.missing_reason,'') <> coalesce(b.missing_reason,'')
               or (a.pred_w is null) <> (b.pred_w is null)
        """).fetchone()[0]
        per_method = con.execute("""
            select method,
                   count(*) as rows,
                   max(abs(a.pred_w - b.pred_w)) as max_abs_w,
                   max(case when greatest(abs(a.pred_w), abs(b.pred_w)) > 0
                            then abs(a.pred_w - b.pred_w) / greatest(abs(a.pred_w), abs(b.pred_w))
                            else 0.0 end) as max_rel,
                   count(*) filter (where abs(a.pred_w - b.pred_w) > ? + ? * greatest(abs(a.pred_w), abs(b.pred_w))) as viols
            from a join b using (case_id, meter_id, n_bins, level_pct, method, bin_us)
            group by method order by method
        """, [tol["absolute"], tol["relative"]]).fetchall()
    rows = []
    total_viols = unmatched + meta_diff + sum(r[4] for r in per_method)
    overall_abs = max((float(r[2] or 0.0) for r in per_method), default=0.0)
    overall_rel = max((float(r[3] or 0.0) for r in per_method), default=0.0)
    rows.append({
        "artifact": label, "comparison_type": "parquet_predictions_all",
        "rows_baseline": na, "rows_repro": nb,
        "exact_match": total_viols == 0 and overall_abs == 0.0,
        "within_tolerance": total_viols == 0 and na == nb,
        "max_abs_diff": overall_abs, "max_rel_diff": overall_rel,
        "notes": f"unmatched_keys={unmatched}, meta_diff={meta_diff}, value_viols={sum(r[4] for r in per_method)}",
    })
    for method, cnt, max_a, max_r, viols in per_method:
        max_a = float(max_a or 0.0)
        max_r = float(max_r or 0.0)
        rows.append({
            "artifact": f"{label}[{method}]", "comparison_type": "parquet_method_pred_w",
            "rows_baseline": cnt, "rows_repro": cnt,
            "exact_match": viols == 0 and max_a == 0.0,
            "within_tolerance": viols == 0,
            "max_abs_diff": max_a, "max_rel_diff": max_r,
            "notes": f"viols={viols}",
        })
    return rows


def compare_wide_predictions(path_a, path_b, methods, tol, label):
    """Compare wide-format E01 validation predictions.parquet."""
    with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as con:
        con.read_parquet(str(path_a)).create_view("a")
        con.read_parquet(str(path_b)).create_view("b")
        na = con.sql("select count(*) from a").fetchone()[0]
        nb = con.sql("select count(*) from b").fetchone()[0]
        unmatched = con.sql("""
            select count(*) from a full outer join b
            using (case_id, meter_id, n_bins, bin_us, level_pct)
            where a.case_id is null or b.case_id is null
        """).fetchone()[0]
        rows = []
        total_viols = unmatched
        overall_abs, overall_rel = 0.0, 0.0
        for method in methods:
            cnt, max_a, max_r, viols = con.execute(f"""
                select count(*),
                       max(abs(a.{method} - b.{method})),
                       max(case when greatest(abs(a.{method}), abs(b.{method})) > 0
                                then abs(a.{method} - b.{method}) / greatest(abs(a.{method}), abs(b.{method}))
                                else 0.0 end),
                       count(*) filter (where abs(a.{method} - b.{method}) > ? + ? * greatest(abs(a.{method}), abs(b.{method}))
                                        or (a.{method} is null) <> (b.{method} is null))
                from a join b using (case_id, meter_id, n_bins, bin_us, level_pct)
            """, [tol["absolute"], tol["relative"]]).fetchone()
            max_a, max_r = float(max_a or 0.0), float(max_r or 0.0)
            total_viols += viols
            overall_abs = max(overall_abs, max_a)
            overall_rel = max(overall_rel, max_r)
            rows.append({
                "artifact": f"{label}[{method}]", "comparison_type": "parquet_wide_pred_w",
                "rows_baseline": cnt, "rows_repro": cnt,
                "exact_match": viols == 0 and max_a == 0.0,
                "within_tolerance": viols == 0,
                "max_abs_diff": max_a, "max_rel_diff": max_r,
                "notes": f"viols={viols}",
            })
    summary = {
        "artifact": label, "comparison_type": "parquet_wide_all",
        "rows_baseline": na, "rows_repro": nb,
        "exact_match": total_viols == 0 and overall_abs == 0.0 and na == nb,
        "within_tolerance": total_viols == 0 and na == nb,
        "max_abs_diff": overall_abs, "max_rel_diff": overall_rel,
        "notes": f"unmatched_keys={unmatched}, total_viols={total_viols}",
    }
    return [summary, *rows]


def independent_recompute_test(test_run, cases_run, support_run, methods, excluded, tol):
    """Independently recompute case_scores, summary, comparison, and mask_effect in pandas/numpy."""
    cat = pd.read_csv(cases_run / "cases.csv", float_precision="round_trip")
    cat = cat[cat["split"] == "test"].copy()
    scales = pd.read_csv(support_run / "scales.csv", float_precision="round_trip").set_index("meter_id")["scale_w"]
    masks = pd.read_parquet(support_run / "masks.parquet", filters=[("split", "=", "test")])[
        ["case_id", "level_pct", "removed_cells"]
    ]
    truth = pd.read_parquet(cases_run / "truth.parquet").merge(
        cat[["case_id", "meter_id", "n_bins"]], on="case_id", validate="many_to_one"
    )
    parts = []
    for method in methods:
        pred = pq.read_table(
            test_run / "predictions.parquet",
            filters=[("method", "=", method)],
            columns=["case_id", "meter_id", "n_bins", "level_pct", "bin_us", "pred_w", "fallback", "missing_reason"],
        ).to_pandas()
        pred = pred.merge(truth, on=["case_id", "meter_id", "n_bins", "bin_us"], validate="many_to_one")
        pred["err"] = pred["pred_w"] - pred["ref_w"]
        pred["abs_err"] = pred["err"].abs()
        pred["has_fb"] = pred["fallback"].fillna("") != ""
        keys = ["meter_id", "case_id", "n_bins", "level_pct"]
        grp = pred.groupby(keys, as_index=False).agg(
            mae_w=("abs_err", "mean"),
            signed_err=("err", "sum"),
            valid_cnt=("err", "count"),
            fallback_bins=("has_fb", "sum"),
        )
        grp["method"] = method
        grp["complete"] = grp["valid_cnt"] == grp["n_bins"]
        grp.loc[~grp["complete"], "mae_w"] = np.nan
        grp["abs_energy_kwh"] = np.where(grp["complete"], grp["signed_err"].abs() * 0.25 / 1000.0, np.nan)
        grp["scale_w"] = grp["meter_id"].map(scales)
        grp["nmae"] = grp["mae_w"] / grp["scale_w"]
        parts.append(grp)
    scored = pd.concat(parts, ignore_index=True)
    scored["paired"] = scored.groupby(["case_id", "level_pct"])["complete"].transform("all")

    def max_diff_table(exported_name, local_df, join_cols, numeric_cols):
        exp = pd.read_csv(test_run / exported_name, float_precision="round_trip", low_memory=False)
        for k in join_cols:
            if exp[k].dtype == object or local_df[k].dtype == object:
                exp[k] = exp[k].fillna("").astype(str)
                local_df[k] = local_df[k].fillna("").astype(str)
        m = exp.merge(local_df, on=join_cols, validate="one_to_one", suffixes=("_e", "_r"))
        assert len(m) == len(exp) == len(local_df), (exported_name, len(m), len(exp), len(local_df))
        max_abs, max_rel, viols = 0.0, 0.0, 0
        for col in numeric_cols:
            va = m[f"{col}_e"].to_numpy(dtype=float)
            vb = m[f"{col}_r"].to_numpy(dtype=float)
            ok = np.isclose(va, vb, rtol=tol["relative"], atol=tol["absolute"], equal_nan=True)
            viols += int((~ok).sum())
            both = np.isfinite(va) & np.isfinite(vb)
            if both.any():
                d = np.abs(va[both] - vb[both])
                max_abs = max(max_abs, float(d.max()))
                denom = np.maximum(np.abs(va[both]), np.abs(vb[both]))
                nz = denom > 0
                if nz.any():
                    max_rel = max(max_rel, float((d[nz] / denom[nz]).max()))
        return {
            "artifact": f"independent_recompute:{test_run.name}/{exported_name}",
            "comparison_type": "independent_pandas_recompute",
            "rows_baseline": len(exp), "rows_repro": len(local_df),
            "exact_match": viols == 0 and max_abs == 0.0,
            "within_tolerance": viols == 0,
            "max_abs_diff": max_abs, "max_rel_diff": max_rel,
            "notes": f"viols={viols}",
        }

    results = [
        max_diff_table(
            "case_scores.csv", scored,
            ["meter_id", "case_id", "n_bins", "level_pct", "method"],
            ["mae_w", "nmae", "abs_energy_kwh", "scale_w", "fallback_bins"],
        )
    ]
    scoped_frames = [scored.assign(scope="all")]
    for omit in excluded:
        scoped_frames.append(scored[scored["meter_id"] != omit].assign(scope=f"without_{omit}"))
    all_scoped = pd.concat(scoped_frames, ignore_index=True)
    paired_only = all_scoped[all_scoped["paired"]].copy()
    by_meter = paired_only.groupby(["scope", "n_bins", "level_pct", "method", "meter_id"], as_index=False).agg(
        paired_cases=("case_id", "count"),
        mae_w=("mae_w", "mean"),
        nmae=("nmae", "mean"),
        abs_energy_kwh=("abs_energy_kwh", "mean"),
    )
    summary_m = by_meter.groupby(["scope", "n_bins", "level_pct", "method"], as_index=False).agg(
        paired_cases=("paired_cases", "sum"),
        paired_meters=("meter_id", "nunique"),
        meter_mae_w=("mae_w", "mean"),
        meter_nmae=("nmae", "mean"),
        meter_abs_energy_kwh=("abs_energy_kwh", "mean"),
    )
    summary_c = paired_only.groupby(["scope", "n_bins", "level_pct", "method"], as_index=False).agg(
        case_mae_w=("mae_w", "mean"),
        case_nmae=("nmae", "mean"),
        case_abs_energy_kwh=("abs_energy_kwh", "mean"),
    )
    summary = summary_m.merge(summary_c, on=["scope", "n_bins", "level_pct", "method"], validate="one_to_one")
    exp_summary = pd.read_csv(test_run / "summary.csv", float_precision="round_trip", low_memory=False)
    exp_summary_nonempty = exp_summary[exp_summary["paired_cases"] > 0]
    results.append(
        max_diff_table(
            "summary.csv", summary,
            ["scope", "n_bins", "level_pct", "method"],
            ["paired_cases", "paired_meters", "meter_mae_w", "meter_nmae", "meter_abs_energy_kwh",
             "case_mae_w", "case_nmae", "case_abs_energy_kwh"],
        ) if len(exp_summary_nonempty) == len(exp_summary) else {
            "artifact": f"independent_recompute:{test_run.name}/summary.csv",
            "comparison_type": "independent_pandas_recompute",
            "rows_baseline": len(exp_summary_nonempty), "rows_repro": len(summary),
            "exact_match": len(exp_summary_nonempty) == len(summary),
            "within_tolerance": len(exp_summary_nonempty) == len(summary)
            and np.allclose(
                exp_summary_nonempty.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_nmae"].to_numpy(dtype=float),
                summary.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_nmae"].to_numpy(dtype=float),
                rtol=tol["relative"], atol=tol["absolute"], equal_nan=True,
            ),
            "max_abs_diff": float(np.nanmax(np.abs(
                exp_summary_nonempty.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_nmae"].to_numpy(dtype=float)
                - summary.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_nmae"].to_numpy(dtype=float)
            ))) if len(summary) else 0.0,
            "max_rel_diff": 0.0,
            "notes": f"empty_groups={len(exp_summary) - len(exp_summary_nonempty)}",
        }
    )
    comp = summary.groupby(["scope", "method"], as_index=False).agg(
        scored_groups=("meter_nmae", "count"),
        equal_group_nmae=("meter_nmae", "mean"),
    )
    results.append(
        max_diff_table("comparison.csv", comp, ["scope", "method"], ["scored_groups", "equal_group_nmae"])
    )
    with_mask = scored.merge(masks, on=["case_id", "level_pct"], validate="many_to_one")
    base0 = scored[scored["level_pct"] == 0][["case_id", "method", "nmae", "paired"]].rename(
        columns={"nmae": "nmae0", "paired": "paired0"}
    )
    with_mask = with_mask.merge(base0, on=["case_id", "method"], validate="many_to_one")
    with_mask["delta_mask_nmae"] = np.where(
        (with_mask["removed_cells"] > 0) & with_mask["paired"] & with_mask["paired0"],
        with_mask["nmae"] - with_mask["nmae0"],
        np.nan,
    )
    eff_parts = [with_mask[with_mask["level_pct"] > 0].assign(scope="all")]
    for omit in excluded:
        eff_parts.append(with_mask[(with_mask["level_pct"] > 0) & (with_mask["meter_id"] != omit)].assign(scope=f"without_{omit}"))
    eff_all = pd.concat(eff_parts, ignore_index=True)
    pm = eff_all.groupby(["scope", "n_bins", "level_pct", "method", "meter_id"], as_index=False)["delta_mask_nmae"].mean()
    eff = eff_all.groupby(["scope", "n_bins", "level_pct", "method"], as_index=False).agg(
        cases=("case_id", "size"),
        scored_pairs=("delta_mask_nmae", "count"),
        case_delta_nmae=("delta_mask_nmae", "mean"),
    ).merge(
        pm.groupby(["scope", "n_bins", "level_pct", "method"], as_index=False).agg(
            scored_meters=("delta_mask_nmae", "count"),
            meter_delta_nmae=("delta_mask_nmae", "mean"),
        ),
        on=["scope", "n_bins", "level_pct", "method"],
        validate="one_to_one",
    )
    exp_eff = pd.read_csv(test_run / "mask_effect.csv", float_precision="round_trip", low_memory=False)
    exp_eff_nonempty = exp_eff[exp_eff["cases"] > 0]
    if len(exp_eff_nonempty) == len(exp_eff):
        results.append(
            max_diff_table(
                "mask_effect.csv", eff,
                ["scope", "n_bins", "level_pct", "method"],
                ["cases", "scored_pairs", "scored_meters", "case_delta_nmae", "meter_delta_nmae"],
            )
        )
    else:
        results.append({
            "artifact": f"independent_recompute:{test_run.name}/mask_effect.csv",
            "comparison_type": "independent_pandas_recompute",
            "rows_baseline": len(exp_eff_nonempty), "rows_repro": len(eff),
            "exact_match": len(exp_eff_nonempty) == len(eff),
            "within_tolerance": len(exp_eff_nonempty) == len(eff)
            and np.allclose(
                exp_eff_nonempty.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_delta_nmae"].to_numpy(dtype=float),
                eff.sort_values(["scope", "n_bins", "level_pct", "method"])["meter_delta_nmae"].to_numpy(dtype=float),
                rtol=tol["relative"], atol=tol["absolute"], equal_nan=True,
            ),
            "max_abs_diff": 0.0, "max_rel_diff": 0.0,
            "notes": f"empty_groups={len(exp_eff) - len(exp_eff_nonempty)}",
        })
    return results


def bench_single_method_worker(method, cases_dir, support_dir, panel_dir, train_dir, ext_dir, cfg_path, out_json):
    """Standalone worker to measure per-method Q4 inference wall time, predict time, and live RSS."""
    from .phase3_features import target_predictions

    self_proc = psutil.Process()
    self_peak_rss = self_proc.memory_info().rss

    def sample_rss():
        nonlocal self_peak_rss
        self_peak_rss = max(self_peak_rss, self_proc.memory_info().rss)

    wall_start = perf_counter()
    cfg = read_json(cfg_path)
    start, end = validate_v3_config(cfg)["test"]
    profiles = read_json(train_dir / "profiles.json")
    alphas = read_json(train_dir / "selection.json")["blend_alpha"]
    scales = {r["meter_id"]: float(r["scale_w"]) if r["scale_w"] else None for r in read_rows(support_dir / "scales.csv")}
    ranked = defaultdict(list)
    for r in read_rows(support_dir / "support_graph.csv"):
        ranked[r["meter_id"]].append(r["donor_id"])
    catalog = defaultdict(list)
    for r in read_rows(cases_dir / "cases.csv"):
        if r["split"] == "test":
            catalog[r["meter_id"]].append(r)
    needs_donors = method in ("ExtraTrees", "RidgeResidual", "BoostResidual")
    masks = {}
    series = {}
    if needs_donors:
        table = pq.read_table(
            support_dir / "masks.parquet",
            columns=["case_id", "level_pct", "masked_donors"],
            filters=[("split", "=", "test")],
        )
        masks = {(r["case_id"], r["level_pct"]): set(r["masked_donors"]) for r in table.to_pylist()}
        for donor in sorted({d for m in catalog for d in ranked[m]}):
            values = np.full((end - start) // BIN, np.nan)
            ticks, power = (
                c.to_numpy() for c in valid_panel(panel_dir / f"{donor}.parquet", (start, end), ["bin_us", "power_w"]).columns
            )
            values[(ticks - start) // BIN] = power
            series[donor] = values
    folder = ext_dir if method in ("RidgeResidual", "BoostResidual") else train_dir
    index = read_json(folder / "model_index.json") if needs_donors else {}
    sample_rss()

    predict_s = 0.0
    total_bins = 0
    finite_bins = 0
    with threadpool_limits(limits=1):
        for m, rows in sorted(catalog.items()):
            contexts = case_values(cases_dir / "masked.parquet", rows, "observed_w", True)
            if not needs_donors:
                t0 = perf_counter()
                out_parts = []
                for r in rows:
                    cid, n, s = r["case_id"], int(r["n_bins"]), int(r["start_us"])
                    ticks = s + np.arange(n) * BIN
                    left, right = contexts[cid][s - BIN], contexts[cid][s + n * BIN]
                    lin, seas, _ = target_predictions(ticks, left, right, profiles[m])
                    if method == "Linear":
                        out_parts.append(lin)
                    elif method == "Seasonal":
                        out_parts.append(seas)
                    elif method == "Blend":
                        out_parts.append(blend_prediction(lin, seas, alphas[str(n)]))
                    elif method == "PCHIP":
                        view = type("V", (), dict(n=n, start=s, linear=lin))()
                        out_parts.append(pchip(view, contexts[cid]))
                    elif method == "SeasonalAdjusted":
                        view = type("V", (), dict(n=n, start=s, seasonal=seas))()
                        out_parts.append(lin + np.nan_to_num(seasonal_shape(view, profiles[m])))
                arr = np.concatenate(out_parts)
                vals = [arr for _ in LEVELS]
                predict_s += perf_counter() - t0
            else:
                donors_m = ranked[m]
                medians = {d: profiles[d]["meter"] for d in donors_m}
                donor_inputs = {d: series[d] for d in donors_m}
                views = [case_input(r, contexts, donors_m, donor_inputs, start, medians, masks, profiles[m]) for r in rows]
                linear = np.concatenate([v.linear for v in views])
                if method == "ExtraTrees":
                    entry = index.get(m, {})
                    model = joblib.load(folder / entry["file"]) if "file" in entry else None
                    sample_rss()
                    t0 = perf_counter()
                    vals = []
                    for level in LEVELS:
                        x = np.concatenate([v.features[level] for v in views])
                        vals.append(tree_prediction(model, scales[m], x, linear))
                    predict_s += perf_counter() - t0
                else:
                    shapes = [seasonal_shape(v, profiles[m]) for v in views]
                    rviews = [residual_inputs(v, s, scales[m], donors_m, medians, scales) for v, s in zip(views, shapes)]
                    entry = index.get(m, {}).get(method)
                    model = joblib.load(folder / entry["file"]) if entry else None
                    sample_rss()
                    t0 = perf_counter()
                    vals = []
                    for level in LEVELS:
                        x = np.concatenate([v.features[level] for v in rviews])
                        pred = tree_prediction(model, scales[m], x, linear)
                        if model is not None:
                            pred = pred + linear
                        vals.append(pred)
                    predict_s += perf_counter() - t0
            sample_rss()
            for arr in vals:
                total_bins += len(arr)
                finite_bins += int(np.isfinite(arr).sum())
    payload = {
        "method": method,
        "cases": sum(len(v) for v in catalog.values()),
        "bin_scenarios": total_bins,
        "finite_bin_scenarios": finite_bins,
        "predict_seconds": predict_s,
        "wall_seconds": perf_counter() - wall_start,
        "self_peak_rss_bytes": self_peak_rss,
    }
    write_json(out_json, payload)


def compare_model_index(path_a, path_b, is_extension, label):
    idx_a, idx_b = read_json(path_a), read_json(path_b)
    same_keys = sorted(idx_a) == sorted(idx_b)
    structural_diffs = 0
    exact_hash = 0
    total_models = 0
    if same_keys:
        for m in idx_a:
            va, vb = idx_a[m], idx_b[m]
            if is_extension:
                for field in ("fit_examples", "donors", "scale_w", "fallback_reason"):
                    if va.get(field) != vb.get(field):
                        structural_diffs += 1
                for name in ("RidgeResidual", "BoostResidual"):
                    if (name in va) != (name in vb):
                        structural_diffs += 1
                    elif name in va:
                        total_models += 1
                        if va[name]["sha256"] == vb[name]["sha256"]:
                            exact_hash += 1
            else:
                if ("file" in va) != ("file" in vb):
                    structural_diffs += 1
                elif "file" in va:
                    total_models += 1
                    for field in ("donors", "scale_w", "fit_examples"):
                        if va.get(field) != vb.get(field):
                            structural_diffs += 1
                    if va["sha256"] == vb["sha256"]:
                        exact_hash += 1
                else:
                    if va != vb:
                        structural_diffs += 1
    else:
        structural_diffs = 1
    return {
        "artifact": label, "comparison_type": "model_index_structure",
        "rows_baseline": len(idx_a), "rows_repro": len(idx_b),
        "exact_match": structural_diffs == 0 and exact_hash == total_models,
        "within_tolerance": structural_diffs == 0,
        "max_abs_diff": 0.0 if structural_diffs == 0 else None,
        "max_rel_diff": 0.0 if structural_diffs == 0 else None,
        "notes": f"structural_diffs={structural_diffs}, exact_joblib_sha256={exact_hash}/{total_models}",
    }


def summarize_method_costs(t20_orig, t20_repro, t21_orig, t21_repro, e01_orig, e01_repro, e02_orig, e02_repro, iso_bench):
    def read_t20_fit(t20_dir):
        df = pd.read_csv(t20_dir / "costs.csv")
        grid = df[df["stage"].str.startswith("ET_")].groupby("meter_id")["fit_s"].sum()
        refit = df[df["stage"] == "selected_refit"].set_index("meter_id")["fit_s"]
        examples = df[df["stage"] == "selected_refit"]["fit_examples"].sum()
        temp_val_s = df[df["stage"] == "temporal_validation"]["validation_predict_s"].sum()
        model_bytes = sum(p.stat().st_size for p in (t20_dir / "models").glob("*.joblib"))
        prof_bytes = (t20_dir / "profiles.json").stat().st_size
        return {
            "et_meters": len(refit),
            "et_examples": int(examples),
            "et_refit_total_s": float(refit.sum()),
            "et_refit_max_s": float(refit.max()) if len(refit) else 0.0,
            "et_grid_plus_refit_total_s": float(grid.sum() + refit.sum()),
            "et_grid_plus_refit_max_s": float((grid.add(refit, fill_value=0.0)).max()) if len(refit) else 0.0,
            "et_model_mib": model_bytes / 2**20,
            "profiles_mib": prof_bytes / 2**20,
            "temporal_val_s": float(temp_val_s),
        }

    def read_inf_cost(run_dir):
        df = pd.read_csv(run_dir / "inference_cost.csv")
        return df.groupby("model")["predict_seconds"].sum().to_dict()

    def read_e01_fit(e01_dir):
        if e01_dir is None:
            return {}
        df = pd.read_csv(e01_dir / "costs.csv")
        trained = df[df["fallback_reason"].fillna("") == ""]
        ridge_bytes = sum(p.stat().st_size for p in (e01_dir / "models").glob("*_RidgeResidual.joblib"))
        boost_bytes = sum(p.stat().st_size for p in (e01_dir / "models").glob("*_BoostResidual.joblib"))
        return {
            "meters": len(trained),
            "examples": int(trained["fit_examples"].sum()),
            "combined_fit_total_s": float(trained["fit_s"].sum()),
            "combined_fit_max_s": float(trained["fit_s"].max()) if len(trained) else 0.0,
            "ridge_mib": ridge_bytes / 2**20,
            "boost_mib": boost_bytes / 2**20,
        }

    t20_o = read_t20_fit(t20_orig)
    t20_r = read_t20_fit(t20_repro)
    inf_t21_o = read_inf_cost(t21_orig)
    inf_t21_r = read_inf_cost(t21_repro)
    e01_o = read_e01_fit(e01_orig)
    e01_r = read_e01_fit(e01_repro)
    inf_e02_o = read_inf_cost(e02_orig) if e02_orig else {}
    inf_e02_r = read_inf_cost(e02_repro) if e02_repro else {}

    methods = ALL_METHODS if e02_orig is not None else CORE_METHODS
    rows = []
    for m in methods:
        study = "T21" if m in CORE_METHODS else "E02"
        iso = iso_bench[m]
        if m == "ExtraTrees":
            rows.append((
                m, study, t20_o["et_meters"], t20_o["et_examples"],
                round(t20_o["et_refit_total_s"], 4), round(t20_o["et_refit_max_s"], 4),
                round(t20_r["et_refit_total_s"], 4), round(t20_r["et_refit_max_s"], 4),
                round(t20_r["et_model_mib"], 3),
                iso["cases"], iso["bin_scenarios"],
                round(inf_t21_o.get(m, 0.0), 4), round(inf_t21_r.get(m, 0.0), 4),
                round(iso["wall_seconds"], 4), round(iso["predict_seconds"], 4),
                round(iso["peak_tree_rss_bytes"] / 2**20, 2),
                f"grid+refit orig={t20_o['et_grid_plus_refit_total_s']:.2f}s (max {t20_o['et_grid_plus_refit_max_s']:.2f}s/meter), "
                f"repro={t20_r['et_grid_plus_refit_total_s']:.2f}s (max {t20_r['et_grid_plus_refit_max_s']:.2f}s/meter)",
            ))
        elif m in ("RidgeResidual", "BoostResidual"):
            mib = e01_r["ridge_mib"] if m == "RidgeResidual" else e01_r["boost_mib"]
            rows.append((
                m, study, e01_o["meters"], e01_o["examples"],
                round(e01_o["combined_fit_total_s"], 4), round(e01_o["combined_fit_max_s"], 4),
                round(e01_r["combined_fit_total_s"], 4), round(e01_r["combined_fit_max_s"], 4),
                round(mib, 3),
                iso["cases"], iso["bin_scenarios"],
                round(inf_e02_o.get(m, 0.0), 4), round(inf_e02_r.get(m, 0.0), 4),
                round(iso["wall_seconds"], 4), round(iso["predict_seconds"], 4),
                round(iso["peak_tree_rss_bytes"] / 2**20, 2),
                "E01 costs.csv records combined Ridge+Boost fit_s per meter; Q4 inference_cost.csv is per-model",
            ))
        else:
            model_mib = round(t20_r["profiles_mib"], 3) if m in ("Seasonal", "Blend", "SeasonalAdjusted") else 0.0
            note = "Target-only; no learned model weights"
            if m in ("Seasonal", "Blend", "SeasonalAdjusted"):
                note += f"; shares fit profiles.json ({t20_r['profiles_mib']:.2f} MiB)"
            if m == "Blend":
                note += "; alpha=1.0 on all 5 lengths (identical predictions to Linear)"
            rows.append((
                m, study, 0, 0, 0.0, 0.0, 0.0, 0.0, model_mib,
                iso["cases"], iso["bin_scenarios"],
                "", "",
                round(iso["wall_seconds"], 4), round(iso["predict_seconds"], 4),
                round(iso["peak_tree_rss_bytes"] / 2**20, 2),
                note,
            ))
    return rows


def run_t22(run, checks, args):
    cfg = read_json(args.config)
    validate_v3_config(cfg)
    snapshot = run.path / "evaluation_config.json"
    copyfile(args.config, snapshot)
    cfg_sha = sha256(snapshot)
    tol = cfg["tolerance"]
    rss_limit = cfg["budget"]["tree_rss_limit_bytes"]
    artifact_limit = cfg["budget"]["artifact_cap_mib_per_run"] * 2**20
    include_ext = not args.skip_extension

    full = completed_input(run, args.full, "T14", ["panel", "predictions.csv"])
    orig_t17 = completed_input(run, args.coverage, "T17", ["coverage_summary.csv"]) if args.coverage.exists() else None
    orig_t18 = completed_input(run, args.cases, "T18", ["cases.csv", "candidate_counts.csv", "masked.parquet", "truth.parquet", "summary.json", "evaluation_config.json"])
    orig_t19 = completed_input(run, args.support, "T19", ["scales.csv", "support_graph.csv", "masks.parquet", "mask_bins.parquet", "pair_counts.csv", "summary.json", "evaluation_config.json"])
    orig_t20 = completed_input(run, args.training, "T20", ["model_lock.json", "profiles.json", "selection.json", "model_index.json", "validation_cases.csv", "validation_groups.csv", "seasonal_usage.csv", "costs.csv", "evaluation_config.json"])
    orig_t21 = completed_input(run, args.test_run, "T21", ["predictions.parquet", "case_scores.csv", "mask_deltas.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "inference_cost.csv", "evaluation_config.json"])
    orig_e01 = orig_e02 = None
    if include_ext:
        orig_e01 = completed_input(run, args.extension, "E01", ["experiment.json", "model_index.json", "predictions.parquet", "validation_cases.csv", "validation_groups.csv", "comparison.csv", "costs.csv", "evaluation_config.json"])
        orig_e02 = completed_input(run, args.e02_run, "E02", ["predictions.parquet", "case_scores.csv", "mask_deltas.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "inference_cost.csv", "transfer_protocol.json", "evaluation_config.json"])

    for label, d in (("T18", orig_t18), ("T19", orig_t19), ("T20", orig_t20), ("T21", orig_t21)):
        checks.check(f"original {label} config matches v3.1", cfg_sha, sha256(d / "evaluation_config.json"), d)

    prefix = run.path.name
    runs_root = run.path.parent
    repro_t18 = args.repro_cases or (runs_root / f"{prefix}_t18")
    repro_t19 = args.repro_support or (runs_root / f"{prefix}_t19")
    repro_t20 = args.repro_training or (runs_root / f"{prefix}_t20")
    repro_t21 = args.repro_test or (runs_root / f"{prefix}_t21")
    repro_e01 = (args.repro_extension or (runs_root / f"{prefix}_e01")) if include_ext else None
    repro_e02 = (args.repro_e02 or (runs_root / f"{prefix}_e02")) if include_ext else None

    replay_metrics = {}
    stage_plan = []
    if args.repro_cases is None:
        stage_plan.append((
            "T18", repro_t18,
            [sys.executable, "-m", "honda.phase3", "T18", "--run", str(repro_t18), "--prior", orig_t18.name,
             "--config", str(args.config), "--full", str(full)],
        ))
    if args.repro_support is None:
        stage_plan.append((
            "T19", repro_t19,
            [sys.executable, "-m", "honda.phase3", "T19", "--run", str(repro_t19), "--prior", orig_t19.name,
             "--config", str(args.config), "--full", str(full), "--cases", str(repro_t18)],
        ))
    if args.repro_training is None:
        stage_plan.append((
            "T20", repro_t20,
            [sys.executable, "-u", "-m", "honda.phase3", "T20", "--run", str(repro_t20), "--prior", orig_t20.name,
             "--config", str(args.config), "--full", str(full), "--cases", str(repro_t18), "--support", str(repro_t19)],
        ))
    if args.repro_test is None:
        stage_plan.append((
            "T21", repro_t21,
            [sys.executable, "-m", "honda.phase3", "T21", "--run", str(repro_t21), "--prior", orig_t21.name,
             "--config", str(args.config), "--full", str(full), "--cases", str(repro_t18),
             "--support", str(repro_t19), "--training", str(repro_t20)],
        ))
    if include_ext and args.repro_extension is None:
        stage_plan.append((
            "E01", repro_e01,
            [sys.executable, "-m", "honda.phase3_extension", "--run", str(repro_e01), "--prior", orig_e01.name,
             "--config", str(args.config), "--experiment", str(args.experiment), "--full", str(full),
             "--cases", str(repro_t18), "--support", str(repro_t19), "--training", str(repro_t20)],
        ))

    for stage, target_dir, cmd in stage_plan:
        print(f"[T22] Running fresh replay stage {stage} -> {target_dir.name} ...", flush=True)
        res = run_monitored(cmd, run.path / f"replay_{stage.lower()}.log", rss_limit)
        replay_metrics[stage] = res
        checks.check(f"replay {stage} within RSS budget", None, res["budget_hit"], res["log_file"])
        checks.check(f"replay {stage} exit code", 0, res["exit_code"], res["log_file"])
        _, sz = dir_stats(target_dir)
        checks.check(f"replay {stage} artifact budget", True, sz <= artifact_limit, target_dir)

    if include_ext and args.repro_e02 is None:
        base_proto = read_json(args.test_protocol)
        replay_proto = dict(base_proto)
        replay_proto["e01_manifest_sha256"] = sha256(repro_e01 / "run_manifest.json")
        replay_proto["t20_lock_sha256"] = sha256(repro_t20 / "model_lock.json")
        proto_path = run.path / "e02_replay_protocol.json"
        write_json(proto_path, replay_proto)
        cmd = [
            sys.executable, "-m", "honda.phase3", "E02", "--run", str(repro_e02), "--prior", orig_e02.name,
            "--config", str(args.config), "--full", str(full), "--cases", str(repro_t18),
            "--support", str(repro_t19), "--training", str(repro_t20), "--extension", str(repro_e01),
            "--test-protocol", str(proto_path),
        ]
        print(f"[T22] Running fresh replay stage E02 -> {repro_e02.name} ...", flush=True)
        res = run_monitored(cmd, run.path / "replay_e02.log", rss_limit)
        replay_metrics["E02"] = res
        checks.check("replay E02 within RSS budget", None, res["budget_hit"], res["log_file"])
        checks.check("replay E02 exit code", 0, res["exit_code"], res["log_file"])
        _, sz = dir_stats(repro_e02)
        checks.check("replay E02 artifact budget", True, sz <= artifact_limit, repro_e02)

    # Register reproduced runs as verified completed inputs
    repro_t18 = completed_input(run, repro_t18, "T18", ["cases.csv", "candidate_counts.csv", "masked.parquet", "truth.parquet", "summary.json", "evaluation_config.json"])
    repro_t19 = completed_input(run, repro_t19, "T19", ["scales.csv", "support_graph.csv", "masks.parquet", "mask_bins.parquet", "pair_counts.csv", "summary.json", "evaluation_config.json"])
    repro_t20 = completed_input(run, repro_t20, "T20", ["model_lock.json", "profiles.json", "selection.json", "model_index.json", "validation_cases.csv", "validation_groups.csv", "seasonal_usage.csv", "costs.csv", "evaluation_config.json"])
    repro_t21 = completed_input(run, repro_t21, "T21", ["predictions.parquet", "case_scores.csv", "mask_deltas.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "inference_cost.csv", "evaluation_config.json"])
    if include_ext:
        repro_e01 = completed_input(run, repro_e01, "E01", ["experiment.json", "model_index.json", "predictions.parquet", "validation_cases.csv", "validation_groups.csv", "comparison.csv", "costs.csv", "evaluation_config.json"])
        repro_e02 = completed_input(run, repro_e02, "E02", ["predictions.parquet", "case_scores.csv", "mask_deltas.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "inference_cost.csv", "transfer_protocol.json", "evaluation_config.json"])

    discrepancies = []

    def add_exact_file(stage, dir_a, dir_b, filename):
        ha, hb = sha256(dir_a / filename), sha256(dir_b / filename)
        same = ha == hb
        discrepancies.append({
            "stage": stage, "artifact": filename, "comparison_type": "exact_sha256",
            "rows_baseline": "", "rows_repro": "",
            "exact_match": same, "within_tolerance": same,
            "max_abs_diff": 0.0 if same else None, "max_rel_diff": 0.0 if same else None,
            "notes": f"sha256={ha[:16]}" if same else f"diff: {ha[:16]} vs {hb[:16]}",
        })
        checks.check(f"{stage} exact SHA-256 {filename}", ha, hb, f"{dir_a.name} vs {dir_b.name}")

    # T18 exact checks
    for fn in ("evaluation_config.json", "cases.csv", "candidate_counts.csv", "masked.parquet", "truth.parquet", "summary.json"):
        add_exact_file("T18", orig_t18, repro_t18, fn)

    # T19 exact checks
    for fn in ("evaluation_config.json", "scales.csv", "support_graph.csv", "masks.parquet", "mask_bins.parquet", "pair_counts.csv", "summary.json"):
        add_exact_file("T19", orig_t19, repro_t19, fn)

    # T20 checks
    for fn in ("evaluation_config.json", "profiles.json", "selection.json", "seasonal_usage.csv"):
        add_exact_file("T20", orig_t20, repro_t20, fn)
    rec = compare_model_index(orig_t20 / "model_index.json", repro_t20 / "model_index.json", False, "model_index.json")
    rec["stage"] = "T20"
    discrepancies.append(rec)
    checks.check("T20 model_index structure", True, rec["within_tolerance"], rec["notes"])
    for fn, keys in T20_VAL_KEYS.items():
        rec = compare_csv(orig_t20 / fn, repro_t20 / fn, keys, tol, fn)
        rec["stage"] = "T20"
        discrepancies.append(rec)
        checks.check(f"T20 {fn} within tolerance", True, rec["within_tolerance"], rec["notes"])

    # T21 checks
    add_exact_file("T21", orig_t21, repro_t21, "evaluation_config.json")
    for rec in compare_long_predictions(orig_t21 / "predictions.parquet", repro_t21 / "predictions.parquet", tol, "predictions.parquet"):
        rec["stage"] = "T21"
        discrepancies.append(rec)
        checks.check(f"T21 {rec['artifact']} within tolerance", True, rec["within_tolerance"], rec["notes"])
    for fn, keys in T21_KEYS.items():
        rec = compare_csv(orig_t21 / fn, repro_t21 / fn, keys, tol, fn)
        rec["stage"] = "T21"
        discrepancies.append(rec)
        checks.check(f"T21 {fn} within tolerance", True, rec["within_tolerance"], rec["notes"])
    for rec in independent_recompute_test(repro_t21, repro_t18, repro_t19, cfg["methods"], ["H1.Z20"], tol):
        rec["stage"] = "T21_audit"
        discrepancies.append(rec)
        checks.check(f"{rec['artifact']} matches exported", True, rec["within_tolerance"], rec["notes"])

    # E01 + E02 checks
    if include_ext:
        for fn in ("evaluation_config.json", "experiment.json"):
            add_exact_file("E01", orig_e01, repro_e01, fn)
        rec = compare_model_index(orig_e01 / "model_index.json", repro_e01 / "model_index.json", True, "model_index.json")
        rec["stage"] = "E01"
        discrepancies.append(rec)
        checks.check("E01 model_index structure", True, rec["within_tolerance"], rec["notes"])
        for rec in compare_wide_predictions(orig_e01 / "predictions.parquet", repro_e01 / "predictions.parquet", ("Linear", *NEW), tol, "predictions.parquet"):
            rec["stage"] = "E01"
            discrepancies.append(rec)
            checks.check(f"E01 {rec['artifact']} within tolerance", True, rec["within_tolerance"], rec["notes"])
        for fn, keys in E01_VAL_KEYS.items():
            rec = compare_csv(orig_e01 / fn, repro_e01 / fn, keys, tol, fn)
            rec["stage"] = "E01"
            discrepancies.append(rec)
            checks.check(f"E01 {fn} within tolerance", True, rec["within_tolerance"], rec["notes"])

        add_exact_file("E02", orig_e02, repro_e02, "evaluation_config.json")
        p_orig = read_json(orig_e02 / "transfer_protocol.json")
        p_repro = read_json(repro_e02 / "transfer_protocol.json")
        proto_same = all(p_orig[k] == p_repro[k] for k in ("split", "methods", "sensitivity_exclude_each", "metric"))
        checks.check("E02 transfer protocol semantics match", True, proto_same, "transfer_protocol.json")
        for rec in compare_long_predictions(orig_e02 / "predictions.parquet", repro_e02 / "predictions.parquet", tol, "predictions.parquet"):
            rec["stage"] = "E02"
            discrepancies.append(rec)
            checks.check(f"E02 {rec['artifact']} within tolerance", True, rec["within_tolerance"], rec["notes"])
        for fn, keys in T21_KEYS.items():
            rec = compare_csv(orig_e02 / fn, repro_e02 / fn, keys, tol, fn)
            rec["stage"] = "E02"
            discrepancies.append(rec)
            checks.check(f"E02 {fn} within tolerance", True, rec["within_tolerance"], rec["notes"])
        for rec in independent_recompute_test(repro_e02, repro_t18, repro_t19, ["Linear", *NEW], ["H1.Z20", "H2.Z62"], tol):
            rec["stage"] = "E02_audit"
            discrepancies.append(rec)
            checks.check(f"{rec['artifact']} matches exported", True, rec["within_tolerance"], rec["notes"])

    # Isolated per-method Q4 inference wall time + peak tree RSS
    iso_bench = {}
    methods_to_bench = ALL_METHODS if include_ext else CORE_METHODS
    bench_dir = run.path / "scratch"
    bench_dir.mkdir(exist_ok=True)
    for method in methods_to_bench:
        out_json = bench_dir / f"bench_{method}.json"
        cmd = [
            sys.executable, "-m", "honda.phase3_repro",
            "--bench-method", method,
            "--cases", str(repro_t18),
            "--support", str(repro_t19),
            "--full", str(full),
            "--training", str(repro_t20),
            "--extension", str(repro_e01 if include_ext else repro_t20),
            "--config", str(args.config),
            "--out", str(out_json),
        ]
        mon = run_monitored(cmd, run.path / f"bench_{method}.log", rss_limit, sample_s=0.05)
        checks.check(f"per-method bench {method} exit code", 0, mon["exit_code"], mon["log_file"])
        data = read_json(out_json)
        data["peak_tree_rss_bytes"] = data["self_peak_rss_bytes"]
        iso_bench[method] = data

    prior_stage_map = {}
    if args.prior:
        prior_costs_path = runs_root / args.prior / "stage_costs.csv"
        if prior_costs_path.is_file():
            for prow in read_rows(prior_costs_path):
                if prow.get("peak_rss_source") == "psutil_tree_sampler" and prow.get("peak_rss_mib"):
                    prior_stage_map[(prow["phase"], prow["stage"], prow["run_id"])] = (
                        float(prow["wall_seconds"]), float(prow["peak_rss_mib"])
                    )

    # Stage costs table
    stage_rows = []
    stage_entries = []
    if orig_t17 is not None:
        stage_entries.append(("original", "T17", orig_t17, None))
    stage_entries.extend([
        ("original", "T18", orig_t18, None),
        ("original", "T19", orig_t19, None),
        ("original", "T20", orig_t20, None),
        ("original", "T21", orig_t21, None),
    ])
    if include_ext:
        stage_entries.extend([
            ("original", "E01", orig_e01, None),
            ("original", "E02", orig_e02, None),
        ])
    stage_entries.extend([
        ("repro", "T18", repro_t18, replay_metrics.get("T18")),
        ("repro", "T19", repro_t19, replay_metrics.get("T19")),
        ("repro", "T20", repro_t20, replay_metrics.get("T20")),
        ("repro", "T21", repro_t21, replay_metrics.get("T21")),
    ])
    if include_ext:
        stage_entries.extend([
            ("repro", "E01", repro_e01, replay_metrics.get("E01")),
            ("repro", "E02", repro_e02, replay_metrics.get("E02")),
        ])
    for phase, stage, path, mon in stage_entries:
        man = read_json(path / "run_manifest.json")
        n_files, n_bytes = dir_stats(path)
        wall = mon["wall_seconds"] if mon else manifest_wall_seconds(path)
        prior_key = (phase, stage, path.name)
        if mon is not None:
            rss_mib = round(max(mon["peak_tree_rss_bytes"], man.get("process_peak_rss_bytes", 0)) / 2**20, 2)
            rss_src = "psutil_tree_sampler"
            rss_ok = max(mon["peak_tree_rss_bytes"], man.get("process_peak_rss_bytes", 0)) <= rss_limit
        elif prior_key in prior_stage_map:
            wall, rss_mib = prior_stage_map[prior_key]
            rss_src = f"psutil_tree_sampler({args.prior})"
            rss_ok = rss_mib * 2**20 <= rss_limit
        elif "process_peak_rss_bytes" in man:
            rss_mib = round(man["process_peak_rss_bytes"] / 2**20, 2)
            rss_src = "manifest_ru_maxrss"
            rss_ok = man["process_peak_rss_bytes"] <= rss_limit
        else:
            rss_mib = ""
            rss_src = "[chưa đo]"
            rss_ok = True
        within = (man["status"] == "OK") and rss_ok and (n_bytes <= artifact_limit)
        stage_rows.append((
            phase, stage, path.name, man["status"], round(wall, 3),
            rss_mib, rss_src, round(n_bytes / 2**20, 3), n_files, within,
        ))

    csv_rows(
        run.path / "stage_costs.csv",
        ("phase", "stage", "run_id", "status", "wall_seconds", "peak_rss_mib", "peak_rss_source",
         "artifact_mib", "artifact_files", "within_budget"),
        stage_rows,
    )
    method_rows = summarize_method_costs(
        orig_t20, repro_t20, orig_t21, repro_t21, orig_e01, repro_e01, orig_e02, repro_e02, iso_bench
    )
    csv_rows(
        run.path / "method_costs.csv",
        ("method", "study", "fit_meters", "fit_examples_total",
         "fit_total_s_orig", "fit_max_meter_s_orig", "fit_total_s_repro", "fit_max_meter_s_repro",
         "model_storage_mib", "q4_cases", "q4_bin_scenarios",
         "q4_predict_s_orig", "q4_predict_s_repro",
         "isolated_q4_wall_s", "isolated_q4_predict_s", "isolated_q4_peak_rss_mib", "notes"),
        method_rows,
    )
    csv_rows(
        run.path / "discrepancies.csv",
        ("stage", "artifact", "comparison_type", "rows_baseline", "rows_repro",
         "exact_match", "within_tolerance", "max_abs_diff", "max_rel_diff", "notes"),
        [(r["stage"], r["artifact"], r["comparison_type"], r["rows_baseline"], r["rows_repro"],
          r["exact_match"], r["within_tolerance"], r["max_abs_diff"], r["max_rel_diff"], r["notes"])
         for r in discrepancies],
    )
    max_pred_diff = max(
        (float(r["max_abs_diff"] or 0.0) for r in discrepancies if "pred_w" in r["comparison_type"]),
        default=0.0,
    )
    max_audit_diff = max(
        (float(r["max_abs_diff"] or 0.0) for r in discrepancies if r["comparison_type"] == "independent_pandas_recompute"),
        default=0.0,
    )
    summary_payload = {
        "config_sha256": cfg_sha,
        "tolerance": tol,
        "machine": host_info(),
        "baseline_runs": {
            "T17": orig_t17.name if orig_t17 else None,
            "T18": orig_t18.name, "T19": orig_t19.name, "T20": orig_t20.name, "T21": orig_t21.name,
            "E01": orig_e01.name if orig_e01 else None, "E02": orig_e02.name if orig_e02 else None,
        },
        "repro_runs": {
            "T18": repro_t18.name, "T19": repro_t19.name, "T20": repro_t20.name, "T21": repro_t21.name,
            "E01": repro_e01.name if repro_e01 else None, "E02": repro_e02.name if repro_e02 else None,
        },
        "checks_total": len(checks.rows),
        "checks_passed": sum(1 for c in checks.rows if c["status"] == "PASS"),
        "discrepancies_checked": len(discrepancies),
        "all_within_tolerance": all(r["within_tolerance"] for r in discrepancies),
        "max_prediction_diff_w": max_pred_diff,
        "max_independent_recompute_diff": max_audit_diff,
        "all_within_budget": all(r[-1] for r in stage_rows),
        "isolated_method_benchmarks": iso_bench,
    }
    write_json(run.path / "reproduction.json", summary_payload)
    run.info.update(
        config_sha256=cfg_sha,
        include_extension=include_ext,
        checks_passed=summary_payload["checks_passed"],
        max_prediction_diff_w=max_pred_diff,
        max_independent_recompute_diff=max_audit_diff,
        all_within_budget=summary_payload["all_within_budget"],
    )


def main():
    parser = argparse.ArgumentParser(description="Internal per-method benchmark helper for T22.")
    parser.add_argument("--bench-method", required=True, choices=ALL_METHODS)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--support", required=True, type=Path)
    parser.add_argument("--full", required=True, type=Path)
    parser.add_argument("--training", required=True, type=Path)
    parser.add_argument("--extension", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    bench_single_method_worker(
        args.bench_method, args.cases, args.support, args.full / "panel",
        args.training, args.extension, args.config, args.out,
    )


if __name__ == "__main__":
    main()
