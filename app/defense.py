"""Run with python -m streamlit run app/defense.py from the project root."""
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import defense_data as data, spark_demo
from app.defense_charts import (
    BLUE, NAVY, ORANGE, REASONS, TEAL, heading, icon, key, kpis,
    lines, note, num, power_chart, quality_ring, table, winner_matrix,
)
from app.main import BIN, DURATIONS_P3, EMPTY_REASONS_VI, P3_METHODS

PAGES = ["Tổng quan", "Spark SQL", "Hiệu năng", "Thiếu tự nhiên", "Khôi phục", "Kết quả"]
SCRIPT = ROOT / "docs" / "KICH_BAN_DEMO_BIG_DATA.md"
METHODS = ["BoostResidual"] + [m for m in P3_METHODS if m not in ("Linear", "BoostResidual")]
DESCRIPTIONS = {
    "BoostResidual": "Cây tăng cường học phần sai lệch còn lại của Linear, có dùng kênh hỗ trợ.",
    "ExtraTrees": "Rừng cây ước lượng công suất đã chuẩn hóa, có dùng kênh hỗ trợ.",
    "PCHIP": "Nội suy bậc ba từng đoạn bằng các mốc còn quan sát trên chính công tơ đích.",
    "Blend": "Kiểm định chọn trọng số 1 cho Linear ở cả năm độ dài. Hai đường trùng nhau.",
    "Seasonal": "Trung vị lịch sử theo thứ và khung giờ UTC của công tơ đích.",
    "SeasonalAdjusted": "Trừ hồ sơ tuần, nội suy phần dư rồi cộng lại hồ sơ tuần.",
    "RidgeResidual": "Hồi quy Ridge ước lượng phần sai lệch của Linear, có dùng kênh hỗ trợ.",
}


def stamp(tick, fmt="%d/%m/%Y %H:%M"):
    return datetime.fromtimestamp(int(tick) / 1_000_000, UTC).strftime(fmt)


def go(page):
    st.session_state.nav = page


def reset():
    for name in list(st.session_state):
        if name.startswith("demo_"):
            del st.session_state[name]
    go(PAGES[0])


def legend(items):
    st.html('<div class="legend">' + "".join(key(label, color, True) for label, color in items) + '</div>')


def source(text):
    st.html(f'<div class="attribution">{icon("source", 16, "#556e80")} {text}</div>')


@st.dialog("Lời dẫn thuyết trình", width="large")
def script(index):
    # Use the same per-page sections for the rehearsal notes and the reading copy.
    sections = {}
    for part in SCRIPT.read_text(encoding="utf-8").split("\n## ")[1:]:
        title, *pages = part.split("\n### ")
        for page in pages:
            if page.startswith(f"{index + 1}. {PAGES[index]}"):
                sections[title.strip()] = page.strip()

    versions = ["Bản 4 phút", "Bản 8 phút"]
    if not all(name in sections for name in [*versions, "Khi thầy cô hỏi"]):
        st.warning("Chưa tìm thấy đủ lời dẫn cho mục này. Mở docs/KICH_BAN_DEMO_BIG_DATA.md để xem bản đầy đủ.")
        return
    # Keep the selected length when another page opens a fresh dialog.
    if "speech_choice" not in st.session_state:
        st.session_state.speech_choice = st.session_state.get("speech_length", versions[0])
    choice = st.radio("Thời lượng bài nói", versions, horizontal=True, key="speech_choice",
                      label_visibility="collapsed")
    st.session_state.speech_length = choice
    st.caption("Chữ đậm là thao tác. Chỉ đọc phần có vạch xanh bên trái.")
    st.markdown("### " + sections[choice])
    with st.expander("Khi thầy cô hỏi · " + PAGES[index]):
        st.markdown(sections["Khi thầy cô hỏi"].split("\n", 1)[1])


def masthead():
    with st.container(key="mast"):
        logo, tabs, notes = st.columns([1.8, 7.05, 1.15], vertical_alignment="center")
        logo.html(f'<div class="brand"><span class="mark">{icon("power", 25)}</span>'
                  '<span>Honda <b>Power</b></span></div>')
        page = tabs.radio("Nội dung", PAGES, horizontal=True, label_visibility="collapsed", key="nav")
        index = PAGES.index(page)
        if notes.button("Lời dẫn", icon=":material/menu_book:", key="notes", width="stretch"):
            script(index)
    return index


def title(index, name, subtitle):
    with st.container(key="head"):
        left, right = st.columns([3.1, 1.35], vertical_alignment="center")
        left.html(f'<div class="title" role="heading" aria-level="1">{name}</div>'
                  f'<div class="subtitle">{subtitle}</div>')
        with right.container(key="actions", horizontal=True, vertical_alignment="center",
                             horizontal_alignment="right"):
            if index:
                st.button("", icon=":material/restart_alt:", help="Về đầu và đặt lại lựa chọn",
                          key="restart", on_click=reset)
                st.button("", icon=":material/arrow_back:", help="Quay lại " + PAGES[index-1],
                          key="previous", on_click=go, args=(PAGES[index-1],))
            if index < len(PAGES) - 1:
                st.button(PAGES[index + 1] + "   →", key="next", type="primary",
                          on_click=go, args=(PAGES[index+1],))
            else:
                st.button("Về đầu", key="next", type="primary", on_click=reset)


def overview(bundle, meta, coverage):
    title(0, "Khôi phục công suất điện", "Honda Research Institute · Offenbach, Đức  /  Thời gian hiển thị theo UTC")
    cases = bundle["cases"]
    kpis([
        ("Dòng dữ liệu gốc", num(meta["rows"]), "Bản ghi công suất theo phút"),
        ("Công tơ điện", num(meta["channels"]), f'{meta["channels_with_reference"]} công tơ có ô hợp lệ'),
        ("Ô 15 phút", num(meta["bins"]), f'{num(meta["valid"])} ô đủ điều kiện'),
        ("Ca đánh giá", num(len(cases)), f'{cases.meter_id.nunique()} công tơ · Quý IV/2023'),
    ])
    ex = bundle["manifest"]["example_case"]
    start, stop = ex["start_us"], ex["start_us"] + ex["n_bins"] * BIN
    chart, ring = st.columns([2.08, 1])
    with chart.container(key="box_chart"):
        h, t = st.columns([2, 1], vertical_alignment="center")
        with h:
            heading("Công suất theo thời gian", f'{ex["meter_id"]} · Công suất tác dụng (W) · 15 phút/ô')
        masked = t.toggle("Che 72 giờ", key="demo_over_mask")
        df = data.example_trace(ex, 7, masked).rename(columns={"power_w": "Quan sát"})
        power_chart(df[["bin_us", "Quan sát"]], {"Quan sát": TEAL}, (start, stop) if masked else None,
                    overview=True)
        if masked:
            legend([("Quan sát", TEAL), ("Che chủ động · 288 ô từ 01:00 ngày 30/11/2023", ORANGE)])
        else:
            legend([("Công suất quan sát", TEAL),
                    (f'{stamp(df.bin_us.iloc[0], "%d/%m")} – {stamp(df.bin_us.iloc[-1], "%d/%m/%Y")} · UTC', NAVY)])
    with ring.container(key="box_quality"):
        heading("Chất lượng dữ liệu", "Toàn bộ ô 15 phút của 71 công tơ")
        quality_ring(coverage)
    source("Nguồn P · Honda Offenbach  /  T11 và T14 · Toàn lịch sử  /  T18 · Ca đánh giá quý IV/2023")


def spark(meta, coverage):
    title(1, "Từ dữ liệu phút đến bảng 15 phút",
          f'Apache Spark {meta["spark"]["version"]} · {meta["spark"]["master"]} · Hai luồng trên một máy · Múi giờ UTC')
    steps = [
        ("Nguồn", "71 tệp CSV gzip", "Đối chiếu mã công tơ, đơn vị W, thời gian và SHA-256."),
        ("Spark RDD", "Tối đa 8 tệp mỗi đợt", "Mỗi phân vùng nhận mô tả một tệp. Hai luồng xử lý song song."),
        ("Python worker", "Gom 15 mốc phút", "PyArrow đọc dữ liệu. NumPy kiểm tra từng ô và tính trung bình."),
        ("Spark SQL", "71 tệp Parquet", "Đọc theo cột, nhóm theo công tơ, tháng UTC và lý do."),
    ]
    st.html('<div class="flow">' + "".join(
        f'<div><span class="step">{i:02} {tag}</span><b>{head}</b><div class="small">{text}</div></div>'
        for i, (tag, head, text) in enumerate(steps, 1)) + '</div>')
    sql, result = st.columns([1, 1])
    with sql.container(key="box_sql"):
        heading("Truy vấn độ phủ", "Đọc bảng Parquet T14 · 11.906.542 ô")
        st.code(spark_demo.SQL, language="sql")
        if st.button("Chạy Spark SQL", icon=":material/play_arrow:", type="primary", key="run_spark"):
            with st.spinner("Spark đang đọc 71 tệp và đối chiếu từng nhóm với T14…"):
                previous = st.session_state.get("demo_live", {}).get("run_id")
                st.session_state.pop("demo_live", None)
                try:
                    st.session_state.demo_live = spark_demo.launch(previous)
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                    st.warning(f"Chưa xác minh được lượt mới. Bảng bên cạnh dùng kết quả đã lưu. {exc}")
        live = st.session_state.get("demo_live")
        if live:
            note(f'<b>Đã đối chiếu trực tiếp</b> · {num(live["groups"])} nhóm khớp T14, '
                 f'{num(live["bins"])} ô và {num(live["input_rows"])} dòng nguồn.')
        else:
            st.caption("Chạy lại riêng bước SQL. Bảng đã lưu luôn sẵn để tra cứu.")
    with result.container(key="box_coverage"):
        heading("Độ phủ theo công tơ", f'{num(len(coverage))} nhóm đã lưu · T14' +
                (" · Vừa khớp Spark SQL" if live else ""))
        a, b = st.columns(2)
        meters = sorted(coverage.meter_id.unique())
        meter = a.selectbox("Công tơ", meters, index=meters.index("H1.Z11"), key="demo_meter_spark")
        frame = coverage[coverage.meter_id == meter]
        months = sorted(frame.month_utc.unique(), reverse=True)
        month = b.selectbox("Tháng UTC", months, index=months.index("2020-12") if "2020-12" in months else 0,
                            key="demo_spark_" + meter)
        frame = frame[frame.month_utc == month].sort_values("bins", ascending=False)
        table(["Trạng thái", "Số ô", "Dòng gốc"],
              [(REASONS[r.reason][0], num(r.bins), num(r.input_rows)) for r in frame.itertuples()] +
              [("Tổng", num(frame.bins.sum()), num(frame.input_rows.sum()))])
        st.caption("Mỗi ô cần đủ 15 phút phân biệt, đúng lưới, hữu hạn và qua kiểm tra nhật ký, đồng hồ.")
    with st.expander("Xem mã phân việc, checkpoint và kế hoạch truy vấn"):
        st.code("""for start in range(0, len(jobs), 8):
    batch = jobs[start:start+8]
    results = (spark.sparkContext.parallelize(batch, len(batch))
               .map(partial(panel_job, directory=str(folder))).collect())""", language="python")
        st.write("Mỗi worker ghi Parquet Snappy và trả thống kê nhỏ về driver. Driver lưu checkpoint sau "
                 "mỗi đợt. 71 tệp chia thành 8 đợt đủ và 1 đợt 7 tệp. Số đợt này chỉ tính vòng dựng bảng.")
        if live:
            st.caption("Kế hoạch thực thi vừa đo · " + live["run_id"])
            st.code((data.RUNS / live["run_id"] / "plan.txt").read_text(), language="text")
        else:
            st.caption("Bấm Chạy Spark SQL để xem kế hoạch thực thi của lượt mới.")
    source("T14 · scale.py → scale_eval.py → coverage.csv  /  Khóa mỗi ô gồm mã công tơ và mốc bắt đầu UTC")


def bars(measures, suffix="giây", digits=3):
    max_value = max(v for _, v, _ in measures)
    st.html("".join(
        f'<div class="rank"><span>{label}</span><div class="bar"><div style="background:{col};'
        f'width:{100*v/max_value:.3f}%"></div></div><b>{num(v, digits)} {suffix}</b></div>'
        for label, v, col in measures))


def performance():
    title(2, "Spark và DuckDB trên cùng máy", "Trung vị 3 lượt đo cho mỗi cấu hình · Thời gian càng ngắn càng tốt")
    timings, quality = data.benchmarks()
    with st.container(key="box_bench"):
        h, c = st.columns([1, 1], vertical_alignment="center")
        with h:
            heading("Dựng bảng và truy vấn", "T13 · Dữ liệu năm 2023 · Cùng kết quả trong dung sai")
        workloads = {1: "4 × 3 tháng", 2: "4 × 6 tháng", 3: "4 × 12 tháng", 4: "8 × 12 tháng", 5: "16 × 12 tháng"}
        w = c.selectbox("Quy mô · số công tơ × số tháng", list(workloads), index=4,
                        format_func=workloads.get, key="demo_workload")
        block = timings[timings.workload == w].set_index("engine")
        a, b = st.columns(2)
        for col, field, label in [(a, "wall_s", "Dựng và ghi Parquet"), (b, "query_s", "Đọc một đoạn H1.Z20")]:
            with col:
                st.markdown(f"**{label}**")
                bars([("Spark local", block.loc["Spark", field], TEAL), ("DuckDB", block.loc["DuckDB", field], BLUE)])
        row = block.loc["Spark"]
        note(f'<b>{num(row.selected_rows)} dòng trong kỳ</b> trên {num(row.scanned_rows)} dòng của các tệp nguồn. '
             f'Truy vấn từ 06/03 đến trước 20/03 trả về {num(row.query_rows)} ô cho cả hai cách.')
    with st.container(key="box_q04"):
        left, right = st.columns([1.15, 1])
        with left:
            heading("Dựng bản đồ chất lượng", "Q04 · Bắt đầu từ bảng 15 phút của 71 công tơ")
            engines = quality["71"]["engines"]
            bars([("Spark local", engines["spark"]["build_median_s"], TEAL),
                  ("DuckDB", engines["duckdb"]["build_median_s"], BLUE)])
        with right:
            heading("Vì sao thời gian khác nhau?")
            st.write("T13 đọc tệp nén và gom ô. Q04 đã có Parquet, cần tìm các đợt thiếu liên tiếp. "
                     "Ở Q04, Spark còn ghi rồi đọc bảng trung gian và gom đầu ra về một tệp cho mỗi bảng.")
    with st.expander("Điều kiện đo và giới hạn so sánh"):
        st.write("T13 gồm 5 quy mô × 2 cách triển khai × 3 lần. Spark đã mở phiên, dùng Python worker, PyArrow "
                 "và NumPy. DuckDB mở kết nối trong khoảng đo. Cache hệ điều hành giữ tự nhiên. Q04 đo riêng "
                 "khởi động, làm nóng một lần trước ba lần đo. Các thanh được chia tỷ lệ riêng trong từng cặp.")
    source("T13 · t13_scaling_r3  /  Q04 · q04_benchmark  /  Số đo cục bộ, chưa thử trên cụm nhiều máy")


def natural(bundle):
    title(3, "Khi công tơ thiếu dữ liệu thật", "Một đợt gồm các ô 15 phút không hợp lệ liên tiếp trên cùng công tơ.")
    episodes = bundle["q03_curated"]
    labels = [f'{e["meter_id"]}  ·  {num(e["bins"]/4, 1 if e["bins"]%4 else 0)} giờ  ·  '
              f'{stamp(e["start_us"])} UTC' for e in episodes]
    left, right = st.columns([1.8, 1])
    with left.container(key="box_gap"):
        idx = st.selectbox("Đợt thiếu tự nhiên", list(range(len(episodes))), format_func=labels.__getitem__,
                           key="demo_episode")
        episode = episodes[idx]
        start, stop = episode["start_us"], episode["end_us"]
        df = data.panel_window(episode["meter_id"], start, stop)
        if dict(episode["reasons"]) != df.reason.value_counts().to_dict():
            raise ValueError("Lý do loại ô khác giữa Q03 và T14.")
        heading(f'{stamp(start)} → {stamp(stop)}', "Mỗi ô màu ứng với 15 phút UTC. Rê chuột để xem số phút.")
        cells = "".join(
            f'<span title="{stamp(r.bin_us)} · {REASONS[r.reason][0]} · {r.minute_count}/15 phút" '
            f'style="background:{REASONS[r.reason][1]}"></span>' for r in df.itertuples())
        st.html(f'<div class="hours" style="--count:{24 if len(df) <= 96 else 32}">{cells}</div>')
        legend([(f"{REASONS[reason][0]} · {count} ô", REASONS[reason][1]) for reason, count in episode["reasons"]])
        note(f'<b>{num(df.row_count.sum())} dòng nguồn</b> trong khoảng này. Cả {len(df)} ô đều thiếu '
             'giá trị tham chiếu hợp lệ nên chưa thể tính sai số khôi phục.', warn=True)
    with right.container(key="box_support"):
        heading("Độ phủ của công tơ khác", "Xét các kênh khác trong cùng khoảng UTC")
        n, total = episode["supported_bins"], episode["bins"]
        st.html(f'''<div class="metricpair"><span class="label">Ô có hỗ trợ</span><strong>{n}/{total}</strong></div>
            <div class="mini"><span style="background:linear-gradient(to right,{TEAL} {100*n/total}%,
            #e9eef2 {100*n/total}%)"></span></div>
            <div class="metricpair"><span class="label">Kênh đủ suốt đợt</span>
            <strong>{episode["continuous_channels"]}</strong></div>
            <div class="sep"></div>
            <div class="lineitem"><span>Trong nhóm xếp hạng T19</span>
            <b>{episode["top10_continuous_count"]}/{episode["top10_total"]}</b></div>''')
        st.caption("Có dữ liệu cùng lúc chỉ cho biết có nguồn hỗ trợ. Muốn đo sai số, cần biết giá trị đích.")
    with st.expander("Kiểm tra mốc phút của từng ô và các kênh hỗ trợ"):
        a, b = st.columns([1, 1])
        with a:
            tab = df.copy()
            tab["UTC"] = tab.bin_us.apply(stamp)
            tab["Trạng thái"] = tab.reason.map(lambda x: REASONS[x][0])
            st.dataframe(tab[["UTC", "row_count", "minute_count", "Trạng thái"]].rename(
                columns={"row_count": "Dòng", "minute_count": "Phút"}), hide_index=True, width="stretch", height=240)
        with b:
            table(["Kênh", "Ô hợp lệ", "Hạng T19"], [
                (c["channel"], f'{c["valid_bins"]}/{total}', c["t19_rank"] or "—")
                for c in episode["channels"] if c["t19_rank"]])
    source(f'Q03 · 5 ví dụ trong {num(bundle["q03_buckets"].episodes.sum())} đợt tự nhiên  /  '
           'T14 · Các ô Parquet gốc  /  T19 · Xếp hạng theo tương quan trên lịch sử')


def mask_control(name):
    return st.radio("Che thêm kênh hỗ trợ", [0, 50, 100], horizontal=True, format_func=lambda x: f"{x}%",
                    key="demo_mask_" + name)


def reset_case():
    for key_name in list(st.session_state):
        if key_name.startswith(("demo_case_", "demo_mask_case")):
            del st.session_state[key_name]


def comparison(bundle):
    title(4, "Khôi phục khoảng trống", "Che có kiểm soát · Dự đoán đã lưu từ T21 và E02 · Quý IV/2023")
    sample = bundle["manifest"]["example_case"]
    choices = bundle["candidate_counts"]
    meters = sorted(choices.meter_id.unique())
    with st.container(key="box_filters"):
        a, b, c, d, e = st.columns([1.0, .85, 1.55, 1.36, .72], vertical_alignment="bottom")
        meter = a.selectbox("Công tơ đích", meters, index=meters.index(sample["meter_id"]), key="demo_case_meter")
        n = b.selectbox("Độ dài", list(DURATIONS_P3), index=4, format_func=DURATIONS_P3.get, key="demo_case_length")
        cases = bundle["cases"]
        subset = cases[(cases.meter_id == meter) & (cases.n_bins == n)].sort_values("start_us")
        cids = subset.case_id.tolist()
        labels = dict(zip(cids, subset.start_us.apply(stamp)))
        cid = c.selectbox(f"Bắt đầu UTC · {len(cids)} ca", cids, format_func=labels.get,
                          index=cids.index(sample["case_id"]) if sample["case_id"] in cids else 0,
                          placeholder="Không có ca", key=f"demo_case_id_{meter}_{n}")
        method = d.selectbox("So với Linear", METHODS, key="demo_case_method")
        e.button("Ca mẫu", on_click=reset_case, key="preset", width="stretch")
    if not cids:
        row = choices[(choices.meter_id == meter) & (choices.n_bins == n)].iloc[0]
        note(f'<b>{meter} · 0 ca đủ điều kiện.</b> {EMPTY_REASONS_VI.get(row.status_or_reason, row.status_or_reason)} '
             f'Chuỗi dài nhất có {row.longest_valid_streak_bins} ô hợp lệ. Cần {n+2} ô kể cả hai biên. '
             'Bấm <b>Ca mẫu</b> để trở lại H3.Z46.', warn=True)
        return
    start = int(subset.loc[subset.case_id == cid, "start_us"].iloc[0])
    stop = start + n * BIN
    left, right = st.columns([2.08, 1])
    with left.container(key="box_trace"):
        a, b, c = st.columns([1.32, .95, 1.15], vertical_alignment="center")
        with a:
            pct = mask_control("case")
        predicted = b.toggle("Dự đoán", value=True, key="demo_case_predict")
        revealed = c.toggle("Hiện tham chiếu", key="demo_case_truth")
        trace, scores = data.case_trace(cid, pct, method, revealed, predicted)
        colors = {"Quan sát": TEAL}
        if predicted:
            colors.update({"Linear": ORANGE, method: BLUE})
        if revealed:
            colors["Tham chiếu"] = NAVY
        legend(colors.items())
        power_chart(trace, colors, (start, stop))
        st.caption(f'Công suất (W) · {stamp(start)} → {stamp(stop)} UTC · Vùng cam gồm {n} ô bị che.')
    masks = bundle["masks"]
    mask = masks[(masks.case_id == cid) & (masks.level_pct == pct)].iloc[0]
    with right.container(key="box_scores"):
        count = mask.k - len(mask.masked_donors)
        heading("Kênh hỗ trợ còn lại")
        cells = "".join(f'<span title="{name}" style="background:{TEAL if name not in mask.masked_donors else "#dae3e9"}">'
                        '</span>' for name in mask.available_donors)
        st.html(f'''<div class="metricpair"><strong>{count}/{mask.k}</strong>
            <span class="small">Mất {num(mask.fraction_removed*100, 1)}% số ô hỗ trợ</span></div>
            <div class="mini">{cells}</div>''')
        if scores is not None:
            heading("Sai số trên ca này")
            table(["Phương pháp", "MAE (W)", "nMAE"], [
                (m, num(scores.loc[m, "mae_w"], 1), num(scores.loc[m, "nmae"], 4)) for m in ["Linear", method]])
            if scores.loc[method, "fallback_bins"]:
                st.caption(f'{method} dùng dự phòng ở {int(scores.loc[method, "fallback_bins"])} ô.')
            st.caption("nMAE càng nhỏ càng tốt. Xem sai số điện năng ở phần chi tiết.")
        else:
            heading("Đối chiếu với số đo")
            st.write("Linear nối hai giá trị sát biên. " + DESCRIPTIONS[method])
            note("Bật <b>Dự đoán</b> và <b>Hiện tham chiếu</b> để xem sai số trên cùng đoạn che.")
    with st.expander("Cách chọn kênh, sai số điện năng và mã ca"):
        st.write(DESCRIPTIONS[method])
        st.write("Xếp hạng tối đa 10 kênh theo độ lớn tương quan Spearman trên phần dư lịch sử, cần ít nhất "
                 "1.000 mốc chung. Mức 50% che nửa đầu danh sách còn dữ liệu, làm tròn lên.")
        st.caption("Kênh bị che thêm · " + (", ".join(mask.masked_donors) or "Không có"))
        st.caption(f'{num(mask.removed_cells)}/{num(mask.observed_cells)} ô hỗ trợ bị che · Mã ca {cid}')
        if scores is not None:
            table(["Phương pháp", "Sai số điện năng tuyệt đối (kWh)"],
                  [(m, num(scores.loc[m, "abs_energy_kwh"], 3)) for m in ["Linear", method]])
            st.caption("Sai số điện năng = 0,25 × |tổng chênh lệch công suất (W)| / 1.000.")


METRICS = {
    "nMAE": ("meter_nmae", 4, "Sai số công suất chuẩn hóa theo từng công tơ"),
    "MAE (W)": ("meter_mae_w", 1, "Sai lệch tuyệt đối trung bình của từng ô"),
    "Điện năng (kWh)": ("meter_abs_energy_kwh", 2, "Sai lệch tuyệt đối của tổng điện năng mỗi ca"),
}


def group_results(bundle):
    ranking = bundle["comparison"].query('scope == "all"').sort_values("equal_group_nmae")
    a, b = st.columns([1, 1.96])
    with a.container(key="box_rank"):
        heading("nMAE tổng hợp", "Cố định · 5 độ dài × 3 mức che")
        bars([(r.method, r.equal_group_nmae, TEAL if r.method in ("Linear", "Blend") else "#89a5bf")
              for r in ranking.itertuples()], suffix="", digits=4)
        note("<b>Linear và Blend đồng hạng.</b> Blend chọn 100% Linear ở cả 5 độ dài trên tập kiểm định.")
    with b.container(key="box_matrix"):
        label = st.radio("Chỉ số so sánh theo nhóm", list(METRICS), horizontal=True,
                         label_visibility="collapsed", key="demo_metric")
        metric, digits, explanation = METRICS[label]
        groups = data.best_by_group(bundle["summary"], metric)
        wins = int((groups.best < groups.linear).sum())
        heading(f"Phương pháp khác vượt Linear ở {wins}/{len(groups)} nhóm", explanation +
                " · Trung bình đều theo công tơ")
        winner_matrix(groups, DURATIONS_P3, digits)
        st.html('<div class="small"><b>Ô xanh</b> ghi phương pháp có sai số thấp nhất và mức giảm so với Linear. '
                'Mức che áp dụng cho các kênh hỗ trợ.</div>')
    note("<b>Thử đổi chỉ số ở hàng 24 giờ, cột Che 0%.</b> Linear dẫn đầu về nMAE cùng Blend, "
         "còn SeasonalAdjusted có sai số điện năng thấp nhất.")
    with st.expander("Xem đủ 8 phương pháp trong một nhóm"):
        left, right = st.columns(2)
        bins = left.selectbox("Độ dài khoảng trống", list(DURATIONS_P3), index=3,
                              format_func=DURATIONS_P3.get, key="demo_group_length")
        with right:
            level = mask_control("group")
        frame = bundle["summary"]
        detail = frame[(frame.scope == "all") & (frame.n_bins == bins) & (frame.level_pct == level)]
        baseline = groups.loc[(bins, level)]
        st.caption(f'{num(baseline.paired_cases)} ca trên {baseline.paired_meters} công tơ · '
                   f'Xếp theo {label} · Mức thay đổi tính trước khi làm tròn.')
        rows = []
        for row in detail.sort_values(metric).itertuples():
            change = (getattr(row, metric) / baseline.linear - 1) * 100
            comparison = ("Giảm " if change < 0 else "Tăng ") + num(abs(change), 1) + "%"
            if change == 0:
                comparison = "Mốc" if row.method == "Linear" else "Bằng Linear"
            rows.append((row.method, num(row.meter_nmae, 4), num(row.meter_mae_w, 1),
                         num(row.meter_abs_energy_kwh, 2), comparison))
        table(["Phương pháp", "nMAE", "MAE (W)", "Điện năng (kWh)", f"{label} so với Linear"], rows)


def paired_results(bundle):
    c, d, e = st.columns([1.2, 1, 1.3], vertical_alignment="center")
    method = c.selectbox("So với Linear", METHODS, key="demo_results_method")
    n = d.selectbox("Độ dài cần đối chiếu", list(DURATIONS_P3), index=4, format_func=DURATIONS_P3.get,
                    key="demo_pair_duration")
    with e:
        pct = mask_control("results")
    frame = bundle["summary"]
    focus = frame[(frame.scope == "all") & (frame.level_pct == pct) &
                  frame.method.isin(["Linear", method])].sort_values("n_bins").copy()
    focus["duration"] = focus.n_bins.map(DURATIONS_P3)
    group = focus[focus.n_bins == n].set_index("method")
    totals = data.paired_nmae(bundle["manifest"]["hashes"]["case_scores_all.parquet"])
    wins, ties, count = (int(totals.loc[(n, pct), (k, method)]) for k in ("wins", "ties", "count"))
    if not group.paired_cases.eq(count).all():
        raise ValueError("Mẫu số các ca ghép cặp không khớp bảng tổng hợp.")
    meters = int(group.loc["Linear", "paired_meters"])
    a, b = st.columns([1, 1.08])
    with a.container(key="box_pair"):
        heading(f"{DURATIONS_P3[n]} · Che {pct}% kênh hỗ trợ", f"{num(count)} ca ghép cặp trên {meters} công tơ")
        parts = [(method, wins, BLUE), ("Linear", count - wins - ties, TEAL), ("Hòa", ties, "#97a9b5")]
        strip = "".join(f'<span style="width:{100*k/count}%;background:{color}"></span>'
                        for _, k, color in parts)
        st.html(f'<div class="metricpair"><strong>{num(wins)}/{num(count)} ca</strong>'
                f'<b>{num(100*wins/count, 1)}%</b></div>'
                f'<div class="small">{method} có nMAE thấp hơn Linear</div>'
                f'<div class="score-strip">{strip}</div>'
                '<div class="legend">' + "".join(key(f"{label} · {num(k)}", color)
                                                for label, k, color in parts) + '</div>')
        table(["Cách tính nMAE", "Linear", method], [
            (label, *[num(group.loc[m, field], 4) for m in ("Linear", method)])
            for label, field in [("Trung bình đều theo ca", "case_nmae"),
                                 ("Trung bình đều theo công tơ", "meter_nmae")]])
        note("Mỗi ca thắng chỉ được đếm một lần. Điểm tổng hợp còn xét độ lớn sai số và cho mỗi công tơ "
             "trọng số bằng nhau.")
    with b.container(key="box_lengths"):
        heading("nMAE theo độ dài", f"Trung bình đều theo công tơ · Che {pct}% kênh hỗ trợ")
        legend([("Linear", TEAL), (method, BLUE)])
        lines(focus, method, list(DURATIONS_P3.values()))
        st.caption(DESCRIPTIONS[method])
    with st.expander("Công thức, mẫu số và mức thay đổi so với 0%"):
        st.write("nMAE = MAE (W) / max(1 W, trung bình |P| trên các ô huấn luyện hợp lệ của công tơ). "
                 "Điểm chính lấy trung bình các ca trong từng công tơ, rồi trung bình đều giữa các công tơ. "
                 "Cột cuối lấy chênh lệch của phương pháp đã chọn so với chính nó ở 0% trên cùng ca. "
                 "Giá trị dương nghĩa là sai số tăng.")
        delta = bundle["mask_effect"]
        delta = delta[(delta.scope == "all") & (delta.method == method) &
                      (delta.level_pct == pct)].set_index("n_bins")
        table(["Độ dài", "Ca / công tơ", "Linear", method, "Ca dự phòng", "Δ so với 0%"], [
            (r.duration, f"{num(r.paired_cases)} / {r.paired_meters}",
             num(focus[(focus.method == "Linear") & (focus.n_bins == r.n_bins)].meter_nmae.iloc[0], 4),
             num(r.meter_nmae, 4), r.fallback_cases,
             num(delta.loc[r.n_bins, "meter_delta_nmae"], 4) if pct else "—")
            for r in focus[focus.method == method].itertuples()])


def method_questions(bundle):
    a, b = st.columns([1.55, 1])
    with a.container(key="box_hypotheses"):
        heading("Thông tin nào giúp giảm sai số?", "Cùng ca, cùng đáp án, cùng mức che kênh hỗ trợ")
        table(["Phương pháp", "Câu hỏi cần kiểm tra"], [
            ("Linear", "Chỉ nối hai điểm sát biên thì sai số bao nhiêu?"),
            ("PCHIP", "Dùng thêm các điểm lân cận để nội suy đường cong có sát số đo hơn?"),
            ("Seasonal và Blend", "Dùng lịch sử cùng thứ, cùng giờ hoặc kết hợp với Linear có tốt hơn?"),
            ("SeasonalAdjusted", "Nếu trừ quy luật theo tuần trước khi nội suy rồi cộng lại, sai số có giảm?"),
            ("ExtraTrees", "Cây quyết định có thể dùng các công tơ khác để ước lượng trực tiếp công suất?"),
            ("RidgeResidual và BoostResidual", "Hồi quy tuyến tính hoặc mô hình cây có thể học cách sửa sai cho Linear?"),
        ])
    with b.container(key="box_costs"):
        heading("Chi phí dự đoán", "Toàn bộ quý IV · Ba mức che · Đo riêng trên máy")
        timing = bundle["method_costs"].sort_values("isolated_q4_predict_s")
        bars([(r.method, r.isolated_q4_predict_s, TEAL if r.method == "Linear" else BLUE)
              for r in timing.itertuples()])
        st.caption("Thời gian trên chỉ tính bước dự đoán, chưa gồm đọc dữ liệu, huấn luyện và chấm điểm.")
    note("<b>Với hai biên hợp lệ, nhóm chọn Linear làm mốc.</b> Chỉ cân nhắc phương pháp khác khi lợi ích "
         "trên chỉ số cần dùng lặp lại ở dữ liệu mới và xứng đáng với chi phí.")


def results(bundle):
    title(5, "Khi nào phương pháp khác vượt Linear?",
          "Quý IV/2023 · 4.460 ca trên 39 công tơ · Đánh giá hồi cứu · Sai số càng thấp càng tốt")
    with st.container(key="results"):
        groups, pairs, why = st.tabs(["So sánh 15 nhóm", "Đối chiếu từng ca", "Vì sao thử 8 phương pháp?"])
        with groups:
            group_results(bundle)
        with pairs:
            paired_results(bundle)
        with why:
            method_questions(bundle)
    source("T21 và E02 · Kết quả hồi cứu, quý IV đã được xem ở T14. Chỉ chấm đoạn che có đáp án. "
           "Chi phí dự đoán đo ở T22.")


def main():
    st.set_page_config(page_title="Honda Power · Big Data", page_icon="⚡", layout="wide",
                       initial_sidebar_state="collapsed")
    st.html(Path(__file__).with_suffix(".css"))
    index = masthead()
    try:
        if index == 0:
            overview(data.delivery(), *data.pipeline())
        elif index == 1:
            spark(*data.pipeline())
        elif index == 2:
            performance()
        else:
            (natural, comparison, results)[index - 3](data.delivery())
    except (OSError, ValueError, KeyError) as exc:
        st.error(f"Không thể xác minh dữ liệu của mục này. {exc}")
        st.info("Mở dự án ở nhánh dev có đủ thư mục runs. Các mục khác vẫn có thể xem riêng.")


if __name__ == "__main__":
    main()
