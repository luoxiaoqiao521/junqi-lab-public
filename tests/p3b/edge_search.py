"""When does search on guessed boards pay? A table of many rollouts per position, on which every decision rule can be tested afterwards.

usage: edge_search.py collect <checkpoint> --out DIR [--minutes 60] [--boards 16] [--seed 150000] [--early-only] [--blocks N]   GPU; resumable, one file per block of games
       edge_search.py judge DIR [--out build/mainline/edge.json]                                      CPU; compares the rules on games they were not fitted on
       edge_search.py selftest                                                                         CPU, seconds
(PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build and the two TORCH_ variables of hardware.md; approved EDGE-selective-search)
Positions: greedy self-play of the network on human layouts (each seat with chance 1/4 from the library, else one the library does not hold), every
STEP-th decision where the network is not already sure (top move < 90%). Candidates: up to 3 moves with prior >= 1%, the network's own move first.
Guessed boards come from guess_sampler (the mover's own information only): a pool of POOL boards says how likely each result of a candidate's own attack
is, 16 of them are played out. For each candidate x board the network plays on for 12 plies; kept is its value for the mover's team, averaged over
plies 1-4, 5-8 and 9-12 (four seats speak in turn, so an average is far less noisy than one voice).
Outcome, never shown to a rule: each candidate is played on the TRUE board; value averaged over plies 57-60 (low noise, but the same network's opinion) and
the final result (unbiased). The report gives the slope of the one on the other: below 1 the network flatters itself.
judge: a rule sees only the table, the priors and public quantities. Gain = outcome of its move minus outcome of the network's move, per position,
0 where it keeps the network's move. Fitted rules are fitted on other games (5 folds by game). SE by game.
Early positions (before ply EARLY, one in three): every candidate is also played TO THE END on the 16 guessed boards, moves sampled at temperature 0.5,
and scored by 8 separate such play-outs on the true board. With --early-only nothing else is collected and every such position is played to
the end (own folder and own seeds, 154000+): this part runs first (agreed 2026-12-23 00:50 local, before any data). This tests loss_review.py's finding (2026-12-23, lost games only, stage split made afterwards:
+0.032 +- 0.009 games per decision before ply 60) on all games, with the rule fixed beforehand.
Rules, fixed 2026-12-23 before any data. PRIMARY: stake, and early_end for the early positions. The others are for comparison only and cannot pass.
  early_end the candidate with the best mean result of the 16 play-outs to the end (the rule of loss_review.py)
  dj        DeepJunqi's: mean of 8 boards at plies 5-8 plus 0.05 x log prior           deep     all boards, plies 9-12
  weighted  as dj on all boards, each board weighted so that the results of the candidate's own attack have their pool frequencies
  shrunk    mean gain over the network's move minus half its paired standard error
  stake     precision-weighted mean of the network's opinion k*log(prior ratio), spread t, and the search's paired gain with variance SE^2 + b^2;
            leaves the network's move only if that mean exceeds c of its own standard deviations (k, t, b, c fitted on other games)
  learned   ridge from the table's summary to the low-noise outcome; may flatter the value head, so watch its final result
Expected edge 3 to 9 per 1000 positions (upstream: network alone -8.92 and -2.84 against search, together about -6 +- 2).
Pass (two primary rules, so 2.24 SE instead of 2): stake in the low-noise outcome AND its final result not below 0; early_end in its 8 play-outs.
Whole games decide after that.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
STEP, CANDIDATES, POOL, WINDOWS, TRUE_PLY = 5, 3, 48, ((1, 4), (5, 8), (9, 12)), (57, 60)
EARLY, EARLY_SHARE, TRUE_PLAYOUTS, MARK = 60, 1 / 3, 8, 2.24


def roll(net, games, seat, first, forced, windows, end=False, limit=5000, temperature=0.0, rng=None):
    """Plays `forced`, then the network at every seat (its top move, or sampled at `temperature`). Returns [n, windows] mean value for seat's team, and the final result if end."""
    from junqi import NO_ACTION, SEATS, judge
    from junqi.agent import pad_legal, select_rows
    from junqi.search import _outcome_value
    b, n = judge.batch_from_games(games), len(games)
    b.step(np.asarray(forced, np.int32), canonical=True)
    out, last, result = np.zeros((n, len(windows))), max(w[1] for w in windows), np.zeros(n)
    over = np.zeros(n, bool)
    for ply in range(1, (limit if end else last) + 1):
        obs = b.observe(history_limit=net.history_length, canonical=True)
        g = obs["global"]
        fresh = (g[:, 4] != 0) & ~over
        actor = (first - g[:, 11]) % SEATS
        # canonical winner: 0 = the observer's team; the observer of a finished game is its first seat (absolute seat `first`)
        result[fresh] = np.where(g[fresh, 5] < 0, 0.0, np.where((g[fresh, 5] + actor[fresh]) % 2 == seat[fresh] % 2, 1.0, -1.0))
        over |= fresh
        act = np.flatnonzero(~over)
        now = result.copy()
        if act.size:
            ids, off = b.legal_actions(canonical=True)
            rows, rid, roff = select_rows(obs, ids, off, act)
            _, logits, value = net.predict(rows, rid, roff)
            now[act] = np.where(actor[act] % 2 == seat[act] % 2, 1.0, -1.0) * _outcome_value(value, 0.0)
        for k, (lo, hi) in enumerate(windows):
            if lo <= ply <= hi:
                out[:, k] += now / (hi - lo + 1)
        if not act.size:
            for k, (lo, hi) in enumerate(windows):  # everything is decided: the remaining plies of each window hold the result
                out[:, k] += result * max(0, hi - max(lo - 1, ply)) / (hi - lo + 1)
            break
        x = np.full(n, NO_ACTION, np.int32)
        logits = np.asarray(logits, np.float64)
        if temperature:
            logits = logits + temperature * rng.gumbel(size=logits.shape)
        x[act] = pad_legal(rid, roff)[np.arange(act.size), logits.argmax(1)]
        b.step(x, canonical=True)
    if end and not over.all():
        raise RuntimeError("unfinished game")
    return out, result


def attack_results(games, moves, seat):
    """[moves, games]: result of each first move on each guessed board: 0 quiet (or a pass), 1 attacker wins, 2 defender wins, 3 both removed."""
    from junqi import CELLS, PASS_ACTION, combat_outcomes, judge, transform_action
    fight, out = np.asarray(combat_outcomes()), np.zeros((len(moves), len(games)), np.int64)
    boards = [np.asarray(judge.snapshot(g)["board"]) for g in games]
    for i, m in enumerate(moves):
        if m < PASS_ACTION:
            src, dst = divmod(int(transform_action(int(m), seat)), CELLS)
            if boards[0][dst, 0] >= 0:
                out[i] = [fight[b[src, 1], b[dst, 1]] for b in boards]
    return out


def collect(net, sampler, out, minutes, boards, seed, block=8, chunk=2560, deals=None, max_blocks=10**9, early_only=False):
    import ctypes
    from junqi import judge
    from junqi.search import SearchPolicy, _combat_strata, information_state
    from plan_search import selfplay
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    root, t0, total = SearchPolicy(net, greedy=True), time.time(), 0
    out.mkdir(parents=True, exist_ok=True)
    if deals is None:
        lib, new = (np.asarray(json.load(open(ROOT / f"data/derived/layouts-dj/{n}.json", encoding="utf-8"))["layouts"], np.uint8) for n in ("human-train", "human-eval-clean"))

        def deals(s):
            r = np.random.default_rng(s)
            return np.stack([lib[r.integers(len(lib))] if r.random() < 0.25 else new[r.integers(len(new))] for _ in range(4)])
    for number in range(max_blocks):
        path, seeds = out / f"block-{seed + number * block}.npz", list(range(seed + number * block, seed + (number + 1) * block))
        if path.exists():
            continue
        if time.time() - t0 > 60 * minutes:
            break
        cards, pos = [deals(s) for s in seeds], []
        for s, card, line in zip(seeds, cards, selfplay(net, cards, [s % 4 for s in seeds])):
            g, wait = judge.game_from_layouts(card, first=s % 4, allow_pass=True, direction=1), int(np.random.default_rng([s, 1]).integers(STEP))
            for ply, a in enumerate(line):
                wait -= 1
                if wait < 0 and not g.done and not (early_only and ply >= EARLY):
                    state = information_state(g, 256)
                    lp, _ = root._root(state, None)
                    order = np.argsort(-lp)[:CANDIDATES]
                    order = order[np.exp(lp[order]) >= 0.01]
                    if len(order) > 1 and np.exp(lp[order[0]]) < 0.9:
                        W = sampler(state, max(boards, POOL), np.random.default_rng([s, ply, 2])).games
                        if len(W) >= boards:
                            moves = np.asarray(state.step_actions)[order]
                            hits = attack_results(W, moves, int(g.turn))
                            pos.append(dict(game=s, ply=ply, seat=int(g.turn), first=s % 4, moves=moves, prior=np.exp(lp[order]), W=W[:boards], hits=hits[:, :boards], pool=np.stack([np.bincount(h, minlength=4) / len(W) for h in hits]), true=judge.replay(**judge.record(g)),
                                            attack=bool(_combat_strata(state, moves)), open=int(sum(bin(int(x)).count("1") > 1 for x in state.observation["piece_support"]))))
                            wait = STEP - 1
                g.step(int(a), canonical=True)
        table, late, final = np.full((len(pos), CANDIDATES, boards, len(WINDOWS)), np.nan, np.float32), np.full((len(pos), CANDIDATES), np.nan, np.float32), np.full((len(pos), CANDIDATES), np.nan, np.float32)
        jobs = [(i, c, w) for i, p in enumerate(pos) for c in range(len(p["moves"])) for w in range(boards)]
        for lo in range(0, len(jobs), chunk):
            j = jobs[lo:lo + chunk]
            v, _ = roll(net, [pos[i]["W"][w] for i, _, w in j], np.array([pos[i]["seat"] for i, _, _ in j]), np.array([pos[i]["first"] for i, _, _ in j]), [pos[i]["moves"][c] for i, c, _ in j], WINDOWS)
            for (i, c, w), x in zip(j, v):
                table[i, c, w] = x
        j = [(i, c) for i, p in enumerate(pos) for c in range(len(p["moves"]))]
        for lo in range(0, len(j), 1024):
            q = j[lo:lo + 1024]
            v, r = roll(net, [pos[i]["true"] for i, _ in q], np.array([pos[i]["seat"] for i, _ in q]), np.array([pos[i]["first"] for i, _ in q]), [pos[i]["moves"][c] for i, c in q], (TRUE_PLY,), end=True)
            for (i, c), x, y in zip(q, v, r):
                late[i, c], final[i, c] = x[0], y
        far, truth = np.full((len(pos), CANDIDATES, boards), np.nan, np.float32), np.full((len(pos), CANDIDATES, TRUE_PLAYOUTS), np.nan, np.float32)
        chosen = [i for i, p in enumerate(pos) if p["ply"] < EARLY and np.random.default_rng([p["game"], p["ply"], 4]).random() < (1 if early_only else EARLY_SHARE)]
        j = [(far, i, c, w, pos[i]["W"][w]) for i in chosen for c in range(len(pos[i]["moves"])) for w in range(boards)]
        j += [(truth, i, c, w, pos[i]["true"]) for i in chosen for c in range(len(pos[i]["moves"])) for w in range(TRUE_PLAYOUTS)]
        for lo in range(0, len(j), 1536):
            q = j[lo:lo + 1536]
            _, res = roll(net, [x[4] for x in q], np.array([pos[x[1]]["seat"] for x in q]), np.array([pos[x[1]]["first"] for x in q]), [pos[x[1]]["moves"][x[2]] for x in q],
                          (WINDOWS[0],), end=True, temperature=0.5, rng=np.random.default_rng([seeds[0], lo, 6]))
            for x, y in zip(q, res):
                x[0][x[1], x[2], x[3]] = y
        prior = np.full((len(pos), CANDIDATES), np.nan, np.float32)
        for i, p in enumerate(pos):
            prior[i, :len(p["prior"])] = p["prior"]
        hits, pool = np.zeros((len(pos), CANDIDATES, boards), np.int8), np.zeros((len(pos), CANDIDATES, 4), np.float32)
        for i, p in enumerate(pos):
            hits[i, :len(p["moves"])], pool[i, :len(p["moves"])] = p["hits"], p["pool"]
        part = path.with_suffix(".part.npz")
        np.savez_compressed(part, table=table, hits=hits, pool=pool, far=far, truth=truth, late=late, final=final, prior=prior, **{k: np.array([p[k] for p in pos]) for k in ("game", "ply", "seat", "attack", "open")})
        part.replace(path)
        total += len(pos)
        print(f"block {number}: {total} positions, {time.time() - t0:.0f} s", flush=True)


def load(folder):
    z = [dict(np.load(f)) for f in sorted(Path(folder).glob("block-*.npz")) if not f.name.endswith(".part.npz")]
    return {k: np.concatenate([x[k] for x in z]) for k in z[0]}


def rules(D):
    """name -> chosen candidate per position (0 = the network's move). Nothing here reads D['late'] or D['final'] of the position it decides."""
    T, P, n = D["table"].astype(np.float64), D["prior"].astype(np.float64), len(D["ply"])
    ok, K, W, rows = ~np.isnan(P), P.shape[1], T.shape[2], np.arange(n)
    lp = np.where(ok, np.log(np.maximum(np.nan_to_num(P), 1e-9)), -np.inf)
    lr = np.where(ok, lp - lp[:, :1], -50.0)
    pick = lambda q: np.where(ok, np.nan_to_num(q, nan=-9.0), -np.inf).argmax(1)
    chosen = np.stack([(D["hits"] == h).sum(2) for h in range(4)], 2)                       # how often each result is among the boards played out
    w = np.take_along_axis(D["pool"] / np.maximum(chosen, 1), D["hits"].astype(np.int64), 2)
    w = w / np.maximum(w.sum(2, keepdims=True), 1e-9)
    mean = np.einsum("icwd,icw->icd", np.nan_to_num(T), w)
    out = dict(dj=pick(T[:, :, :8, 1].mean(2) + 0.05 * lp), deep=pick(T[:, :, :, 2].mean(2) + 0.05 * lp), weighted=pick(mean[:, :, 1] + 0.05 * lp))
    gap = T - T[:, :1]                                                                       # paired: candidate minus the network's move on the same board
    m, se = np.nan_to_num(gap.mean(2)), np.nan_to_num(gap.std(2, ddof=1)) / W ** 0.5
    first = np.arange(K)[None] == 0
    out["shrunk"] = pick(np.where(first, 0.0, m[:, :, 2] - 0.5 * se[:, :, 2] + 0.05 * lr))
    d, v = 0.5 * (mean[:, :, 1] - mean[:, :1, 1] + mean[:, :, 2] - mean[:, :1, 2]), (0.5 * (se[:, :, 1] + se[:, :, 2])) ** 2
    y, fold = np.nan_to_num(D["late"] - D["late"][:, :1]).astype(np.float64), D["game"] % 5

    def stake(k, t, b, c):
        a1, a2 = t ** -2.0, 1 / (v + b * b + 1e-6)
        z = (a1 * k * lr + a2 * d) / (a1 + a2) - c * (a1 + a2) ** -0.5
        return np.where(first, 0.0, np.where(ok, z, -np.inf)).argmax(1)
    grid = [(k, t, b, c) for k in (0.0, 0.01, 0.02, 0.05) for t in (0.03, 0.06, 0.12) for b in (0.0, 0.05, 0.1) for c in (0.0, 0.3, 0.7, 1.2)]
    tried = [stake(*g) for g in grid]
    got = np.stack([np.bincount(fold, y[rows, q], 5) for q in tried])                        # [setting, fold]: summed gain
    out["stake"], rules.fitted = np.zeros(n, np.int64), []
    for f in range(5):
        i = int((got.sum(1) - got[:, f]).argmax())
        if got[i].sum() - got[i, f] > 0:                                                     # no setting gains on the other games: bet nothing
            out["stake"][fold == f] = tried[i][fold == f]
            rules.fitted.append(grid[i])
    col = np.stack([m[..., 0], d, v ** 0.5, d / (v ** 0.5 + 0.02), np.where(ok, (gap[..., 2] > 0).mean(2), 0), lr, lr * d,
                    np.broadcast_to(np.minimum(D["ply"], 300)[:, None] / 100, P.shape), np.broadcast_to(D["attack"][:, None], P.shape).astype(float)], -1)
    use, pred = ok & ~first, np.zeros(P.shape)
    for f in range(5):
        a, b = use & (fold[:, None] != f), use & (fold[:, None] == f)
        if a.sum() >= 50 and b.any():
            mu, sd = col[a].mean(0), col[a].std(0) + 1e-9
            Z = np.c_[(col[a] - mu) / sd, np.ones(a.sum())]
            pred[b] = np.c_[(col[b] - mu) / sd, np.ones(b.sum())] @ np.linalg.solve(Z.T @ Z + 30 * np.diag(np.r_[np.ones(Z.shape[1] - 1), 0]), Z.T @ y[a])
    out["learned"] = np.where(ok, pred, -np.inf).argmax(1)
    return out


def judge_rules(D, boot=4000):
    g, gi = np.unique(D["game"], return_inverse=True)
    pick, i = rules(D), np.arange(len(gi))
    draw = np.random.default_rng(0).integers(len(g), size=(boot, len(g)))

    def est(v):
        s, n = np.bincount(gi, v, len(g)), np.bincount(gi, minlength=len(g))
        return [round(1000 * float(v.mean()), 2), round(1000 * float((s[draw].sum(1) / n[draw].sum(1)).std()), 2)]
    pick["true best (ceiling, reads the outcome)"] = np.where(np.isnan(D["late"]), -9, D["late"]).argmax(1)
    out = {}
    for name, k in pick.items():
        out[name] = dict(changed=round(float((k > 0).mean()), 3), late_per_1000=est((D["late"][i, k] - D["late"][:, 0]).astype(float)), final_per_1000=est((D["final"][i, k] - D["final"][:, 0]).astype(float)))
    early = ~np.isnan(D["far"][:, 0, 0])
    e = {}
    if early.sum() > 1:
        t, gj = np.nan_to_num(D["truth"].mean(2), nan=0.0).astype(float)[early], gi[early]
        far = np.where(np.isnan(D["far"][:, :, 0]), -9.0, D["far"].mean(2))[early].argmax(1)
        for name, k in dict(early_end=far, stake=pick["stake"][early], dj=pick["dj"][early], ceiling=np.where(np.isnan(D["truth"][early, :, 0]), -9, t).argmax(1)).items():
            v = t[np.arange(len(k)), k] - t[:, 0]
            a, c = np.bincount(gj, v, len(g)), np.bincount(gj, minlength=len(g))
            e[name] = dict(changed=round(float((k > 0).mean()), 3), gain_per_1000=[round(1000 * float(v.mean()), 2), round(1000 * float((a[draw].sum(1) / np.maximum(c[draw].sum(1), 1)).std()), 2)])
    x, y = (np.nan_to_num(D[k][:, 1:] - D[k][:, :1]).ravel().astype(float) for k in ("late", "final"))
    return dict(positions=len(gi), games=len(g), boards=int(D["table"].shape[2]), slope_final_on_late=round(float((x * y).sum() / max((x * x).sum(), 1e-9)), 3), stake_settings=rules.fitted, rules=out, early_positions=int(early.sum()), early=e)


def selftest():
    """Planted data: the judge must find a real edge where there is one, and none where the table is pure noise."""
    for edge in (0.0, 0.25):
        r = np.random.default_rng(3)
        n, K, W = 6000, CANDIDATES, 16
        good = r.random((n, 1)) < 0.2                                         # the count is high at one position in five
        t = np.where(np.arange(K)[None] == 0, 0.0, r.normal(-0.06, 0.03, (n, K)) + edge * good * r.random((n, K)))
        D = dict(table=(t[:, :, None, None] * (1 if edge else 0) + r.normal(0, [0.12, 0.2, 0.3], (n, K, W, 3))).astype(np.float32), prior=np.sort(r.dirichlet(np.ones(K), n) * 0.95 + 0.01)[:, ::-1],
                 hits=np.zeros((n, K, W), np.int8), pool=np.eye(4, dtype=np.float32)[np.zeros((n, K), int)], late=t + r.normal(0, 0.3, (n, K)), final=np.sign(t + r.normal(0, 1, (n, K))), far=np.clip(t[:, :, None] + r.normal(0, 0.95, (n, K, W)), -1, 1).astype(np.float32), truth=np.clip(t[:, :, None] + r.normal(0, 0.95, (n, K, 8)), -1, 1).astype(np.float32), game=np.repeat(np.arange(n // 20), 20), ply=r.integers(10, 300, n), attack=good[:, 0], open=r.integers(5, 40, n))
        J = judge_rules(D, 500)["rules"]
        lo = {k: v["late_per_1000"] for k, v in J.items()}
        print("   early_end:", judge_rules(D, 500)["early"])
        print("edge", edge, {k: (v["changed"], v["late_per_1000"]) for k, v in J.items()})
        if edge:
            assert lo["stake"][0] > 3 * lo["stake"][1] and lo["stake"][0] >= lo["dj"][0], lo
        else:
            assert -1 < lo["stake"][0] < 2.5 * lo["stake"][1] + 1e-9 and lo["dj"][0] < 0, lo
    import tempfile
    from junqi import judge
    from junqi.agent import pad_legal
    from junqi.search import sample_worlds

    class Net:
        """Moves by a fixed rule on what the seat sees; its value says -1 / 0 / 1 by which kind of its own is on the board."""
        name, history_length = "stand-in", 8

        def predict(self, o, ids, off):
            pad = pad_legal(ids, off)
            x = (o["cells"].astype(np.int64) * np.arange(1, 9)).sum((1, 2)) * 31 + o["piece_support"].astype(np.int64).sum(1)
            s = np.where(pad >= 0, np.sin(pad * 0.37 + x[:, None] % 1009), -np.inf)
            v = np.stack([np.cos(x), np.sin(x), np.cos(2.0 * x)], 1)
            return pad, np.where(pad >= 129 * 129, s - 3, s), v
    net = Net()
    # roll() against the judge, one game at a time: same final result for both teams, and the same values averaged by hand
    from junqi.agent import four_dark_policy_inputs
    from junqi.search import _outcome_value
    r = np.random.default_rng(0)
    games, seat, first, forced, want, end = [], [], [], [], [], []
    for k in range(12):
        g = judge.game_from_layouts(judge.random_layouts(k), first=k % 4, allow_pass=True, direction=1)
        for _ in range(int(r.integers(0, 250))):
            if not g.done:
                g.step(int(r.choice(g.legal_actions(canonical=True))), canonical=True)
        if g.done:
            continue
        s, m = int(g.turn), int(r.choice(g.legal_actions(canonical=True)))
        games.append(judge.replay(**judge.record(g))), seat.append(s), first.append(k % 4), forced.append(m)
        g.step(m, canonical=True)
        vals = []
        while not g.done:
            view, legal, steps = four_dark_policy_inputs(g, 8)
            _, q, v = net.predict({k_: np.asarray(x)[None] for k_, x in view.items()}, np.asarray(legal), np.array([0, len(legal)]))
            vals.append((1 if int(g.turn) % 2 == s % 2 else -1) * float(_outcome_value(v, 0.0)[0]))
            g.step(int(steps[int(np.argmax(q[0]))]), canonical=True)
        res = 0.0 if g.winner < 0 else 1.0 if g.winner % 2 == s % 2 else -1.0
        vals += [res] * 100
        want.append([np.mean(vals[lo - 1:hi]) for lo, hi in WINDOWS]), end.append(res)
    got, res = roll(net, games, np.array(seat), np.array(first), forced, WINDOWS, end=True)
    assert np.allclose(got, want, atol=1e-9) and np.array_equal(res, end), (got - np.array(want), res, end)
    checked = 0
    for g, s_ in zip(games, seat):
        legal = [int(x) for x in g.legal_actions(canonical=True)]
        got_ = attack_results([g], legal, s_)[:, 0]
        for m, h in list(zip(legal, got_))[::7]:
            c = judge.replay(**judge.record(g))
            c.step(m, canonical=True)
            assert int(judge.observe_for(c, s_, history_limit=1)["history"][-1][3]) == h, (m, h)
            checked += h > 0
    assert checked > 5
    with tempfile.TemporaryDirectory() as d:
        collect(net, sample_worlds, Path(d), 1, 8, 5, block=2, deals=lambda s: np.asarray(judge.random_layouts(s), np.uint8), max_blocks=2)
        D = load(d)
        e = ~np.isnan(D["far"][:, 0, 0])
        assert e.any() and (D["ply"][e] < EARLY).all() and np.isfinite(D["truth"][e, 0]).all() and np.isnan(D["truth"][~e]).all()
        assert len(D["ply"]) > 10 and np.isfinite(D["late"][:, 1]).all() and set(np.unique(D["final"][:, 0])) <= {-1.0, 0.0, 1.0}
        judge_rules({k: np.repeat(v, 8, 0) for k, v in D.items()}, 50)
        n = len(D["ply"])
        collect(net, sample_worlds, Path(d) / "e", 1, 8, 5, block=2, deals=lambda s: np.asarray(judge.random_layouts(s), np.uint8), max_blocks=1, early_only=True)
        x = load(Path(d) / "e")
        assert len(x["ply"]) and (x["ply"] < EARLY).all() and np.isfinite(x["far"][:, 0]).all() and np.isfinite(x["truth"][:, 0]).all()
        collect(net, sample_worlds, Path(d), 1, 8, 5, block=2, deals=lambda s: np.asarray(judge.random_layouts(s), np.uint8), max_blocks=2)
        assert len(load(d)["ply"]) == n, "a finished block was collected twice"
    print("selftest ok:", len(end), "rollouts equal the judge,", n, "positions collected")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("collect", "judge", "selftest"))
    ap.add_argument("what", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--boards", type=int, default=16)
    ap.add_argument("--seed", type=int, default=150000)
    ap.add_argument("--early-only", action="store_true")
    ap.add_argument("--blocks", type=int, default=250, help="blocks of 8 games; 250 keeps the seeds inside the plan")
    a = ap.parse_args()
    if a.mode == "selftest":
        return selftest()
    if a.mode == "judge":
        d = judge_rules(load(a.what))
        r = d["rules"]["stake"]
        d.update(primary="stake", heldout_gain=r["late_per_1000"][0] if r["final_per_1000"][0] >= 0 else 0.0, heldout_se=r["late_per_1000"][1])
        q = d["early"].get("early_end", dict(gain_per_1000=[0, 1]))["gain_per_1000"]
        d["passes"] = dict(stake=bool(r["late_per_1000"][0] >= MARK * r["late_per_1000"][1] and r["final_per_1000"][0] >= 0 and r["changed"] > 0), early_end=bool(q[0] >= MARK * q[1] > 0))
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(d, indent=1), encoding="utf-8")
        return print(json.dumps(d, indent=1))
    from junqi.agent import CheckpointPolicy
    from guess_sampler import factory
    collect(CheckpointPolicy(a.what, "cuda", True, temperature=0.0, precision="bf16"), factory(), Path(a.out), a.minutes, a.boards, a.seed, max_blocks=a.blocks, early_only=a.early_only)


if __name__ == "__main__":
    main()
