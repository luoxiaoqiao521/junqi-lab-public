"""Calibration sweep for the HV3 belief: residual temperature and HV1 floor (aggregates only)."""
import sys, json
import numpy as np, lightgbm as lgb
sys.argv += [] 
from probe_fit import load, inputs, softmax_masked, project, category
dark = int(sys.argv[1])
te = load("test", dark)
x, init, hv1 = inputs(te)
m = lgb.Booster(model_file=f"D:/junqi-lab/data/derived/hv2/probe-{dark}.lgb")
res = m.predict(x, raw_score=True)
t = te[:, 4].astype(int); top = t >= 9; late = te[:, 1] >= 160
for tau in (0.5, 0.75, 1.0):
    q = project(te, softmax_masked(tau * res + init, hv1))
    for keep in (0.0, 0.15, 0.3):
        p = keep * hv1 + (1 - keep) * q
        pt = p[np.arange(len(p)), t]; nll = -np.log(np.maximum(pt, 1e-9))
        cw = (p.max(1) > .8) & (p.argmax(1) != t)
        print(json.dumps(dict(tau=tau, keep=keep, nll=round(float(nll.mean()), 4), nll_top=round(float(nll[top].mean()), 4),
                              p_top=round(float(pt[top].mean()), 4), cw_top_late=round(float(cw[top & late].mean()), 4))))
pt = hv1[np.arange(len(hv1)), t]
print(json.dumps(dict(model="hv1", nll=round(float(-np.log(np.maximum(pt,1e-9)).mean()),4), nll_top=round(float(-np.log(np.maximum(pt[top],1e-9)).mean()),4), p_top=round(float(pt[top].mean()),4))))
