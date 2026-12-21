import unittest
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor

from honda.phase3_features import (case_input, fit_profile, training_matrix, tree_prediction, blend_prediction)
from honda.phase3_training import fallback_reason, select
from honda.source import BIN


class T20Tests(unittest.TestCase):
    def test_truth_isolation_donor_mask_and_fallback(self):
        case = dict(case_id="c",start_us=BIN,n_bins=4,meter_id="A")
        edges = {"c":{0:-2.,5*BIN:8.}}
        series = {"B":np.array([9999,1,np.nan,-5,3,8888])}
        masks = {("c",0):set(), ("c",50):{"B"}, ("c",100):{"B"}}
        profile = fit_profile(np.arange(6)*BIN,np.arange(6,dtype=float))
        def predict_inputs():
            return case_input(case,edges,["B"],series,0,{"B":2},masks,profile)
        c = predict_inputs()
        np.testing.assert_allclose(c.linear,[0,2,4,6])
        np.testing.assert_allclose(c.seasonal,[1,2,3,4])
        np.testing.assert_array_equal(c.features[0][:,-1],[1,0,1,1])
        np.testing.assert_array_equal(c.features[50][:,-2],2)
        labels = {"c":np.array([0,2,4,6])}
        params = dict(seed=42,max_examples_per_case=12,max_fit_examples_per_meter=12,
                      training_mask_levels=[0.,0.5,1.])
        x,y = training_matrix([c],labels,2.,params)
        model = ExtraTreesRegressor(n_estimators=3,random_state=42).fit(x,y)
        def output(view, level):
            return (view.linear, view.seasonal, blend_prediction(view.linear,view.seasonal,.5),
                    tree_prediction(model,2.,view.features[level],view.linear))
        old = {lv:output(c,lv) for lv in (0,50,100)}
        labels["c"][:] = 99999
        for level in (0,50,100):
            new = output(predict_inputs(),level)
            np.testing.assert_array_equal(new,old[level])
            np.testing.assert_array_equal(new[:3],old[0][:3])
        self.assertEqual(fallback_reason(None,None,64),"no_fit_scale")
        self.assertEqual(fallback_reason(x,2,64),"insufficient_fit_examples")
        np.testing.assert_array_equal(tree_prediction(None,None,c.features[0],c.linear),c.linear)
        np.testing.assert_array_equal(blend_prediction(c.linear,np.full(4,np.nan),.5),c.linear)
        empty = fit_profile(np.array([],dtype=int),np.array([]))
        self.assertIsNone(empty["meter"])

    def test_validation_weighting_and_ties(self):
        grid=[dict(n_estimators=n,min_samples_leaf=leaf) for n,leaf in [(5,2),(5,3),(10,2)]]
        cfg=dict(gap_bins=[1,4],blend=dict(alpha_grid=[0,1]),extratrees=dict(param_grid=grid))
        scores=[]
        for cid,meter,error in (("1","A",1.),("2","A",1.),("3","B",3.)):
            for name in ("Blend_0","Blend_1","ET_5_2","ET_5_3","ET_10_2"):
                scores.append((meter,cid,1,0,name,error,error,""))
        a,b,objectives,_=select(scores,cfg)
        self.assertEqual(a,{"1":1,"4":None})
        self.assertEqual(b,grid[1])
        self.assertEqual(set(objectives.values()),{2.})
