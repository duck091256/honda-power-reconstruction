"""T23 Phase 3 delivery: unified portable bundle, SVG charts, verified report, and ZIP smoke test."""
from datetime import UTC, datetime
import os
from pathlib import Path
from shutil import copy2
import subprocess
import sys
from zipfile import ZIP_STORED, ZipFile

import duckdb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .phase3_charts import DURATIONS, build_all_charts, fmt_vn, validate_svg
from .quality_engine import Duck, detail, load_map, load_panel
from .run import completed_input, read_json, sha256, write_json

ROOT = Path(__file__).resolve().parents[2]
DURATION_LABEL = dict(DURATIONS)
CURATED_EPISODE_SPECS = [
    ("6 giờ · H1.Z11 (ví dụ Q05, 24/24 ô hỗ trợ)", ("H1.Z11", 1607072400000000, 1607094000000000)),
    ("24 giờ · H3.Z48 (96/96 ô hỗ trợ, 22 kênh liên tục)", ("H3.Z48", 1675096200000000, 1675182600000000)),
    ("72,5 giờ · H3.Z48 (290/290 ô hỗ trợ, 15 kênh liên tục)", ("H3.Z48", 1681475400000000, 1681736400000000)),
    ("6 giờ · H1.Z21 (1/24 ô hỗ trợ, có liên kết nhật ký T11)", ("H1.Z21", 1682740800000000, 1682762400000000)),
    ("73,5 giờ · H3.Z71 (0/294 ô hỗ trợ, 80 khoảng nhật ký T11)", ("H3.Z71", 1694762100000000, 1695026700000000)),
]


def utc_str(us):
    return datetime.fromtimestamp(int(us) / 1_000_000, UTC).strftime("%Y-%m-%d %H:%M UTC")


def sql_lit(path):
    return "'" + str(path).replace("'", "''") + "'"


def build_unified_tables(bundle, cases_dir, support_dir, t21_dir, e02_dir, checks):
    """Export unified Q4 Parquet/CSV tables for all 8 methods across T21 and E02."""
    with duckdb.connect(config={"threads": "2", "memory_limit": "1GB"}) as con:
        # 1. Verify T21 Linear == E02 Linear across all 469,062 Q4 bin-scenarios before deduplicating
        max_lin_diff = con.execute("""
            select max(abs(a.pred_w - b.pred_w))
            from read_parquet(?) a
            join read_parquet(?) b using (case_id, meter_id, n_bins, level_pct, bin_us)
            where a.method = 'Linear' and b.method = 'Linear'
        """, [str(t21_dir / "predictions.parquet"), str(e02_dir / "predictions.parquet")]).fetchone()[0]
        checks.check("T21 and E02 Linear predictions agree exactly", 0.0, float(max_lin_diff), "predictions_all.parquet")

        # 2. Export Q4 cases, masked context, truth, and masks
        con.execute(f"""
            copy (
                select case_id, split, meter_id, start_us, n_bins,
                       strftime(make_timestamp(start_us), '%Y-%m') as month_utc
                from read_csv({sql_lit(cases_dir / 'cases.csv')}) where split = 'test'
                order by meter_id, n_bins, start_us
            ) to {sql_lit(bundle / 'cases_test.parquet')} (format parquet, compression zstd)
        """)
        con.execute(f"""
            copy (
                select m.case_id, m.bin_us, m.observed_w, m.state
                from read_parquet({sql_lit(cases_dir / 'masked.parquet')}) m
                join (select case_id from read_csv({sql_lit(cases_dir / 'cases.csv')}) where split = 'test') c using (case_id)
                order by m.case_id, m.bin_us
            ) to {sql_lit(bundle / 'masked_test.parquet')} (format parquet, compression zstd)
        """)
        con.execute(f"""
            copy (
                select t.case_id, t.bin_us, t.ref_w
                from read_parquet({sql_lit(cases_dir / 'truth.parquet')}) t
                join (select case_id from read_csv({sql_lit(cases_dir / 'cases.csv')}) where split = 'test') c using (case_id)
                order by t.case_id, t.bin_us
            ) to {sql_lit(bundle / 'truth_test.parquet')} (format parquet, compression zstd)
        """)
        con.execute(f"""
            copy (
                select case_id, meter_id, n_bins, level_pct, k, available_donors, masked_donors,
                       observed_cells, removed_cells, fraction_removed, canonical_level_pct, support_status
                from read_parquet({sql_lit(support_dir / 'masks.parquet')}) where split = 'test'
                order by case_id, level_pct
            ) to {sql_lit(bundle / 'masks_test.parquet')} (format parquet, compression zstd)
        """)

        # 3. Unified predictions across all 8 distinct methods (sorted by case_id, level_pct for fast filtering)
        con.execute(f"""
            copy (
                select case_id, meter_id, n_bins, level_pct, method, bin_us, pred_w, fallback, missing_reason
                from (
                    select * from read_parquet({sql_lit(t21_dir / 'predictions.parquet')})
                    union all
                    select * from read_parquet({sql_lit(e02_dir / 'predictions.parquet')}) where method <> 'Linear'
                )
                order by case_id, level_pct, method, bin_us
            ) to {sql_lit(bundle / 'predictions_all.parquet')} (format parquet, compression zstd)
        """)

        pred_cnt = con.execute("select count(*) from read_parquet(?)", [str(bundle / "predictions_all.parquet")]).fetchone()[0]
        checks.check("unified predictions row count (8 methods x 3 levels x 156,354 bins)", 8 * 3 * 156354, pred_cnt, "predictions_all.parquet")

        # 4. Unified case scores & by_meter in Parquet (deduplicating Linear to T21 while keeping study tag)
        con.execute(f"""
            copy (
                select 'T21' as study, * from read_csv({sql_lit(t21_dir / 'case_scores.csv')}, all_varchar=false, sample_size=-1)
                union all
                select 'E02' as study, * from read_csv({sql_lit(e02_dir / 'case_scores.csv')}, all_varchar=false, sample_size=-1) where method <> 'Linear'
                order by case_id, level_pct, method
            ) to {sql_lit(bundle / 'case_scores_all.parquet')} (format parquet, compression zstd)
        """)
        con.execute(f"""
            copy (
                select 'T21' as study, * from read_csv({sql_lit(t21_dir / 'by_meter.csv')}, sample_size=-1)
                union all
                select 'E02' as study, * from read_csv({sql_lit(e02_dir / 'by_meter.csv')}, sample_size=-1) where method <> 'Linear'
                order by scope, n_bins, level_pct, method, meter_id
            ) to {sql_lit(bundle / 'by_meter_all.parquet')} (format parquet, compression zstd)
        """)

    # 5. Unified summary, comparison, mask_effect, and test candidate_counts CSVs
    cand = pd.read_csv(cases_dir / "candidate_counts.csv")
    cand[cand["split"] == "test"].sort_values(["meter_id", "n_bins"]).to_csv(bundle / "candidate_counts_test.csv", index=False)

    t21_sum = pd.read_csv(t21_dir / "summary.csv").assign(study="T21")
    e02_sum = pd.read_csv(e02_dir / "summary.csv").assign(study="E02")
    # Keep Linear once for scope all & without_H1.Z20 (from T21) AND keep E02 Linear for without_H2.Z62
    e02_sum_keep = e02_sum[(e02_sum["method"] != "Linear") | (e02_sum["scope"] == "without_H2.Z62")]
    summary_all = pd.concat([t21_sum, e02_sum_keep], ignore_index=True).sort_values(["scope", "n_bins", "level_pct", "meter_nmae", "method"])
    summary_all.to_csv(bundle / "summary_all.csv", index=False)

    t21_comp = pd.read_csv(t21_dir / "comparison.csv").assign(study="T21")
    e02_comp = pd.read_csv(e02_dir / "comparison.csv").assign(study="E02")
    e02_comp_keep = e02_comp[(e02_comp["method"] != "Linear") | (e02_comp["scope"] == "without_H2.Z62")]
    comp_all = pd.concat([t21_comp, e02_comp_keep], ignore_index=True).sort_values(["scope", "equal_group_nmae", "method"])
    comp_all.to_csv(bundle / "comparison_all.csv", index=False)

    t21_eff = pd.read_csv(t21_dir / "mask_effect.csv").assign(study="T21")
    e02_eff = pd.read_csv(e02_dir / "mask_effect.csv").assign(study="E02")
    e02_eff_keep = e02_eff[(e02_eff["method"] != "Linear") | (e02_eff["scope"] == "without_H2.Z62")]
    mask_effect_all = pd.concat([t21_eff, e02_eff_keep], ignore_index=True).sort_values(["scope", "n_bins", "level_pct", "method"])
    mask_effect_all.to_csv(bundle / "mask_effect_all.csv", index=False)

    return summary_all, comp_all, mask_effect_all


def build_q03_section(bundle, q03_dir, full_dir, support_dir, checks):
    """Package Q03 natural-episode tables, duration-bucket stats, and curated episode cross-checks."""
    q03_tables = q03_dir / "level_71" / "tables"
    dest = bundle / "q03_tables"
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("episodes.parquet", "episode_reasons.parquet", "support.parquet", "log_links.parquet"):
        copy2(q03_tables / name, dest / name)

    graph_df = pd.read_csv(support_dir / "support_graph.csv")
    graph_lookup = {}
    for row in graph_df.itertuples(index=False):
        graph_lookup.setdefault(row.meter_id, {})[row.donor_id] = (int(row.rank), float(row.spearman_rho))

    meters = sorted(p.stem for p in (full_dir / "panel").glob("*.parquet"))
    with duckdb.connect(config={"threads": "2", "memory_limit": "1GB"}) as conn:
        buckets = conn.execute("""
            select
              case
                when bins < 4 then '<1 giờ (1–3 ô)'
                when bins < 24 then '1–<6 giờ (4–23 ô)'
                when bins < 96 then '6–<24 giờ (24–95 ô)'
                when bins < 288 then '24–<72 giờ (96–287 ô)'
                else '≥72 giờ (≥288 ô)'
              end as bucket_label,
              min(bins) as sort_key,
              count(*)::int as episodes,
              count(*) filter(where continuous_channels > 0)::int as with_continuous_support,
              count(*) filter(where supported_bins > 0)::int as with_any_support,
              count(*) filter(where supported_bins = 0)::int as zero_support
            from read_parquet(?)
            group by 1 order by sort_key
        """, [str(q03_tables / "support.parquet")]).df()
        buckets.drop(columns=["sort_key"]).to_csv(bundle / "q03_bucket_summary.csv", index=False)

        db = Duck(conn, "snappy")
        load_map(db, q03_tables)
        load_panel(db, full_dir / "panel", meters)
        curated = []
        for label, key in CURATED_EPISODE_SPECS:
            obs = detail(db, key)
            bins, supported, continuous = obs["support"]
            meter = key[0]
            top10 = graph_lookup.get(meter, {})
            channels = []
            top10_cont = 0
            for ch, valid_bins in sorted(obs["channels"], key=lambda x: (-x[1], x[0])):
                is_cont = (valid_bins == bins)
                rank, rho = top10.get(ch, (None, None))
                if rank is not None and is_cont:
                    top10_cont += 1
                channels.append({
                    "channel": ch,
                    "valid_bins": int(valid_bins),
                    "episode_bins": int(bins),
                    "continuous": bool(is_cont),
                    "t19_rank": rank,
                    "spearman_rho": rho,
                })
            curated.append({
                "label": label,
                "meter_id": meter,
                "start_us": int(key[1]),
                "end_us": int(key[2]),
                "bins": int(bins),
                "supported_bins": int(supported),
                "continuous_channels": int(continuous),
                "top10_total": len(top10),
                "top10_continuous_count": int(top10_cont),
                "reasons": [[r, int(n)] for r, n in obs["reasons"]],
                "logs": [[int(i), int(a), int(b)] for i, a, b in obs["logs"]],
                "channels": channels,
            })
        checks.check("curated Q03 real episodes verified against T14 panel", len(CURATED_EPISODE_SPECS), len(curated), "q03_curated_episodes.json")
        checks.check("Q05 6h H1.Z11 episode matches 24/24 supported", [24, 24, 24],
                     [curated[0]["bins"], curated[0]["supported_bins"], curated[0]["continuous_channels"]], "q03_curated_episodes.json")
        checks.check("H1.Z21 6h episode matches 1/24 supported and T11 log index 36", [24, 1, [36]],
                     [curated[3]["bins"], curated[3]["supported_bins"], [row[0] for row in curated[3]["logs"]]], "q03_curated_episodes.json")
    write_json(bundle / "q03_curated_episodes.json", curated)
    return buckets.drop(columns=["sort_key"]), curated


def select_examples(bundle):
    """Deterministically select verified long-gap, empty-group, and fallback examples."""
    cases = pd.read_parquet(bundle / "cases_test.parquet")
    masks = pd.read_parquet(bundle / "masks_test.parquet")
    scores = pd.read_parquet(bundle / "case_scores_all.parquet")
    cand = pd.read_csv(bundle / "candidate_counts_test.csv")

    # Select H3.Z46 72h case where BoostResidual shows clear monotonic degradation across 0% -> 50% -> 100%
    b72 = scores[(scores["n_bins"] == 288) & (scores["method"] == "BoostResidual") & (scores["meter_id"] != "H2.Z62")]
    p = b72.pivot(index=["case_id", "meter_id"], columns="level_pct", values="nmae").reset_index()
    p["delta_100_0"] = p[100] - p[0]
    good = p[(p[0] < 0.5) & (p[50] > p[0]) & (p[100] > p[50])].sort_values(["delta_100_0", "case_id"], ascending=[False, True])
    chosen = good.iloc[0]
    cid = str(chosen["case_id"])
    crow = cases[cases["case_id"] == cid].iloc[0]
    m0 = masks[(masks["case_id"] == cid) & (masks["level_pct"] == 0)].iloc[0]
    m50 = masks[(masks["case_id"] == cid) & (masks["level_pct"] == 50)].iloc[0]
    m100 = masks[(masks["case_id"] == cid) & (masks["level_pct"] == 100)].iloc[0]
    example_case = {
        "case_id": cid,
        "meter_id": str(crow["meter_id"]),
        "n_bins": int(crow["n_bins"]),
        "start_us": int(crow["start_us"]),
        "k": int(m0["k"]),
        "masked_50": len(m50["masked_donors"]),
        "masked_100": len(m100["masked_donors"]),
        "boost_nmae_0": float(chosen[0]),
        "boost_nmae_50": float(chosen[50]),
        "boost_nmae_100": float(chosen[100]),
    }

    # Verified empty group on a meter that HAS short Q4 cases (e.g., H1.Z10 at 72h)
    q4_meters = set(cases["meter_id"].unique())
    empty_df = cand[(cand["meter_id"].isin(q4_meters)) & (cand["selected_cap30"] == 0) & (cand["n_bins"] == 288)].sort_values("meter_id")
    erow = empty_df.iloc[0]
    example_empty = {
        "meter_id": str(erow["meter_id"]),
        "n_bins": int(erow["n_bins"]),
        "reason": str(erow["status_or_reason"]),
        "longest_valid_streak_bins": int(erow["longest_valid_streak_bins"]),
        "dominant_invalid_reason": str(erow["dominant_invalid_reason"]),
    }

    # Verified PCHIP fallback case (H3.Z48 only_two_edges)
    fb = scores[scores["fallback"].fillna("") != ""].sort_values(["case_id", "level_pct"])
    fb_row = fb.iloc[0] if len(fb) else None
    example_fallback = None if fb_row is None else {
        "case_id": str(fb_row["case_id"]),
        "meter_id": str(fb_row["meter_id"]),
        "n_bins": int(fb_row["n_bins"]),
        "method": str(fb_row["method"]),
        "fallback": str(fb_row["fallback"]),
    }
    return example_case, example_empty, example_fallback


def write_report(path, meta, inv_man, t14_man, t18_sum, t19_sum, t20_sel, cand_df, e01_comp, summary_all, comp_all, mask_effect_all, bucket_df, curated, stage_costs, method_costs, repro_json, ex_case, ex_empty, ex_fallback):
    lines = [
        "# Báo cáo Giai đoạn 3 · Khôi phục khoảng trống dài với công tơ hỗ trợ (Honda P)",
        "",
        f"**Mã bàn giao:** `{meta['delivery_run']}` · **Cấu hình khóa:** `configs/evaluation_v3_1.json` (SHA-256 `{meta['config_sha256']}`)",
        f"**Chuỗi run đã đối soát:** T11 `{meta['t11_run']}` · T14 `{meta['t14_run']}` · Q03 `{meta['q03_run']}` · "
        f"T18 `{meta['t18_run']}` · T19 `{meta['t19_run']}` · T20 `{meta['t20_run']}` · T21 `{meta['t21_run']}` · "
        f"E01 `{meta['e01_run']}` · E02 `{meta['e02_run']}` · T22 `{meta['t22_run']}`.",
        "",
        "## 1. Tóm tắt kết quả chính và phễu dữ liệu",
        "",
        "Trên **4.460 ca đánh giá quý IV/2023 UTC** (39 công tơ, 156.354 ô tham chiếu, 5 độ dài từ 15 phút đến 72 giờ, "
        "3 mức che kênh hỗ trợ 0% / 50% / 100%), **Linear** (và **Blend**, do chọn α = 1 ở cả năm độ dài) đạt nMAE tổng hợp 15 nhóm thấp nhất là **0,4849**, "
        "thấp hơn **BoostResidual** (**0,5054**), **PCHIP** (**0,5060**), **SeasonalAdjusted** (**0,5155**), "
        "**RidgeResidual** (**3,8097**), **ExtraTrees** (**7,6369**) và **Seasonal** (**7,7086**). "
        "Toàn bộ 8 phương pháp dự đoán đủ 100% ở cả ba mức che. Quý IV/2023 đã từng được xem ở T14 nên kết quả này mang tính khám phá hồi cứu.",
        "",
        "| Bước trong phễu dữ liệu | Quy mô thực đo trong workspace | Ghi chú nguồn và điều kiện |",
        "| --- | ---: | --- |",
        f"| Thư mục URN cục bộ (T11) | {fmt_vn(inv_man['inventory_rows'], 0)} URN | Đối chiếu bảng 2 & 4 của Engel và cộng sự |",
        f"| Nguồn công suất tác dụng điện P hợp lệ (T11) | {fmt_vn(inv_man['eligible'], 0)} tệp gzip | {fmt_vn(t14_man['rows'], 0)} dòng phút, {fmt_vn(inv_man['selected_bytes'], 0)} byte gzip (bài báo báo cáo 57 kênh sau kiểm định §3.1) |",
        f"| Bảng công suất 15 phút (T14) | {fmt_vn(t14_man['bins'], 0)} ô | Khóa `(meter_id, bin_us)` UTC, phạm vi riêng từng kênh |",
        f"| Ô tham chiếu hợp lệ (T14) | {fmt_vn(t14_man['valid'], 0)} ô / {t14_man['channels_with_reference']} công tơ | Đủ 15 vị trí phút UTC, loại khoảng nhật ký đệm ±15 phút và vùng đồng hồ ABB trước 01/04/2020 |",
        f"| Đồ thị công tơ hỗ trợ miền fit (T19) | {t19_sum['meters_with_scale']}/71 công tơ · {t19_sum['directed_edges']} cạnh | 01/04/2020–25/03/2023 UTC, tối đa 10 kênh/công tơ, ≥1.000 mốc chung |",
        f"| Tập ca hồi cứu v3.1 (T18) | {fmt_vn(t18_sum['cases'], 0)} ca ({fmt_vn(t18_sum['truth_rows'], 0)} ô đáp án) | Fit: 6.219 ca (44 ct) · Val Q2–Q3: 4.686 ca (40 ct) · Test Q4: 4.460 ca (39 ct, 156.354 ô) |",
        "",
        "## 2. Độ phủ theo độ dài, mẫu số và lý do nhóm rỗng (T18–T19)",
        "",
        "| Độ dài khoảng che | Fit (01/04/2020–25/03/2023) | Kiểm định Q2–Q3 (01/04–24/09/2023) | Chấm Q4 (01/10/2023–01/01/2024) | Công tơ Q4 có 0 ca |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    meters_by = cand_df[cand_df["selected_cap30"] > 0].groupby(["split", "n_bins"])["meter_id"].nunique().to_dict()
    total_meters = int(cand_df["meter_id"].nunique())
    for nb, lbl in DURATIONS:
        fc = t18_sum["by_split"]["fit"][str(nb)]
        vc = t18_sum["by_split"]["val"][str(nb)]
        tc = t18_sum["by_split"]["test"][str(nb)]
        fm = int(meters_by.get(("fit", nb), 0))
        vm = int(meters_by.get(("val", nb), 0))
        tm = int(meters_by.get(("test", nb), 0))
        lines.append(
            f"| {lbl} ({nb} ô) | {fmt_vn(fc, 0)} ca / {fm} ct | {fmt_vn(vc, 0)} ca / {vm} ct | "
            f"{fmt_vn(tc, 0)} ca / {tm} ct | {total_meters - tm}/{total_meters} ct |"
        )
    lines.extend([
        "",
        "- **Khớp T14:** Ba độ dài cũ (15 phút, 1 giờ, 6 giờ) giữ chính xác 3.487 khóa ca test của T14; dự đoán `Linear` khớp 0,0 W.",
        "- **Lý do nhóm rỗng ở Q4:** 32/71 công tơ không có ca ở bất kỳ độ dài nào do `out_of_scope_in_split` hoặc `no_valid_reference_in_split`. "
        f"Trong 39 công tơ còn lại, có 2 công tơ thiếu ca 24 giờ và 21 công tơ thiếu ca 72 giờ do `max_streak_shorter_than_gap_plus_edges` "
        f"(ví dụ `{ex_empty['meter_id']}` có chuỗi hợp lệ dài nhất {ex_empty['longest_valid_streak_bins']} ô < 290 ô cần cho 72 giờ, nguyên nhân chính `{ex_empty['dominant_invalid_reason']}`).",
        "- **Mặt nạ kênh hỗ trợ (T19):** Cả 4.460 ca Q4 đều có K ≥ 1 kênh hỗ trợ còn quan sát và cả ba mức che 0% / 50% / 100% đều tạo mặt nạ khác nhau (4.460/4.460 ca đổi mặt nạ ở mỗi cặp mức).",
        "",
        "## 3. Sai số khôi phục trên Q4/2023 và tác động mất kênh hỗ trợ (T21 & E02)",
        "",
        "### 3.1. Xếp hạng tổng hợp 8 phương pháp (Kiểm định Q2–Q3 vs Q4 và độ nhạy công tơ)",
        "",
        "Điểm tổng hợp lấy trung bình theo ca trong từng công tơ, sau đó trung bình đều giữa các công tơ có ca, rồi trung bình đều qua 15 nhóm (5 độ dài × 3 mức che). "
        "Đơn vị: **nMAE không có đơn vị** (MAE theo W chia cho thang fit của từng công tơ `max(1 W, mean(|P|))`).",
        "",
        "| Phương pháp | Lượt | nMAE Val Q2–Q3 (40 ct / 4.686 ca) | nMAE Q4 toàn bộ (39 ct / 4.460 ca) | nMAE Q4 bỏ H1.Z20 (38 ct) | nMAE Q4 bỏ H2.Z62 (38 ct, E02) | Ghi chú |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- |",
    ])
    val_map = e01_comp[e01_comp["label"] == "all"].set_index("method")["nmae"].to_dict()
    q4_all = comp_all[comp_all["scope"] == "all"].set_index("method")
    q4_z20 = comp_all[comp_all["scope"] == "without_H1.Z20"].set_index("method")
    q4_z62 = comp_all[comp_all["scope"] == "without_H2.Z62"].set_index("method")
    order_methods = ["Linear", "Blend", "BoostResidual", "PCHIP", "SeasonalAdjusted", "RidgeResidual", "ExtraTrees", "Seasonal"]
    method_notes = {
        "Linear": "Chỉ dùng 2 biên đích; bất biến theo mức che",
        "Blend": "T20 chọn α = 1 ở cả 5 độ dài → trùng dự đoán Linear",
        "BoostResidual": "Học phần dư (truth − Linear)/thang fit bằng HistGBR",
        "PCHIP": f"1 ca dự phòng Linear (`{ex_fallback['meter_id']}`, 1 giờ, `only_two_edges`)" if ex_fallback else "Nội suy PCHIP trên ngữ cảnh quan sát",
        "SeasonalAdjusted": "Nội suy phần dư quanh hồ sơ tuần UTC; bất biến theo mức che",
        "RidgeResidual": "Hồi quy Ridge phần dư; nhạy mạnh với ngoại lệ kênh hỗ trợ ở mức 0%",
        "ExtraTrees": "100 cây, lá ≥2; dự đoán mức tuyệt đối → sai số lớn khi dịch chuyển phân bố & thang nhỏ",
        "Seasonal": "Trung vị thứ × ô giờ UTC từ miền fit; bất biến theo mức che",
    }
    for m in order_methods:
        study = str(q4_all.loc[m, "study"])
        v_str = fmt_vn(float(val_map[m]), 4) if m in val_map else "—"
        a_str = fmt_vn(float(q4_all.loc[m, "equal_group_nmae"]), 4)
        z20_str = fmt_vn(float(q4_z20.loc[m, "equal_group_nmae"]), 4)
        z62_str = fmt_vn(float(q4_z62.loc[m, "equal_group_nmae"]), 4) if m in q4_z62.index else "—"
        lines.append(f"| {m} | {study} | {v_str} | {a_str} | {z20_str} | {z62_str} | {method_notes[m]} |")

    lines.extend([
        "",
        "![Sai số nMAE theo độ dài và mức che](charts/nmae_by_duration_mask.svg)",
        "",
        "![Chuyển kỳ Q2-Q3 sang Q4 và độ nhạy công tơ](charts/sensitivity_meters_and_val_vs_q4.svg)",
        "",
        "### 3.2. Chi tiết theo độ dài khoảng trống tại mức che 0% và 100% (Toàn bộ 39 công tơ Q4)",
        "",
        "| Độ dài | Mẫu số ghép cặp | Phương pháp | Lượt | Mức che | nMAE đều công tơ | nMAE đều ca | MAE công tơ (W) | Điện năng công tơ (kWh) | Ca dự phòng |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    s_all = summary_all[summary_all["scope"] == "all"]
    focus_methods = ["Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted", "ExtraTrees", "Seasonal"]
    for nb, lbl in DURATIONS:
        for m in focus_methods:
            levels_for_m = [0, 100] if m in ("BoostResidual", "ExtraTrees") else [0]
            for lv in levels_for_m:
                row = s_all[(s_all["n_bins"] == nb) & (s_all["method"] == m) & (s_all["level_pct"] == lv)].iloc[0]
                lv_txt = f"{lv}%" if m in ("BoostResidual", "ExtraTrees") else "0/50/100% (bất biến)"
                lines.append(
                    f"| {lbl} | {int(row['paired_cases'])} ca / {int(row['paired_meters'])} ct | {m} | {row['study']} | {lv_txt} | "
                    f"{fmt_vn(float(row['meter_nmae']), 4)} | {fmt_vn(float(row['case_nmae']), 4)} | "
                    f"{fmt_vn(float(row['meter_mae_w']), 2)} | {fmt_vn(float(row['meter_abs_energy_kwh']), 3)} | {int(row['fallback_cases'])} |"
                )

    lines.extend([
        "",
        "### 3.3. Tác động che kênh hỗ trợ (ΔnMAE = nMAE mức che − nMAE mức 0% trên cùng ca)",
        "",
        "Các phương pháp chỉ dùng công tơ đích (`Linear`, `Blend`, `Seasonal`, `PCHIP`, `SeasonalAdjusted`) có ΔnMAE = **0,0000** ở mọi độ dài và mức che. "
        "Bảng dưới báo trung bình đều theo công tơ trên toàn bộ các ca có mặt nạ thay đổi thực tế (toàn bộ 39 công tơ Q4):",
        "",
        "| Độ dài | Cặp ghép đủ điểm | BoostResidual Δ(50%−0%) | BoostResidual Δ(100%−0%) | ExtraTrees Δ(50%−0%) | ExtraTrees Δ(100%−0%) | RidgeResidual Δ(100%−0%) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    eff_all = mask_effect_all[mask_effect_all["scope"] == "all"]
    for nb, lbl in DURATIONS:
        def get_delta(method, lv):
            r = eff_all[(eff_all["n_bins"] == nb) & (eff_all["method"] == method) & (eff_all["level_pct"] == lv)].iloc[0]
            return float(r["meter_delta_nmae"]), int(r["scored_pairs"]), int(r["scored_meters"])

        b50, npair, nmet = get_delta("BoostResidual", 50)
        b100, _, _ = get_delta("BoostResidual", 100)
        e50, _, _ = get_delta("ExtraTrees", 50)
        e100, _, _ = get_delta("ExtraTrees", 100)
        r100, _, _ = get_delta("RidgeResidual", 100)
        lines.append(
            f"| {lbl} | {npair} ca / {nmet} ct | {fmt_vn(b50, 4)} | {fmt_vn(b100, 4)} | "
            f"{fmt_vn(e50, 4)} | {fmt_vn(e100, 4)} | {fmt_vn(r100, 4)} |"
        )

    lines.extend([
        "",
        "![Tác động che kênh hỗ trợ ΔnMAE](charts/mask_effect_delta_nmae.svg)",
        "",
        f"- **Diễn giải chính:** Ở 72 giờ (154 ca / 18 công tơ), che toàn bộ kênh hỗ trợ làm `BoostResidual` tăng sai số thêm **+0,0253 nMAE** "
        f"(và trên ca ví dụ demo `{ex_case['meter_id']}` khóa `{ex_case['case_id'][:12]}`, nMAE tăng từ **{fmt_vn(ex_case['boost_nmae_0'], 4)}** → **{fmt_vn(ex_case['boost_nmae_50'], 4)}** → **{fmt_vn(ex_case['boost_nmae_100'], 4)}**). "
        "Ngược lại, ở 24 giờ (819 ca / 37 công tơ), che 100% làm `BoostResidual` giảm nhẹ **−0,0129 nMAE** (trung bình 3 mức 0,6036 so với Linear 0,6055). "
        "Điều này cho thấy kênh hỗ trợ có thể giúp ở khoảng rất dài nhưng cũng dễ mang nhiễu chuyển kỳ vào mô hình học phần dư.",
        "- **Độ nhạy theo công tơ:** Khi loại `H2.Z62` (thang fit chỉ 14,76 W), nMAE tổng hợp Q4 của `Linear` giảm từ **0,4849** xuống **0,2964**, `PCHIP` đạt **0,2988**, `BoostResidual` đạt **0,3178**; ở 72 giờ (140 ca / 17 ct), `Linear` đạt 0,1684 (trung bình đều công tơ) so với `BoostResidual` 0,2126 (nhưng tính theo trung bình đều ca, `BoostResidual` đạt 0,1358 thấp hơn `Linear` 0,1773 — phản ánh sự chênh lệch trọng số giữa công tơ có nhiều và ít ca dài).",
        "",
        "## 4. Ví dụ đợt thiếu tự nhiên thực tế từ bản đồ chất lượng (Q03 / Q05)",
        "",
        "Khác với tập ca chủ động che có hạn mức 30 ca/công tơ/độ dài ở trên, phân bố gián đoạn thực tế trong toàn lịch sử 71 kênh (`runs/q03_map_r2`, 136.514 đợt) "
        "chủ yếu là các khoảng ngắn: **97,22%** đợt dài dưới 1 giờ (132.718 đợt), trong khi 142 đợt dài 24–<72 giờ và 256 đợt dài ≥72 giờ. "
        "Tổng cộng **103.239/136.514 đợt (75,63%)** có ít nhất một công tơ khác hợp lệ suốt đợt.",
        "",
        "| Nhóm thời lượng đợt thật (Q03) | Tổng số đợt | Có ≥1 kênh hợp lệ suốt đợt | Tỷ lệ liên tục | Có ≥1 ô hỗ trợ | 0 ô hỗ trợ |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in bucket_df.itertuples(index=False):
        pct = 100.0 * row.with_continuous_support / row.episodes if row.episodes else 0.0
        lines.append(
            f"| {row.bucket_label} | {fmt_vn(row.episodes, 0)} | {fmt_vn(row.with_continuous_support, 0)} | "
            f"{fmt_vn(pct, 2)}% | {fmt_vn(row.with_any_support, 0)} | {fmt_vn(row.zero_support, 0)} |"
        )
    lines.extend([
        "",
        "Các đợt thật dưới đây đã được đối soát trực tiếp với panel T14, đồ thị kênh hỗ trợ T19 và khoảng nhật ký T11, và tích hợp sẵn trong tab thứ hai của demo:",
        "",
        "| Công tơ | Khoảng thời gian UTC | Thời lượng | Ô được hỗ trợ | Kênh liên tục (cả hệ / top-10 T19) | Lý do T14 chính | Liên kết nhật ký T11 |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: |",
    ])
    for ep in curated:
        rs = ", ".join(f"{r}:{n}" for r, n in ep["reasons"])
        lines.append(
            f"| `{ep['meter_id']}` | [{utc_str(ep['start_us'])}, {utc_str(ep['end_us'])}) | {ep['bins']} ô ({fmt_vn(ep['bins'] * 15, 0)} phút) | "
            f"{ep['supported_bins']}/{ep['bins']} | {ep['continuous_channels']} ({ep['top10_continuous_count']}/{ep['top10_total']}) | `{rs}` | {len(ep['logs'])} |"
        )
    lines.extend([
        "",
        "![Phân bố đợt thiếu tự nhiên Q03 và chi phí suy luận T22](charts/natural_episodes_and_costs.svg)",
        "",
        "## 5. Kiểm chứng tái tạo và chi phí tài nguyên (T22)",
        "",
        f"Lượt tái tạo `{meta['t22_run']}` (kế thừa chuỗi dựng mới `runs/t22_repro_{{t18,t19,t20,t21,e01,e02}}` từ `runs/t22_repro`, chạy trên "
        f"`{repro_json['machine']['cpu']}`, RAM {fmt_vn(repro_json['machine']['ram_bytes']/2**30, 1)} GiB, Python 3.12, scikit-learn `{repro_json['machine']['packages']['scikit-learn']}`) đạt **{repro_json['checks_passed']}/{repro_json['checks_total']}** phép kiểm trong dung sai đã đăng ký (`abs=10⁻⁸`, `rel=10⁻¹²`):",
        "- T18 (6/6 tệp) và T19 (7/7 tệp) khớp SHA-256 tuyệt đối.",
        "- T20 khớp SHA-256 trên 44/44 mô hình ExtraTrees, `profiles.json`, `selection.json` và 89.034 dòng điểm kiểm định; E01 khớp SHA-256 trên 88/88 mô hình Ridge/Boost và 0,0 W trên toàn bộ 558.432 × 5 ô kiểm định.",
        f"- T21 (1.876.248 dự đoán) và E02 (2.345.310 dự đoán) đều có sai khác dự đoán lớn nhất **{fmt_vn(repro_json['max_prediction_diff_w'], 1)} W**; `case_scores.csv` và `mask_deltas.csv` khớp SHA-256; các bảng tổng hợp khớp trong 1,16 × 10⁻¹⁰; tính lại độc lập từ `predictions.parquet` và `truth.parquet` bằng pandas khớp trong **{repro_json['max_independent_recompute_diff']:.2e}**.",
        "- Tất cả các công đoạn đều nằm trong ngân sách (`tree_rss_limit = 3.072 MiB`, `artifact_cap = 1.024 MiB/run`, `fit_limit = 120 s/công tơ`).",
        "",
        "### 5.1. Chi phí theo công đoạn (chuỗi tái tạo `t22_repro`)",
        "",
        "| Công đoạn | Run gốc (wall s / MiB) | Run tái tạo | Wall tái tạo (s) | RSS đỉnh thực đo (MiB) | Dung lượng (MiB) | Trong ngân sách |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ])
    orig_sc = stage_costs[stage_costs["phase"] == "original"].set_index("stage")
    repro_sc = stage_costs[stage_costs["phase"] == "repro"].set_index("stage")
    for stg in ("T18", "T19", "T20", "T21", "E01", "E02"):
        o = orig_sc.loc[stg]
        r = repro_sc.loc[stg]
        lines.append(
            f"| {stg} | `{o['run_id']}` ({fmt_vn(float(o['wall_seconds']), 1)}s / {fmt_vn(float(o['artifact_mib']), 1)} MiB) | "
            f"`{r['run_id']}` | {fmt_vn(float(r['wall_seconds']), 2)} | {fmt_vn(float(r['peak_rss_mib']), 1)} | "
            f"{fmt_vn(float(r['artifact_mib']), 2)} | {'Đạt' if r['within_budget'] else 'Vượt'} |"
        )

    lines.extend([
        "",
        "### 5.2. Chi phí huấn luyện và suy luận cô lập theo từng phương pháp (Q4: 4.460 ca × 3 mức = 469.062 ô–kịch bản)",
        "",
        "| Phương pháp | Lượt | Công tơ fit | Thời gian fit tái tạo (s) | Lưu trữ mô hình (MiB) | Suy luận cô lập Q4 (wall s) | Tính dự đoán thuần (s) | RSS đỉnh cô lập (MiB) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in method_costs.itertuples(index=False):
        fit_txt = fmt_vn(float(row.fit_total_s_repro), 2) if row.fit_meters else "0,00"
        if row.method in ("RidgeResidual", "BoostResidual"):
            fit_txt += " (gộp E01)"
        lines.append(
            f"| {row.method} | {row.study} | {int(row.fit_meters)} | {fit_txt} | "
            f"{fmt_vn(float(row.model_storage_mib), 3)} | {fmt_vn(float(row.isolated_q4_wall_s), 2)} | "
            f"{fmt_vn(float(row.isolated_q4_predict_s), 3)} | {fmt_vn(float(row.isolated_q4_peak_rss_mib), 1)} |"
        )

    lines.extend([
        "",
        "## 6. Giới hạn hiện tại và căn cứ quyết định thử BRITS ở giai đoạn sau",
        "",
        "### Giới hạn cần nêu rõ khi báo cáo",
        "- **Tính khám phá trên Q4/2023:** Kỳ quý IV/2023 từng được dùng ở T14 và chọn phương án val Q2–Q3 dựa trên độ phủ T17; kết quả đo sai số trên đoạn quan sát hợp lệ được chủ động che, không suy ra sai số trên các đợt thiếu tự nhiên không có đáp án.",
        "- **Tác động của công tơ thang nhỏ và chuyển mùa:** `H2.Z62` (thang fit 14,76 W) làm tăng vọt nMAE khi công suất Q4 đổi mức, làm khác biệt rõ giữa toàn mẫu (0,4849) và mẫu bỏ `H2.Z62` (0,2964). Các mô hình học từ miền fit 2020–03/2023 chưa thích nghi tốt với dịch chuyển mức nền ở cuối năm 2023.",
        "- **Diễn giải kịch bản mất kênh 0/50/100%:** Phép thử che theo thứ hạng Spearman đo tác động tổng hợp của việc mất các kênh xếp hạng đầu; muốn tách riêng vai trò *danh tính kênh* khỏi *số lượng quan sát bị mất*, cần bổ sung đối chứng ghép lượng mất từng mốc ngoài đồ thị như §2.2 bản thảo.",
        "- **Hạ tầng và học phần:** Mọi phép đo thực hiện trên một máy laptop CPU (Spark local[2] và DuckDB/scikit-learn 1–2 luồng). Nếu rubric học phần yêu cầu triển khai cụm Spark nhiều nút, cần bổ sung bước chạy kiểm chứng trên cụm được cấp.",
        "",
        "### Quyết định về BRITS sau T23",
        "Theo điều kiện trong `SPEC.md` (căn cứ vào sai số còn lại ở ca dài, số ca đủ lịch sử và chi phí đo trên máy), **chưa khuyến nghị triển khai BRITS trong phạm vi CPU cục bộ hiện tại; chỉ mở nhánh BRITS ở giai đoạn sau khi thỏa ba điều kiện:**",
        "1. **Sai số còn lại và dịch chuyển phân bố:** Ở 24–72 giờ trên Q4, `Linear` vẫn đạt 0,6055 / 0,8187 (và 0,4717 / 0,1684 khi bỏ `H2.Z62`), trong khi `BoostResidual` dù cải thiện mạnh trên kiểm định Q2–Q3 (0,6409 / 0,6357) lại không giữ được ưu thế trên Q4 (0,6070 / 0,8604 ở mức 0%). Trước khi dùng mô hình chuỗi sâu nặng hơn như BRITS, cần giải quyết nguồn gốc dịch chuyển mức nền/mùa vụ giữa kỳ huấn luyện và kỳ kiểm tra.",
        "2. **Số ca dài đủ lịch sử còn hạn chế:** Ở 72 giờ, tập fit có 969 ca (39 công tơ), kiểm định có 231 ca (28 công tơ) và Q4 chỉ còn 154 ca trên 18 công tơ (không có công tơ tòa H1 nào), nên dễ quá khớp với mạng RNN hai chiều nhiều tham số.",
        "3. **Chi phí tài nguyên trên CPU cục bộ:** Trên máy hiện tại chưa có GPU/PyTorch cho bài toán này; riêng `ExtraTrees` đã chiếm 309,9 s (926,95 MiB mô hình) còn `BoostResidual` chỉ tốn 13,9 s (3,56 MiB). Nếu có ngân sách GPU riêng sau T23, thử nghiệm BRITS phải giữ nguyên khóa ca T18, mặt nạ T19 và đặt cạnh `Linear` cùng `BoostResidual` để đối chiếu công bằng cả sai số lẫn chi phí.",
        "",
        "## 7. Hướng dẫn mở demo cục bộ từ gói bàn giao",
        "",
        f"Từ thư mục giải nén `honda-phase3-demo.zip` (hoặc trực tiếp từ workspace với `-- --bundle runs/{meta['delivery_run']}/bundle`):",
        "",
        "```bash",
        "python -m venv .venv",
        ".venv/bin/python -m pip install -r requirements-demo.txt",
        ".venv/bin/python verify_demo.py",
        ".venv/bin/python -m streamlit run app/main.py --server.address 127.0.0.1",
        "```",
        "",
        "Giao diện gồm hai tab: tab đầu cho phép chọn công tơ (gồm cả nhóm rỗng kèm lý do), độ dài (15 phút–72 giờ), tháng UTC, **mức che kênh hỗ trợ (0% / 50% / 100%)**, chọn trong 8 phương pháp và bật/tắt đường tham chiếu; tab thứ hai trình bày các **đợt thiếu tự nhiên thực tế** từ bản đồ chất lượng Q03 cùng độ phủ kênh hỗ trợ ngoài thực tế.",
        "",
    ])
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def run_t23(run, checks, args):
    inv = completed_input(run, args.inventory, "T11", ["sources.json"])
    full = completed_input(run, args.full, "T14", ["panel", "predictions.csv"])
    q03 = completed_input(run, args.map, "Q03", ["level_71/tables"])
    cases_dir = completed_input(run, args.cases, "T18", ["cases.csv", "candidate_counts.csv", "masked.parquet", "truth.parquet", "summary.json", "evaluation_config.json"])
    support_dir = completed_input(run, args.support, "T19", ["scales.csv", "support_graph.csv", "masks.parquet", "pair_counts.csv", "summary.json", "evaluation_config.json"])
    train_dir = completed_input(run, args.training, "T20", ["selection.json", "model_lock.json", "evaluation_config.json"])
    t21_dir = completed_input(run, args.test_run, "T21", ["predictions.parquet", "case_scores.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "evaluation_config.json"])
    e01_dir = completed_input(run, args.extension, "E01", ["comparison.csv", "experiment.json", "evaluation_config.json"])
    e02_dir = completed_input(run, args.e02_run, "E02", ["predictions.parquet", "case_scores.csv", "by_meter.csv", "summary.csv", "mask_effect.csv", "comparison.csv", "transfer_protocol.json", "evaluation_config.json"])
    t22_dir = completed_input(run, args.repro_run, "T22", ["reproduction.json", "stage_costs.csv", "method_costs.csv", "discrepancies.csv", "checks.json", "evaluation_config.json"])

    cfg_sha = sha256(args.config)
    for label, d in (("T18", cases_dir), ("T19", support_dir), ("T20", train_dir), ("T21", t21_dir), ("E01", e01_dir), ("E02", e02_dir), ("T22", t22_dir)):
        checks.check(f"{label} config matches v3.1", cfg_sha, sha256(d / "evaluation_config.json"), d)

    repro_json = read_json(t22_dir / "reproduction.json")
    checks.check("T22 reproduction checks all passed", repro_json["checks_total"], repro_json["checks_passed"], t22_dir / "reproduction.json")
    checks.check("T22 all within tolerance and budget", [True, True], [repro_json["all_within_tolerance"], repro_json["all_within_budget"]], t22_dir / "reproduction.json")

    bundle = run.path / "bundle"
    bundle.mkdir()
    copy2(args.config, bundle / "evaluation_config.json")
    copy2(train_dir / "selection.json", bundle / "selection.json")
    copy2(support_dir / "scales.csv", bundle / "scales.csv")
    copy2(support_dir / "support_graph.csv", bundle / "support_graph.csv")
    for fn in ("reproduction.json", "stage_costs.csv", "method_costs.csv", "discrepancies.csv"):
        copy2(t22_dir / fn, bundle / fn)

    summary_all, comp_all, mask_effect_all = build_unified_tables(bundle, cases_dir, support_dir, t21_dir, e02_dir, checks)
    bucket_df, curated = build_q03_section(bundle, q03, full, support_dir, checks)
    ex_case, ex_empty, ex_fallback = select_examples(bundle)

    e01_comp = pd.read_csv(e01_dir / "comparison.csv")
    stage_costs = pd.read_csv(t22_dir / "stage_costs.csv")
    method_costs = pd.read_csv(t22_dir / "method_costs.csv")

    meta = {
        "delivery_run": run.path.name,
        "config_sha256": cfg_sha,
        "t11_run": inv.name,
        "t14_run": full.name,
        "q03_run": q03.name,
        "t18_run": cases_dir.name,
        "t19_run": support_dir.name,
        "t20_run": train_dir.name,
        "t21_run": t21_dir.name,
        "e01_run": e01_dir.name,
        "e02_run": e02_dir.name,
        "t22_run": t22_dir.name,
    }
    chart_files = build_all_charts(
        run.path / "charts", summary_all, mask_effect_all, e01_comp, comp_all, bucket_df, method_costs, meta
    )
    (bundle / "charts").mkdir(exist_ok=True)
    for name, src_svg in chart_files.items():
        copy2(src_svg, bundle / "charts" / name)
        checks.check(f"SVG chart valid XML {name}", True, validate_svg(bundle / "charts" / name) > 500, src_svg)

    write_report(
        run.path / "report.md",
        meta,
        read_json(inv / "run_manifest.json"),
        read_json(full / "run_manifest.json"),
        read_json(cases_dir / "summary.json"),
        read_json(support_dir / "summary.json"),
        read_json(train_dir / "selection.json"),
        pd.read_csv(cases_dir / "candidate_counts.csv"),
        e01_comp,
        summary_all,
        comp_all,
        mask_effect_all,
        bucket_df,
        curated,
        stage_costs,
        method_costs,
        repro_json,
        ex_case,
        ex_empty,
        ex_fallback,
    )

    hashes = {
        str(p.relative_to(bundle)): sha256(p)
        for p in sorted(bundle.rglob("*"))
        if p.is_file() and p.name != "bundle_manifest.json"
    }
    manifest_payload = {
        "kind": "honda_phase3",
        "delivery_run": run.path.name,
        "config_sha256": cfg_sha,
        "runs": {
            "T11": inv.name, "T14": full.name, "Q03": q03.name,
            "T18": cases_dir.name, "T19": support_dir.name, "T20": train_dir.name,
            "T21": t21_dir.name, "E01": e01_dir.name, "E02": e02_dir.name, "T22": t22_dir.name,
        },
        "charts": sorted(chart_files),
        "example_case": ex_case,
        "example_empty": ex_empty,
        "example_fallback": ex_fallback,
        "example_real_episode": curated[0],
        "hashes": hashes,
    }
    write_json(bundle / "bundle_manifest.json", manifest_payload)

    demo_reqs = (
        "streamlit==1.50.0\n"
        "duckdb==1.4.3\n"
        "pyarrow==26.0.1\n"
        "pandas==2.3.3\n"
        "altair==5.5.0\n"
        "numpy==2.5.5\n"
    )
    zip_readme = (
        "# Demo Khôi phục Công suất Honda · Giai đoạn 3 (T23)\n\n"
        "Gói độc lập chạy cục bộ trên Python 3.12 (không cần dữ liệu gốc hay mô hình huấn luyện).\n\n"
        "```bash\n"
        "python -m venv .venv\n"
        ".venv/bin/python -m pip install -r requirements-demo.txt\n"
        ".venv/bin/python verify_demo.py\n"
        ".venv/bin/python -m streamlit run app/main.py --server.address 127.0.0.1\n"
        "```\n\n"
        "- `REPORT.md` và `charts/*.svg`: báo cáo đầy đủ số liệu Q4 (T21 & E02), đợt thật Q03, tái tạo T22 và quyết định BRITS.\n"
        "- `bundle/bundle_manifest.json`: khóa nguồn run và SHA-256 của toàn bộ tệp dữ liệu đi kèm.\n"
    )

    archive = run.path / "honda-phase3-demo.zip"
    with ZipFile(archive, "w", compression=ZIP_STORED) as pkg:
        pkg.write(ROOT / "app/main.py", "app/main.py")
        pkg.write(ROOT / "tests/phase3_demo_smoke.py", "verify_demo.py")
        pkg.write(run.path / "report.md", "REPORT.md")
        pkg.writestr("requirements-demo.txt", demo_reqs)
        pkg.writestr("README.md", zip_readme)
        for name, src_svg in sorted(chart_files.items()):
            pkg.write(src_svg, f"charts/{name}")
        for p in sorted(bundle.rglob("*")):
            if p.is_file():
                pkg.write(p, Path("bundle") / p.relative_to(bundle))

    # Extract into clean temp scratch dir and run standalone verify_demo.py without PYTHONPATH
    extracted = run.path / "scratch" / "extracted"
    extracted.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as pkg:
        checks.check("ZIP CRC integrity", None, pkg.testzip(), archive.name)
        pkg.extractall(extracted)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    with (run.path / "demo_smoke.log").open("wb") as log:
        proc = subprocess.run(
            [sys.executable, "verify_demo.py"],
            cwd=extracted, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180,
        )
    checks.check("unpacked ZIP verify_demo.py passed", 0, proc.returncode, "demo_smoke.log")

    cfg = read_json(args.config)
    total_bytes = sum(
        p.stat().st_size for p in run.path.rglob("*")
        if p.is_file() and "scratch" not in p.relative_to(run.path).parts
    )
    checks.check("T23 artifact size within 1024 MiB budget", True,
                 total_bytes <= cfg["budget"]["artifact_cap_mib_per_run"] * 2**20, run.path)

    run.info.update(
        config_sha256=cfg_sha,
        zip_bytes=archive.stat().st_size,
        total_artifact_bytes=total_bytes,
        bundle_files=len(hashes),
        charts=sorted(chart_files),
        zip_demo_verified=True,
    )
