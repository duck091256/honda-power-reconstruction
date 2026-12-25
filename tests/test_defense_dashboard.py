"""Exercise the presentation, including the actual data passed to the browser."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "runs/t23_delivery_r4/bundle"


@unittest.skipUnless((BUNDLE / "bundle_manifest.json").is_file(), "requires dev branch demo data")
class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.ui = AppTest.from_file(str(ROOT / "app/defense.py"), default_timeout=30).run()
        self.assert_clean()

    def assert_clean(self):
        self.assertFalse(self.ui.exception, self.ui.exception)
        self.assertFalse(self.ui.error, self.ui.error)

    def html(self):
        return "\n".join(element.proto.body for element in self.ui.get("html"))

    def chart_rows(self):
        chart = self.ui.get("arrow_vega_lite_chart")[0].proto
        return pd.DataFrame(json.loads(chart.spec)["layer"][0]["data"]["values"])

    def navigate(self, section):
        self.ui.radio(key="nav").set_value(section).run()
        self.assert_clean()

    def test_next_notes_and_reset(self):
        for step, page in enumerate(self.ui.radio(key="nav").options, start=1):
            self.assertEqual(self.ui.radio(key="nav").value, page)
            self.ui.button(key="notes").click().run()
            self.assert_clean()
            self.assertEqual(self.ui.radio(key="speech_choice").value, "Bản 4 phút")
            self.assertTrue(any(m.value.startswith(f"### {step}. {page}") for m in self.ui.markdown))
            self.assertIn(f"Khi thầy cô hỏi · {page}", [e.label for e in self.ui.expander])
            self.ui.button(key="next").click().run()
            self.assert_clean()
        self.assertEqual(self.ui.radio(key="nav").value, "Tổng quan")

    def test_long_script_keeps_selection_across_pages(self):
        self.ui.button(key="notes").click().run()
        self.ui.radio(key="speech_choice").set_value("Bản 8 phút")
        # AppTest runs the full app, so reopen the dialog with the new selection.
        self.ui.button(key="notes").click().run()
        self.assertTrue(any("0:00–1:15" in m.value for m in self.ui.markdown))
        for step, page in enumerate(self.ui.radio(key="nav").options[1:], start=2):
            self.navigate(page)
            self.ui.button(key="notes").click().run()
            self.assert_clean()
            self.assertEqual(self.ui.radio(key="speech_choice").value, "Bản 8 phút")
            self.assertTrue(any(m.value.startswith(f"### {step}. {page}") for m in self.ui.markdown))
        self.assertTrue(any("6:35–8:00" in m.value for m in self.ui.markdown))

    def test_overview_hides_only_the_chosen_288_bins(self):
        before = self.chart_rows()
        self.ui.toggle(key="demo_over_mask").set_value(True).run()
        self.assert_clean()
        after = self.chart_rows()
        changed = before["Quan sát"].notna() & after["Quan sát"].isna()
        self.assertEqual(changed.sum(), 288)
        self.assertEqual(after.loc[changed, "utc"].iloc[[0, -1]].tolist(), ["30/11 01:00", "03/12 00:45"])
        self.assertTrue(before.loc[~changed, "Quan sát"].equals(after.loc[~changed, "Quan sát"]))

    def test_mask_switch_plot_and_scores_match_parquet(self):
        self.navigate("Khôi phục")
        self.assertNotIn("Tham chiếu", self.chart_rows().columns)
        self.assertNotIn("0,1269", self.html())
        self.ui.toggle(key="demo_case_truth").set_value(True).run()
        case = json.loads((BUNDLE / "bundle_manifest.json").read_text())["example_case"]
        preds = pd.read_parquet(BUNDLE / "predictions_all.parquet", filters=[("case_id", "=", case["case_id"])])
        for pct, score, remaining in [(0, "0,1269", 10), (50, "0,2168", 5), (100, "0,2420", 0)]:
            self.ui.radio(key="demo_mask_case").set_value(pct).run()
            self.assert_clean()
            chart = self.chart_rows().dropna(subset=["Tham chiếu"])
            self.assertEqual(len(chart), 288)
            self.assertTrue(chart["Quan sát"].isna().all())
            for name in ("Linear", "BoostResidual"):
                expected = preds[(preds.level_pct == pct) & (preds.method == name)].sort_values("bin_us")
                self.assertEqual(chart.time.tolist(), (expected.bin_us // 1000).tolist())
                self.assertEqual(chart[name].tolist(), expected.pred_w.tolist())
            for token in ("0,1607", score, f"{remaining}/10"):
                self.assertIn(token, self.html())

    def test_empty_selection_and_sample_reset(self):
        self.navigate("Khôi phục")
        self.ui.selectbox(key="demo_case_meter").select("H1.Z10").run()
        self.assert_clean()
        self.assertIn("192 ô", self.html())
        self.assertIn("290 ô", self.html())
        self.ui.button(key="preset").click().run()
        self.assert_clean()
        self.assertEqual(self.ui.selectbox(key="demo_case_meter").value, "H3.Z46")
        self.ui.selectbox(key="demo_case_length").select(1).run()
        self.assert_clean()
        self.assertEqual(self.chart_rows()["Linear"].count(), 1)

    def test_spark_unavailable_and_episodes(self):
        self.navigate("Spark SQL")
        with patch("app.spark_demo.launch", side_effect=RuntimeError("Java unavailable")):
            self.ui.button(key="run_spark").click().run()
        self.assert_clean()
        self.assertIn("kết quả đã lưu", self.ui.warning[0].value)
        self.assertIn("2.181", self.html())
        self.navigate("Thiếu tự nhiên")
        self.assertIn("138 dòng nguồn", self.html())
        for i in range(1, 5):
            self.ui.selectbox(key="demo_episode").select(i).run()
            self.assert_clean()
        self.assertIn("0/294", self.html())

    def test_benchmark_and_aggregate_samples(self):
        self.navigate("Hiệu năng")
        self.assertIn("7.145.599", self.html())
        self.ui.selectbox(key="demo_workload").select(1).run()
        self.assertIn("517.238", self.html())
        self.navigate("Kết quả")
        self.ui.radio(key="demo_mask_results").set_value(100).run()
        self.assert_clean()
        self.assertIn("0,4849", self.html())
        rows = self.chart_rows()
        self.assertEqual(len(rows), 10)
        self.assertTrue((rows.level_pct == 100).all())
        self.assertTrue((rows[rows.n_bins == 288].paired_cases == 154).all())


    def test_results_switch_metrics_and_keep_overall_score_fixed(self):
        self.navigate("Kết quả")
        self.assertEqual([t.label for t in self.ui.tabs],
                         ["So sánh 15 nhóm", "Đối chiếu từng ca", "Vì sao thử 8 phương pháp?"])
        for label, n, tokens in [
            ("nMAE", 4, ("0,2912 · giảm 0,5%", "0,5940 · giảm 1,9%")),
            ("MAE (W)", 6, ("1.416,1 · giảm 4,8%", "3.189,3 · giảm 2,5%")),
            ("Điện năng (kWh)", 8, ("52,30 · giảm 10,7%", "51,90 · giảm 11,3%")),
        ]:
            self.ui.radio(key="demo_metric").set_value(label).run()
            self.assert_clean()
            self.assertIn(f"{n}/15 nhóm", self.html())
            self.assertIn("0,4849", self.html())
            self.assertEqual(self.html().count('class="better"'), n)
            self.assertEqual(self.html().count('class="same"'), 15-n)
            for token in tokens:
                self.assertIn(token, self.html())
        self.ui.button(key="notes").click().run()
        self.assertTrue(any("80 trên 154" in m.value and "52,30 kWh" in m.value for m in self.ui.markdown))

    def test_case_wins_vs_meter_weighting_and_blend_ties(self):
        self.navigate("Kết quả")
        for token in ["80/154 ca", "51,9%", "1,2029", "1,2406", "0,8604", "0,8187"]:
            self.assertIn(token, self.html())
        self.ui.radio(key="demo_mask_results").set_value(100).run()
        self.assertIn("73/154 ca", self.html())
        self.ui.selectbox(key="demo_pair_duration").select(96).run()
        self.assertIn("376/819 ca", self.html())
        self.ui.selectbox(key="demo_results_method").select("Blend").run()
        self.assert_clean()
        self.assertIn("0/819 ca", self.html())
        self.assertIn("Hòa · 819", self.html())

    def test_all_group_winners_recomputed_from_case_scores(self):
        from app.defense_data import best_by_group
        scores = pd.read_parquet(BUNDLE / "case_scores_all.parquet")
        summary = pd.read_csv(BUNDLE / "summary_all.csv")
        group = ["n_bins", "level_pct", "method"]
        metrics = {"nmae": "meter_nmae", "mae_w": "meter_mae_w",
                   "abs_energy_kwh": "meter_abs_energy_kwh"}
        by_meter = scores.groupby(group + ["meter_id"])[list(metrics)].mean()
        weighted = by_meter.groupby(level=group).mean()
        for field, metric in metrics.items():
            raw = weighted[field].unstack("method")
            results = best_by_group(summary, metric)
            self.assertEqual(len(results), 15)
            for ix, row in results.iterrows():
                self.assertAlmostEqual(row.linear, raw.loc[ix, "Linear"])
                self.assertAlmostEqual(row.best, raw.loc[ix].min())
                self.assertAlmostEqual(row.best, raw.loc[ix, row.method])
                self.assertAlmostEqual(row.reduction, 100*(1 - raw.loc[ix].min()/raw.loc[ix, "Linear"]))

    def test_group_detail_includes_nonwinning_improvements(self):
        self.navigate("Kết quả")
        self.ui.radio(key="demo_metric").set_value("Điện năng (kWh)").run()
        self.assert_clean()
        self.assertIn("Giảm 10,7%", self.html())
        self.assertIn("Giảm 5,7%", self.html())
        self.assertIn("55,22", self.html())
        self.ui.radio(key="demo_mask_group").set_value(100).run()
        self.assert_clean()
        self.assertIn("Giảm 11,3%", self.html())
        self.assertNotIn("Giảm 5,7%", self.html())
