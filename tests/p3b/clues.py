"""Which public clues tell what a hidden piece is, and which of them does the network not use yet? (human games)

usage: clues.py features            CPU: clue values for every open enemy or partner piece at sampled positions
       clues.py readout             GPU, 1-2 minutes: what the policy network already knows about the same pieces (cross-fitted)
       clues.py score               CPU: table of clues, and bits gained when the clues are added to the read-out
All clues use public information only: places, moves, fights and their results, who could have been attacked and was not. Training games fit,
held-out games score. Files: build/tactics/clues-*.npz
"""
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
import numpy as np  # noqa: E402

OUT = HERE.parents[1] / "build/tactics"
TRAIN, PER = 1500, 5
NAMES = ["first_move_ply", "order_in_seat", "moves", "since_last_move", "distance_from_start", "in_camp", "camp_plies", "fights_won", "fights_defended",
         "attacked_unmoved", "attacked_moved", "attacked_proven", "declined_unknown", "declined_proven", "threatened_stayed", "threatened_left",
         "toward_proven", "away_from_proven", "ran_far", "returned", "neighbours_unmoved", "neighbours_moved", "beside_own_hq", "in_front_of_hq",
         "avenged", "owner_moved_others", "column", "row", "own_flag_known", "owner_pieces_left", "enemy_near", "enters_enemy_home", "guards_hq_side",
         "follows_winner", "swapped_back"]


def geometry():
    import junqi_four_dark as jf
    b = jf.board()
    adj = [set() for _ in range(129)]
    for name in b:                                     # neighbours by road AND by rail: most contact happens on the rails
        if name.endswith("_edges"):
            for x, y in np.asarray(b[name])[:, :2].reshape(-1, 2):
                adj[int(x)].add(int(y)); adj[int(y)].add(int(x))
    dep = np.zeros(129, bool)
    dep[np.asarray(b["deployment_cells"]).reshape(-1)] = True
    camp = np.array([c < 120 and not dep[c] for c in range(129)])
    return adj, np.asarray(b["coordinates"], float), camp


def sample(kind):
    """The same games and plies as identity_probe.collect: (games, wanted plies per game)."""
    import human_games
    H = human_games.load("train" if kind == "train" else "eval")
    if kind == "train":
        H = [H[i] for i in np.random.default_rng(0).permutation(len(H))[:TRAIN]]
    rng, want = np.random.default_rng(1 if kind == "train" else 2), []
    for h in H:
        n = len(h["actions"])
        want.append(set(rng.choice(np.arange(8, n), min(PER, n - 8), replace=False).tolist()) if n > 16 else set())
    return H, want


def one(args):
    gi, h, want = args
    from junqi import PASS_ACTION, judge
    adj, xy, camp = geometry()
    dist = lambda a, b: float(np.abs(xy[a] - xy[b]).sum())
    g = judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=-1)
    b = judge.snapshot(g)["board"].copy()
    uid, start = np.arange(129), np.arange(129)
    own0 = b[:, 0].copy()
    F = np.zeros((129, len(NAMES)))
    ix = {n: i for i, n in enumerate(NAMES)}
    F[:, ix["first_move_ply"]] = 999
    F[:, ix["since_last_move"]] = 999
    lastmove, prev, order, proven, turns = np.full(129, -1), {}, np.zeros(4, int), {}, np.zeros(4, int)
    lost, rows = {}, []
    for ply, a in enumerate(h["actions"]):
        a, m = int(a), int(g.turn)
        if ply in want and not g.done:
            alive = np.flatnonzero(b[:, 0] >= 0)
            for c in alive:
                u = int(uid[c]); o = int(b[c, 0]); f = F[u].copy()
                near = [x for x in adj[c] if b[x, 0] >= 0]
                f[ix["since_last_move"]] = ply - lastmove[u] if lastmove[u] >= 0 else 999
                f[ix["distance_from_start"]] = dist(c, u)
                f[ix["in_camp"]] = camp[c]
                f[ix["neighbours_unmoved"]] = sum(b[x, 0] == o and lastmove[uid[x]] < 0 for x in near)
                f[ix["neighbours_moved"]] = sum(b[x, 0] == o and lastmove[uid[x]] >= 0 for x in near)
                f[ix["enemy_near"]] = sum(b[x, 0] % 2 != o % 2 for x in near)
                r, k = (u % 30) // 5, u % 5
                f[ix["row"]], f[ix["column"]] = r, k
                f[ix["beside_own_hq"]] = r == 5 and k in (0, 2, 4)
                f[ix["in_front_of_hq"]] = r == 4 and k in (1, 3)
                f[ix["owner_moved_others"]] = turns[o] - f[ix["moves"]]
                f[ix["owner_pieces_left"]] = (b[:, 0] == o).sum()
                f[ix["enters_enemy_home"]] = c < 120 and own0[c - c % 30 + 2] % 2 != o % 2
                rows.append((gi, ply, c, m, o, int(b[c, 1]), f))
        if a >= PASS_ACTION:
            g.step(a); b = judge.snapshot(g)["board"].copy(); continue
        s, d = a // 129, a % 129
        u, hit = int(uid[s]), b[d, 0] >= 0
        turns[m] += 1
        for c in np.flatnonzero(b[:, 0] == m):                      # chances this seat passes up with its other pieces
            v = int(uid[c])
            foes = [x for x in adj[c] if b[x, 0] >= 0 and b[x, 0] % 2 != m % 2 and not camp[x]]
            for x in foes:
                p = proven.get(int(uid[x]), 0)
                if c != s:
                    F[v, ix["declined_proven" if p else "declined_unknown"]] += 1
                    F[v, ix["threatened_stayed"]] += bool(p) and not camp[c]
                elif p and not hit:
                    F[v, ix["threatened_left"]] += 1
        for w, p in proven.items():                                  # does it walk towards or away from a proven attacker?
            x = np.flatnonzero((uid == w) & (b[:, 0] >= 0))
            if len(x) and b[x[0], 0] % 2 != m % 2 and dist(s, x[0]) <= 8:
                F[u, ix["toward_proven" if dist(d, x[0]) < dist(s, x[0]) else "away_from_proven"]] += 1
        if lastmove[u] < 0:
            F[u, ix["first_move_ply"]] = ply
            F[u, ix["order_in_seat"]] = order[m]
            order[m] += 1
        F[u, ix["moves"]] += 1
        F[u, ix["ran_far"]] = max(F[u, ix["ran_far"]], dist(s, d))
        F[u, ix["returned"]] += prev.get(u) == d
        F[u, ix["swapped_back"]] += camp[s] and not hit
        prev[u] = s
        F[u, ix["camp_plies"]] += camp[d]
        F[u, ix["follows_winner"]] += any(b[x, 0] % 2 == m % 2 and b[x, 0] >= 0 and int(uid[x]) in proven and int(uid[x]) != u for x in adj[d])
        if hit:
            w = int(uid[d])
            F[u, ix["attacked_proven" if w in proven else "attacked_moved" if lastmove[w] >= 0 else "attacked_unmoved"]] += 1
            if d in lost and ply - lost[d][1] <= 4 and lost[d][0] is not None:
                F[lost[d][0], ix["avenged"]] += 1
        lastmove[u] = ply
        g.step(a)
        n = judge.snapshot(g)["board"].copy()
        up = n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]
        if hit:
            if up:
                F[u, ix["fights_won"]] += 1; proven[u] = proven.get(u, 0) + 1; lost[d] = (w, ply)
            elif n[d, 0] >= 0:
                F[w, ix["fights_defended"]] += 1; proven[w] = proven.get(w, 0) + 1
        if up:
            uid[d] = u
        b = n
    return rows


def features():
    t = time.time()
    for kind in ("train", "eval"):
        H, want = sample(kind)
        with Pool(8) as p:
            R = [r for part in p.imap(one, [(i, h, w) for i, (h, w) in enumerate(zip(H, want))], chunksize=8) for r in part]
        g, ply, c, m, o, k, f = zip(*R)
        np.savez_compressed(OUT / f"clues-{kind}.npz", g=np.array(g), ply=np.array(ply), cell=np.array(c), mover=np.array(m), owner=np.array(o), kind=np.array(k), f=np.array(f, np.float32))
        print(kind, len(g), "pieces", round(time.time() - t), "s", flush=True)


def readout():
    import torch
    import torch.nn.functional as T
    import identity_probe as ip
    from junqi.agent import CheckpointPolicy
    pol = CheckpointPolicy("D:/junqi-lab/build/djtrain/djh1/checkpoint_0014.pt", "cuda", True, temperature=0.0, precision="bf16")
    D = {k: ip.collect(pol, sample(k)[0], PER, 1 if k == "train" else 2) for k in ("train", "eval")}
    x = {k: v["x"].float().cuda() for k, v in D.items()}
    mu, sd = x["train"].mean(0), x["train"].std(0) + 1e-4
    x = {k: (v - mu) / sd for k, v in x.items()}
    M = {k: torch.as_tensor(((v["s"][:, None] >> np.arange(12)) & 1).astype(bool), device="cuda") for k, v in D.items()}
    y, half, P = torch.as_tensor(D["train"]["k"], device="cuda").long(), torch.as_tensor(D["train"]["g"] % 2, device="cuda"), {"train": torch.zeros(len(D["train"]["k"]), 12, device="cuda"), "eval": 0}
    for f in (0, 1):                                                 # each half is read by a net fitted on the other half
        torch.manual_seed(f)
        net = torch.nn.Sequential(torch.nn.Linear(x["train"].shape[1], 256), torch.nn.ReLU(), torch.nn.Dropout(.2), torch.nn.Linear(256, 12)).cuda()
        opt, idx = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2), torch.nonzero(half == f)[:, 0]
        for _ in range(5):
            for j in idx[torch.randperm(len(idx), device="cuda")].split(4096):
                loss = T.cross_entropy(net(x["train"][j]).masked_fill(~M["train"][j], -1e9), y[j]); opt.zero_grad(); loss.backward(); opt.step()
        net.eval()
        with torch.no_grad():
            other = torch.nonzero(half != f)[:, 0]
            P["train"][other] = net(x["train"][other]).masked_fill(~M["train"][other], -1e9).log_softmax(1)
            P["eval"] = P["eval"] + net(x["eval"]).masked_fill(~M["eval"], -1e9).log_softmax(1).exp() / 2
    P["eval"] = P["eval"].clamp_min(1e-9).log()
    for k in D:
        np.savez_compressed(OUT / f"clues-net-{k}.npz", logp=P[k].cpu().numpy().astype(np.float32), **{q: D[k][q] for q in ("k", "s", "g", "ply", "cell", "rel", "z")})
        print(k, len(D[k]["k"]), flush=True)


def joined(kind):
    a, n = np.load(OUT / f"clues-{kind}.npz"), np.load(OUT / f"clues-net-{kind}.npz")
    key = lambda z: z["g"].astype(np.int64) * 10 ** 6 + z["ply"].astype(np.int64) * 200 + z["cell"]
    ka, kn = key(a), key(n)
    o = np.argsort(ka)
    j = o[np.searchsorted(ka[o], kn)]
    assert (ka[j] == kn).all() and (a["kind"][j] == n["k"]).all()
    return dict(f=a["f"][j], k=n["k"], s=n["s"], g=n["g"], rel=n["rel"], ply=n["ply"], logp=np.maximum(n["logp"], -20))


def score():
    import lightgbm as lgb
    A, E = joined("train"), joined("eval")
    cand = lambda D: ((D["s"][:, None] >> np.arange(12)) & 1).astype(np.float32)
    ply = lambda D: D["ply"][:, None].astype(np.float32)
    sets = dict(clues=lambda D: np.hstack([D["f"], cand(D), ply(D)]), network=lambda D: np.hstack([D["logp"], cand(D), ply(D), D["f"][:, [NAMES.index("row"), NAMES.index("column")]]]),
                both=lambda D: np.hstack([D["logp"], cand(D), ply(D), D["f"]]))
    ng, P = E["g"].max() + 1, {}
    boot = np.random.default_rng(0).integers(ng, size=(1000, ng))
    val = A["g"] % 10 == 0
    for n, X in sets.items():
        d = lgb.Dataset(X(A)[~val], A["k"][~val])
        m = lgb.train(dict(objective="multiclass", num_class=12, learning_rate=.08, num_leaves=31, min_data_in_leaf=100, feature_fraction=.6, bagging_fraction=.7, bagging_freq=1, num_threads=12, verbose=-1),
                      d, 250, valid_sets=[lgb.Dataset(X(A)[val], A["k"][val], reference=d)], callbacks=[lgb.early_stopping(20, verbose=False)])
        p = m.predict(X(E), num_threads=12) * cand(E)
        P[n] = p / p.sum(1, keepdims=True)
        if n == "both":
            gain = dict(zip(NAMES, m.feature_importance("gain")[-len(NAMES):]))
            print("clues the combined model leans on most:", [k for k, _ in sorted(gain.items(), key=lambda z: -z[1])[:12]])
    P["read-out alone"] = np.exp(E["logp"]) / np.exp(E["logp"]).sum(1, keepdims=True)
    G = np.array([0, 1, 1, 1, 2, 2, 3, 3, 3, 4, 5, 6])
    bits = {n: -np.log2(np.maximum(p[np.arange(len(p)), E["k"]], 1e-9)) for n, p in P.items()}
    role = {n: np.stack([p[:, G == r].sum(1) for r in range(7)], 1).argmax(1) == G[E["k"]] for n, p in P.items()}
    for who, use in (("enemies", E["rel"] % 2 == 1), ("partner", E["rel"] == 2), ("enemies after ply 130", (E["rel"] % 2 == 1) & (E["ply"] >= 130))):
        c = np.bincount(E["g"][use], minlength=ng)
        for n in P:
            q = np.bincount(E["g"][use], (bits[n] - bits["network"])[use], ng)
            print(f"{who:<22} {n:<15} bits {bits[n][use].mean():.3f} | against network {(bits[n]-bits['network'])[use].mean():+.4f}+-{(q[boot].sum(1)/np.maximum(c[boot].sum(1),1)).std():.4f} | role right {role[n][use].mean():.3f}")
    # one clue at a time: how far does it move the odds, compared with pieces of the same starting row, moved or not, same stage
    B = {k: np.concatenate([A[k], E[k]]) for k in ("f", "k", "ply")}
    f = {n: B["f"][:, i] for i, n in enumerate(NAMES)}
    cell = (f["row"].astype(int) * 2 + (f["moves"] > 0)) * 4 + np.digitize(B["ply"], (40, 90, 150))
    R = np.eye(7)[G[B["k"]]]
    base = np.stack([np.bincount(cell, R[:, r], 48) for r in range(7)], 1) / np.maximum(np.bincount(cell, minlength=48), 1)[:, None]
    q = f["moves"] > 0
    tests = {"等着先手的敌子却不打（未知子）3 次以上": f["declined_unknown"] >= 3, "旁边有赢过的敌子，放着不打": f["declined_proven"] >= 1, "受威胁仍不动 2 次以上": f["threatened_stayed"] >= 2,
             "受威胁就走开": f["threatened_left"] >= 1, "主动向赢过的敌子靠近 3 步以上": f["toward_proven"] - f["away_from_proven"] >= 3, "一直躲着赢过的敌子 3 步以上": f["away_from_proven"] - f["toward_proven"] >= 3,
             "躲进行营": q & (f["in_camp"] > 0), "跑长途铁路": f["ran_far"] >= 8, "主动撞没动过的子": f["attacked_unmoved"] >= 1, "主动撞赢过的子": f["attacked_proven"] >= 1, "全家最先动的三枚之一": q & (f["order_in_seat"] < 3),
             "很晚才第一次动（100 手后）": q & (f["first_move_ply"] >= 100), "来回走 2 次以上": f["returned"] >= 2, "被吃后家里马上报复（原地）": f["avenged"] >= 1, "跟在己方赢过的子旁边": f["follows_winner"] >= 1,
             "正对大本营前的格": f["in_front_of_hq"] > 0, "大本营两侧": f["beside_own_hq"] > 0, "深入敌方家里": f["enters_enemy_home"] > 0, "守住过一次攻击": f["fights_defended"] >= 1, "赢过一次主动进攻": f["fights_won"] >= 1}
    role_name = ["工兵", "小子", "团旅", "师以上", "地雷", "炸弹", "军旗"]
    lines = []
    for n, u in tests.items():
        if u.sum() < 300:
            continue
        got, exp = R[u].mean(0), base[cell[u]].mean(0)
        kl = float((got * np.log2(np.maximum(got, 1e-4) / np.maximum(exp, 1e-4))).sum())
        top = np.argsort(-np.abs(got - exp))[:3]
        lines.append((kl, f"{n} | n {int(u.sum())} | " + "，".join(f"{role_name[r]} {100*got[r]:.0f}%（同类 {100*exp[r]:.0f}%）" for r in top)))
    for kl, l in sorted(lines, reverse=True):
        print(f"{kl:.3f} {l}")


if __name__ == "__main__":
    dict(features=features, readout=readout, score=score)[sys.argv[1]]()
