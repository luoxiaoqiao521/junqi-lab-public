"""How would a PERSON who holds this layout move? A copy of our network, trained on the moves of real games (LAYOUT-library-matching, method: arXiv 1905.10911).

usage: human_moves.py prep                                             CPU: human games turned to clockwise play, every game checked by the judge
       human_moves.py train OUT.pt [--epochs 2] [--lr 2e-5] [--base CK]   GPU, about 10 minutes per epoch; the 369 held-out games are never trained on
       human_moves.py eval CK.pt [--games 369]                         log-loss and top move on the held-out games
       human_moves.py selftest                                         CPU, seconds
The network sees only what the mover saw: own pieces and the public record. Weights are DeepJunqi-derived (CC BY-NC-SA 4.0), not for git; no player information is read.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/p3b"), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
DATA, BASE = ROOT / "data/derived/human-dj/clockwise.npz", ROOT / "data/derived/n1223/move.pt"
GAMES, BATCH = 256, 512


def turn(h):
    """One human game (recorded counterclockwise) in clockwise play: layouts, first seat, canonical actions."""
    from junqi import RESIGN_ACTION, SEATS, transform_action
    from junqi.agent import mirror_four_dark_openings
    can = np.array([[transform_action(int(a), -int(s) % SEATS) for a, s in zip(h["actions"], h["seats"])]], np.int32)
    quits = can >= RESIGN_ACTION                       # RESIGN_ACTION + seat, seen from the mover: left and right neighbour change places
    gone = RESIGN_ACTION + (-(can - RESIGN_ACTION)) % SEATS
    can = np.where(quits, 0, can)
    L, f, a = mirror_four_dark_openings(np.asarray(h["layouts"], np.uint8)[None].copy(), np.array([h["first"]], np.uint8), can)
    return np.asarray(L)[0], int(f[0]), np.where(quits, gone, a)[0]


def check(h):
    from junqi import judge
    L, f, a = turn(h)
    g = judge.game_from_layouts(L, first=f, allow_pass=True, direction=1)
    try:
        for x in a:
            g.step(int(x), canonical=True)
    except ValueError:
        return None
    same = not g.done or h["winner"] < 0 or int(g.winner) % 2 == int(h["winner"]) % 2
    return (L, f, a, same, bool(h["held_out"]))


def prep():
    from multiprocessing import Pool
    import human_games
    H = human_games.load()
    with Pool(12) as p:
        R = p.map(check, H, chunksize=32)
    bad = sum(r is None or not r[3] for r in R)
    R = [r for r in R if r and r[3]]
    np.savez(DATA, layouts=np.stack([r[0] for r in R]), first=np.array([r[1] for r in R]), actions=np.concatenate([r[2] for r in R]).astype(np.int32),
             lengths=np.array([len(r[2]) for r in R]), held_out=np.array([r[4] for r in R]))
    print(len(R), "games written,", bad, "not reproduced by the judge in clockwise play")


def games(split):
    z = dict(np.load(DATA))
    e, out = np.cumsum(z["lengths"]), []
    for i in np.flatnonzero(z["held_out"].astype(bool) == (split == "eval")):
        x = z["actions"][e[i] - z["lengths"][i]:e[i]]
        quits = np.flatnonzero(x > 129 * 129)                 # the batch judge cannot play a resignation: the game ends there (95.5% of the moves are kept)
        out.append(dict(layouts=z["layouts"][i], first=int(z["first"][i]), actions=x[:quits[0]] if len(quits) else x))
    return out


def rows(H):
    """All decisions of these games: (observations, legal ids padded, index of the move played), one array per key."""
    from junqi import NO_ACTION, judge
    from junqi.agent import pad_legal, select_rows
    b = judge.batch_from_games([judge.game_from_layouts(h["layouts"], first=h["first"], allow_pass=True, direction=1) for h in H])
    O, A, Y = [], [], []
    ends = np.array([len(h["actions"]) for h in H])
    for t in range(ends.max()):
        q = np.flatnonzero(ends > t)
        obs = b.observe(history_limit=256, canonical=True)
        ids, off = b.legal_actions(canonical=True)
        step = np.where((obs["global"][:, 4] == 0) & (np.diff(off) > 0), ids[np.minimum(off[:-1], len(ids) - 1)], NO_ACTION).astype(np.int32)   # games past their record: any legal move
        step[q] = [H[k]["actions"][t] for k in q]
        o, i, f = select_rows(obs, ids, off, q)
        pad = pad_legal(i, f)
        hit = pad == step[q][:, None]
        assert hit.any(1).all(), "a recorded move is not legal"
        O.append(o), A.append(pad), Y.append(hit.argmax(1))
        b.step(step, canonical=True)
    w = max(a.shape[1] for a in A)
    return {k: np.concatenate([o[k] for o in O]) for k in O[0]}, np.concatenate([np.pad(a, ((0, 0), (0, w - a.shape[1])), constant_values=NO_ACTION) for a in A]), np.concatenate(Y)


def forward(net, obs, legal, q):
    import torch
    from junqi.agent import fit_history, inference_autocast, tensor_observation
    x = legal[q]
    x = x[:, : max(1, int((x >= 0).sum(1).max()))]
    t = tensor_observation(fit_history({k: v[q] for k, v in obs.items()}, net.model.history_length), net.device, include_capture_counts=True)
    with inference_autocast(net.device, net.precision):
        return net.model(t, torch.as_tensor(x, device=net.device), return_outcome_logits=True)[0].float()


def load(path, device):
    from junqi.agent import CheckpointPolicy
    return CheckpointPolicy(str(path), device, True, temperature=0.0, precision="bf16" if device == "cuda" else "fp32")


def score(net, H):
    """(log-loss in bits, share of top moves, decisions) and the per-game losses."""
    import torch
    import torch.nn.functional as F
    nll, top, n = 0.0, 0, 0
    net.model.eval()
    with torch.inference_mode():
        for lo in range(0, len(H), GAMES):
            obs, legal, y = rows(H[lo:lo + GAMES])
            for i in range(0, len(y), 1024):
                q = np.arange(i, min(i + 1024, len(y)))
                lg, t = forward(net, obs, legal, q), torch.as_tensor(y[q], device=net.device)
                nll += float(F.cross_entropy(lg, t, reduction="sum")) / np.log(2)
                top += int((lg.argmax(1) == t).sum())
                n += len(q)
    return nll / n, top / n, n


def train(a, H=None, E=None):
    import torch
    import torch.nn.functional as F
    from junqi.checkpoint import read_checkpoint
    net, H, E, r, t0 = load(a.base, a.device), H or games("train"), E or games("eval"), np.random.default_rng(231000), time.time()
    print("before: bits per move %.3f, same top move %.1f%%, %d unseen moves" % (lambda s: (s[0], 100 * s[1], s[2]))(score(net, E)), flush=True)
    net.model.requires_grad_(True)
    opt, total, step = torch.optim.Adam(net.model.parameters(), lr=a.lr), a.epochs * sum(len(h["actions"]) for h in H) / BATCH, 0
    for e in range(a.epochs):
        order = r.permutation(len(H))
        for lo in range(0, len(H), GAMES):
            obs, legal, y = rows([H[i] for i in order[lo:lo + GAMES]])
            net.model.train()
            mix, losses = r.permutation(len(y)), []
            for i in range(0, len(y) - len(y) % BATCH or len(y), BATCH):
                q = np.sort(mix[i:i + BATCH])
                for g in opt.param_groups:
                    g["lr"] = a.lr * (0.1 + 0.9 * max(0.0, 1 - step / total)) * min(1.0, (step + 1) / 50)
                loss = F.cross_entropy(forward(net, obs, legal, q), torch.as_tensor(y[q], device=net.device))
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.model.parameters(), 1.0)
                opt.step()
                losses.append(loss.detach())
                step += 1
            print(f"epoch {e + 1}, {min(lo + GAMES, len(H))} games, {float(torch.stack(losses).mean()) / np.log(2):.3f} bits, {time.time() - t0:.0f} s", flush=True)
        s = score(net, E)
        print(f"after epoch {e + 1}: bits per move {s[0]:.3f}, same top move {100 * s[1]:.1f}%", flush=True)
        save(net, a, s, e + 1)


def save(net, a, s, epoch):
    import torch
    c = torch.load(a.base, map_location="cpu", weights_only=False)
    state = {k: v.detach().cpu() for k, v in net.model.state_dict().items()}
    old = c["model"]
    c["model"] = {k: state[k].to(old[k].dtype) for k in old}
    if "pass_policy" in c:
        c["pass_policy"] = {k: state[k].to(v.dtype) for k, v in c["pass_policy"].items()}
    c["human_moves"] = dict(base=str(a.base), epochs=int(epoch), bits_unseen=float(s[0]), top_unseen=float(s[1]))
    part = Path(str(a.file) + ".part")
    torch.save(c, part)
    part.replace(a.file)


def selftest():
    import tempfile
    import torch
    H = games("eval")[:3]
    obs, legal, y = rows(H)
    assert len(y) == sum(len(h["actions"]) for h in H) and (legal[np.arange(len(y)), y] >= 0).all()
    small = [dict(h, actions=h["actions"][:24]) for h in H]
    f = Path(tempfile.mkdtemp()) / "x.pt"
    a = argparse.Namespace(file=f, base=BASE, device="cpu", epochs=2, lr=2e-5)
    torch.set_num_threads(8)
    before = score(load(BASE, "cpu"), small)
    train(a, small, small)
    after = score(load(f, "cpu"), small)
    assert after[0] < before[0] and after[2] == before[2], (before, after)
    print("selftest ok: the written file loads and predicts these moves better", [round(x, 3) for x in (before[0], after[0])])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("prep", "train", "eval", "selftest"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--base", default=str(BASE))
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--games", type=int, default=369)
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    if a.mode == "eval":
        print("bits per move %.3f, same top move %.3f, %d moves" % score(load(a.file, a.device), games("eval")[: a.games]))
    else:
        dict(prep=prep, train=lambda: train(a), selftest=selftest)[a.mode]()
