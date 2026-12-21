"""Unit tests for T23 SVG charts and backward-compatible Streamlit demo."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

import pandas as pd

from honda.phase3_charts import build_all_charts

ROOT = Path(__file__).resolve().parents[1]


class T23Tests(unittest.TestCase):
    def test_svg_charts_generate_valid_xml(self):
        with TemporaryDirectory() as tmp:
            rows_s = []
            rows_e = []
            for nb in (1, 4, 24, 96, 288):
                for lv in (0, 50, 100):
                    for m, v in [("Linear", 0.3), ("BoostResidual", 0.35), ("PCHIP", 0.32),
                                 ("SeasonalAdjusted", 0.34), ("RidgeResidual", 1.5), ("ExtraTrees", 4.0), ("Seasonal", 5.0)]:
                        rows_s.append({"scope": "all", "n_bins": nb, "level_pct": lv, "method": m, "meter_nmae": v})
                        if lv > 0:
                            rows_e.append({"scope": "all", "n_bins": nb, "level_pct": lv, "method": m,
                                           "scored_pairs": 100, "scored_meters": 10, "meter_delta_nmae": 0.01 if m == "BoostResidual" else 0.02})
            e01_comp = pd.DataFrame([{"label": "all", "method": m, "nmae": 0.35}
                                     for m in ("Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted")])
            comp_all = pd.DataFrame([
                {"scope": sc, "method": m, "equal_group_nmae": 0.4}
                for sc in ("all", "without_H1.Z20", "without_H2.Z62")
                for m in ("Linear", "BoostResidual", "PCHIP", "SeasonalAdjusted")
            ])
            buckets = pd.DataFrame([
                {"bucket_label": "<1 giờ", "episodes": 100, "with_continuous_support": 80, "with_any_support": 85, "zero_support": 15},
                {"bucket_label": "≥72 giờ", "episodes": 10, "with_continuous_support": 4, "with_any_support": 9, "zero_support": 1},
            ])
            mcosts = pd.DataFrame([
                {"method": "Linear", "isolated_q4_wall_s": 3.0, "isolated_q4_peak_rss_mib": 330.0},
                {"method": "ExtraTrees", "isolated_q4_wall_s": 14.0, "isolated_q4_peak_rss_mib": 580.0},
            ])
            meta = {"t21_run": "t21", "e02_run": "e02", "e01_run": "e01", "t22_run": "t22", "q03_run": "q03"}
            out = build_all_charts(Path(tmp), pd.DataFrame(rows_s), pd.DataFrame(rows_e), e01_comp, comp_all, buckets, mcosts, meta)
            self.assertEqual(len(out), 4)
            for p in out.values():
                root = ET.fromstring(p.read_text(encoding="utf-8"))
                self.assertTrue(root.tag.endswith("svg"))

    def test_legacy_t15_bundle_still_opens_cleanly(self):
        t15_bundle = ROOT / "runs/t15_delivery/bundle"
        if not (t15_bundle / "bundle_manifest.json").is_file():
            self.skipTest("runs/t15_delivery/bundle not present")
        from streamlit.testing.v1 import AppTest

        app = ROOT / "app/main.py"
        argv = sys.argv
        try:
            sys.argv = [str(app), "--bundle", str(t15_bundle)]
            ui = AppTest.from_file(str(app), default_timeout=45).run()
            self.assertFalse(ui.exception)
            self.assertTrue(len(ui.get("arrow_vega_lite_chart")) >= 1)
        finally:
            sys.argv = argv

    def test_phase3_delivery_bundle_opens_and_switches_mask_level(self):
        p3_bundle = ROOT / "runs/t23_delivery_r4/bundle"
        if not (p3_bundle / "bundle_manifest.json").is_file():
            self.skipTest("runs/t23_delivery_r4/bundle not present")
        from streamlit.testing.v1 import AppTest

        app = ROOT / "app/main.py"
        argv = sys.argv
        try:
            sys.argv = [str(app), "--bundle", str(p3_bundle)]
            ui = AppTest.from_file(str(app), default_timeout=60).run()
            self.assertFalse(ui.exception)
            self.assertEqual(ui.selectbox(key="mask_level").value, 0)
            ui.selectbox(key="mask_level").select(100).run()
            self.assertFalse(ui.exception)
            self.assertEqual(ui.selectbox(key="mask_level").value, 100)
        finally:
            sys.argv = argv


if __name__ == "__main__":
    unittest.main()
