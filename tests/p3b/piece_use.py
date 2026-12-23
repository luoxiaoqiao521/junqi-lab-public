"""How people really use and protect their pieces: real human games (training part), true kinds, counts only, no player information. CPU."""
import sys, numpy as np
from collections import Counter
from multiprocessing import Pool
sys.path[:0] = ['tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']
G = ['engineer','small','small','small','middle','middle','big','big','big','mine','bomb','flag']   # small: platoon..battalion, middle: regiment, brigade, big: division..marshal
def one(h):
    import clues; from junqi import PASS_ACTION, judge
    adj, xy, camp = clues.geometry(); C = Counter()
    g = judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=h.get('direction', -1)); b = judge.snapshot(g)['board'].copy()
    uid, fought, wait, dug = np.arange(129), set(), {}, []
    for ply, a in enumerate(h['actions']):
        a, m = int(a), int(g.turn)
        s, d = (a // 129, a % 129) if a < PASS_ACTION else (-1, -1)
        for x, sc, xu, su in wait.pop(m, []):                                  # m answers the threats of this round
            if b[x, 0] != m or uid[x] != xu or b[sc, 0] < 0 or uid[sc] != su: continue
            r = 'takes it on' if s == x and d == sc else 'into a camp' if s == x and camp[d] else 'moves away' if s == x else 'another piece attacks' if d == sc else 'does nothing'
            C['answer', G[b[x, 1]], r] += 1
        if s < 0: g.step(a); b = judge.snapshot(g)['board'].copy(); continue
        hit, A, D = b[d, 0] >= 0, int(b[s, 1]), int(b[d, 1]); known = uid[d] in fought; u = int(uid[s])
        if hit and not known and D != 11:
            C['sent against an unknown piece, moves ' + ('0-59' if ply < 60 else '60-129' if ply < 130 else '130+'), G[A]] += 1
        if hit:
            if D == 10 and A != 10: C['hits a waiting bomb', G[A]] += 1
            if A == 10 and D != 10: C['bomb strikes', G[D]] += 1
            if A == 0: C['engineer attacks', {9: 'mine', 10: 'bomb', 11: 'flag'}.get(D, 'other piece')] += 1; C['engineer time', 'early' if ply < 80 else 'middle' if ply < 160 else 'late'] += 1
            if A == 0 and D == 9: dug.append((ply, m, u))
            if D == 11:
                C['flag taken by', G[A]] += 1
                last = [p for p, t, e in dug if t % 2 == m % 2 and e != u and ply - p <= 8]; same = [p for p, t, e in dug if t % 2 == m % 2 and ply - p <= 40]
                C['flag', 'all'] += 1; C['flag', 'a mine was cleared in the 10 rounds before'] += bool(same); C['flag', 'engineer right after another engineer cleared a mine (2 rounds)'] += bool(last) and A == 0
        g.step(a); n = judge.snapshot(g)['board'].copy()
        if hit: fought |= {u, int(uid[d])}
        if n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]: uid[d] = u
        b = n
        if not hit and not camp[d] and u not in fought:                         # an unproven piece walks up to unproven enemy pieces
            for x in adj[d]:
                if b[x, 0] >= 0 and b[x, 0] % 2 != m % 2 and not camp[x] and int(uid[x]) not in fought and x not in adj[s]:
                    wait.setdefault(int(b[x, 0]), []).append((x, d, int(uid[x]), u)); C['walks up', G[A]] += 1
    return C
if __name__ == '__main__':
    import human_games as H
    import pickle
    games = pickle.load(open(sys.argv[1], 'rb')) if sys.argv[1:] and sys.argv[1].endswith('.pkl') else H.load('train')[::int(sys.argv[1]) if sys.argv[1:] else 1]; T = Counter()
    with Pool(12) as p:
        for c in p.imap_unordered(one, games, chunksize=16): T.update(c)
    print(len(games), 'games')
    R = ['takes it on', 'into a camp', 'moves away', 'another piece attacks', 'does nothing']
    print('ANSWER of an unproven piece when an unproven enemy piece walks up to it')
    for k in ('engineer', 'small', 'middle', 'big', 'bomb', 'mine', 'flag'):
        n = [T['answer', k, r] for r in R]; print(f'  {k:9} n {sum(n):6} | ' + ' | '.join(f'{r} {x / max(sum(n), 1):.0%}' for r, x in zip(R, n)))
    for r in R:
        n = {k: T['answer', k, r] for k in ('engineer', 'small', 'middle', 'big', 'bomb', 'mine', 'flag')}; t = sum(n.values()); print(f'  "{r}" came from: ' + ', '.join(f'{k} {v / t:.0%}' for k, v in n.items()))
    for key in (*sorted({k[0] for k in T if k[0].startswith('sent')}), 'walks up', 'hits a waiting bomb', 'bomb strikes', 'engineer attacks', 'engineer time', 'flag taken by'):
        n = {k[1]: v for k, v in T.items() if k[0] == key}; t = sum(n.values()); print(f'{key} ({t}): ' + ', '.join(f'{k} {v / t:.0%}' for k, v in sorted(n.items(), key=lambda z: -z[1])))
    print('flags', {k[1]: v for k, v in T.items() if k[0] == 'flag'})
