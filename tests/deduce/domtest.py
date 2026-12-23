import time, numpy as np, sys
import core
from core import *
from junqi.search import information_state, build_constraints
r = np.random.default_rng(int(sys.argv[1])); L = np.stack([LIB[r.choice(len(LIB), 4, replace=False)] for _ in range(24)]); e = Env(L, np.arange(24) % 4); g = [judge.game_from_layouts(x, first=i % 4, direction=1, allow_pass=True) for i, x in enumerate(L)]; net = Lib("n1223", "cpu"); W = (1 << LIB.astype(int)).astype(np.uint16); rec = {}; lost = 0; more = 0; t0 = time.time()
for t in range(260):
    if time.time() - t0 > 85: break
    on = e.see()
    if len(on) < 8: break
    i, f = e.legal; pad, lg, _ = net.look(e, on); a = pad[np.arange(len(on)), np.where(pad >= 0, lg, -9e9).argmax(1)]
    if t % 20 == 19:
        for k in on:
            q = int(e.seat[k]); c = np.array([int(d) for d in build_constraints(information_state(g[k], 256)).domains]).reshape(4, 25); m = e.dom[k, q].reshape(4, 25)
            for o in range(4):
                if o == q: continue
                T = 1 << L[k, o].astype(int); assert e.dom[k, q, 25 * o:25 * o + 25].any(); lost += int(((m[o] & T) == 0).sum()); base = (1 << np.arange(12)).sum(); fm, fc = [((W & d.astype(np.uint16)) != 0).all(1).sum() for d in (m[o], c[o])]; rec.setdefault(t // 40 * 40, []).append((fm, fc))
    for k, x in zip(on, a): x = int(x); q = int(e.seat[k]); g[k].step(int(INV[q][x // CELLS] * CELLS + INV[q][x % CELLS]) if x < NC else x)
    e.play(on, a)
print("true kinds struck out:", lost); [print("move", k, "formations left (median): mine", int(np.median([x[0] for x in v])), "engine", int(np.median([x[1] for x in v])), "| exactly one left: mine", round(np.mean([x[0] == 1 for x in v]), 2), "engine", round(np.mean([x[1] == 1 for x in v]), 2)) for k, v in sorted(rec.items())]
