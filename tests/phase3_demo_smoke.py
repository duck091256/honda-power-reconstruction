"""Standalone verification for the unpacked Phase 3 Honda demo ZIP (T23)."""
from hashlib import file_digest
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent


def sha256(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify():
    bundle = ROOT / "bundle"
    manifest = json.loads((bundle / "bundle_manifest.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "honda_phase3", manifest.get("kind")
    for rel, expected in manifest["hashes"].items():
        actual = sha256(bundle / rel)
        assert actual == expected, f"Checksum mismatch for {rel}: {actual} != {expected}"

    charts = manifest["charts"]
    assert len(charts) == 4, charts
    for name in charts:
        for folder in (ROOT / "charts", bundle / "charts"):
            svg_path = folder / name
            assert svg_path.is_file(), svg_path
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            assert root.tag.endswith("svg"), svg_path

    report_text = (ROOT / "REPORT.md").read_text(encoding="utf-8")
    for token in (
        manifest["runs"]["T21"],
        manifest["runs"]["E02"],
        manifest["runs"]["T22"],
        manifest["runs"]["Q03"],
        "4.460",
        "156.354",
        "0,4849",
        "0,5054",
        "BRITS",
    ):
        assert token in report_text, f"Missing expected verified token in REPORT.md: {token}"

    ex_case = manifest["example_case"]
    ex_empty = manifest["example_empty"]
    curated = json.loads((bundle / "q03_curated_episodes.json").read_text(encoding="utf-8"))
    scores_df = pd.read_parquet(bundle / "case_scores_all.parquet")
    ex_scores = scores_df[scores_df["case_id"] == ex_case["case_id"]]

    app_file = ROOT / "app/main.py"
    argv = sys.argv
    try:
        sys.argv = [str(app_file), "--bundle", str(bundle)]
        ui = AppTest.from_file(str(app_file), default_timeout=60).run()
        assert not ui.exception, ui.exception
        assert ui.selectbox(key="meter").value == ex_case["meter_id"]
        assert ui.selectbox(key="duration").value == ex_case["n_bins"]
        assert ui.selectbox(key="mask_level").value == 0
        assert len(ui.get("arrow_vega_lite_chart")) >= 2
        assert any(ex_case["case_id"] in c.value for c in ui.caption)

        def metrics_map(app_state):
            return {m.label: m.value for m in app_state.metric}

        def case_table_nmae(app_state):
            df = app_state.dataframe[0].value
            return dict(zip(df["method"], df["nmae"]))

        m0 = metrics_map(ui)
        assert m0["Kênh hỗ trợ còn quan sát"] == f"{ex_case['k']}/{ex_case['k']}", m0
        nmae_ui_0 = case_table_nmae(ui)
        exp0 = ex_scores[ex_scores["level_pct"] == 0].set_index("method")["nmae"].to_dict()
        for meth, val in exp0.items():
            assert np.isclose(nmae_ui_0[meth], val, rtol=1e-12, atol=1e-8), (meth, nmae_ui_0[meth], val)

        # Switch mask level 0% -> 50% -> 100%
        ui.selectbox(key="mask_level").select(50).run()
        assert not ui.exception, ui.exception
        m50 = metrics_map(ui)
        expected_obs_50 = ex_case["k"] - ex_case["masked_50"]
        assert m50["Kênh hỗ trợ còn quan sát"] == f"{expected_obs_50}/{ex_case['k']}", m50
        nmae_ui_50 = case_table_nmae(ui)
        assert np.isclose(nmae_ui_50["Linear"], nmae_ui_0["Linear"], rtol=1e-12, atol=1e-8)
        exp50_boost = float(ex_scores[(ex_scores["level_pct"] == 50) & (ex_scores["method"] == "BoostResidual")]["nmae"].iloc[0])
        assert np.isclose(nmae_ui_50["BoostResidual"], exp50_boost, rtol=1e-12, atol=1e-8)

        ui.selectbox(key="mask_level").select(100).run()
        assert not ui.exception, ui.exception
        m100 = metrics_map(ui)
        assert m100["Kênh hỗ trợ còn quan sát"] == f"0/{ex_case['k']}", m100
        nmae_ui_100 = case_table_nmae(ui)
        assert np.isclose(nmae_ui_100["Linear"], nmae_ui_0["Linear"], rtol=1e-12, atol=1e-8)
        exp100_boost = float(ex_scores[(ex_scores["level_pct"] == 100) & (ex_scores["method"] == "BoostResidual")]["nmae"].iloc[0])
        assert np.isclose(nmae_ui_100["BoostResidual"], exp100_boost, rtol=1e-12, atol=1e-8)
        assert not np.isclose(nmae_ui_100["BoostResidual"], nmae_ui_0["BoostResidual"], atol=1e-6)

        # Toggle reference truth curve ON and add extra methods
        ui.checkbox(key="truth").check().run()
        assert not ui.exception, ui.exception
        assert ui.checkbox(key="truth").value is True
        ui.multiselect(key="methods").select("PCHIP").run()
        assert not ui.exception, ui.exception

        # Real natural episode tab verification (default + second 24h episode)
        ep0 = curated[0]
        assert ui.selectbox(key="real_episode").value == ep0["label"]
        assert metrics_map(ui)["Thời lượng đợt thật"] == f"{ep0['bins'] * 15:,} phút ({ep0['bins']} ô)"
        assert metrics_map(ui)["Ô có ≥1 kênh khác hợp lệ"] == f"{ep0['supported_bins']:,}/{ep0['bins']:,}"
        assert metrics_map(ui)["Kênh khác hợp lệ suốt đợt"] == str(ep0["continuous_channels"])
        ep1 = curated[1]
        ui.selectbox(key="real_episode").select(ep1["label"]).run()
        assert not ui.exception, ui.exception
        assert metrics_map(ui)["Thời lượng đợt thật"] == f"{ep1['bins'] * 15:,} phút ({ep1['bins']} ô)"
        assert metrics_map(ui)["Ô có ≥1 kênh khác hợp lệ"] == f"{ep1['supported_bins']:,}/{ep1['bins']:,}"

        # Select verified empty Q4 group and check reason
        ui.selectbox(key="meter").select(ex_empty["meter_id"]).run()
        assert not ui.exception, ui.exception
        ui.selectbox(key="duration").select(ex_empty["n_bins"]).run()
        assert not ui.exception, ui.exception
        assert any(ex_empty["reason"] in info.value and "0 ca đủ điều kiện" in info.value for info in ui.info), [
            i.value for i in ui.info
        ]
    finally:
        sys.argv = argv

    print(json.dumps({
        "files_verified": len(manifest["hashes"]),
        "charts_verified": charts,
        "example_case": ex_case["case_id"],
        "mask_switch_verified": [0, 50, 100],
        "truth_toggle_verified": True,
        "empty_group_verified": ex_empty,
        "real_episodes_verified": [curated[0]["meter_id"], curated[1]["meter_id"]],
        "report_tokens_verified": True,
    }, ensure_ascii=False))


if __name__ == "__main__":
    verify()
