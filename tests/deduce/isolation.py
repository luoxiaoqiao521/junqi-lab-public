"""Two games with the same public record but other hidden pieces must give the library player exactly the same knowledge and the same answer."""
import numpy as np
from core import *
from junqi.search import information_state, sample_worlds
r = np.random.default_rng(4); m = Lib("n1223", "cpu"); same = moved = mate = 0
for s in range(5):
    L = LIB[r.choice(len(LIB), 4, replace=False)]; g = judge.game_from_layouts(L, first=s % 4, direction=1, allow_pass=True); e = Env(L[None], [s % 4]); acts = []
    for t in range(121):
        on = e.see()
        if not len(on): break
        q = int(e.seat[0]); pad, lg, v = m.look(e, on)
        if t % 24 == 23:
            for z in sample_worlds(information_state(g, 256), 2, r).games:
                L2 = np.asarray(judge.record(z)["layouts"]).reshape(4, 25); assert (L2[q] == L[q]).all(); e2 = Env(L2[None], [s % 4])
                for a in acts: e2.see(); (int(e2.seat[0]) == q) and m.look(e2, np.array([0])); e2.play(np.array([0]), np.array([a]))
                e2.see(); p2, l2, v2 = m.look(e2, np.array([0])); assert int(e2.seat[0]) == q and np.array_equal(e2.dom[0, q], e.dom[0, q]) and np.array_equal(p2, pad) and np.allclose(l2, lg, atol=1e-4) and np.allclose(v2, v, atol=1e-4); same += 1; d = L2 != L; moved += d.sum(); mate += d[(q + 2) % 4].sum()
        a = int(pad[0, lg[0].argmax()]); acts.append(a); g.step(int(INV[q][a // CELLS] * CELLS + INV[q][a % CELLS]) if a < NC else a); e.play(on, np.array([a]))
print("isolation ok:", same, "comparisons,", int(moved), "hidden pieces exchanged,", int(mate), "of them the partner's")
