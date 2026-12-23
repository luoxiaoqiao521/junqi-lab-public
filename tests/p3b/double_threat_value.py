"""Does the network see a double fly? At the attackers' next turn: its expected result against the real one, and whether it follows up. One close piece against one of each ally."""
import sys, pickle, numpy as np
sys.path[:0] = ['tools', 'tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']
from multiprocessing import Pool
from double_threat import beats  # games: build/review-1223/net-games.pkl, made by build/review-1223/net_games.py
def events(a):
    i, h = a
    from junqi import PASS_ACTION, judge, position_moves
    import clues
    adj, _, _ = clues.geometry(); g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=h['direction']); old, wait, out = {}, [], []
    def close(b, t, v):
        f = np.flatnonzero((b[:, 0] == v) & (b[:, 1] == 11)); own = b[:, 0].astype(np.int16)
        if not f.size: return None
        F, who, follow = int(f[0]), [], {}
        for q in (t, t + 2):
            P = position_moves(own, q)
            for c in np.flatnonzero(own == q):
                k = int(b[c, 1])
                if k in (9, 11): continue
                r = P[1 if k == 0 else 0][c]; m = [F] if r[F] else [x for x in adj[F] if own[x] % 2 != t or own[x] < 0 if r[x] and (own[x] < 0 or beats(k, int(b[x, 1])))]
                if m: who.append(q); follow.setdefault(q, []).extend((int(c), int(x)) for x in m)
        return who, follow
    for ply, a in enumerate(h['actions']):
        a, m = int(a), int(g.turn); b = judge.snapshot(g)['board']
        for e in [e for e in wait if m % 2 == e['t']]:                      # the attackers' next turn after the enemy's answer
            wait.remove(e); c = close(b, e['t'], e['v'])
            if c is None: continue
            f = c[1].get(m, []); out.append((i, ply, e['kind'], int(m), f, (a // 129, a % 129) in f if a < PASS_ACTION else False, 0 if h['winner'] < 0 else 1 if h['winner'] == e['t'] else -1))
        g.step(a)
        if g.done or a >= PASS_ACTION: continue
        b = judge.snapshot(g)['board'].copy(); t = m % 2
        for v in (1 - t, 3 - t):
            c = close(b, t, v)
            if c is None: continue
            k = 0 if not c[0] else 1 if len(c[0]) == 1 else 2 if len(set(c[0])) == 1 else 3
            if min(k, 2) > min(old.get((t, v), 0), 2) and k in (1, 3): wait.append(dict(t=t, v=v, kind=k))
            old[t, v] = k
    return out
if __name__ == '__main__':
    G = pickle.load(open('build/review-1223/net-games.pkl', 'rb'))
    with Pool(12) as p: E = [e for x in p.imap(events, list(enumerate(G)), chunksize=8) for e in x]
    r = np.random.default_rng(0); E = [e for k in (1, 3) for e in (lambda z: [z[j] for j in r.permutation(len(z))[:1000]])([e for e in E if e[2] == k])]
    from junqi import judge, CELLS, transform_action
    from junqi.agent import CheckpointPolicy, pad_legal, select_rows
    net = CheckpointPolicy('data/derived/n1223/move.pt', 'cuda', True, temperature=0.0, precision='bf16'); V, F, S = [], [], []
    games = []
    for i, ply, *_ in E:
        h = G[i]; games.append(judge.replay(layouts=h['layouts'], first=h['first'], actions=h['actions'][:ply].tolist(), direction=1, allow_pass=True))
    for lo in range(0, len(E), 256):
        b = judge.batch_from_games(games[lo:lo + 256]); obs = b.observe(history_limit=256, canonical=True); ids, off = b.legal_actions(canonical=True); n = len(games[lo:lo + 256])
        o, i, f = select_rows(obs, ids, off, np.arange(n)); _, lg, v = net.predict(o, i, f); A = pad_legal(i, f); lg = np.asarray(lg, float); v = np.asarray(v, float)
        if abs(v.sum(1).mean() - 1) > .05: v = np.exp(v - v.max(1, keepdims=True)); v /= v.sum(1, keepdims=True)
        V += list(v[:, 2] - v[:, 0])
        for j in range(n):
            e = E[lo + j]; pr = np.exp(lg[j] - lg[j].max()); pr /= pr.sum()
            F.append(sum(p for p, x in zip(pr, A[j]) if 0 <= x < CELLS * CELLS and divmod(int(transform_action(int(x), e[3])), CELLS) in e[4]) if e[4] else np.nan)
    V, F = np.array(V), np.array(F); W = np.array([e[6] for e in E]); K = np.array([e[2] for e in E]); D = np.array([e[5] for e in E]); game = np.array([e[0] for e in E])
    se = lambda x, g: float(np.std([(x[g == u] - x.mean()).sum() for u in np.unique(g)]) * len(np.unique(g)) ** .5 / len(x))
    for k, name in ((1, 'one piece close'), (3, 'one piece of each ally')):
        q = K == k; c = q & ~np.isnan(F); d = W[q] - V[q]
        print(f'{name}: {q.sum()} moments | expected result {V[q].mean():+.3f}, real {W[q].mean():+.3f}, real minus expected {d.mean():+.3f} +- {se(d, game[q]):.3f} | follow-up possible {c.sum()}, played {D[c].mean():.0%}, network gives it {np.nanmean(F[c]):.0%}')
