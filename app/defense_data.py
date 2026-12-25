"""Read the archived Honda experiments without modifying their inputs."""
from hashlib import file_digest
import json

import numpy as np
import pandas as pd
import streamlit as st

from app.main import BIN, load_phase3_bundle, query_phase3_case
from app.spark_demo import PANEL_RUN, ROOT

RUNS = ROOT / "runs"
T14 = RUNS / PANEL_RUN
BUNDLE = RUNS / "t23_delivery_r4" / "bundle"


def manifest(folder):
    meta = json.loads((folder / "run_manifest.json").read_text(encoding="utf-8"))
    if meta["status"] != "OK" or meta["id"] != folder.name:
        raise ValueError(f"Lượt chạy chưa hoàn tất hoặc sai tên thư mục {folder.name}")
    return meta


def checked(folder, meta, key):
    path = folder / key
    with path.open("rb") as handle:
        if file_digest(handle, "sha256").hexdigest() != meta["artifacts_sha256"][key]:
            raise ValueError(f"SHA-256 không khớp tại {folder.name}/{key}")
    return path


@st.cache_data(show_spinner=False)
def pipeline():
    meta = manifest(T14)
    coverage = pd.read_csv(checked(T14, meta, "coverage.csv"))
    if (coverage.bins.sum(), coverage.input_rows.sum(), coverage.meter_id.nunique(),
            coverage.loc[coverage.reason == "valid", "bins"].sum()) != (
            meta["bins"], meta["rows"], meta["channels"], meta["valid"]):
        raise ValueError("Tổng số ô, dòng hoặc công tơ lệch với T14.")
    return meta, coverage


@st.cache_data(show_spinner=False)
def benchmarks():
    t13, q04 = RUNS / "t13_scaling_r3", RUNS / "q04_benchmark"
    timing = pd.read_json(checked(t13, manifest(t13), "scaling.json"))
    quality = json.loads(checked(q04, manifest(q04), "benchmark.json").read_text())
    return timing, quality


@st.cache_data(show_spinner=False, max_entries=12)
def panel_window(meter, start, end):
    path = checked(T14, manifest(T14), f"panel/{meter}.parquet")
    df = pd.read_parquet(path, filters=[("bin_us", ">=", start), ("bin_us", "<", end)],
                         columns=["bin_us", "power_w", "minute_count", "row_count", "reason"])
    df = df.sort_values("bin_us").reset_index(drop=True)
    if df.bin_us.tolist() != list(range(start, end, BIN)):
        raise ValueError(f"Lưới 15 phút không khớp cho {meter}.")
    return df


def delivery():
    data = load_phase3_bundle(str(BUNDLE), (BUNDLE / "bundle_manifest.json").read_bytes())
    if data["manifest"]["runs"]["T14"] != PANEL_RUN:
        raise ValueError("Gói demo và bảng công suất thuộc hai lượt T14 khác nhau.")
    return data


def example_trace(example, days, masked):
    start = int(example["start_us"])
    stop = start + int(example["n_bins"]) * BIN
    margin = (days * 96 - example["n_bins"]) // 2 * BIN
    df = panel_window(example["meter_id"], start - margin, stop + margin)
    hidden = (df.bin_us >= start) & (df.bin_us < stop)
    if not df.loc[hidden, "power_w"].notna().all():
        raise ValueError("Ca mẫu thiếu tham chiếu.")
    if masked:
        df.loc[hidden, "power_w"] = None
    return df


def case_trace(cid, pct, method, revealed, predicted):
    context, truth, preds, scores = query_phase3_case(str(BUNDLE), cid, pct)
    hidden = context.loc[context.state == "hidden", "bin_us"].tolist()
    if hidden != truth.bin_us.tolist() or context.loc[context.state != "observed", "observed_w"].notna().any():
        raise ValueError("Ngữ cảnh và tham chiếu không cùng khóa hoặc đoạn che còn giá trị.")
    trace = context.set_index("bin_us")[["observed_w"]].rename(columns={"observed_w": "Quan sát"})
    if predicted:
        for name in ("Linear", method):
            values = preds[preds.method == name].set_index("bin_us").pred_w
            if values.index.tolist() != hidden:
                raise ValueError(f"Dự đoán thiếu mốc hoặc sai thứ tự ở {name}.")
            trace[name] = values
    if revealed:
        trace["Tham chiếu"] = truth.set_index("bin_us").ref_w
    selected = scores[(scores.level_pct == pct) & scores.method.isin(["Linear", method])]
    return trace.reset_index(), selected.set_index("method") if revealed and predicted else None


def best_by_group(summary, metric):
    """Compare only paired, complete Q4 groups. Keep Linear as the reference on ties."""
    frame = summary[summary.scope == "all"]
    keys = ["n_bins", "level_pct"]
    wide = frame.pivot(index=keys, columns="method", values=metric)
    sizes = frame.groupby(keys)[["paired_cases", "paired_meters"]]
    if (wide.isna().any().any() or sizes.nunique().gt(1).any().any()
            or not frame.paired_cases.eq(frame.cases).all()):
        raise ValueError("Các phương pháp chưa có đủ cùng tập ca để so sánh.")
    out = sizes.first()
    out["linear"] = wide.Linear
    out["best"] = wide.min(axis=1)
    out["method"] = wide.idxmin(axis=1).where(out.best < out.linear, "Linear")
    out["reduction"] = (out.linear - out.best) / out.linear * 100
    # The matrix shows one baseline and denominator per duration across all masks.
    common = out.groupby(level="n_bins")
    if (common[["paired_cases", "paired_meters"]].nunique().gt(1).any().any()
            or not np.allclose(out.linear, common.linear.transform("first"), rtol=1e-12, atol=1e-8)):
        raise ValueError("Các mức che không cùng mẫu số hoặc điểm Linear.")
    return out


@st.cache_data(show_spinner=False)
def paired_nmae(expected_hash):
    """Count strict wins on matching case IDs separately from the size of errors."""
    path = BUNDLE / "case_scores_all.parquet"
    with path.open("rb") as handle:
        if file_digest(handle, "sha256").hexdigest() != expected_hash:
            raise ValueError("SHA-256 không khớp ở bảng điểm từng ca.")
    scores = pd.read_parquet(path)
    keys = ["n_bins", "level_pct", "meter_id", "case_id"]
    paired = scores[scores.paired & scores.complete].pivot(index=keys, columns="method", values="nmae")
    if paired.isna().any().any():
        raise ValueError("Thiếu điểm nMAE khi ghép cặp theo mã ca.")
    diff = paired.sub(paired.Linear, axis=0)
    levels = ["n_bins", "level_pct"]
    return pd.concat({
        "wins": diff.lt(0).groupby(level=levels).sum(),
        "ties": diff.eq(0).groupby(level=levels).sum(),
        "count": diff.groupby(level=levels).count(),
    }, axis=1)
