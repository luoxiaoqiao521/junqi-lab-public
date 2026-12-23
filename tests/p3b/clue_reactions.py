"""How does the owner answer when a piece that could be a bomb walks up to one of its unproven pieces? And does the network read it?"""
import sys, numpy as np
from multiprocessing import Pool
sys.path.insert(0, 'tests/p3b'); import clues
N = ['left', 'camp', 'ignored', 'hit', 'blocked']
def one(a):
    gi, h, want = a
    from junqi import PASS_ACTION, judge
    adj, xy, camp = clues.geometry()
    g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=-1); b = judge.snapshot(g)['board'].copy()
    uid = np.arange(129); fought, moved, C, wait, rows = set(), set(), np.zeros((129, 5), int), {}, []
    for ply, a in enumerate(h['actions']):
        a, m = int(a), int(g.turn)
        if ply in want and not g.done:
            rows += [(gi, ply, c, int(uid[c]) in fought, int(uid[c]) in moved, *C[uid[c]]) for c in np.flatnonzero(b[:, 0] >= 0)]
        if a >= PASS_ACTION: g.step(a); b = judge.snapshot(g)['board'].copy(); continue
        s, d = a // 129, a % 129; u, w = int(uid[s]), int(uid[d]); hit = b[d, 0] >= 0
        for x, sc in [z for z in wait.pop(m, []) if uid[z[0]] == z[2] and b[z[0], 0] == m] if False else []: pass
        for x, sc, xu in wait.pop(m, []):                       # m answers the threats of this round
            if b[x, 0] != m or int(uid[x]) != xu or b[sc, 0] < 0: continue
            C[xu, 3 if s == x and d == sc else 1 if s == x and camp[d] else 0 if s == x and not hit else 4 if d == sc else 2] += 1
        g.step(a); n = judge.snapshot(g)['board'].copy(); moved.add(u)
        if hit: fought |= {u, w}
        if n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]: uid[d] = u
        b = n
        if not hit and not camp[d] and u not in fought and (u % 30) // 5 >= 1:   # could still be a bomb
            for x in adj[d]:
                if b[x, 0] >= 0 and b[x, 0] % 2 != m % 2 and not camp[x] and int(uid[x]) not in fought and x not in adj[s]:
                    wait.setdefault(int(b[x, 0]), []).append((x, d, int(uid[x])))
    return rows
if __name__ == '__main__':
    G = np.array([0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 5, 6]); T = []
    for kind in ('train', 'eval'):
        H, want = clues.sample(kind)
        with Pool(8) as p: R = np.array([r for q in p.imap(one, [(i, h, w) for i, (h, w) in enumerate(zip(H, want))], chunksize=8) for r in q])
        n = np.load(clues.OUT / f'clues-net-{kind}.npz'); key = lambda g, p, c: g.astype(np.int64) * 10**6 + p.astype(np.int64) * 200 + c
        kr = key(R[:, 0], R[:, 1], R[:, 2]); o = np.argsort(kr); j = o[np.searchsorted(kr[o], key(n['g'], n['ply'], n['cell']))]
        pr = np.exp(n['logp']); pr /= pr.sum(1, keepdims=True)
        T.append((R[j], n['k'], pr, n['g'] + (10**5 if kind == 'eval' else 0), n['ply'], (n['z'] // 5)))
    R, k, P, g, ply, row = (np.concatenate(x) for x in zip(*T)); fo, mo, C = R[:, 3] > 0, R[:, 4] > 0, R[:, 5:]
    role = lambda r: G[k] == r; pred = lambda r: P[:, G == r].sum(1); cell = (row * 2 + mo) * 4 + np.digitize(ply, (40, 90, 150)); base = {r: np.bincount(cell[~fo], role(r)[~fo], 48) / np.maximum(np.bincount(cell[~fo], minlength=48), 1) for r in (0, 3, 5)}
    ug, gi = np.unique(g, return_inverse=True); B = np.random.default_rng(0).integers(len(ug), size=(400, len(ug)))
    print('open pieces that never fought', int((~fo).sum()))
    for i, nm in enumerate(('走开', '躲进营', '不理', '反打它', '别的子来挡（打它）')):
        u = ~fo & (C[:, i] >= 1)
        if u.sum() < 100: continue
        txt = []
        for r, rn in ((3, '师以上'), (0, '工兵'), (5, '炸弹')):
            d = (role(r) - pred(r)) * u; s, c = np.bincount(gi, d), np.bincount(gi, u); se = (s[B].sum(1) / np.maximum(c[B].sum(1), 1)).std()
            txt.append(f'{rn} 实际 {100*role(r)[u].mean():.0f}% 同类 {100*base[r][cell[u]].mean():.0f}% AI估 {100*pred(r)[u].mean():.0f}% 差 {100*d.sum()/u.sum():+.1f}±{100*se:.1f}')
        print(f'{nm} n {int(u.sum())} | ' + ' | '.join(txt))
