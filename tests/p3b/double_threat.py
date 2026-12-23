"""Double fly (user 2026-12-23): two allied pieces both fly, or both get down, to an enemy flag; the enemy can deal with only one of them per turn. How often, and does it win?
A piece is "close" if it can take the flag now, or drop onto a square beside the flag now (empty, or held by a piece it beats) and take it with its next move.
And why do big pieces run into bombs: unseen, a big prize behind it, or a deadlock to break? Real human games (training part), true kinds, counts only. CPU.
usage: double_threat.py [EVERY_NTH_GAME]"""
import sys, numpy as np
from collections import Counter
from multiprocessing import Pool
sys.path[:0] = ['tests/p3b', 'D:/junqi-dj', 'D:/junqi-dj/src', 'D:/junqi-dj/build']


def beats(a, d):
    return d == 11 or (a == 0 if d == 9 else d != 10 and a != 10 and a > d)


def one(h):
    from junqi import PASS_ACTION, judge, position_moves
    import clues
    adj, _, _ = clues.geometry()
    near = [set(a) | {y for x in a for y in adj[x]} for a in adj]             # squares within two steps by road
    C, g = Counter(), judge.game_from_layouts(h['layouts'], first=h['first'], allow_pass=True, direction=h.get('direction', -1))
    b, before, open_, quiet = judge.snapshot(g)['board'].copy(), {}, [], 0
    for ply, a in enumerate(h['actions']):
        a, m = int(a), int(g.turn)
        if a < PASS_ACTION:
            s, d = a // 129, a % 129
            if b[d, 0] >= 0:
                A, D = int(b[s, 1]), int(b[d, 1])
                if D != 11 and A in (6, 7, 8):
                    flag = np.flatnonzero((b[:, 0] == b[d, 0]) & (b[:, 1] == 11)); prize, stuck = bool(flag.size and flag[0] in near[d]), quiet >= 12
                    C['big piece meets', 'bomb' if D == 10 else 'other', 'near the flag' if prize else 'after 3 quiet rounds' if stuck else 'neither'] += 1
                if D == 11:
                    v = int(b[d, 0]); k = before.get((m % 2, v), (0, 0)); C['flag taken, pieces that could take it', min(k[0], 2)] += 1
                quiet = 0
            else:
                quiet += 1
        g.step(a); b = judge.snapshot(g)['board'].copy()
        alive = {int(x) for x in b[b[:, 1] == 11, 0]}
        for e in [e for e in open_ if e['v'] not in alive or ply >= e['end']]:   # did the flag fall within two rounds?
            C[e['kind'], 'flag falls' if e['v'] not in alive else 'saved'] += 1; open_.remove(e)
        if g.done or a >= PASS_ACTION: continue
        own, t, now = b[:, 0].astype(np.int16), m % 2, {}
        moves = {q: position_moves(own, q) for q in (t, t + 2) if q in alive}
        for v in (1 - t, 3 - t):
            f = np.flatnonzero((b[:, 0] == v) & (b[:, 1] == 11))
            if not f.size: continue
            gate = [x for x in adj[f[0]] if own[x] < 0 or own[x] % 2 != t]
            who, flyers = [], 0
            for q, (plain, sapper) in moves.items():
                for c in np.flatnonzero(own == q):
                    k = int(b[c, 1])
                    if k in (9, 11): continue
                    reach = (sapper if k == 0 else plain)[c]
                    if reach[f[0]] or any(reach[x] and (own[x] < 0 or beats(k, int(b[x, 1]))) for x in gate): who.append(q); flyers += k == 0
            now[t, v] = (len(who), len(set(who)))
            old = before.get((t, v), (0, 0))
            if min(len(who), 2) > min(old[0], 2):                               # this move made the threat, or doubled it
                open_.append(dict(v=v, end=ply + 8, kind='one piece close to the flag' if len(who) == 1 else 'two pieces of one player' if len(set(who)) == 1 else 'two pieces, one of each ally'))
        before.update(now)
        for q in (1 - t,):                                                       # the other side's threats may have been removed by this move
            for v in (t, t + 2): before.pop((q, v), None) if v not in alive else None
    return C


if __name__ == '__main__':
    import human_games as H
    import pickle
    games = pickle.load(open(sys.argv[1], 'rb')) if sys.argv[1:] and sys.argv[1].endswith('.pkl') else H.load('train')[::int(sys.argv[1]) if sys.argv[1:] else 1]; T = Counter()
    with Pool(12) as p:
        for c in p.imap_unordered(one, games, chunksize=8): T.update(c)
    print(len(games), 'games')
    for k in ('one piece close to the flag', 'two pieces of one player', 'two pieces, one of each ally'):
        w, l = T[k, 'flag falls'], T[k, 'saved']; print(f'{k}: {w + l} times, the flag falls within two rounds {w / max(w + l, 1):.0%}')
    n = {k: T['flag taken, pieces that could take it', k] for k in (0, 1, 2)}; print('flags taken:', sum(n.values()), '| two or more pieces were close before the last answer', f'{n[2] / sum(n.values()):.0%}')
    for D in ('bomb', 'other'):
        n = {w: T['big piece meets', D, w] for w in ('near the flag', 'after 3 quiet rounds', 'neither')}; t = sum(n.values()); print(f'big piece attacks and meets a {D} ({t}):', ', '.join(f'{k} {v / t:.0%}' for k, v in n.items()))
    for w in ('near the flag', 'after 3 quiet rounds', 'neither'):
        x, y = T['big piece meets', 'bomb', w], T['big piece meets', 'other', w]; print(f'chance that a big piece runs into a bomb, {w}: {x / (x + y):.1%} of {x + y} attacks')
