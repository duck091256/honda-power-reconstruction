"""Shared visual language for the Honda defense dashboard."""
from base64 import b64encode
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

TEAL, BLUE, ORANGE, NAVY, PURPLE = "#008879", "#4179dc", "#e48728", "#173b55", "#8860c9"
REASONS = {
    "valid": ("Đủ điều kiện", TEAL),
    "clock_unverified": ("Đồng hồ chưa xác minh", BLUE),
    "off_minute_grid": ("Lệch lưới phút", "#f4af48"),
    "issue_interval": ("Bị loại theo nhật ký", PURPLE),
    "missing_minute": ("Thiếu phút", "#e27365"),
    "conflicting_duplicate": ("Trùng xung đột", "#ad485f"),
    "nonfinite": ("Giá trị không hữu hạn", "#687680"),
}
SYMBOLS = {
    "power": "M2 12h5l3-9 4 18 3-9h5",
    "db": "M4 6c0-4.8 16-4.8 16 0S4 10.8 4 6v12c0 4.8 16 4.8 16 0V6M4 12c0 4.8 16 4.8 16 0",
    "meter": "M3 17a10 10 0 1 1 18 0l-2 2H5z M12 13l4-5 M11 13a1 1 0 1 0 2 0a1 1 0 1 0-2 0",
    "time": "M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0-20 M12 6v6l4 2",
    "test": "M9 4H6a2 2 0 0 0-2 2v14a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V6a2 2 0 0 0-2-2h-3M9 2h6v4H9zM8 13l3 3 5-6",
    "source": "M12 2 2 7l10 5 10-5z M2 12l10 5 10-5 M2 17l10 5 10-5",
}


def icon(name, size=22, color="white"):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true"><path d="{SYMBOLS[name]}"/></svg>')
    encoded = b64encode(svg.encode()).decode()
    return f'<img alt="" width="{size}" height="{size}" src="data:image/svg+xml;base64,{encoded}">'


def num(value, decimals=0):
    return f"{value:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def key(name, color, line=False):
    return (f'<span class="key"><i class="{"dash" if line else "dot"}" '
            f'style="background:{color}"></i>{escape(str(name))}</span>')


def heading(label, detail=""):
    st.html(f'<div class="heading">{label}</div>' +
            (f'<div class="small" style="margin-top:4px">{detail}</div>' if detail else ""))


def note(text, warn=False):
    st.html(f'<div class="note {"warn" if warn else ""}">{text}</div>')


def kpis(items):
    cards = []
    for (name, value, detail), symbol, color in zip(
            items, ("db", "meter", "time", "test"), (TEAL, BLUE, PURPLE, "#cc7612")):
        cards.append(f'''<div class="kpi">
            <div class="emblem" style="background:{color}14;color:{color}">{icon(symbol, color=color)}</div>
            <div class="label">{name}</div><div class="value">{value}</div>
            <div class="small">{detail}</div></div>''')
    st.html('<div class="kpis">' + "".join(cards) + '</div>')


def table(columns, rows):
    headers = "".join(f"<th>{escape(str(c))}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows)
    st.html(f'<div class="tabwrap"><table class="tabular"><thead><tr>{headers}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def quality_ring(coverage):
    counts = coverage.groupby("reason").bins.sum().sort_values(ascending=False)
    total = counts.sum()
    stops, rows, offset = [], [], 0
    for code, n in counts.items():
        label, color = REASONS[code]
        pct = n / total * 100
        stops.append(f"{color} {offset}% {offset + pct - .24}%, white {offset + pct - .24}% {offset + pct}%")
        rows.append(f'<div class="lineitem" title="{num(n)} ô">{key(label, color)}<b>{num(pct, 1)}%</b></div>')
        offset += pct
    st.html(f'''<div class="ring" style="background:conic-gradient({", ".join(stops)})">
                   <div><strong>{num(100*counts["valid"]/total, 1)}%</strong><span class="small">hợp lệ</span></div>
                </div>{"".join(rows)}''')


def show(chart, height):
    chart = (chart.properties(height=height)
             .configure_view(stroke=None)
             .configure_axis(labelColor="#536a7a", labelFontSize=13, labelPadding=9, title=None,
                             gridColor="#e4ebf0", gridDash=[4, 4], domain=False, ticks=False))
    # Keep the small plotted slice inside its layer. Streamlit 1.50 can leave
    # a stale or missing Vega dataset after a mask switch if the axes stay fixed.
    spec = chart.to_dict()
    records = spec.pop("datasets")[spec.pop("data")["name"]]
    spec.pop("$schema", None)
    layer = {k: spec.pop(k) for k in ("layer", "mark", "encoding") if k in spec}
    spec["layer"] = [{"data": {"values": records}, **layer}]
    st.vega_lite_chart(spec, use_container_width=True, theme=None)


def power_chart(frame, colors, gap, *, overview=False):
    """Use UTC scales even if the browser is in a different time zone. Never bridge missing bins."""
    data = frame.copy()
    stamps = pd.to_datetime(data.pop("bin_us"), unit="us", utc=True)
    data["time"] = stamps.astype("int64") // 1_000_000
    data["utc"] = stamps.dt.strftime("%d/%m %H:%M")
    hours = (stamps.max() - stamps.min()).total_seconds() / 3600
    tick_fmt = "%d/%m" if hours >= 96 else ("%d/%m %Hh" if hours >= 24 else "%H:%M")
    utc = alt.Scale(type="utc")
    x = alt.X("time:T", scale=utc, axis=alt.Axis(format=tick_fmt, grid=False, tickCount=6))
    # Domains depend only on curves currently shown, including when all estimates are hidden.
    visible = data[list(colors)].stack()
    spread = max(float(visible.max() - visible.min()), 1.0)
    domain = [float(visible.min()) - spread * .09, float(visible.max()) + spread * .09]
    scale = alt.Scale(domain=domain, nice=False, zero=False)
    layers = []
    if gap:
        data["first"] = data.index == 0
        data["left"] = gap[0] // 1_000
        data["right"] = gap[1] // 1_000
        layers.append(alt.Chart().transform_filter(alt.datum.first)
                      .mark_rect(color="#fee4bb", opacity=.52).encode(
            x=alt.X("left:T", scale=utc), x2="right:T"))
    for i, (name, color) in enumerate(colors.items()):
        data[f"run{i}"] = data[name].isna().cumsum()
        base = alt.Chart().transform_filter(alt.expr.isValid(alt.datum[name])).encode(x=x,
            y=alt.Y(field=name, type="quantitative", scale=scale, axis=alt.Axis(tickCount=5, format="~s")),
            detail=f"run{i}:N")
        if overview:
            fade = alt.Gradient(gradient="linear", x1=0, x2=0, y1=0, y2=1, stops=[
                alt.GradientStop(offset=0, color="#9be2d2"), alt.GradientStop(offset=1, color="#f6fcfb")])
            layers.append(base.mark_area(color=fade, opacity=.65).encode(y2=alt.Y2(datum=domain[0])))
        line = dict(color=color, strokeWidth=2.4 if name == "Linear" else 2.0, clip=True)
        if name == "Tham chiếu":
            line.update(strokeDash=[5, 3])
        layers.append(base.mark_line(**line))
        if not overview and (i == 0 or data[name].count() <= 24):
            layers.append(base.mark_circle(color=color, size=48, opacity=1, stroke="white", strokeWidth=1))
    nearest = alt.selection_point(fields=["utc"], nearest=True, on="pointerover", clear="pointerout", empty=False)
    hover = alt.Chart().encode(x=x)
    tips = [alt.Tooltip("utc:N", title="UTC")] + [
        alt.Tooltip(field=n, type="quantitative", title=f"{n} (W)", format=",.2f") for n in colors]
    layers.append(hover.mark_rule(color=NAVY, strokeDash=[3, 3]).encode(
        opacity=alt.condition(nearest, alt.value(.6), alt.value(0)), tooltip=tips).add_params(nearest))
    show(alt.layer(*layers, data=data), 265 if overview else 256)


def lines(frame, method, labels):
    colors = [TEAL, BLUE]
    base = alt.Chart(frame).encode(
        x=alt.X("duration:N", sort=labels, axis=alt.Axis(labelAngle=0, grid=False)),
        y=alt.Y("meter_nmae:Q", scale=alt.Scale(zero=True), axis=alt.Axis(tickCount=5)),
        color=alt.Color("method:N", legend=None, scale=alt.Scale(domain=["Linear", method], range=colors)),
        tooltip=[alt.Tooltip("method:N", title="Phương pháp"), alt.Tooltip("duration:N", title="Độ dài"),
                 alt.Tooltip("meter_nmae:Q", title="nMAE", format=".4f"),
                 alt.Tooltip("paired_cases:Q", title="Ca"), alt.Tooltip("paired_meters:Q", title="Công tơ")])
    show(base.mark_line(strokeWidth=3, point=alt.OverlayMarkDef(size=95, filled=True)), 243)


def winner_matrix(groups, durations, digits):
    """Show all 5 × 3 scenarios together. A tie with Linear never counts as a gain."""
    rows = []
    for bins, label in durations.items():
        baseline = groups.loc[(bins, 0)]
        cells = [
            f'<th scope="row">{label}<small>{num(baseline.paired_cases)} ca · '
            f'{num(baseline.paired_meters)} công tơ</small></th>',
            f'<td class="baseline">{num(baseline.linear, digits)}</td>',
        ]
        for pct in (0, 50, 100):
            row = groups.loc[(bins, pct)]
            if row.method == "Linear":
                cells.append('<td class="same">Linear</td>')
            else:
                cells.append(f'<td class="better"><b>{escape(row.method)}</b>'
                             f'<small>{num(row.best, digits)} · giảm {num(row.reduction, 1)}%</small></td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    st.html('<div class="tabwrap"><table class="winners"><thead><tr><th>Khoảng trống</th>'
            '<th>Linear</th><th>Che 0%</th><th>Che 50%</th><th>Che 100%</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')
