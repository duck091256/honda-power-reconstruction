import argparse
from datetime import UTC, datetime
from hashlib import file_digest
import json
from pathlib import Path
import sys

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

DURATIONS_LEGACY = {1: "15 phút", 4: "1 giờ", 24: "6 giờ"}
DURATIONS_P3 = {1: "15 phút", 4: "1 giờ", 24: "6 giờ", 96: "24 giờ", 288: "72 giờ"}
MASK_LABELS = {
    0: "0% (giữ kênh hỗ trợ còn sẵn)",
    50: "50% (che ⌈K/2⌉ kênh xếp hạng đầu)",
    100: "100% (che toàn bộ K kênh hỗ trợ)",
}
SCOPE_LABELS = {
    "all": "Toàn bộ 39 công tơ Q4",
    "without_H1.Z20": "Bỏ H1.Z20 (38 công tơ)",
    "without_H2.Z62": "Bỏ H2.Z62 (38 công tơ · E02)",
}
EMPTY_REASONS_VI = {
    "out_of_scope_in_split": "Công tơ không còn dữ liệu trong phạm vi thời gian quý IV/2023 UTC.",
    "no_valid_reference_in_split": "Công tơ có hàng trong quý IV nhưng không có ô nào đạt quy tắc tham chiếu hợp lệ.",
    "max_streak_shorter_than_gap_plus_edges": "Chuỗi ô hợp lệ liên tục dài nhất nhỏ hơn (độ dài khoảng che + 2 ô biên).",
    "insufficient_disjoint_windows_below_cap": "Không đủ cửa sổ rời nhau đạt hạn mức tối đa.",
}
Q03_REASON_VI = {
    "valid": "Hợp lệ",
    "missing_minute": "Thiếu phút",
    "clock_unverified": "Đồng hồ chưa xác minh",
    "off_minute_grid": "Lệch lưới phút",
    "issue_interval": "Khoảng nhật ký có đệm",
    "nonfinite": "Giá trị không hữu hạn",
    "conflicting_duplicate": "Bản ghi trùng xung đột",
    "out_of_scope": "Ngoài phạm vi",
}
BIN = 900_000_000
LEGACY_SERIES = ["Quan sát", "Tham chiếu", "Linear", "Seasonal"]
LEGACY_COLORS = ["#17536A", "#30333C", "#7546AB", "#B54A17"]
P3_METHODS = [
    "Linear", "Blend", "Seasonal", "ExtraTrees",
    "BoostResidual", "PCHIP", "SeasonalAdjusted", "RidgeResidual",
]
P3_DEFAULT_METHODS = ["Linear", "ExtraTrees", "BoostResidual", "SeasonalAdjusted"]
P3_SERIES = ["Quan sát", "Tham chiếu", *P3_METHODS]
P3_COLORS = [
    "#17536A", "#111827",
    "#1f5a73", "#3b82a6", "#64748b", "#b5364a",
    "#c95b1e", "#6e52a3", "#24826e", "#b5851b",
]
P3_DASH = [
    [1, 0], [5, 3],
    [1, 0], [4, 2], [2, 2], [1, 0],
    [1, 0], [6, 2], [3, 2], [2, 3],
]


def fmt_utc(us_tick):
    return datetime.fromtimestamp(int(us_tick) / 1_000_000, UTC).strftime("%Y-%m-%d %H:%M UTC")


def time(value):
    return pd.to_datetime(value, unit="us", utc=True)


@st.cache_data(show_spinner=False)
def load_legacy_bundle(path_str, manifest_bytes):
    path = Path(path_str)
    manifest = json.loads(manifest_bytes)
    for name, expected in manifest["hashes"].items():
        with (path / name).open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum không khớp cho {name}")
    return {
        "manifest": manifest,
        "cases": json.loads((path / "masked.json").read_text()),
        "summary": pd.read_json(path / "summary.json"),
        "cost": json.loads((path / "cost.json").read_text()),
        "truth": pd.read_csv(path / "truth.csv"),
        "predictions": pd.read_csv(path / "predictions.csv"),
        "scores": pd.read_csv(path / "case_scores.csv"),
        "groups": pd.read_csv(path / "selected_counts.csv"),
        "by_meter": pd.read_json(path / "metrics_by_meter.json")
        if (path / "metrics_by_meter.json").exists() else None,
    }


@st.cache_data(show_spinner=False)
def load_phase3_bundle(path_str, manifest_bytes):
    path = Path(path_str)
    manifest = json.loads(manifest_bytes)
    for rel, expected in manifest["hashes"].items():
        target = path / rel
        with target.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Checksum không khớp cho {rel}")
    return {
        "manifest": manifest,
        "cases": pd.read_parquet(path / "cases_test.parquet"),
        "candidate_counts": pd.read_csv(path / "candidate_counts_test.csv"),
        "scales": pd.read_csv(path / "scales.csv").set_index("meter_id")["scale_w"].to_dict(),
        "support_graph": pd.read_csv(path / "support_graph.csv"),
        "masks": pd.read_parquet(path / "masks_test.parquet"),
        "summary": pd.read_csv(path / "summary_all.csv"),
        "comparison": pd.read_csv(path / "comparison_all.csv"),
        "mask_effect": pd.read_csv(path / "mask_effect_all.csv"),
        "stage_costs": pd.read_csv(path / "stage_costs.csv"),
        "method_costs": pd.read_csv(path / "method_costs.csv"),
        "reproduction": json.loads((path / "reproduction.json").read_text(encoding="utf-8")),
        "selection": json.loads((path / "selection.json").read_text(encoding="utf-8")),
        "q03_buckets": pd.read_csv(path / "q03_bucket_summary.csv"),
        "q03_curated": json.loads((path / "q03_curated_episodes.json").read_text(encoding="utf-8")),
    }


@st.cache_data(show_spinner=False)
def query_phase3_case(path_str, case_id, level_pct):
    path = Path(path_str)
    with duckdb.connect(config={"threads": "2"}) as con:
        context = con.execute(
            "SELECT bin_us, observed_w, state FROM read_parquet(?) WHERE case_id = ? ORDER BY bin_us",
            [str(path / "masked_test.parquet"), case_id],
        ).df()
        truth = con.execute(
            "SELECT bin_us, ref_w FROM read_parquet(?) WHERE case_id = ? ORDER BY bin_us",
            [str(path / "truth_test.parquet"), case_id],
        ).df()
        preds = con.execute(
            """SELECT method, bin_us, pred_w, fallback, missing_reason
               FROM read_parquet(?) WHERE case_id = ? AND level_pct = ? ORDER BY method, bin_us""",
            [str(path / "predictions_all.parquet"), case_id, int(level_pct)],
        ).df()
        scores = con.execute(
            """SELECT study, method, level_pct, mae_w, nmae, abs_energy_kwh, fallback_bins, fallback, complete, paired
               FROM read_parquet(?) WHERE case_id = ? ORDER BY level_pct, nmae, method""",
            [str(path / "case_scores_all.parquet"), case_id],
        ).df()
    return context, truth, preds, scores


def chart_legacy(case, truth, predictions, show_truth, methods):
    start = case["start_us"]
    end = start + case["n_bins"] * BIN
    shaded = [{"start": time(start), "end": time(end), "state": "Chủ động che"}]
    points = []
    segment = 0
    for slot, value, state in case["context"]:
        if state == "observed":
            points.append((time(slot), value, "Quan sát", str(segment)))
        else:
            segment += 1
            if state == "missing":
                shaded.append({"start": time(slot), "end": time(slot + BIN),
                               "state": "Thiếu tự nhiên / không hợp lệ"})
    if show_truth:
        points.extend((time(row.bin_us), row.ref_w, "Tham chiếu", "truth")
                      for row in truth.itertuples())
    for method in methods:
        segment = 0
        estimates = predictions[predictions.method == method].sort_values("bin_us")
        for row in estimates.itertuples():
            if pd.isna(row.pred_w):
                segment += 1
            else:
                points.append((time(row.bin_us), row.pred_w, method, f"{method}-{segment}"))
    frame = pd.DataFrame(points, columns=["utc", "watts", "series", "segment"])
    domain = [time(case["context"][0][0]).isoformat(),
              time(case["context"][-1][0] + BIN).isoformat()]
    frame["utc_label"] = frame["utc"].dt.strftime("%Y-%m-%d %H:%M")

    def x(field):
        return alt.X(field, scale=alt.Scale(type="utc", domain=domain), title="Thời gian UTC",
                     axis=alt.Axis(format="%d/%m %H:%M", labelOverlap=True))

    areas = alt.Chart(pd.DataFrame(shaded)).mark_rect(opacity=0.24).encode(
        x=x("start:T"), x2="end:T",
        color=alt.Color("state:N", title="Trạng thái",
                        scale=alt.Scale(domain=["Chủ động che", "Thiếu tự nhiên / không hợp lệ"],
                                        range=["#C4B0E8", "#94A3B8"])),
        tooltip=[alt.Tooltip("state:N", title="Trạng thái")],
    )
    curves = alt.Chart(frame).mark_line(point=alt.OverlayMarkDef(size=34), strokeWidth=2.2).encode(
        x=x("utc:T"),
        y=alt.Y("watts:Q", title="Công suất tác dụng (W)", scale=alt.Scale(zero=False)),
        color=alt.Color("series:N", title="Đường công suất", sort=LEGACY_SERIES,
                        scale=alt.Scale(domain=LEGACY_SERIES, range=LEGACY_COLORS)),
        detail="segment:N",
        strokeDash=alt.StrokeDash("series:N", legend=None,
                                  scale=alt.Scale(domain=LEGACY_SERIES, range=[[1, 0], [5, 3], [1, 0], [1, 0]])),
        tooltip=[
            alt.Tooltip("utc_label:N", title="UTC"),
            alt.Tooltip("series:N", title="Đường"),
            alt.Tooltip("watts:Q", title="Công suất (W)", format=",.2f"),
        ],
    )
    return (areas + curves).resolve_scale(color="independent", x="shared").properties(height=390)


def chart_phase3(case_row, context_df, truth_df, preds_df, show_truth, methods):
    start = int(case_row["start_us"])
    n_bins = int(case_row["n_bins"])
    end = start + n_bins * BIN
    shaded = [{"start": time(start), "end": time(end), "state": "Chủ động che"}]
    points = []
    segment = 0
    for row in context_df.itertuples(index=False):
        if row.state == "observed" and pd.notna(row.observed_w):
            points.append((time(row.bin_us), float(row.observed_w), "Quan sát", f"obs-{segment}"))
        else:
            segment += 1
            if row.state == "missing":
                shaded.append({"start": time(row.bin_us), "end": time(row.bin_us + BIN),
                               "state": "Thiếu tự nhiên / không hợp lệ"})
    if show_truth:
        points.extend((time(row.bin_us), float(row.ref_w), "Tham chiếu", "truth")
                      for row in truth_df.itertuples(index=False))
    for method in methods:
        seg = 0
        sub = preds_df[preds_df["method"] == method].sort_values("bin_us")
        for row in sub.itertuples(index=False):
            if pd.isna(row.pred_w):
                seg += 1
            else:
                points.append((time(row.bin_us), float(row.pred_w), method, f"{method}-{seg}"))
    frame = pd.DataFrame(points, columns=["utc", "watts", "series", "segment"])
    first_t = int(context_df["bin_us"].iloc[0]) if len(context_df) else start
    last_t = int(context_df["bin_us"].iloc[-1]) if len(context_df) else (end - BIN)
    domain = [time(first_t).isoformat(), time(last_t + BIN).isoformat()]
    frame["utc_label"] = frame["utc"].dt.strftime("%Y-%m-%d %H:%M UTC")
    use_points = n_bins <= 24

    def x(field):
        return alt.X(field, scale=alt.Scale(type="utc", domain=domain), title="Thời gian UTC",
                     axis=alt.Axis(format="%d/%m %H:%M", labelOverlap=True))

    areas = alt.Chart(pd.DataFrame(shaded)).mark_rect(opacity=0.22).encode(
        x=x("start:T"), x2="end:T",
        color=alt.Color("state:N", title="Trạng thái ô",
                        scale=alt.Scale(domain=["Chủ động che", "Thiếu tự nhiên / không hợp lệ"],
                                        range=["#C4B0E8", "#94A3B8"])),
        tooltip=[alt.Tooltip("state:N", title="Trạng thái")],
    )
    mark = alt.Chart(frame).mark_line(point=alt.OverlayMarkDef(size=28) if use_points else False, strokeWidth=2.1)
    curves = mark.encode(
        x=x("utc:T"),
        y=alt.Y("watts:Q", title="Công suất tác dụng P (W)", scale=alt.Scale(zero=False)),
        color=alt.Color("series:N", title="Đường công suất", sort=P3_SERIES,
                        scale=alt.Scale(domain=P3_SERIES, range=P3_COLORS)),
        detail="segment:N",
        strokeDash=alt.StrokeDash("series:N", legend=None,
                                  scale=alt.Scale(domain=P3_SERIES, range=P3_DASH)),
        tooltip=[
            alt.Tooltip("utc_label:N", title="Thời điểm"),
            alt.Tooltip("series:N", title="Đường"),
            alt.Tooltip("watts:Q", title="Công suất (W)", format=",.2f"),
        ],
    )
    return (areas + curves).resolve_scale(color="independent", x="shared").properties(height=410)


def render_legacy(path, manifest_bytes):
    data = load_legacy_bundle(str(path), manifest_bytes)
    st.title("Khôi phục công suất điện Honda")
    if data["manifest"]["kind"] != "honda":
        st.warning("Dữ liệu mô phỏng · Kết quả Honda [chưa đo]")
    st.caption(f"Run {data['manifest']['run_id']} · {path}")

    groups = data["groups"]
    meters = sorted(groups.meter_id.unique())
    expanded = "scaling" in data["cost"]
    columns = st.columns([1, 1, 1, 2] if expanded else [1, 1, 2])
    meter_col, duration_col, case_col = columns[0], columns[1], columns[-1]
    meter = meter_col.selectbox("Công tơ", meters, key="meter")
    n_bins = duration_col.selectbox("Độ dài khoảng che", list(DURATIONS_LEGACY),
                                    format_func=DURATIONS_LEGACY.get, key="duration")
    options = sorted((c for c in data["cases"] if c["meter_id"] == meter and c["n_bins"] == n_bins),
                     key=lambda case: case["start_us"])
    if expanded:
        months = sorted({time(c["start_us"]).strftime("%Y-%m") for c in data["cases"]})
        month = columns[2].selectbox("Tháng UTC", ["Cả kỳ", *months], key="month")
        if month != "Cả kỳ":
            options = [case for case in options if time(case["start_us"]).strftime("%Y-%m") == month]
    if not options:
        st.info(f"{meter} · {DURATIONS_LEGACY[n_bins]} · 0 ca đủ điều kiện.")
    else:
        by_label = {time(c["start_us"]).strftime("%d/%m/%Y %H:%M"): c for c in options}
        selected = case_col.selectbox("Ca theo thời điểm UTC", list(by_label),
                                      key=f"case_{meter}_{n_bins}")
        case = by_label[selected]
        toggles = st.columns(3)
        show_truth = toggles[0].checkbox("Hiện tham chiếu", value=False, key="truth")
        methods = [method for col, method in zip(toggles[1:], ("Linear", "Seasonal"))
                   if col.checkbox(method, value=True, key=method)]
        cid = case["case_id"]
        st.altair_chart(chart_legacy(case, data["truth"].query("case_id == @cid"),
                                     data["predictions"].query("case_id == @cid"), show_truth, methods),
                        use_container_width=True)
        st.caption(f"Ca {cid[:12]} · {DURATIONS_LEGACY[n_bins]} · "
                   f"{len(options)} ca của công tơ trong nhóm")
        st.dataframe(
            data["scores"].query("case_id == @cid")[["method", "mae_w", "abs_energy_error_kwh"]],
            hide_index=True,
            column_config={
                "method": "Phương pháp", "mae_w": st.column_config.NumberColumn("MAE (W)", format="%.2f"),
                "abs_energy_error_kwh": st.column_config.NumberColumn(
                    "Sai số điện năng (kWh)", format="%.3f"),
            },
        )

    st.subheader("Kết quả theo độ dài")
    summary = data["summary"].assign(duration=data["summary"]["n_bins"].map(DURATIONS_LEGACY))
    st.dataframe(summary[["duration", "method", "selected_cases", "available_cases", "paired_cases",
                          "paired_meters", "mean_paired_mae_w", "mean_paired_abs_energy_error_kwh"]],
                 hide_index=True,
                 column_config={
                     "duration": "Khoảng che", "method": "Phương pháp", "selected_cases": "Ca đã chọn",
                     "available_cases": "Có dự đoán", "paired_cases": "Ca ghép cặp", "paired_meters": "Công tơ",
                     "mean_paired_mae_w": st.column_config.NumberColumn("MAE (W)", format="%.2f"),
                     "mean_paired_abs_energy_error_kwh": st.column_config.NumberColumn(
                         "Sai số điện năng (kWh)", format="%.3f"),
                 })
    if expanded:
        metrics = data["by_meter"].query("meter_id == @meter").copy()
        metrics["duration"] = metrics["n_bins"].map(DURATIONS_LEGACY)
        with st.expander(f"Kết quả riêng cho {meter}"):
            st.dataframe(metrics[["duration", "method", "selected_cases", "paired_cases",
                                  "mean_paired_mae_w", "mean_paired_abs_energy_error_kwh"]],
                         hide_index=True)
        with st.expander("Chi phí Spark và DuckDB"):
            scaling = pd.DataFrame(data["cost"]["scaling"])
            scaling["quy_mo"] = scaling["labels"]
            st.altair_chart(alt.Chart(scaling).mark_bar().encode(
                x=alt.X("quy_mo:N", title="Phạm vi", sort=scaling["quy_mo"].unique().tolist()),
                xOffset="engine:N", color=alt.Color("engine:N", title="Công cụ"),
                y=alt.Y("wall_s:Q", title="Trung vị thời gian dựng panel (s)"),
                tooltip=["quy_mo", "engine", "selected_rows", "wall_s", "query_s"],
            ), use_container_width=True)
        return

    with st.expander("Chi phí truy vấn Spark"):
        layouts = data["cost"]["layouts"]
        st.dataframe(pd.DataFrame([
            {"Bố cục": label, "Trung vị (s)": layouts[name]["median_query_s"],
             "Tệp": layouts[name]["files"], "Dung lượng (byte)": layouts[name]["bytes"]}
            for name, label in (("plain", "Parquet thường"), ("partitioned", "Phân vùng năm/tháng"))
        ]), hide_index=True)


def render_phase3(path, manifest_bytes):
    data = load_phase3_bundle(str(path), manifest_bytes)
    man = data["manifest"]
    st.title("Khôi phục công suất điện Honda · Giai đoạn 3 (Khoảng trống dài & công tơ hỗ trợ)")
    st.caption(
        f"Gói {man['delivery_run']} · T21 `{man['runs']['T21']}` · E02 `{man['runs']['E02']}` · "
        f"Tái tạo T22 `{man['runs']['T22']}` · Bản đồ Q03 `{man['runs']['Q03']}` · Kỳ Q4/2023 UTC (khám phá)"
    )

    tab_recon, tab_real = st.tabs([
        "Khôi phục khoảng trống (4.460 ca Q4 · Đổi mức che)",
        "Đợt thiếu tự nhiên thực tế (Bản đồ chất lượng Q03)",
    ])

    with tab_recon:
        cand = data["candidate_counts"]
        cases_df = data["cases"]
        masks_df = data["masks"]
        summary_df = data["summary"]
        comp_df = data["comparison"]
        effect_df = data["mask_effect"]
        graph_df = data["support_graph"]
        scales = data["scales"]

        all_meters = sorted(cand["meter_id"].unique().tolist())
        default_case = man["example_case"]
        default_meter = default_case["meter_id"]
        default_dur = int(default_case["n_bins"])

        c1, c2, c3, c4 = st.columns([1.2, 1.0, 1.1, 1.7])
        meter = c1.selectbox(
            "Công tơ (71 nguồn P)",
            all_meters,
            index=all_meters.index(default_meter) if default_meter in all_meters else 0,
            key="meter",
        )
        n_bins = c2.selectbox(
            "Độ dài khoảng che",
            list(DURATIONS_P3),
            index=list(DURATIONS_P3).index(default_dur),
            format_func=DURATIONS_P3.get,
            key="duration",
        )
        months = sorted(cases_df["month_utc"].unique().tolist())
        month = c3.selectbox("Tháng UTC", ["Cả quý IV/2023", *months], key="month")
        mask_level = c4.selectbox(
            "Mức che kênh hỗ trợ",
            [0, 50, 100],
            format_func=MASK_LABELS.get,
            key="mask_level",
        )

        # Group-level fallback summary (all meters in Q4 at selected n_bins x mask_level)
        grp_sum = summary_df[
            (summary_df["scope"] == "all")
            & (summary_df["n_bins"] == n_bins)
            & (summary_df["level_pct"] == mask_level)
        ]
        fb_notes = [
            f"{row.method}: {int(row.fallback_cases)}/{int(row.cases)}"
            for row in grp_sum.itertuples(index=False)
            if int(row.fallback_cases) > 0
        ]
        fb_text = ", ".join(fb_notes) if fb_notes else f"0/{int(grp_sum['cases'].max()) if len(grp_sum) else 0} ca"

        cand_row = cand[(cand["meter_id"] == meter) & (cand["n_bins"] == n_bins)].iloc[0]
        meter_cases = cases_df[(cases_df["meter_id"] == meter) & (cases_df["n_bins"] == n_bins)].sort_values("start_us")
        filtered = meter_cases if month == "Cả quý IV/2023" else meter_cases[meter_cases["month_utc"] == month]

        if filtered.empty:
            reason_code = str(cand_row["status_or_reason"])
            if len(meter_cases) > 0:
                st.info(
                    f"Nhóm rỗng theo bộ lọc tháng: `{meter}` · `{DURATIONS_P3[n_bins]}` có **0 ca** trong tháng `{month}` "
                    f"(nhưng có {len(meter_cases)} ca trong cả quý IV/2023)."
                )
            else:
                reason_vi = EMPTY_REASONS_VI.get(reason_code, reason_code)
                st.info(
                    f"Nhóm rỗng Q4: `{meter}` · `{DURATIONS_P3[n_bins]}` có **0 ca đủ điều kiện**. "
                    f"Lý do: **{reason_code}** — {reason_vi}"
                )
            st.dataframe(
                pd.DataFrame([{
                    "Công tơ": meter,
                    "Độ dài": DURATIONS_P3[n_bins],
                    "Ô trong kỳ": int(cand_row["panel_bins"]),
                    "Ô hợp lệ": int(cand_row["valid_bins"]),
                    "Chuỗi hợp lệ dài nhất (ô)": int(cand_row["longest_valid_streak_bins"]),
                    "Mốc hợp lệ": int(cand_row["eligible_starts"]),
                    "Ca đã chọn": int(cand_row["selected_cap30"]),
                    "Lý do loại chính": str(cand_row["dominant_invalid_reason"]),
                    "Mã trạng thái nhóm": reason_code,
                }]),
                hide_index=True,
                width="stretch",
            )
        else:
            case_records = filtered.to_dict("records")
            by_label = {
                f"{fmt_utc(r['start_us'])} · {r['case_id'][:10]}": r for r in case_records
            }
            labels = list(by_label)
            default_idx = 0
            if meter == default_meter and n_bins == default_dur and month == "Cả quý IV/2023":
                for i, rec in enumerate(case_records):
                    if rec["case_id"] == default_case["case_id"]:
                        default_idx = i
                        break
            choice = st.selectbox(
                f"Ca theo thời điểm UTC ({len(labels)} ca khớp bộ lọc)",
                labels,
                index=default_idx,
                key=f"case_{meter}_{n_bins}_{month}",
            )
            case_row = by_label[choice]
            cid = case_row["case_id"]

            t1, t2 = st.columns([1, 3.2])
            show_truth = t1.checkbox("Hiện tham chiếu", value=False, key="truth")
            methods = t2.multiselect(
                "Phương pháp hiển thị (T21: Linear, Blend, Seasonal, ExtraTrees · E02: BoostResidual, PCHIP, SeasonalAdjusted, RidgeResidual)",
                P3_METHODS,
                default=P3_DEFAULT_METHODS,
                key="methods",
            )

            mask_row = masks_df[(masks_df["case_id"] == cid) & (masks_df["level_pct"] == mask_level)].iloc[0]
            avail_donors = list(mask_row["available_donors"])
            masked_donors = list(mask_row["masked_donors"])
            obs_donors = [d for d in avail_donors if d not in set(masked_donors)]
            k_avail = int(mask_row["k"])
            obs_cells = int(mask_row["observed_cells"])
            rem_cells = int(mask_row["removed_cells"])
            frac_rem = float(mask_row["fraction_removed"]) if pd.notna(mask_row["fraction_removed"]) else 0.0

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Kênh hỗ trợ còn quan sát", f"{len(obs_donors)}/{k_avail}",
                      help=f"Đã che {len(masked_donors)} kênh ở mức {mask_level}%")
            m2.metric("Ô quan sát hỗ trợ bị che", f"{rem_cells:,}/{obs_cells:,}",
                      help=f"Tỷ lệ mất thực tế: {100 * frac_rem:.1f}%")
            m3.metric("Ca dự phòng trong nhóm", fb_text,
                      help=f"Tổng số ca dùng dự phòng trên toàn nhóm {DURATIONS_P3[n_bins]} · mức {mask_level}%")
            scale_val = scales.get(meter)
            m4.metric("Thang công suất fit", f"{scale_val:,.2f} W" if pd.notna(scale_val) else "[thiếu]")

            context_df, truth_df, preds_df, scores_all_lv = query_phase3_case(str(path), cid, mask_level)
            st.altair_chart(
                chart_phase3(case_row, context_df, truth_df, preds_df, show_truth, methods),
                use_container_width=True,
            )
            st.caption(
                f"Khóa ca `{cid}` · {meter} · [{fmt_utc(case_row['start_us'])}, "
                f"{fmt_utc(int(case_row['start_us']) + n_bins * BIN)}) · "
                f"{DURATIONS_P3[n_bins]} ({n_bins} ô) · Mức che {mask_level}% · "
                f"Lưu ý: Blend chọn α = {data['selection']['blend_alpha'][str(n_bins)]:g} nên trùng dự đoán Linear."
            )

            cur_scores = scores_all_lv[scores_all_lv["level_pct"] == mask_level].copy()
            base_scores = scores_all_lv[scores_all_lv["level_pct"] == 0][["study", "method", "nmae"]].rename(
                columns={"nmae": "nmae_0"}
            )
            cur_scores = cur_scores.merge(base_scores, on=["study", "method"], how="left")
            cur_scores["delta_vs_0"] = cur_scores["nmae"] - cur_scores["nmae_0"]
            st.markdown(f"**Điểm khôi phục của ca ở mức che {mask_level}%**")
            st.dataframe(
                cur_scores[["study", "method", "mae_w", "nmae", "delta_vs_0", "abs_energy_kwh", "fallback_bins", "fallback"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "study": "Lượt",
                    "method": "Phương pháp",
                    "mae_w": st.column_config.NumberColumn("MAE (W)", format="%.2f"),
                    "nmae": st.column_config.NumberColumn("nMAE", format="%.4f"),
                    "delta_vs_0": st.column_config.NumberColumn("ΔnMAE so với 0%", format="%+.4f"),
                    "abs_energy_kwh": st.column_config.NumberColumn("Sai số điện năng (kWh)", format="%.4f"),
                    "fallback_bins": "Ô dự phòng",
                    "fallback": "Lý do dự phòng",
                },
            )

            with st.expander("So sánh 3 mức che (0% / 50% / 100%) trên cùng ca này và danh sách kênh hỗ trợ"):
                piv = scores_all_lv.pivot_table(
                    index=["study", "method"], columns="level_pct", values="nmae", aggfunc="first"
                ).reset_index()
                piv.columns = ["Lượt", "Phương pháp", "nMAE (0%)", "nMAE (50%)", "nMAE (100%)"]
                piv["Δ(50%−0%)"] = piv["nMAE (50%)"] - piv["nMAE (0%)"]
                piv["Δ(100%−0%)"] = piv["nMAE (100%)"] - piv["nMAE (0%)"]
                st.dataframe(piv, hide_index=True, width="stretch")

                g_meter = graph_df[graph_df["meter_id"] == meter].sort_values("rank").copy()
                if len(g_meter):
                    avail_set, masked_set = set(avail_donors), set(masked_donors)
                    g_meter["status"] = g_meter["donor_id"].map(
                        lambda d: "Không có ô hợp lệ trong khoảng đích" if d not in avail_set
                        else (f"Bị che ở mức {mask_level}%" if d in masked_set else "Còn quan sát")
                    )
                    st.markdown(f"**Đồ thị kênh hỗ trợ học từ miền fit cho {meter} (tối đa 10 kênh)**")
                    st.dataframe(
                        g_meter[["rank", "donor_id", "spearman_rho", "common_fit_bins", "status"]],
                        hide_index=True,
                        width="stretch",
                        column_config={
                            "rank": "Hạng",
                            "donor_id": "Kênh hỗ trợ",
                            "spearman_rho": st.column_config.NumberColumn("Spearman ρ (fit)", format="%.4f"),
                            "common_fit_bins": "Mốc chung (fit)",
                            "status": f"Trạng thái ở mức {mask_level}%",
                        },
                    )
                else:
                    st.info(f"{meter} không có kênh hỗ trợ đạt ngưỡng trong miền fit.")

        st.divider()
        st.subheader("Tổng hợp sai số Q4/2023 theo độ dài, mức che và độ nhạy công tơ")
        scope = st.selectbox(
            "Phạm vi công tơ",
            list(SCOPE_LABELS),
            format_func=SCOPE_LABELS.get,
            key="scope",
        )
        sc_sum = summary_df[summary_df["scope"] == scope].copy()
        sc_sum["duration"] = sc_sum["n_bins"].map(DURATIONS_P3)
        sc_comp = comp_df[comp_df["scope"] == scope].copy()

        left_col, right_col = st.columns([1.05, 1.45])
        with left_col:
            st.markdown("**Xếp hạng nMAE tổng hợp 15 nhóm (5 độ dài × 3 mức che)**")
            st.dataframe(
                sc_comp[["study", "method", "scored_groups", "equal_group_nmae"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "study": "Lượt",
                    "method": "Phương pháp",
                    "scored_groups": "Nhóm đủ điểm",
                    "equal_group_nmae": st.column_config.NumberColumn("nMAE tổng hợp", format="%.4f"),
                },
            )
        with right_col:
            chart_methods = [m for m in (methods if not filtered.empty else P3_DEFAULT_METHODS) if m in set(sc_sum["method"])]
            if not chart_methods:
                chart_methods = ["Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted"]
            c_df = sc_sum[(sc_sum["method"].isin(chart_methods)) & (sc_sum["level_pct"] == mask_level)].copy()
            st.markdown(f"**nMAE trung bình đều theo công tơ tại mức che {mask_level}%**")
            st.altair_chart(
                alt.Chart(c_df).mark_line(point=True, strokeWidth=2.2).encode(
                    x=alt.X("duration:N", sort=list(DURATIONS_P3.values()), title="Độ dài khoảng che"),
                    y=alt.Y("meter_nmae:Q", title="nMAE trung bình đều theo công tơ"),
                    color=alt.Color("method:N", title="Phương pháp",
                                    scale=alt.Scale(domain=P3_METHODS, range=P3_COLORS[2:])),
                    tooltip=["duration", "method", "paired_cases", "paired_meters",
                             alt.Tooltip("meter_nmae:Q", format=".4f"),
                             alt.Tooltip("meter_mae_w:Q", format=",.2f")],
                ).properties(height=280),
                use_container_width=True,
            )

        st.markdown(f"**Bảng đầy đủ theo độ dài tại mức che {mask_level}% ({SCOPE_LABELS[scope]})**")
        tbl = sc_sum[sc_sum["level_pct"] == mask_level].sort_values(["n_bins", "meter_nmae", "method"])
        st.dataframe(
            tbl[["study", "duration", "method", "cases", "paired_cases", "paired_meters",
                 "prediction_rate", "fallback_cases", "meter_mae_w", "meter_nmae",
                 "case_nmae", "meter_abs_energy_kwh"]],
            hide_index=True,
            width="stretch",
            column_config={
                "study": "Lượt",
                "duration": "Khoảng che",
                "method": "Phương pháp",
                "cases": "Ca chọn",
                "paired_cases": "Ca ghép cặp",
                "paired_meters": "Công tơ",
                "prediction_rate": st.column_config.NumberColumn("Tỷ lệ đủ", format="%.2%"),
                "fallback_cases": "Ca dự phòng",
                "meter_mae_w": st.column_config.NumberColumn("MAE ct (W)", format="%.2f"),
                "meter_nmae": st.column_config.NumberColumn("nMAE ct", format="%.4f"),
                "case_nmae": st.column_config.NumberColumn("nMAE ca", format="%.4f"),
                "meter_abs_energy_kwh": st.column_config.NumberColumn("Điện năng ct (kWh)", format="%.3f"),
            },
        )

        with st.expander("Tác động che kênh hỗ trợ (ΔnMAE ghép cặp so với mức 0%)"):
            eff = effect_df[effect_df["scope"] == scope].copy()
            eff["duration"] = eff["n_bins"].map(DURATIONS_P3)
            st.dataframe(
                eff[["study", "duration", "level_pct", "method", "changed_cases", "scored_pairs",
                     "scored_meters", "meter_delta_nmae", "case_delta_nmae"]],
                hide_index=True,
                width="stretch",
                column_config={
                    "study": "Lượt",
                    "duration": "Khoảng che",
                    "level_pct": "Mức che (%)",
                    "method": "Phương pháp",
                    "changed_cases": "Ca đổi mặt nạ",
                    "scored_pairs": "Cặp đủ điểm",
                    "scored_meters": "Công tơ",
                    "meter_delta_nmae": st.column_config.NumberColumn("ΔnMAE ct", format="%+.4f"),
                    "case_delta_nmae": st.column_config.NumberColumn("ΔnMAE ca", format="%+.4f"),
                },
            )

        with st.expander("Kiểm chứng tái tạo & chi phí tài nguyên (T22)"):
            repro = data["reproduction"]
            r1, r2, r3 = st.columns(3)
            r1.metric("Kiểm tra T22 đạt", f"{repro['checks_passed']}/{repro['checks_total']}")
            r2.metric("Lệch dự đoán lớn nhất (T21 & E02)", f"{repro['max_prediction_diff_w']:.1f} W")
            r3.metric("Lệch tính lại độc lập tối đa", f"{repro['max_independent_recompute_diff']:.2e}")
            st.markdown("**Chi phí từng phương pháp trên 4.460 ca Q4 (469.062 ô–kịch bản/phương pháp)**")
            st.dataframe(data["method_costs"], hide_index=True, width="stretch")
            st.markdown("**Chi phí các công đoạn Giai đoạn 3 (gốc và tái tạo)**")
            st.dataframe(data["stage_costs"], hide_index=True, width="stretch")

    with tab_real:
        st.info(
            "Các đợt thiếu tự nhiên dưới đây trích trực tiếp từ bản đồ chất lượng Q03 (71 công tơ, 11.906.542 ô T14). "
            "Đợt thiếu tự nhiên **không có đáp án tham chiếu** nên chỉ dùng quan sát độ phủ kênh hỗ trợ ngoài thực tế, "
            "tách biệt với các ca chủ động che ở tab trước."
        )
        st.markdown("**Phân bố 136.514 đợt thiếu tự nhiên theo độ dài và tỷ lệ có kênh khác hợp lệ suốt đợt (Q03)**")
        buckets = data["q03_buckets"].copy()
        buckets["pct_continuous"] = 100.0 * buckets["with_continuous_support"] / buckets["episodes"]
        st.dataframe(
            buckets[["bucket_label", "episodes", "with_continuous_support", "pct_continuous", "with_any_support", "zero_support"]],
            hide_index=True,
            width="stretch",
            column_config={
                "bucket_label": "Nhóm thời lượng đợt",
                "episodes": "Tổng số đợt",
                "with_continuous_support": "Có ≥1 kênh hợp lệ suốt đợt",
                "pct_continuous": st.column_config.NumberColumn("Tỷ lệ liên tục (%)", format="%.2f%%"),
                "with_any_support": "Có ≥1 ô được hỗ trợ",
                "zero_support": "0 ô được hỗ trợ",
            },
        )

        curated = data["q03_curated"]
        ep_map = {item["label"]: item for item in curated}
        ep_labels = list(ep_map)
        chosen_ep_label = st.selectbox(
            "Chọn ví dụ đợt thiếu tự nhiên đã đối chiếu trực tiếp với panel T14 & đồ thị T19",
            ep_labels,
            index=0,
            key="real_episode",
        )
        ep = ep_map[chosen_ep_label]
        st.caption(
            f"Khóa đợt: `{ep['meter_id']}` · [{fmt_utc(ep['start_us'])}, {fmt_utc(ep['end_us'])}) · "
            f"Nguồn bảng: `{man['runs']['Q03']}` & nhật ký `{man['runs']['T11']}`"
        )
        e1, e2, e3, e4 = st.columns(4)
        e1.metric("Thời lượng đợt thật", f"{ep['bins'] * 15:,} phút ({ep['bins']} ô)")
        e2.metric("Ô có ≥1 kênh khác hợp lệ", f"{ep['supported_bins']:,}/{ep['bins']:,}")
        e3.metric("Kênh khác hợp lệ suốt đợt", str(ep["continuous_channels"]))
        e4.metric("Kênh top-10 T19 hợp lệ suốt đợt", f"{ep['top10_continuous_count']}/{ep['top10_total']}")

        left_ep, right_ep = st.columns([1, 1.4])
        with left_ep:
            st.markdown("**Lý do loại ô trong đợt (T14)**")
            st.dataframe(
                pd.DataFrame([
                    {"Lý do chính": Q03_REASON_VI.get(r, r), "Mã": r, "Số ô": n}
                    for r, n in ep["reasons"]
                ]),
                hide_index=True,
                width="stretch",
            )
            st.markdown("**Khoảng nhật ký T11 giao với đợt**")
            if ep["logs"]:
                st.dataframe(
                    pd.DataFrame([
                        {"Chỉ số T11": i, "Đầu khoảng UTC": fmt_utc(a), "Cuối khoảng UTC": fmt_utc(b)}
                        for i, a, b in ep["logs"]
                    ]),
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.info("Không có khoảng nhật ký T11 của công tơ giao với đợt này.")
        with right_ep:
            st.markdown("**Kênh khác còn quan sát được trong đợt (đối chiếu với đồ thị hỗ trợ T19)**")
            if ep["channels"]:
                ch_df = pd.DataFrame(ep["channels"])
                st.dataframe(
                    ch_df,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "channel": "Công tơ khác",
                        "valid_bins": "Ô hợp lệ",
                        "episode_bins": "Ô trong đợt",
                        "continuous": "Hợp lệ suốt đợt",
                        "t19_rank": "Hạng T19",
                        "spearman_rho": st.column_config.NumberColumn("Spearman ρ (fit)", format="%.4f"),
                    },
                )
            else:
                st.warning("Không có bất kỳ công tơ nào khác hợp lệ trong suốt đợt này (sự cố đồng thời toàn hệ thống).")

        q03_dir = path / "q03_tables"
        if q03_dir.is_dir():
            with st.expander("Tra cứu thêm các đợt thật khác từ bảng Q03 (136.514 đợt)"):
                b1, b2 = st.columns(2)
                q_meter = b1.selectbox("Công tơ (Q03)", all_meters, index=all_meters.index(ep["meter_id"]), key="q03_meter")
                min_bins = b2.selectbox("Thời lượng tối thiểu", [1, 4, 24, 96, 288], index=2, format_func=DURATIONS_P3.get, key="q03_min_bins")
                with duckdb.connect(config={"threads": "2"}) as con:
                    rows = con.execute(
                        """SELECT meter_id, start_us, end_us, bins, supported_bins, continuous_channels
                           FROM read_parquet(?) WHERE meter_id = ? AND bins >= ?
                           ORDER BY bins DESC, start_us LIMIT 50""",
                        [str(q03_dir / "support.parquet"), q_meter, int(min_bins)],
                    ).df()
                if rows.empty:
                    st.info(f"Công tơ `{q_meter}` không có đợt thiếu tự nhiên nào dài từ {DURATIONS_P3[min_bins]} trở lên.")
                else:
                    rows["Bắt đầu UTC"] = rows["start_us"].map(fmt_utc)
                    rows["Kết thúc UTC"] = rows["end_us"].map(fmt_utc)
                    st.dataframe(
                        rows[["meter_id", "Bắt đầu UTC", "Kết thúc UTC", "bins", "supported_bins", "continuous_channels"]],
                        hide_index=True,
                        width="stretch",
                    )


def render(directory):
    path = directory.resolve()
    try:
        manifest_bytes = (path / "bundle_manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes)
    except (ValueError, OSError) as exc:
        st.error(f"Không đọc được gói demo tại {path}. {exc}")
        return
    try:
        if manifest.get("kind") == "honda_phase3":
            render_phase3(path, manifest_bytes)
        else:
            render_legacy(path, manifest_bytes)
    except (ValueError, OSError) as exc:
        st.error(f"Lỗi kiểm tra toàn vẹn gói demo tại {path}. {exc}")


def demo_directory(requested):
    root = Path(__file__).resolve().parents[1]
    packaged = root / "bundle"
    if requested is not None:
        path = requested.resolve()
        if path != packaged or path.exists():
            return path
    for candidate in (packaged, root / "runs/t23_delivery_r4/bundle",
                      root / "runs/t23_delivery_r2/bundle",
                      root / "runs/t15_delivery/bundle", root / "runs/t09_demo/bundle"):
        if (candidate / "bundle_manifest.json").is_file():
            return candidate
    return packaged


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args(sys.argv[1:])
    st.set_page_config(page_title="Khôi phục công suất Honda", layout="wide")
    render(demo_directory(args.bundle))


if __name__ == "__main__":
    main()
