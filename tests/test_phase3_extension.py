import unittest

import numpy as np

from honda.phase3_extension import pchip, residual_inputs, seasonal_shape
from honda.phase3_features import case_input, fit_profile
from honda.source import BIN


class ExtensionTests(unittest.TestCase):
    def test_temporal_shapes_use_only_allowed_context_and_profile(self):
        profile = fit_profile(np.arange(8)*BIN, np.array([0.,1.,2.,8.,9.,5.,4.,3.]))
        c = dict(case_id="a",meter_id="T",n_bins=3,start_us=3*BIN)
        edges = {0:0., BIN:1., 2*BIN:2., 6*BIN:4., 7*BIN:3.}
        masks = {("a",l):set() for l in (0,50,100)}
        view = case_input(c,{"a":edges},[],{},0,{},masks,profile)
        np.testing.assert_allclose(view.linear+seasonal_shape(view,profile),[8.,9.,5.])
        np.testing.assert_allclose(pchip(view,{2*BIN:2.,6*BIN:4.}),view.linear)
        curve = pchip(view,edges)
        self.assertTrue(np.all((curve>=2.) & (curve<=4.)))
        self.assertFalse(np.allclose(curve,view.linear))
        with self.assertRaises(ValueError):
            pchip(view,{**edges,3*BIN:12345.})

    def test_residual_feature_and_mask_invariance(self):
        n=4
        row=dict(case_id="a",meter_id="T",n_bins=n,start_us=BIN)
        profile=fit_profile(np.arange(6)*BIN,np.zeros(6))
        masks={("a",lv):({"D"} if lv else set()) for lv in (0,50,100)}
        def make(offset,donor):
            view=case_input(row,{"a":{0:1.+offset,5*BIN:9.+offset}},["D"],{"D":donor},0,
                            {"D":2.},masks,profile)
            return residual_inputs(view,seasonal_shape(view,profile),3.,["D"],{"D":2.},{"D":2.})
        a=make(0.,np.arange(6,dtype=float))
        b=make(50.,np.arange(6,dtype=float))
        for lv in (0,50,100):
            np.testing.assert_allclose(a.features[lv],b.features[lv])
        np.testing.assert_allclose(b.linear-a.linear,50.)
        c=make(0.,np.full(6,1000.))
        np.testing.assert_array_equal(a.features[100],c.features[100])
        self.assertFalse(np.array_equal(a.features[0],c.features[0]))


class ContextReadTests(unittest.TestCase):
    def test_outer_context_of_isolated_case_is_batch_independent(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import pyarrow as pa
        import pyarrow.parquet as pq
        from honda.phase3_features import case_values
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"masked.parquet"
            c = dict(case_id="a", start_us=4*BIN, n_bins=1)
            pq.write_table(pa.table(dict(case_id=["a"]*9,bin_us=[i*BIN for i in range(9)],
                observed_w=[float(i) if i!=4 else None for i in range(9)],
                state=["hidden" if i==4 else "observed" for i in range(9)])), path)
            got = case_values(path,[c],"observed_w",True)
            self.assertEqual(got["a"],{i*BIN:float(i) for i in range(9) if i!=4})
