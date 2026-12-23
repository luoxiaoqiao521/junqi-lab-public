"""Fast rounds (user, 2026-12-23): each deal draws four different formations of the 12,612 in the library, one per seat. Team n1223 + n1223, each seat seeing only its own pieces,
against another pair of networks. One network look per move. Every deal twice: same formations on the same seats, the teams change sides.
usage: rounds.py cuda|cpu OUT.json DEALS SEED ENEMY1 ENEMY2 | rounds.py views      ENEMY: gen18118 gen11916 hv16 djh1 n1223"""
import json, pickle, sys, time
import numpy as np
import common
from junqi import judge, transform_action
from junqi.agent import CheckpointPolicy, select_rows
P = "D:/junqi-lab/"
NETS = dict(n1223=P + "data/derived/n1223/move.pt", hv16=P + "data/derived/hv16/dj-soup-cool.pt", gen18118=common.NET, gen11916=P + "build/quarantine/deepjunqi/weights-dl/junqi-policy-gen11916-obs256.pt", djh1=P + "build/djtrain/djh1/checkpoint_0014.pt")
F = P + "data/derived/layouts-dj/"
LIB = np.unique(np.concatenate([np.array(json.load(open(F + n + ".json", encoding="utf-8"))["layouts"], np.uint8) for n in ("human-train", "human-eval", "library")]), axis=0); assert len(LIB) == 12612, len(LIB)
deal = lambda s: LIB[np.random.default_rng([s, 11]).choice(len(LIB), 4, replace=False)]

def views():
    """What a seat's network is given must not change when the partner's and the enemies' hidden pieces are exchanged for others that fit the record."""
    from junqi.search import information_state, sample_worlds
    r, same, moved, mate = np.random.default_rng(2), 0, 0, 0
    for s in range(6):
        g = judge.game_from_layouts(deal(s), first=s % 4, direction=1, allow_pass=True)
        for t in range(61):
            i = information_state(g, 256)
            if t % 15 == 0:
                for z in sample_worlds(i, 2, r).games:
                    a, b = [np.asarray(judge.record(x)["layouts"]).reshape(4, 25) for x in (g, z)]; q = int(g.turn); moved += int((a != b).sum()); mate += int((a[(q + 2) % 4] != b[(q + 2) % 4]).sum())
                    x, y = [judge.batch_from_games([w]) for w in (g, z)]; ox, oy = [w.observe(history_limit=256, canonical=True) for w in (x, y)]
                    assert all(np.array_equal(ox[k], oy[k]) for k in ox) and all(np.array_equal(u, v) for u, v in zip(x.legal_actions(canonical=True), y.legal_actions(canonical=True))); same += 1
            g.step(int(i.step_actions[r.integers(len(i.step_actions))]), canonical=True)
            if g.done: break
    print("views ok:", same, "times identical input with", moved, "hidden pieces exchanged,", mate, "of them the partner's")

def main():
    dev, out, D, seed, e = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5:7]; t0 = time.time()
    net = {k: CheckpointPolicy(NETS[k], dev, True, temperature=0.0, precision="bf16" if dev == "cuda" else "fp32") for k in {"n1223", *e}}
    g, key, who = [], [], []
    for s in range(seed, seed + D):
        for t in (0, 1):
            w = ["n1223"] * 4; k = s // 4 % 2; w[1 - t], w[3 - t] = e[k], e[1 - k]
            g.append(judge.game_from_layouts(deal(s), first=s % 4, direction=1, allow_pass=True)); key.append((s, t)); who.append(w)
    res, live, b, n = {}, list(range(len(g))), judge.batch_from_games(g), 0
    while live:
        on = [k for k, i in enumerate(live) if not g[i].done]; step = np.full(len(live), -1, np.int32)
        if on:
            obs = b.observe(history_limit=256, canonical=True); ids, off = b.legal_actions(canonical=True); turn = np.array([who[live[k]][int(g[live[k]].turn)] for k in on]); on = np.array(on)
            for name, p in net.items():
                rows = on[turn == name]
                for lo in range(0, len(rows), 1024):
                    q = rows[lo:lo + 1024]; o, i, f = select_rows(obs, ids, off, q); pad, lg, _ = p.predict(o, i, f)
                    for k, a in zip(q, pad[np.arange(len(q)), np.where(pad >= 0, np.asarray(lg, float), -np.inf).argmax(1)]):
                        z = g[live[k]]; a = int(a); a = int(transform_action(a, int(z.turn))) if a < 129 * 129 else a; step[k] = a; z.step(a)
            b.step(step); n += 1
        if len(on) < .7 * len(live) or all(g[i].done for i in live):
            for i in live:
                if g[i].done and i not in res: w = int(g[i].winner); res[i] = .5 if w < 0 else float(w % 2 == key[i][1])
            live = [i for i in live if not g[i].done]
            if live: b = judge.batch_from_games([g[i] for i in live])
    v = np.array([res[i] for i in range(len(g))]); p = v.reshape(-1, 2).mean(1)
    pickle.dump([dict(seed=key[i][0], team=key[i][1], first=key[i][0] % 4, score=res[i], nets=who[i], layouts=np.asarray(judge.record(g[i])["layouts"], np.uint8), actions=np.asarray(judge.record(g[i])["actions"], np.int32)) for i in range(len(g))], open(out.replace(".json", ".pkl"), "wb"))
    o = dict(team="n1223+n1223", enemy="+".join(e), deals=D, games=len(v), wins=int((v == 1).sum()), draws=int((v == .5).sum()), losses=int((v == 0).sum()), score=round(float(p.mean()), 4), se=round(float(p.std(ddof=1) / D ** .5), 4), seed=seed, seconds=round(time.time() - t0))
    json.dump(dict(o, pairs=p.tolist()), open(out, "w")); print(json.dumps(o), flush=True)

if __name__ == "__main__": views() if sys.argv[1] == "views" else main()
