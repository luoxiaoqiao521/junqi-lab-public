"""B5-0 layout chooser, fitted ONLY on split-0 j0 HV3 four-dark self-play (deals 9400-17905).

Candidate set: split-0 library layouts that pass R1-R4 (hard filters, user ruling 2026-12-16). R5 is reported only.
Three ranking rules are compared by the SAME repeated game-level half splits of j0 (rank on half A, realised
first-mover-adjusted seat score of the top 10% on half B, minus the half-B mean):
  layout   per-layout seat mean, empirical-Bayes shrunk (tau2 by method of moments on half A)
  feature  joint class regression of P6 (features x team contrasts), layout score = class betas
  combined feature score + EB-shrunk per-layout residual after the feature model
Pre-stated rule (written before any game): use the rule with the highest mean cross-fit gain; ties within 0.002
per seat go to `combined` (it nests the other two). Then refit that rule on ALL j0 games and keep the top 10%
(ceil) of the R1-R4 candidates. Output: build/b5/chosen.json (indices, scores, features) and chosen.txt (indices).
Referee-side offline table; no game is played and no split-1/2 data is read.
"""
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "an"))
from common import library, deals, features  # noqa: E402
from p6 import classes, design, fit  # noqa: E402

OUT = Path("D:/junqi-lab/build/b5")
RNG = np.random.default_rng(20261218)
REPS = 200
TOP = 0.10
SIGN = np.array([1, -1, 1, -1])
NAMES = None


def load():
    head, games = deals("j0")
    games = [g for g in games if g["result"] in (1, 2, 3)]
    idx = np.array([g["idx"] for g in games])
    first = np.array([g["first"] for g in games])
    res = np.array([g["result"] for g in games])
    y = np.where(res == 1, 1.0, np.where(res == 2, 0.0, 0.5))
    assert min(g["g"] for g in games) >= 9400 and max(g["g"] for g in games) <= 17905
    return head, idx, first, y


def model_parts(cl, idx, first):
    names = [k for k in cl if k not in ("R1_4", "big_front3")]
    lay, gX = [], []
    for k in names:
        cls, labels = cl[k]
        lay += [(cls == c).astype(float) for c in range(1, len(labels))]
        gX.append(design(cls, len(labels), idx, first)[:, 2:])
    X = np.column_stack([np.ones(len(idx)), (first % 2 == 0).astype(float) - .5] + gX)
    return names, np.column_stack(lay), X


def seat_values(resid, idx):
    return idx.ravel(), (resid[:, None] * SIGN).ravel()


def eb_means(L, v):
    """Per-layout mean of seat values, shrunk toward 0 with method-of-moments tau2."""
    s = np.bincount(L, v, minlength=1615)
    n = np.bincount(L, minlength=1615).astype(float)
    ok = n > 0
    m = np.zeros(1615)
    m[ok] = s[ok] / n[ok]
    sigma2 = v.var()
    tau2 = max(np.var(m[ok]) - np.mean(sigma2 / n[ok]), 1e-6)
    shrunk = np.where(ok, m * n * tau2 / (n * tau2 + sigma2), 0.)
    return shrunk, tau2, sigma2


def scores(rule, lay, X, idx, y):
    beta = fit(X, y)
    fm = X[:, 1]
    if rule == "layout":
        b = np.polyfit(fm, y - .5, 1)[0]
        sc, tau2, _ = eb_means(*seat_values((y - .5) - b * fm, idx))
        return sc, dict(tau2=tau2)
    feat = lay @ beta[2:]
    if rule == "feature":
        return feat, dict(beta=beta)
    resid = (y - .5) - X @ beta  # game-level residual after first mover and all feature contrasts
    u, tau2, sigma2 = eb_means(*seat_values(resid, idx))
    return feat + u, dict(beta=beta, tau2_resid=tau2, sigma2=sigma2)


def top_set(sc, cand):
    k = math.ceil(TOP * len(cand))
    order = cand[np.argsort(-sc[cand], kind="stable")]
    return np.sort(order[:k])


def realised(top, idx, first, y):
    b = np.polyfit((first % 2 == 0).astype(float) - .5, y - .5, 1)[0]
    L, v = seat_values((y - .5) - b * ((first % 2 == 0).astype(float) - .5), idx)
    return v[np.isin(L, top)].mean() - v.mean()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    head, idx, first, y = load()
    rows = library()
    f = features(rows, head)
    pool0 = np.array(head["pools"][0])
    assert np.isin(idx, pool0).all()
    cand = np.array([i for i in pool0 if f["R1_4"][i] and i in set(idx.ravel())])
    cl = classes(f)
    names, lay, X = model_parts(cl, idx, first)
    n = len(y)
    rules = ["layout", "feature", "combined"]
    gains = {r: [] for r in rules}
    for _ in range(REPS):
        half = RNG.random(n) < .5
        a, bb = np.flatnonzero(half), np.flatnonzero(~half)
        for r in rules:
            sc, _ = scores(r, lay, X[a], idx[a], y[a])
            gains[r].append(realised(top_set(sc, cand), idx[bb], first[bb], y[bb]))
    cross = {r: dict(per_seat=float(np.mean(g)), two_seat=2 * float(np.mean(g)),
                     two_seat_ci=[2 * float(np.quantile(g, .025)), 2 * float(np.quantile(g, .975))])
             for r, g in gains.items()}
    best = max(rules, key=lambda r: cross[r]["per_seat"])
    if cross["combined"]["per_seat"] >= cross[best]["per_seat"] - .002:
        best = "combined"
    sc, info = scores(best, lay, X, idx, y)
    top = top_set(sc, cand)
    keys = ["R1", "R2", "R3", "R4", "R5", "mines_by_flag", "marshal_row", "big_front2", "eng_front2",
            "flag_left", "bombs_front3"]
    def dist(sel):
        out = {}
        for k in keys:
            vals, cnt = np.unique(f[k][sel].astype(int), return_counts=True)
            out[k] = {str(int(a)): round(float(c) / len(sel), 4) for a, c in zip(vals, cnt)}
        return out
    text = "".join(f"{i}\n" for i in top)
    (OUT / "chosen.txt").write_text(text, newline="\n")
    res = dict(rule=best, crossfit=cross, reps=REPS, games=int(n), pool0=int(len(pool0)), candidates=int(len(cand)),
               chosen=int(len(top)), indices=[int(i) for i in top], scores=[float(sc[i]) for i in top],
               candidate_score_mean=float(sc[cand].mean()), chosen_score_mean=float(sc[top].mean()),
               fit={k: (v.tolist() if isinstance(v, np.ndarray) else float(v)) for k, v in info.items()},
               terms=names, chosen_txt_sha256=sha256(text.encode()).hexdigest(),
               features_chosen=dist(top), features_candidates=dist(cand), features_pool0=dist(pool0),
               features_pool1=dist(np.array(head["pools"][1])), features_pool2=dist(np.array(head["pools"][2])))
    (OUT / "chosen.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("rule", "crossfit", "candidates", "chosen", "chosen_txt_sha256")}, indent=1))
    print("chosen features", json.dumps(res["features_chosen"]))


if __name__ == "__main__":
    main()
