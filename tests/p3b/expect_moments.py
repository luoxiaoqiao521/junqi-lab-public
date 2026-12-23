"""Moments for the page where the user checks the player's expectations: unseen human games, enemy layout in the library. CPU. usage: moments.py PART PARTS OUT.pkl"""
import sys, pickle, time, numpy as np
sys.path[:0] = ['tools', 'tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']
import torch; torch.set_num_threads(6)
import expectation as E, human_moves as HM, clues
from guess_sampler import habits
from junqi import judge, CELLS, SEATS, transform_action
from junqi.agent import select_rows
from junqi.search import INVENTORY, _initial_assignment, _sample_layout, build_constraints, information_state, replay_world
part, parts, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
H, (L, use) = HM.games('eval'), E.library(HM.games('train')); known = {bytes(x.astype(np.uint8)) for x in L}; adj, _, camp = clues.geometry(); r = np.random.default_rng(50 + part)
net, prior, t0, done = HM.load(E.HUMAN, 'cpu'), np.tile(habits(L), (4, 1)) / np.maximum(np.asarray(INVENTORY, float), 1) + 1e-9, time.time(), []
R = ('takes it on', 'into a camp', 'moves away', 'another piece attacks', 'something else')
for gi in r.permutation(len(H))[part::parts]:
    h = H[gi]; g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=1); b = judge.snapshot(g)['board'].copy(); uid, fought, C = np.arange(CELLS), set(), []
    for t, a in enumerate(h['actions'][:-1]):
        m, a = int(g.turn), int(a); q = (m + 1) % SEATS
        if a < CELLS * CELLS:
            x = int(transform_action(a, m)); s, d = x // CELLS, x % CELLS; hit = b[d, 0] >= 0; u = int(uid[s])
            if 44 <= t <= 150 and not hit and not camp[d] and u not in fought and bytes(np.asarray(h['layouts'][q], np.uint8)) in known:
                for z in adj[d]:
                    if b[z, 0] == q and not camp[z] and int(uid[z]) not in fought and z not in adj[s]: C.append((t, d, int(z), information_state(g, 256)))
            v = int(uid[d]); g.step(a, canonical=True); n = judge.snapshot(g)['board'].copy()
            if hit: fought |= {u, v}
            if n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]: uid[d] = u
            b = n
        else: g.step(a, canonical=True); b = judge.snapshot(g)['board'].copy()
        if g.done: break
    r.shuffle(C); took = 0
    for t, d, z, st in C:
        c = build_constraints(st); q = (st.seat + 1) % SEATS; dom = [int(v) for v in c.domains]; j = int(c.piece_at[z]) - 25 * q; m = np.array(dom[25 * q:25 * q + 25])
        if not 0 <= j < 25: continue
        fit = np.flatnonzero((((1 << L) & m) != 0).all(1)); w0 = use[fit]; p0 = np.bincount(L[fit][:, j], w0, 12) / max(w0.sum(), 1)
        if not 4 <= len(fit) <= 90 or p0.max() > .8: continue
        W, K = [], []
        for i in fit:
            c.domains = [1 << int(L[i][k - 25 * q]) if 25 * q <= k < 25 * q + 25 else v for k, v in enumerate(dom)]; y = _sample_layout(_initial_assignment(c), r, prior)
            if y is not None and replay_world(st, y) is not None: W.append(np.asarray(y).reshape(4, 25)); K.append(i)
        if len(K) < 4: continue
        story, _ = E.stories(net, W, h, q, t); a = int(h['actions'][t + 1])
        B = judge.batch_from_games([judge.game_from_layouts(y, first=h['first'], allow_pass=True, direction=1) for y in W])
        for x in h['actions'][:t + 1]: B.step(np.full(len(W), int(x), np.int32), canonical=True)
        obs = B.observe(history_limit=256, canonical=True); ids, off = B.legal_actions(canonical=True); o, i, f = select_rows(obs, ids, off, np.arange(len(W))); pad, lg, _ = net.predict(o, i, f); lg = np.asarray(lg, float); P = np.exp(lg - lg.max(1, keepdims=True)); P /= P.sum(1, keepdims=True)
        def kind(x):
            if x < 0 or x >= CELLS * CELLS: return 4
            y = int(transform_action(int(x), q)); s, e = y // CELLS, y % CELLS
            return 0 if s == z and e == d else 3 if e == d else 1 if s == z and camp[e] else 2 if s == z else 4
        cls = np.array([[kind(x) for x in row] for row in pad]); PC = np.stack([(P * (cls == k)).sum(1) for k in range(5)], 1); hit = np.where(pad == a, P, 0).sum(1)
        done.append(dict(game=int(gi), t=t, viewer=int(st.seat), seat=q, slot=j, cell=int(z), our=int(d), kinds=L[K][:, j], use=use[K], story=story, reply=PC, played=hit, answer=kind(a), truth=int(h['layouts'][q][j]), true_in=bool((L[K] == np.asarray(h['layouts'][q])).all(1).any())))
        took += 1; print(len(done), 'moments', round(time.time() - t0), 's', flush=True); pickle.dump(done, open(out, 'wb'))
        if took == 1: break
    if len(done) >= 20 or time.time() - t0 > 1500: break
