"""Pure-Python deterministic vector SVG charts for the Phase 3 delivery report (T23)."""
from html import escape
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import pandas as pd

DURATIONS = [(1, "15 phút"), (4, "1 giờ"), (24, "6 giờ"), (96, "24 giờ"), (288, "72 giờ")]
METHOD_COLORS = {
    "Linear": "#1f5a73",
    "Blend": "#3b82a6",
    "BoostResidual": "#c95b1e",
    "PCHIP": "#6e52a3",
    "SeasonalAdjusted": "#24826e",
    "RidgeResidual": "#b5851b",
    "ExtraTrees": "#b5364a",
    "Seasonal": "#5b6472",
}
METHOD_LABELS = {
    "Linear": "Linear (trùng Blend)",
    "Blend": "Blend (α=1)",
    "BoostResidual": "BoostResidual",
    "PCHIP": "PCHIP",
    "SeasonalAdjusted": "SeasonalAdjusted",
    "RidgeResidual": "RidgeResidual",
    "ExtraTrees": "ExtraTrees",
    "Seasonal": "Seasonal",
}
FONT = "Inter, DejaVu Sans, Arial, sans-serif"


def fmt_vn(val, decimals=3):
    return f"{val:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def svg_wrap(width, height, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">\n'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>\n'
        f'<style>'
        f'text {{ font-family: {FONT}; fill: #1f2937; }} '
        f'.title {{ font-size: 16px; font-weight: 700; }} '
        f'.sub {{ font-size: 11.5px; fill: #4b5563; }} '
        f'.axis {{ font-size: 11px; fill: #374151; }} '
        f'.small {{ font-size: 10px; fill: #4b5563; }} '
        f'.panel {{ font-size: 12.5px; font-weight: 600; fill: #111827; }} '
        f'.foot {{ font-size: 10px; fill: #6b7280; }}'
        f'</style>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def validate_svg(path):
    text = Path(path).read_text(encoding="utf-8")
    root = ET.fromstring(text)
    if not root.tag.endswith("svg"):
        raise ValueError(f"Invalid SVG root in {path}")
    return len(text)


def chart_nmae_by_duration_mask(summary_df, out_path, meta):
    """Two-panel chart: (A) competitive methods across 5 lengths x 3 mask levels; (B) high-error methods."""
    w, h = 980, 560
    body = [
        f'<text x="28" y="30" class="title">{escape("Sai số nMAE theo độ dài khoảng trống và mức che kênh hỗ trợ (Q4/2023)")}</text>',
        f'<text x="28" y="48" class="sub">{escape("Trung bình đều theo công tơ (không đơn vị) · 4.460 ca / 39 công tơ · Mẫu số từng độ dài: 1.170 / 1.170 / 1.147 / 819 / 154 ca")}</text>',
    ]
    sub = summary_df[summary_df["scope"] == "all"].copy()
    # Panel A: 3 mask-level subplots side-by-side for top methods (Linear, BoostResidual, PCHIP, SeasonalAdjusted)
    top_methods = ["Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted"]
    top_data = sub[sub["method"].isin(top_methods)]
    y_max_a = max(1.0, math.ceil(float(top_data["meter_nmae"].max()) * 10) / 10.0)
    levels = [(0, "Mức che 0% (giữ kênh hỗ trợ)"), (50, "Mức che 50% (che nửa đầu)"), (100, "Mức che 100% (che toàn bộ)")]
    panel_w, panel_h = 278, 195
    top_y = 86
    for idx, (lv, lv_title) in enumerate(levels):
        px = 58 + idx * 304
        body.append(f'<text x="{px + panel_w/2:.1f}" y="{top_y - 10}" text-anchor="middle" class="panel">{escape(lv_title)}</text>')
        body.append(f'<rect x="{px}" y="{top_y}" width="{panel_w}" height="{panel_h}" fill="#f9fafb" stroke="#e5e7eb"/>')
        # Horizontal grid
        ticks = [0.0, 0.25, 0.5, 0.75, 1.0]
        if y_max_a > 1.0:
            ticks = [round(y_max_a * k / 4, 2) for k in range(5)]
        for tv in ticks:
            yy = top_y + panel_h - (tv / y_max_a) * panel_h
            body.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px + panel_w}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
            if idx == 0:
                body.append(f'<text x="{px - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="small">{fmt_vn(tv, 2)}</text>')
        if idx == 0:
            body.append(f'<text x="18" y="{top_y + panel_h/2:.1f}" text-anchor="middle" class="axis" transform="rotate(-90 18 {top_y + panel_h/2:.1f})">nMAE (không đơn vị)</text>')
        xs = [px + 22 + i * (panel_w - 44) / 4 for i in range(5)]
        for i, (nb, lbl) in enumerate(DURATIONS):
            body.append(f'<text x="{xs[i]:.1f}" y="{top_y + panel_h + 15}" text-anchor="middle" class="small">{escape(lbl)}</text>')
        lv_df = top_data[top_data["level_pct"] == lv]
        for method in top_methods:
            mdf = lv_df[lv_df["method"] == method].set_index("n_bins")
            pts = []
            for i, (nb, _) in enumerate(DURATIONS):
                if nb in mdf.index:
                    val = float(mdf.loc[nb, "meter_nmae"])
                    yy = top_y + panel_h - (val / y_max_a) * panel_h
                    pts.append((xs[i], yy, val))
            if pts:
                col = METHOD_COLORS[method]
                d_str = " ".join(f"{'M' if j == 0 else 'L'}{x:.1f},{y:.1f}" for j, (x, y, _) in enumerate(pts))
                dash = ' stroke-dasharray="5,3"' if method == "Linear" else ""
                body.append(f'<path d="{d_str}" fill="none" stroke="{col}" stroke-width="2.2"{dash}/>')
                for x, y, val in pts:
                    body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="{col}"/>')
    # Legend for Panel A
    lx = 58
    ly = top_y + panel_h + 36
    for method in top_methods:
        col = METHOD_COLORS[method]
        body.append(f'<line x1="{lx}" y1="{ly - 4}" x2="{lx + 18}" y2="{ly - 4}" stroke="{col}" stroke-width="2.5"/>')
        body.append(f'<circle cx="{lx + 9}" cy="{ly - 4}" r="3" fill="{col}"/>')
        label = METHOD_LABELS[method]
        body.append(f'<text x="{lx + 24}" y="{ly}" class="axis">{escape(label)}</text>')
        lx += 165 if method == "Linear" else 145

    # Panel B: High-error methods bar comparison at level 0% and 100% across durations
    bot_y = 352
    bot_h = 148
    bot_x, bot_w = 58, 886
    body.append(f'<text x="{bot_x}" y="{bot_y - 10}" class="panel">{escape("B. Nhóm sai số lớn (RidgeResidual, ExtraTrees, Seasonal) — nMAE trung bình đều theo công tơ (mức che 0% và 100%)")}</text>')
    body.append(f'<rect x="{bot_x}" y="{bot_y}" width="{bot_w}" height="{bot_h}" fill="#f9fafb" stroke="#e5e7eb"/>')
    high_methods = ["RidgeResidual", "ExtraTrees", "Seasonal"]
    high_df = sub[(sub["method"].isin(high_methods)) & (sub["level_pct"].isin([0, 100]))]
    y_max_b = max(14.0, math.ceil(float(high_df["meter_nmae"].max()) / 2.0) * 2.0)
    for tv in [0, y_max_b * 0.25, y_max_b * 0.5, y_max_b * 0.75, y_max_b]:
        yy = bot_y + bot_h - (tv / y_max_b) * bot_h
        body.append(f'<line x1="{bot_x}" y1="{yy:.1f}" x2="{bot_x + bot_w}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
        body.append(f'<text x="{bot_x - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="small">{fmt_vn(tv, 1)}</text>')
    body.append(f'<text x="18" y="{bot_y + bot_h/2:.1f}" text-anchor="middle" class="axis" transform="rotate(-90 18 {bot_y + bot_h/2:.1f})">nMAE</text>')
    grp_w = bot_w / 5.0
    series = [("RidgeResidual", 0, 1.0), ("RidgeResidual", 100, 0.55), ("ExtraTrees", 0, 1.0), ("ExtraTrees", 100, 0.55), ("Seasonal", 0, 1.0)]
    bar_w = 22
    for i, (nb, lbl) in enumerate(DURATIONS):
        gx = bot_x + i * grp_w + 26
        body.append(f'<text x="{bot_x + (i + 0.5) * grp_w:.1f}" y="{bot_y + bot_h + 15}" text-anchor="middle" class="small">{escape(lbl)}</text>')
        for j, (m, lv, op) in enumerate(series):
            row = high_df[(high_df["n_bins"] == nb) & (high_df["method"] == m) & (high_df["level_pct"] == lv)]
            if len(row):
                val = float(row.iloc[0]["meter_nmae"])
                bh = (val / y_max_b) * bot_h
                bx = gx + j * (bar_w + 4)
                by = bot_y + bot_h - bh
                body.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{bh:.1f}" fill="{METHOD_COLORS[m]}" fill-opacity="{op}"/>')
                body.append(f'<text x="{bx + bar_w/2:.1f}" y="{max(bot_y + 10, by - 3):.1f}" text-anchor="middle" class="small">{fmt_vn(val, 1)}</text>')
    lx = bot_x
    ly = bot_y + bot_h + 34
    for lbl, col, op in [
        ("RidgeResidual 0%", METHOD_COLORS["RidgeResidual"], 1.0),
        ("RidgeResidual 100%", METHOD_COLORS["RidgeResidual"], 0.55),
        ("ExtraTrees 0%", METHOD_COLORS["ExtraTrees"], 1.0),
        ("ExtraTrees 100%", METHOD_COLORS["ExtraTrees"], 0.55),
        ("Seasonal (bất biến)", METHOD_COLORS["Seasonal"], 1.0),
    ]:
        body.append(f'<rect x="{lx}" y="{ly - 9}" width="12" height="10" fill="{col}" fill-opacity="{op}"/>')
        body.append(f'<text x="{lx + 16}" y="{ly}" class="small">{escape(lbl)}</text>')
        lx += 155
    foot = f"Nguồn: {meta['t21_run']} (T21) và {meta['e02_run']} (E02) · Đối soát tái tạo: {meta['t22_run']} · Kỳ đánh giá: 01/10/2023–01/01/2024 UTC."
    body.append(f'<text x="28" y="{h - 8}" class="foot">{escape(foot)}</text>')
    out_path.write_text(svg_wrap(w, h, body), encoding="utf-8")
    validate_svg(out_path)


def chart_mask_effect(mask_effect_df, out_path, meta):
    """Paired delta nMAE (level - 0%) on changed cases across 5 gap lengths for donor-using methods."""
    w, h = 920, 420
    body = [
        f'<text x="28" y="30" class="title">{escape("Tác động che kênh hỗ trợ (ΔnMAE = nMAE mức che − nMAE mức 0%)")}</text>',
        f'<text x="28" y="48" class="sub">{escape("Tính ghép cặp trên cùng ca có thay đổi mặt nạ thực tế (trung bình đều theo công tơ) · Giá trị dương = sai số tăng khi mất kênh")}</text>',
    ]
    sub = mask_effect_df[(mask_effect_df["scope"] == "all") & (mask_effect_df["method"].isin(["BoostResidual", "ExtraTrees"]))].copy()
    panels = [(50, "Che 50% kênh hỗ trợ (so với 0%)"), (100, "Che 100% kênh hỗ trợ (so với 0%)")]
    ymin = min(-0.04, float(sub["meter_delta_nmae"].min()) - 0.015)
    ymax = max(0.06, float(sub["meter_delta_nmae"].max()) + 0.015)
    # Round nicely
    ymin = math.floor(ymin * 50) / 50.0
    ymax = math.ceil(ymax * 50) / 50.0
    pw, ph = 395, 250
    top_y = 86

    for idx, (lv, title) in enumerate(panels):
        px = 68 + idx * 432
        body.append(f'<text x="{px + pw/2:.1f}" y="{top_y - 10}" text-anchor="middle" class="panel">{escape(title)}</text>')
        body.append(f'<rect x="{px}" y="{top_y}" width="{pw}" height="{ph}" fill="#f9fafb" stroke="#e5e7eb"/>')

        def y_pos(v):
            return top_y + ph - ((v - ymin) / (ymax - ymin)) * ph

        for k in range(6):
            tv = ymin + k * (ymax - ymin) / 5.0
            yy = y_pos(tv)
            body.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px + pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
            if idx == 0:
                body.append(f'<text x="{px - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="small">{fmt_vn(tv, 3)}</text>')
        y0 = y_pos(0.0)
        body.append(f'<line x1="{px}" y1="{y0:.1f}" x2="{px + pw}" y2="{y0:.1f}" stroke="#374151" stroke-width="1.3"/>')
        if idx == 0:
            body.append(f'<text x="16" y="{top_y + ph/2:.1f}" text-anchor="middle" class="axis" transform="rotate(-90 16 {top_y + ph/2:.1f})">ΔnMAE (không đơn vị)</text>')

        lv_df = sub[sub["level_pct"] == lv]
        grp_w = pw / 5.0
        bw = 26
        for i, (nb, lbl) in enumerate(DURATIONS):
            cx = px + (i + 0.5) * grp_w
            cnt_row = lv_df[lv_df["n_bins"] == nb]
            n_pairs = int(cnt_row.iloc[0]["scored_pairs"]) if len(cnt_row) else 0
            n_meters = int(cnt_row.iloc[0]["scored_meters"]) if len(cnt_row) else 0
            body.append(f'<text x="{cx:.1f}" y="{top_y + ph + 15}" text-anchor="middle" class="small">{escape(lbl)}</text>')
            body.append(f'<text x="{cx:.1f}" y="{top_y + ph + 28}" text-anchor="middle" class="foot">{n_pairs} ca / {n_meters} ct</text>')
            for j, m in enumerate(["BoostResidual", "ExtraTrees"]):
                row = lv_df[(lv_df["n_bins"] == nb) & (lv_df["method"] == m)]
                if len(row):
                    val = float(row.iloc[0]["meter_delta_nmae"])
                    bx = cx - bw - 2 + j * (bw + 4)
                    yv = y_pos(val)
                    by = min(y0, yv)
                    bh = max(1.0, abs(yv - y0))
                    body.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" fill="{METHOD_COLORS[m]}"/>')
                    ty = by - 4 if val >= 0 else by + bh + 10
                    body.append(f'<text x="{bx + bw/2:.1f}" y="{ty:.1f}" text-anchor="middle" class="small">{fmt_vn(val, 3)}</text>')

    ly = top_y + ph + 54
    lx = 68
    for m, txt in [
        ("BoostResidual", "BoostResidual (E02)"),
        ("ExtraTrees", "ExtraTrees (T21)"),
        ("Linear", "Đường 0: Linear / Blend / Seasonal / PCHIP / SeasonalAdjusted bất biến (ΔnMAE = 0)"),
    ]:
        if m == "Linear":
            body.append(f'<line x1="{lx}" y1="{ly - 4}" x2="{lx + 18}" y2="{ly - 4}" stroke="#374151" stroke-width="1.5"/>')
            body.append(f'<text x="{lx + 24}" y="{ly}" class="small">{escape(txt)}</text>')
        else:
            body.append(f'<rect x="{lx}" y="{ly - 9}" width="12" height="10" fill="{METHOD_COLORS[m]}"/>')
            body.append(f'<text x="{lx + 16}" y="{ly}" class="axis">{escape(txt)}</text>')
            lx += 170
    ridge_24 = mask_effect_df[
        (mask_effect_df["scope"] == "all")
        & (mask_effect_df["n_bins"] == 96)
        & (mask_effect_df["level_pct"] == 100)
        & (mask_effect_df["method"] == "RidgeResidual")
    ]
    r24_txt = f" (24h: {fmt_vn(float(ridge_24.iloc[0]['meter_delta_nmae']), 2)} khi che 100%)" if len(ridge_24) else ""
    foot = (
        f"Ghi chú: RidgeResidual có ngoại lệ lớn ở mức 0%{r24_txt} nên trình bày riêng ở bảng văn bản. "
        f"Nguồn: {meta['t21_run']} và {meta['e02_run']} · Tái tạo: {meta['t22_run']}."
    )
    body.append(f'<text x="28" y="{h - 10}" class="foot">{escape(foot)}</text>')
    out_path.write_text(svg_wrap(w, h, body), encoding="utf-8")
    validate_svg(out_path)


def chart_sensitivity_and_transfer(e01_comp, comp_all, out_path, meta):
    """Compare Q2-Q3 validation vs Q4 test nMAE and H1.Z20 / H2.Z62 meter-exclusion sensitivity."""
    w, h = 920, 420
    body = [
        f'<text x="28" y="30" class="title">{escape("Chuyển kỳ (Kiểm định Q2–Q3 → Q4) và độ nhạy loại trừ công tơ (nMAE tổng hợp 15 nhóm)")}</text>',
        f'<text x="28" y="48" class="sub">{escape("Trung bình đều 15 nhóm (5 độ dài × 3 mức che) của nMAE trung bình đều theo công tơ · Thấp hơn là tốt hơn")}</text>',
    ]
    methods = ["Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted"]
    val_map = e01_comp[e01_comp["label"] == "all"].set_index("method")["nmae"].to_dict()
    q4_all = comp_all[comp_all["scope"] == "all"].drop_duplicates("method").set_index("method")["equal_group_nmae"].to_dict()
    q4_no_z20 = comp_all[comp_all["scope"] == "without_H1.Z20"].drop_duplicates("method").set_index("method")["equal_group_nmae"].to_dict()
    q4_no_z62 = comp_all[comp_all["scope"] == "without_H2.Z62"].drop_duplicates("method").set_index("method")["equal_group_nmae"].to_dict()

    px, py, pw, ph = 70, 86, 810, 240
    body.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="#f9fafb" stroke="#e5e7eb"/>')
    ymax = 0.60
    for k in range(7):
        tv = k * 0.10
        yy = py + ph - (tv / ymax) * ph
        body.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px + pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
        body.append(f'<text x="{px - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="small">{fmt_vn(tv, 2)}</text>')
    body.append(f'<text x="18" y="{py + ph/2:.1f}" text-anchor="middle" class="axis" transform="rotate(-90 18 {py + ph/2:.1f})">nMAE tổng hợp 15 nhóm</text>')

    series = [
        ("Kiểm định Q2–Q3 (40 ct / 4.686 ca)", val_map, "#64748b"),
        ("Q4 toàn bộ (39 ct / 4.460 ca)", q4_all, "#1f5a73"),
        ("Q4 bỏ H1.Z20 (38 ct)", q4_no_z20, "#24826e"),
        ("Q4 bỏ H2.Z62 (38 ct, E02)", q4_no_z62, "#c95b1e"),
    ]
    grp_w = pw / len(methods)
    bw = 34
    for i, m in enumerate(methods):
        cx = px + (i + 0.5) * grp_w
        body.append(f'<text x="{cx:.1f}" y="{py + ph + 18}" text-anchor="middle" class="panel">{escape(METHOD_LABELS[m])}</text>')
        start_x = cx - (len(series) * (bw + 4) - 4) / 2
        for j, (_, mp, col) in enumerate(series):
            val = float(mp[m])
            bh = (val / ymax) * ph
            bx = start_x + j * (bw + 4)
            by = py + ph - bh
            body.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" fill="{col}"/>')
            body.append(f'<text x="{bx + bw/2:.1f}" y="{by - 4:.1f}" text-anchor="middle" class="small">{fmt_vn(val, 4)}</text>')

    ly = py + ph + 46
    lx = px
    for lbl, _, col in series:
        body.append(f'<rect x="{lx}" y="{ly - 9}" width="12" height="10" fill="{col}"/>')
        body.append(f'<text x="{lx + 16}" y="{ly}" class="small">{escape(lbl)}</text>')
        lx += 205
    foot = (
        f"Lưu ý: H2.Z62 có thang fit 14,76 W khiến nMAE Q4 tăng mạnh (Linear: 0,4849 → 0,2964 khi bỏ H2.Z62). "
        f"Nguồn: {meta['e01_run']}, {meta['t21_run']}, {meta['e02_run']}."
    )
    body.append(f'<text x="28" y="{h - 10}" class="foot">{escape(foot)}</text>')
    out_path.write_text(svg_wrap(w, h, body), encoding="utf-8")
    validate_svg(out_path)


def chart_natural_and_costs(bucket_df, method_costs_df, out_path, meta):
    """Two-panel chart: (A) Q03 natural missing episodes & continuous donor support; (B) T22 per-method Q4 cost."""
    w, h = 980, 460
    body = [
        f'<text x="28" y="30" class="title">{escape("Phân bố đợt thiếu tự nhiên Q03 (71 kênh) và chi phí suy luận Q4 theo phương pháp (T22)")}</text>',
        f'<text x="28" y="48" class="sub">{escape("Trái: 136.514 đợt thực tế trên toàn lịch sử (103.239 đợt = 75,63% có ≥1 kênh khác hợp lệ suốt đợt) · Phải: 4.460 ca Q4 × 3 mức (469.062 ô–kịch bản/phương pháp)")}</text>',
    ]
    # Left panel: percentage of episodes with continuous support by duration bucket + episode count label
    lx, ly, lw, lh = 66, 90, 405, 250
    body.append(f'<text x="{lx + lw/2:.1f}" y="{ly - 10}" text-anchor="middle" class="panel">{escape("A. Tỷ lệ đợt Q03 có kênh khác hợp lệ suốt đợt (%)")}</text>')
    body.append(f'<rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" fill="#f9fafb" stroke="#e5e7eb"/>')
    for pct in (0, 25, 50, 75, 100):
        yy = ly + lh - (pct / 100.0) * lh
        body.append(f'<line x1="{lx}" y1="{yy:.1f}" x2="{lx + lw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
        body.append(f'<text x="{lx - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="small">{pct}%</text>')
    body.append(f'<text x="18" y="{ly + lh/2:.1f}" text-anchor="middle" class="axis" transform="rotate(-90 18 {ly + lh/2:.1f})">Tỷ lệ có kênh liên tục (%)</text>')

    n_b = len(bucket_df)
    gw = lw / n_b
    bw = 42
    for i, row in enumerate(bucket_df.itertuples(index=False)):
        cx = lx + (i + 0.5) * gw
        pct = 100.0 * row.with_continuous_support / row.episodes if row.episodes else 0.0
        bh = (pct / 100.0) * lh
        bx = cx - bw / 2
        by = ly + lh - bh
        body.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" fill="#198071"/>')
        body.append(f'<text x="{cx:.1f}" y="{by - 5:.1f}" text-anchor="middle" class="small">{fmt_vn(pct, 1)}%</text>')
        raw_lbl = str(row.bucket_label)
        if " (" in raw_lbl:
            line1, line2 = raw_lbl.split(" (", 1)
            line2 = "(" + line2
        else:
            line1, line2 = raw_lbl, ""
        body.append(f'<text x="{cx:.1f}" y="{ly + lh + 15}" text-anchor="middle" class="small">{escape(line1)}</text>')
        if line2:
            body.append(f'<text x="{cx:.1f}" y="{ly + lh + 27}" text-anchor="middle" class="foot">{escape(line2)}</text>')
        body.append(f'<text x="{cx:.1f}" y="{ly + lh + 40}" text-anchor="middle" class="foot">n={fmt_vn(int(row.episodes), 0)}</text>')

    # Right panel: horizontal bars of isolated Q4 wall time (s) annotated with peak live RSS (MiB)
    rx, ry, rw, rh = 595, 90, 355, 250
    body.append(f'<text x="{rx + rw/2 - 20:.1f}" y="{ry - 10}" text-anchor="middle" class="panel">{escape("B. Thời gian chạy cô lập Q4 (s) & RSS đỉnh thực đo")}</text>')
    body.append(f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" fill="#f9fafb" stroke="#e5e7eb"/>')
    mc = method_costs_df.sort_values("isolated_q4_wall_s", ascending=True).reset_index(drop=True)
    xmax = max(16.0, math.ceil(float(mc["isolated_q4_wall_s"].max()) / 2.0) * 2.0)
    for k in range(5):
        tv = xmax * k / 4.0
        xx = rx + (tv / xmax) * (rw - 95)
        body.append(f'<line x1="{xx:.1f}" y1="{ry}" x2="{xx:.1f}" y2="{ry + rh}" stroke="#e5e7eb" stroke-dasharray="3,3"/>')
        body.append(f'<text x="{xx:.1f}" y="{ry + rh + 15}" text-anchor="middle" class="small">{fmt_vn(tv, 0)} s</text>')
    step = rh / len(mc)
    for i, row in enumerate(mc.itertuples(index=False)):
        cy = ry + (i + 0.5) * step
        bar_h = step * 0.58
        bar_len = (float(row.isolated_q4_wall_s) / xmax) * (rw - 95)
        col = METHOD_COLORS.get(row.method, "#1f5a73")
        body.append(f'<text x="{rx - 8}" y="{cy + 4:.1f}" text-anchor="end" class="small">{escape(row.method)}</text>')
        body.append(f'<rect x="{rx}" y="{cy - bar_h/2:.1f}" width="{bar_len:.1f}" height="{bar_h:.1f}" fill="{col}"/>')
        note = f"{fmt_vn(float(row.isolated_q4_wall_s), 2)}s · {fmt_vn(float(row.isolated_q4_peak_rss_mib), 0)} MiB"
        body.append(f'<text x="{rx + bar_len + 5:.1f}" y="{cy + 4:.1f}" class="small">{escape(note)}</text>')

    foot1 = f"Nguồn: {meta['q03_run']} (71 kênh, 11.906.542 ô T14) và {meta['t22_run']} (Ryzen 7 7735HS, 1 luồng suy luận / 2 luồng fit)."
    foot2 = "Lưu trữ mô hình: ExtraTrees 926,95 MiB · BoostResidual 3,56 MiB · RidgeResidual 0,07 MiB · Hồ sơ tuần dùng chung 0,98 MiB."
    body.append(f'<text x="28" y="{h - 24}" class="foot">{escape(foot1)}</text>')
    body.append(f'<text x="28" y="{h - 10}" class="foot">{escape(foot2)}</text>')
    out_path.write_text(svg_wrap(w, h, body), encoding="utf-8")
    validate_svg(out_path)


def build_all_charts(charts_dir, summary_all, mask_effect_all, e01_comp, comp_all, bucket_df, method_costs_df, meta):
    charts_dir = Path(charts_dir)
    charts_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "nmae_by_duration_mask.svg": charts_dir / "nmae_by_duration_mask.svg",
        "mask_effect_delta_nmae.svg": charts_dir / "mask_effect_delta_nmae.svg",
        "sensitivity_meters_and_val_vs_q4.svg": charts_dir / "sensitivity_meters_and_val_vs_q4.svg",
        "natural_episodes_and_costs.svg": charts_dir / "natural_episodes_and_costs.svg",
    }
    chart_nmae_by_duration_mask(summary_all, files["nmae_by_duration_mask.svg"], meta)
    chart_mask_effect(mask_effect_all, files["mask_effect_delta_nmae.svg"], meta)
    chart_sensitivity_and_transfer(e01_comp, comp_all, files["sensitivity_meters_and_val_vs_q4.svg"], meta)
    chart_natural_and_costs(bucket_df, method_costs_df, files["natural_episodes_and_costs.svg"], meta)
    return files
