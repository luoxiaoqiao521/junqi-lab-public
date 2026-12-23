"""Fast exam with core.py. usage: exam.py cuda|cpu OUT.jsonl DEALS SEED OPP,OPP NAME=SPEC ...   SPEC: network or path, +lib = with library input. Formations: all 12,612; SEED h123 = all seats, m123 = only the enemies, play the 686 formations outside the bank (use BANK=train)"""
import json, os, sys, time
import numpy as np
from core2 import HELD, TRAIN, Env, ask, player
from rounds import deal
def fight(cand, opps, D, seed, dl):
    key = [(j, s, t) for j in range(len(opps)) for s in range(seed, seed + D) for t in (0, 1)]; e = Env([dl(s, t) for _, s, t in key], [s % 4 for _, s, _ in key]); who = np.array([[0 if q % 2 == t else j + 1 for q in range(4)] for j, s, t in key]); res, i = np.zeros(len(key)), np.arange(len(key)); T = np.array([t for *_, t in key]); nets = [cand, *opps]
    while True:
        over, win = e.state(); res[i[over]] = np.where(win[over] < 0, .5, win[over] == T[i[over]])
        if over.all(): break
        if over.mean() > .15: k = np.flatnonzero(~over); e, i = e.fork(k), i[k]
        on = e.see(); pad, pr, _ = ask(nets, who[i], e, on); e.play(on, pad[on, pr[on].argmax(1)])
    return res.reshape(len(opps), D, 2).mean(2)
if __name__ == "__main__":
    dev, out, D, sd, opps = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5].split(","); kind = sd[0]; seed = int(sd.lstrip("hm")); pick = lambda P, s, k: P[np.random.default_rng([s, k]).choice(len(P), 4, replace=False)]
    def dl(s, t):
        if kind == "h": return pick(HELD, s, 12)
        if kind != "m": return deal(s)
        x = pick(TRAIN, s, 13); y = pick(HELD, s, 14); x[[1 - t, 3 - t]] = y[[1 - t, 3 - t]]; return x      # m: our pair plays the library, the enemies play formations it does not hold
    have = {(x["name"], x["opp"], x["seed"], x["deals"]) for x in map(json.loads, open(out))} if os.path.exists(out) else set(); O = {}
    for c in sys.argv[6:]:
        name, spec = c.split("=") if "=" in c else (c, c); need = [o for o in opps if (name, o, sd, D) not in have]; t0 = time.time()
        if not need: continue
        for o in need: O.setdefault(o, player(o, dev))
        r = fight(player(spec, dev), [O[o] for o in need], D, seed, dl)
        with open(out, "a") as f: [f.write(json.dumps(dict(name=name, opp=o, seed=sd, deals=D, score=float(p.mean()), pairs=p.tolist())) + "\n") for o, p in zip(need, r)]
        print(name, {o: round(float(p.mean()), 3) for o, p in zip(need, r)}, "mean", round(float(r.mean()), 4), round(time.time() - t0), "s", flush=True)
