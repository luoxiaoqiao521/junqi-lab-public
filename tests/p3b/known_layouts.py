"""Every seat plays a layout of the library. How well can it be deduced: exact elimination against today's matching tool? CPU, network games of net-games.pkl, own information only."""
import sys, pickle, numpy as np
sys.path[:0] = ['tools', 'tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']
from multiprocessing import Pool
import guess_sampler as Q
L = Q.pool('human-train.json'); SLOT = Q.habits(L); GATE = dict(np.load(Q.GATE)); IDX = {bytes(x.astype(np.uint8)): i for i, x in enumerate(L)}
def one(a):
    i, h = a
    from junqi import judge
    from junqi.search import build_constraints, information_state
    r = np.random.default_rng(i); g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=1); out = []
    want = set(r.integers(8, len(h['actions']), size=6).tolist())
    for ply, act in enumerate(h['actions']):
        if ply in want and not g.done:
            s = information_state(g, 256); c = build_constraints(s); dom = np.array(c.domains, np.int64); alive = {int(x) for x in np.asarray(c.piece_at) if x >= 0}
            for seat in ((s.seat + 1) % 4, (s.seat + 3) % 4):
                p = [j for j in range(25 * seat, 25 * seat + 25) if j in alive and dom[j] & (dom[j] - 1)]
                if not p: continue
                m = dom[25 * seat:25 * seat + 25]; t = np.asarray(h['layouts'][seat], np.int64); k = np.array(p) % 25
                bad = (((1 << L) & m) == 0).sum(1); fit = np.flatnonzero(bad == 0); f, q = Q.features(L, SLOT, m, ply); gate = 1 / (1 + np.exp(-np.r_[(f - GATE['mean']) / GATE['std'], 1] @ GATE['b']))
                true_in = bad[IDX[bytes(t.astype(np.uint8))]] == 0
                out.append((i, ply, len(fit), true_in, (L[fit][:, k] == t[k]).mean() if len(fit) else 0, (q[:, None] * (L[:, k] == t[k])).sum(0).mean(), gate, len(p), len(fit) - 1, min((L[fit][:, k] == t[k]).all(1).sum(), 9)))
        g.step(int(act))
    return out
if __name__ == '__main__':
    G = pickle.load(open('build/review-1223/net-games.pkl', 'rb'))[:500]
    with Pool(12) as p: R = np.array([x for y in p.imap(one, list(enumerate(G)), chunksize=4) for x in y], float)
    print(len(R), 'opponent seats looked at; true layout never excluded:', f'{R[:, 3].mean():.1%}')
    for lo, hi in ((0, 40), (40, 60), (60, 90), (90, 130), (130, 200), (200, 999)):
        q = R[(R[:, 1] >= lo) & (R[:, 1] < hi)]; w = q[:, 7]; av = lambda x: (x * w).sum() / w.sum()
        print(f'moves {lo}-{hi} (n {len(q)}): layouts that still fit, median {np.median(q[:, 2]):.0f}, exactly one {np.mean(q[:, 2] == 1):.0%} | hidden living pieces right: exact elimination {av(q[:, 4]):.0%}, tool before its doubt {av(q[:, 5]):.0%} | tool believes "he is in the library" {q[:, 6].mean():.0%} -> gets at most {av(q[:, 5] * q[:, 6]):.0%} from matching')

    print('STRANGERS: the same games with the true layout taken out of the library')
    for lo, hi in ((0, 40), (40, 60), (60, 90), (90, 130), (130, 200), (200, 999)):
        q = R[(R[:, 1] >= lo) & (R[:, 1] < hi)]; print(f'moves {lo}-{hi}: layouts that wrongly still fit, median {np.median(q[:, 8]):.0f}, none left = proven stranger {np.mean(q[:, 8] == 0):.0%}, one to three left {np.mean((q[:, 8] > 0) & (q[:, 8] <= 3)):.0%}')
    q = R; print('share of the library that still fits by stage:', ' | '.join(f'{lo}-{hi}: {np.median(q[(q[:, 1] >= lo) & (q[:, 1] < hi)][:, 2]) / len(L):.2%}' for lo, hi in ((0, 40), (40, 60), (60, 90), (90, 130), (130, 200))))
    for lo, hi in ((90, 130), (130, 200), (200, 999)):
        z = q[(q[:, 1] >= lo) & (q[:, 1] < hi)]; few = z[(z[:, 2] <= 3)]; print(f'moves {lo}-{hi}: when at most three known layouts still fit, hidden living pieces right {np.average(few[:, 4], weights=few[:, 7]):.0%} ({len(few)} of {len(z)} seats)')
