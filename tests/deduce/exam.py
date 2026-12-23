"""Fast exam with core.py. usage: exam.py cuda|cpu OUT.jsonl DEALS SEED OPP,OPP NAME=SPEC ...   SPEC: network or path, +lib = with library input. Formations: all 12,612; SEED h123 = the 686 formations never used in training"""
import json, os, sys, time
import numpy as np
from core import HELD, Env, ask, player
from rounds import deal
def fight(cand, opps, D, seed, dl):
    key = [(j, s, t) for j in range(len(opps)) for s in range(seed, seed + D) for t in (0, 1)]; e = Env([dl(s) for _, s, _ in key], [s % 4 for _, s, _ in key]); who = np.array([[0 if q % 2 == t else j + 1 for q in range(4)] for j, s, t in key]); res, i = np.zeros(len(key)), np.arange(len(key)); T = np.array([t for *_, t in key]); nets = [cand, *opps]
    while True:
        over, win = e.state(); res[i[over]] = np.where(win[over] < 0, .5, win[over] == T[i[over]])
        if over.all(): break
        if over.mean() > .15: k = np.flatnonzero(~over); e, i = e.fork(k), i[k]
        on = e.see(); pad, pr, _ = ask(nets, who[i], e, on); e.play(on, pad[on, pr[on].argmax(1)])
    return res.reshape(len(opps), D, 2).mean(2)
if __name__ == "__main__":
    dev, out, D, sd, opps = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5].split(","); held = sd[0] == "h"; seed = int(sd.lstrip("h")); dl = (lambda s: HELD[np.random.default_rng([s, 12]).choice(len(HELD), 4, replace=False)]) if held else deal
    have = {(x["name"], x["opp"], x["seed"], x["deals"]) for x in map(json.loads, open(out))} if os.path.exists(out) else set(); O = {}
    for c in sys.argv[6:]:
        name, spec = c.split("=") if "=" in c else (c, c); need = [o for o in opps if (name, o, sd, D) not in have]; t0 = time.time()
        if not need: continue
        for o in need: O.setdefault(o, player(o, dev))
        r = fight(player(spec, dev), [O[o] for o in need], D, seed, dl)
        with open(out, "a") as f: [f.write(json.dumps(dict(name=name, opp=o, seed=sd, deals=D, score=float(p.mean()), pairs=p.tolist())) + "\n") for o, p in zip(need, r)]
        print(name, {o: round(float(p.mean()), 3) for o, p in zip(need, r)}, "mean", round(float(r.mean()), 4), round(time.time() - t0), "s", flush=True)
