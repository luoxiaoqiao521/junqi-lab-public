"""Page for the user: at eight real moments, what the player expected, what the opponent did, how the guess changed. The user states his own expectation first. Local file, no player information."""
import sys, json, pickle, glob, numpy as np
sys.path[:0] = ['tools', 'tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']
import human_moves as HM
from junqi import judge, CELLS, transform_action
from tactics import result
import junqi_four_dark as jf
BETA, H = 0.7, HM.games('eval')
M = [m for f in sorted(glob.glob('build/review-1223/moments-?.pkl')) for m in pickle.load(open(f, 'rb'))]
rot = np.array([[int(transform_action(c * CELLS + (c + 1) % CELLS, s)) // CELLS for c in range(CELLS)] for s in range(4)]); inv = np.argsort(rot, 1)
def think(m):
    w = np.log(m['use']) + BETA * m['story']; w = np.exp(w - w.max()); w /= w.sum(); v = w * np.maximum(m['played'], 1e-6) ** BETA; v /= v.sum()
    p, q = (np.bincount(m['kinds'], x, 12) for x in (w, v)); reply = {int(k): (w[m['kinds'] == k][:, None] * m['reply'][m['kinds'] == k]).sum(0) / max(w[m['kinds'] == k].sum(), 1e-12) for k in np.flatnonzero(p > .02)}
    return p, q, reply, (w[:, None] * m['reply']).sum(0)
def puzzle(m):
    h, V = H[m['game']], m['viewer']; g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=1); B = judge.snapshot(g)['board'].copy(); uid, K0, S0, F, now, focus = np.arange(CELLS), B[:, 1].copy(), B[:, 0].copy(), [], None, None
    for k, a in enumerate(h['actions'][:m['t'] + 2]):
        if k == m['t'] + 1:
            ob = judge.observe_for(g, V, history_limit=1, canonical=False); sup = np.asarray(ob['piece_support']).astype(int); focus = int(inv[V][uid[m['cell']]])
            now = {int(inv[V][uid[c]]): dict(c=int(inv[V][c]), sup=[x for x in range(12) if sup[c] >> x & 1]) for c in range(CELLS) if B[c, 0] >= 0 and B[c, 0] != V}
        a, t = int(a), int(g.turn)
        if a >= CELLS * CELLS: g.step(a, canonical=True); F.append(dict(a=(t - V) % 4, p=1)); B = judge.snapshot(g)['board'].copy(); continue
        y = int(transform_action(a, t)); s, d = y // CELLS, y % CELLS; u, w = int(uid[s]), int(uid[d]); hit = B[d, 0] >= 0; ra, rd = result(K0[u], K0[w]) if hit else (1, 0)
        g.step(a, canonical=True); n = judge.snapshot(g)['board'].copy()
        if ra: uid[d] = u
        F.append(dict(a=(t - V) % 4, s=int(inv[V][s]), d=int(inv[V][d]), u=int(inv[V][u]), **(dict(w=int(inv[V][w]), r=[int(ra), int(rd)]) if hit else {})))
        gone = [int(inv[V][uid[c]]) for c in range(CELLS) if B[c, 0] >= 0 and n[c, 0] < 0 and c not in (s, d)]
        if gone: F[-1]['x'] = gone
        B = n
    p, q, reply, mean = think(m)
    return dict(ply=m['t'] + 1, pieces=[dict(i=int(inv[V][c]), o=int((S0[c] - V) % 4), **(dict(k=int(K0[c])) if S0[c] == V else {})) for c in range(CELLS) if S0[c] >= 0], frames=F, now=now, ask=[focus], left=len(m['use']),
                before=np.round(p, 3).tolist(), after=np.round(q, 3).tolist(), reply={k: np.round(v, 3).tolist() for k, v in reply.items()}, mean=np.round(mean, 3).tolist(), move={int(k): float(round((lambda w: (w * m['played'])[m['kinds'] == k].sum() / max(w[m['kinds'] == k].sum(), 1e-12))(np.exp(np.log(m['use']) + BETA * (m['story'] - m['story'].max()))), 4)) for k in reply}, answer=m['answer'], truth=m['truth'])
for m in M: p, q, *_ = think(m); m['shift'] = float(q[m['truth']] - p[m['truth']]); m['big'] = float(np.abs(q - p).sum() / 2)
S = sorted([m for m in M if think(m)[0][m['truth']] < .9], key=lambda m: -m['shift']); pick = S[:4] + S[-4:]; np.random.default_rng(4).shuffle(pick)      # the four best and the four worst corrections
print('change of the chance of the truth in all moments', [round(m['shift'], 2) for m in S])
bd = jf.board(); D = dict(xy=np.asarray(bd['coordinates']).tolist(), road=np.asarray(bd['road_edges']).tolist(), rail=np.asarray(bd['rail_edges']).tolist(), terrain=[int(x) for x in bd['terrain']], puzzles=[puzzle(m) for m in pick])
old = json.load(open('build/quiz/data.json')); D.update({k: old[k] for k in ('camp', 'hq') if k in old})
from junqi import Terrain
D.update(camp=int(Terrain.CAMP), hq=int(Terrain.HEADQUARTERS))
open('build/expect-page/index.html', 'w', encoding='utf-8').write(open('build/expect-page/page.html', encoding='utf-8').read().replace('__DATA__', json.dumps(D)))
print(len(M), 'moments, chosen', len(pick), '| the guess moved towards the truth in', sum(m['shift'] > 0 for m in pick), 'of them; of all', sum(m['shift'] > 0 for m in M), '| mean chance of the truth', round(np.mean([think(m)[0][m['truth']] for m in M]), 3), '->', round(np.mean([think(m)[1][m['truth']] for m in M]), 3))
