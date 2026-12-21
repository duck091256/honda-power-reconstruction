import unittest
import duckdb

from honda.phase3_test import case_scores, aggregate_tables


class TestScoring(unittest.TestCase):
    def test_signed_energy_common_cases_and_empty_group(self):
        with duckdb.connect() as db:
            db.execute("""create table pred as select 'A' meter_id,'case' case_id,4 n_bins,l level_pct,
                method,i bin_us, case when method='Linear' or i%2=0 then 1000. else -1000. end pred_w,
                '' as fallback,'' missing_reason from range(4) ticks(i),(values (0),(50),(100)) levels(l),
                (values ('Linear'),('Model')) methods(method)""")
            db.execute("create table truth as select distinct case_id,bin_us,0.0 ref_w from pred")
            db.execute("create table scales as select 'A' meter_id,2000. scale_w")
            db.execute("create table masks as select distinct case_id,level_pct,0 removed_cells from pred")
            case_scores(db)
            aggregate_tables(db,[1,4],["Linear","Model"],["A"])
            self.assertEqual(db.sql("select mae_w,nmae,abs_energy_kwh from cases_scored where method='Linear' limit 1").fetchone(),(1000.,.5,1.))
            self.assertEqual(db.sql("select abs_energy_kwh from cases_scored where method='Model' limit 1").fetchone(),(0.,))
            self.assertEqual(db.sql("select count(*) from totals where reason='no_selected_cases'").fetchone()[0],18)
            self.assertEqual(db.sql("select count(delta_mask_nmae) from deltas").fetchone()[0],0)
