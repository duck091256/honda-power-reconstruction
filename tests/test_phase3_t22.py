"""Unit tests for T22 reproduction comparators, budget enforcement, and independent audit."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from honda.phase3_repro import (
    compare_csv,
    compare_long_predictions,
    compare_model_index,
    compare_wide_predictions,
    independent_recompute_test,
    run_monitored,
)
from honda.phase3_test import PRED, aggregate_tables, case_scores
from honda.source import BIN

TOL = {"relative": 1e-12, "absolute": 1e-8}


class T22Tests(unittest.TestCase):
    def test_compare_csv_tolerance_and_mismatch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = root / "a.csv"
            b = root / "b.csv"
            c = root / "c.csv"
            pd.DataFrame([{"k": "x", "v": 10.0, "note": ""}]).to_csv(a, index=False)
            pd.DataFrame([{"k": "x", "v": 10.0 + 1e-10, "note": ""}]).to_csv(b, index=False)
            pd.DataFrame([{"k": "x", "v": 10.0 + 1e-3, "note": ""}]).to_csv(c, index=False)
            ok = compare_csv(a, b, ["k"], TOL, "ab")
            self.assertTrue(ok["within_tolerance"])
            self.assertFalse(ok["exact_match"])
            bad = compare_csv(a, c, ["k"], TOL, "ac")
            self.assertFalse(bad["within_tolerance"])

    def test_compare_long_and_wide_predictions_and_independent_recompute(self):
        import duckdb

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_dir = root / "cases"
            sup_dir = root / "support"
            test_dir = root / "test"
            for d in (cases_dir, sup_dir, test_dir):
                d.mkdir()
            start = 1_700_000_000_000_000
            start = (start // BIN) * BIN
            pd.DataFrame([{"case_id": "c1", "split": "test", "meter_id": "M1", "start_us": start, "n_bins": 4}]).to_csv(
                cases_dir / "cases.csv", index=False
            )
            pd.DataFrame([{"case_id": "c1", "bin_us": start + i * BIN, "ref_w": 100.0} for i in range(4)]).to_parquet(
                cases_dir / "truth.parquet", index=False
            )
            pd.DataFrame([{"meter_id": "M1", "scale_w": 200.0}]).to_csv(sup_dir / "scales.csv", index=False)
            pd.DataFrame([
                {"case_id": "c1", "split": "test", "level_pct": lv, "removed_cells": 0 if lv == 0 else 2}
                for lv in (0, 50, 100)
            ]).to_parquet(sup_dir / "masks.parquet", index=False)

            rows = []
            for lv in (0, 50, 100):
                for method in ("Linear", "Model"):
                    shift = 50.0 if method == "Linear" else (20.0 + lv * 0.1)
                    for i in range(4):
                        rows.append({
                            "case_id": "c1", "meter_id": "M1", "n_bins": 4, "level_pct": lv,
                            "method": method, "bin_us": start + i * BIN, "pred_w": 100.0 + shift,
                            "fallback": "", "missing_reason": "",
                        })
            p1 = test_dir / "predictions.parquet"
            p2 = root / "predictions_b.parquet"
            pq.write_table(pa.Table.from_pylist(rows, schema=PRED), p1)
            rows_b = [dict(r, pred_w=r["pred_w"] + 5e-11) for r in rows]
            pq.write_table(pa.Table.from_pylist(rows_b, schema=PRED), p2)

            long_res = compare_long_predictions(p1, p2, TOL, "predictions.parquet")
            self.assertTrue(all(r["within_tolerance"] for r in long_res))
            self.assertLess(long_res[0]["max_abs_diff"], 1e-9)

            # Export scored CSVs using phase3_test's DuckDB pipeline, then independently recompute
            with duckdb.connect() as db:
                db.read_parquet(str(p1)).create_view("pred")
                db.read_parquet(str(cases_dir / "truth.parquet")).create_view("truth")
                db.read_csv(str(sup_dir / "scales.csv")).create_view("scales")
                db.read_parquet(str(sup_dir / "masks.parquet")).create_view("masks")
                case_scores(db)
                aggregate_tables(db, [4], ["Linear", "Model"], ["H1.Z20"])
                for name, tbl in (("case_scores", "cases_scored"), ("by_meter", "by_meter"),
                                  ("summary", "totals"), ("mask_effect", "effects")):
                    db.sql(f"select * from {tbl} order by all").write_csv(str(test_dir / f"{name}.csv"), header=True)
                db.sql("""select scope, method, count(meter_nmae) as scored_groups, avg(meter_nmae) equal_group_nmae
                          from totals group by all order by scope, equal_group_nmae, method""").write_csv(
                    str(test_dir / "comparison.csv"), header=True
                )
            audit = independent_recompute_test(test_dir, cases_dir, sup_dir, ["Linear", "Model"], ["H1.Z20"], TOL)
            self.assertTrue(all(r["within_tolerance"] for r in audit))

            # Wide prediction comparator
            w1, w2 = root / "w1.parquet", root / "w2.parquet"
            wide = pd.DataFrame([{"case_id": "c1", "meter_id": "M1", "n_bins": 4, "bin_us": start, "level_pct": 0, "Linear": 1.0, "PCHIP": 2.0}])
            wide.to_parquet(w1, index=False)
            wide.assign(PCHIP=2.0 + 1e-10).to_parquet(w2, index=False)
            wres = compare_wide_predictions(w1, w2, ("Linear", "PCHIP"), TOL, "wide")
            self.assertTrue(all(r["within_tolerance"] for r in wres))

    def test_model_index_and_monitored_rss_budget(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "ia.json", root / "ib.json"
            payload = {"M1": {"file": "models/M1.joblib", "sha256": "aaa", "donors": ["M2"], "scale_w": 10.0, "fit_examples": 100}}
            a.write_text(json.dumps(payload))
            payload["M1"]["sha256"] = "bbb"
            b.write_text(json.dumps(payload))
            res = compare_model_index(a, b, False, "model_index.json")
            self.assertTrue(res["within_tolerance"])
            self.assertFalse(res["exact_match"])

            # Verify RSS budget guard triggers cleanly when limit is tiny (1 byte)
            hit = run_monitored([sys.executable, "-c", "import time; time.sleep(0.3)"], root / "hit.log", rss_limit_bytes=1, sample_s=0.05)
            self.assertIsNotNone(hit["budget_hit"])
            ok = run_monitored([sys.executable, "-c", "print('ok')"], root / "ok.log", rss_limit_bytes=2 * 1024**3, sample_s=0.05)
            self.assertIsNone(ok["budget_hit"])
            self.assertEqual(ok["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()
