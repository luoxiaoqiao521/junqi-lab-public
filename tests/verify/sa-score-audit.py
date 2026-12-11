"""Recompute SA from sealed continuation records and verify its published tables."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"sa"))
from report import RECEIPT, WORK, derive, render
from run import digest, settings
from score_audit import TERMS, bh, collinearity, contrasts, fit, np
from uncertainty import envelope


def controls():
    cfg = settings() | {"bootstrap_repeats": 99}
    rng = np.random.default_rng(4)
    x = np.zeros((96,len(TERMS)))
    x[:,:2] = rng.normal(size=(96,2))
    final = x[:,:2].sum(axis=1)
    y = x[:,0]*1.1 + x[:,1]*2.5
    layouts = np.repeat(np.arange(12),8)
    groups = [[0],[1]]
    first = fit((x,final,y,layouts),groups,cfg)
    scaled = fit((x,final,100*y,layouts),groups,cfg)
    assert abs(scaled["lambda_pp"] - 100*first["lambda_pp"]) < 1e-9
    for name in TERMS[:2]:
        assert abs(first["terms"][name]["rho"]-scaled["terms"][name]["rho"]) < 1e-9
        assert np.allclose(first["terms"][name]["interval"],scaled["terms"][name]["interval"])
    x[:,2] = x[:,1]*2
    assert collinearity(x,cfg)["groups"] == [[0],[1,2]]
    terms = {"a": {"p": .01}, "b": {"p": .03}, "c": {"p": .9}}
    bh(terms)
    assert np.allclose([terms[name]["q"] for name in terms],[.03,.045,.9])
    games = []
    for i in range(24):
        baseline = dict(terms=[0.]*9,static=0.,v3=[2,1,4],in_shortlist=True,contact=False)
        candidate = dict(baseline, terms=[1. if i % 2 else 2.]+[0.]*8,
                         static=1. if i % 2 else 2.,v3=[4 if i == 0 else 1,1,4])
        games.append(dict(family=str(i),roots=[dict(actor=0,candidates=[baseline,candidate])]))
    nominal = fit(contrasts(games,"v3"),[[0]],cfg)["terms"]["position"]["interval"]
    bounds = envelope(games,"v3",[[0]],cfg)
    lo, hi = bounds["intervals"]["position"]
    assert bounds["unknown_pairs"] == 1 and lo < nominal[0] <= nominal[1] < hi


def main():
    try:
        controls()
        result = derive()
        tables = WORK/"tables.json"
        assert json.loads(tables.read_bytes()) == json.loads(json.dumps(result,allow_nan=False))
        assert RECEIPT.read_text(encoding="utf8") == render(result)
        print(json.dumps(dict(passed=True,gates=result["gates"] | dict(controls=True,tables=True,receipt=True),
                              confirmed=result["confirmed"],family_counts={k:v["layouts"] for k,v in result["coverage"].items()},
                              seconds=result["locks"],parity=result["parity"],tables_sha256=digest(tables))))
        return 0
    except (AssertionError, KeyError, OSError, ValueError, StopIteration, np.linalg.LinAlgError) as error:
        print(json.dumps(dict(passed=False,gates={},error=str(error) or type(error).__name__)))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
