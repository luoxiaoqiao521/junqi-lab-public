"""Why does our model lose? Play fast games first, then review the lost ones (register row REVIEW-loss-causes, user 2026-12-22).

usage: loss_review.py run --out FILE.jsonl [--deals 60] [--seed 132000] [--every 6] [--playouts 16] [--minutes 60]
       loss_review.py summary FILE.jsonl
       loss_review.py selftest            summary on invented data, then games of a fast stand-in network (CPU, under a minute)
Diagnostic: it reads the judge's truth and is never a player.
Games: djh1 vs gen18118, both play their top move, no search; deals of human-eval.json, each twice with the teams swapped.
Review: lost games only, every EVERY-th own decision with 2 or more moves of prior >= 0.02. The played move and up to 3 alternatives are
each played to the end PLAYOUTS times (each side its own network, sampled at temperature 0.5) on two kinds of board:
  truth  the real board                 guess  boards drawn by our guesser from what the seat can see
Playouts are split in two halves: half A picks the move, half B scores it, so picking the luckiest move earns nothing.
  hindsight  gain on the real board of the move picked on the real board
  judgement  gain on the real board of the move picked on the guessed boards: the seat could have found it with today's guesses
  hidden     hindsight - judgement: lost because pieces were not known. NOT split into "clue missed" and "nobody could know": that needs a
             better guesser as a third kind of board
Gains are in games (0 .. 1) per reviewed decision; SE clustered by game. Rule, fixed before the run: a cause counts if it is >= 2 SE above 0
over 300 or more decisions; hindsight below 2 SE = NO DECISION. If only hindsight counts, no single cause is named.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
STAGES = ((0, 60), (60, 130), (130, 200), (200, 9999))


def team_that_won(observed, first):
    """Absolute winner team, -1 = draw. A canonical observation counts teams from the FIRST seat, so with first seat 1 or 3 the two teams are
    swapped (bug of 2026-12-22, found by session f121c8: half of all results were read backwards)."""
    w = np.asarray(observed).astype(int)
    return np.where(w < 0, -1, (w + np.asarray(first)) % 2)


def playouts(nets, games, forced, first, rng, temperature=0.5):
    """Winner team of each game (-1 = draw) after the forced move; nets[t] plays both seats of team t."""
    from junqi import NO_ACTION, SEATS, judge
    from junqi.agent import four_dark_batch_policy_inputs, pad_legal, select_rows
    n, first = len(games), np.asarray(first)
    b = judge.batch_from_games(games)
    b.step(np.asarray(forced, np.int32), canonical=True)
    while True:
        obs = b.observe(history_limit=nets[0].history_length, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            return team_that_won(obs["global"][:, 5], first)
        ids, off = b.legal_actions(canonical=True)
        actor = (first[act] - obs["global"][act, 11]) % SEATS
        x = np.full(n, NO_ACTION, np.int32)
        for t in (0, 1):
            part = act[actor % 2 == t]
            if part.size:
                rows, rid, roff = select_rows(obs, ids, off, part)
                mrows, mids = four_dark_batch_policy_inputs(rows, rid, 1)
                lg = np.asarray(nets[t].predict(mrows, mids, roff)[1], np.float64)
                if temperature:
                    lg = lg + temperature * rng.gumbel(size=lg.shape)
                x[part] = pad_legal(rid, roff)[np.arange(len(part)), lg.argmax(1)]
        b.step(x, canonical=True)


def greedy_games(nets, layouts, first):
    """Games in one batch, every seat plays its network's top move; layouts [n, 4, 25]. Returns (canonical actions per game, winner teams)."""
    from junqi import NO_ACTION, SEATS, judge
    from junqi.agent import pad_legal, select_rows
    first = np.asarray(first)
    lines = [[] for _ in first]
    b = judge.batch_from_games([judge.game_from_layouts(x, first=int(f), allow_pass=True, direction=1) for x, f in zip(layouts, first)])
    while True:
        obs = b.observe(history_limit=256, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            return lines, team_that_won(obs["global"][:, 5], first)
        ids, off = b.legal_actions(canonical=True)
        actor = (first[act] - obs["global"][act, 11]) % SEATS
        x = np.full(len(first), NO_ACTION, np.int32)
        for t in (0, 1):
            q = act[actor % 2 == t]
            if q.size:
                rows, rid, roff = select_rows(obs, ids, off, q)
                x[q] = pad_legal(rid, roff)[np.arange(len(q)), np.asarray(nets[t].predict(rows, rid, roff)[1]).argmax(1)]
        b.step(x, canonical=True)
        for i in act:
            lines[i].append(int(x[i]))


def fast_games(nets_of, jobs):
    """Greedy games on search_match.deal, one batch per team assignment: [(seed, team, canonical actions, winner team)]."""
    from junqi import SEATS
    from search_match import deal
    out = []
    for team in (0, 1):
        part = [s for s, t in jobs if t == team]
        if part:
            lines, won = greedy_games(nets_of(team), [deal(s) for s in part], [s % SEATS for s in part])
            out += [(s, team, ln, int(w)) for s, ln, w in zip(part, lines, won)]
    return out


def review(nets, ours, guess, seed, team, line, a, rng):
    """One row per reviewed decision; truth and guess hold [move][playout] results for our team, the played move first."""
    from junqi import SEATS, judge
    from junqi.search import SearchPolicy, information_state
    from search_match import deal
    root = SearchPolicy(ours, greedy=True)
    g = judge.game_from_layouts(deal(seed), first=seed % SEATS, allow_pass=True, direction=1)
    rows, jobs, wait = [], [], int(rng.integers(a.every))
    for ply, act in enumerate(line):
        if int(g.turn) % 2 == team and ply >= a.after:
            wait -= 1
            if wait < 0:
                s = information_state(g, 256)
                p = np.exp(root._root(s, None)[0])
                moves = np.asarray(s.step_actions)
                alt = [int(moves[i]) for i in np.argsort(-p) if p[i] >= 0.02 and int(moves[i]) != act][:3]
                if alt:
                    wait = a.every - 1
                    boards = guess(s, a.playouts, rng).games
                    if len(boards) == a.playouts:
                        copy = judge.record(g)
                        for kind in ("truth", "guess"):
                            for m in [int(act)] + alt:
                                for k in range(a.playouts):
                                    jobs.append((len(rows), kind, judge.replay(**copy) if kind == "truth" else judge.replay(**judge.record(boards[k])), m))
                        rows.append(dict(game=seed, team=team, ply=ply, seat=int(g.turn), moves=[int(act)] + alt, truth=[], guess=[]))
        g.step(int(act), canonical=True)
    res = []
    for k in range(0, len(jobs), 1024):
        part = jobs[k:k + 1024]
        res += list(playouts(nets, [j[2] for j in part], [j[3] for j in part], np.full(len(part), seed % SEATS), rng, a.temperature))
    score = np.array([.5 if w < 0 else float(w == team) for w in res])
    for i, r in enumerate(rows):
        for kind in ("truth", "guess"):
            r[kind] = score[[q for q, j in enumerate(jobs) if j[0] == i and j[1] == kind]].reshape(len(r["moves"]), a.playouts).tolist()
    return rows


def gains(r):
    """(hindsight, judgement) of one decision: picked on one half, scored on the other, both ways round."""
    T, G = np.array(r["truth"]), np.array(r["guess"])
    n, out = T.shape[1], []
    for A, B in ((slice(0, None, 2), slice(1, None, 2)), (slice(1, None, 2), slice(0, None, 2))):
        v = T[:, B].mean(1)
        out.append((v[T[:, A].mean(1).argmax()] - v[0], v[G[:, A].mean(1).argmax()] - v[0]))  # both pick with equally many playouts
    return np.mean(out, 0)


def mean_se(x, game):
    m = x.mean()
    return float(m), float(np.sqrt(sum(((x - m)[game == q].sum()) ** 2 for q in np.unique(game))) / len(x))


def summary(rows):
    x, game = np.array([gains(r) for r in rows]), np.array([r["game"] for r in rows])
    ply, win = np.array([r["ply"] for r in rows]), np.array([np.mean(r["truth"][0]) for r in rows])
    cols = dict(hindsight=x[:, 0], judgement=x[:, 1], hidden=x[:, 0] - x[:, 1])
    out = dict(decisions=len(rows), games=len(np.unique(game)), all={k: [round(z, 4) for z in mean_se(v, game)] for k, v in cols.items()}, stages={})
    for lo, hi in STAGES:
        q = (ply >= lo) & (ply < hi)
        if q.sum() > 1:
            out["stages"][f"{lo}-{hi}"] = dict(n=int(q.sum()), win_chance_with_played_move=round(float(win[q].mean()), 3),
                                               **{k: [round(z, 4) for z in mean_se(v[q], game[q])] for k, v in cols.items()})
    ok = {k: m >= 2 * se and m > 0 for k, (m, se) in out["all"].items()}
    out["verdict"] = ("NO DECISION" if len(rows) < 300 or not ok["hindsight"] else
                      " and ".join(k for k in ("judgement", "hidden") if ok[k]) or "real loss of value, no single cause proven")
    return out


class Fast:
    """Stand-in network for the self-test: fixed scores per move, so games are quick, legal and repeatable."""
    history_length, name = 256, "fast"

    def __init__(self, key):
        self.key = key

    def predict(self, observation, ids, offsets):
        from junqi.agent import pad_legal
        pad = np.asarray(pad_legal(ids, offsets))
        real = np.arange(pad.shape[1]) < np.diff(offsets)[:, None]
        return pad, np.where(real, (pad.astype(np.int64) * self.key % 1009) / 400, -1e9), np.zeros(len(pad))


def run(a, nets=None):
    from junqi.agent import CheckpointPolicy
    from guess_sampler import GuessSampler
    from search_match import BASE, OUTSIDE
    ours, them = nets or [CheckpointPolicy(p, "cuda", True, temperature=0.0, precision="bf16") for p in (BASE, OUTSIDE["gen18118"])]
    nets_of = lambda team: (ours, them) if team == 0 else (them, ours)
    t0, out = time.time(), Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {(r["game"], r["team"]) for r in map(json.loads, open(out, encoding="utf-8"))} if out.exists() else set()
    games = fast_games(nets_of, [(s, t) for s in range(a.seed, a.seed + a.deals) for t in (0, 1)])
    lost = [z for z in games if z[3] == 1 - z[1]]
    with open(out.with_suffix(".games.jsonl"), "w", encoding="utf-8") as f:  # for reviews that need no network, e.g. missed flag attacks
        f.writelines(json.dumps(dict(seed=s, team=t, line=ln, winner=w)) + "\n" for s, t, ln, w in games)
    print(len(games), "games", len(lost), "lost", round(time.time() - t0), "s", flush=True)
    guess, n = GuessSampler(), len(done)
    for seed, team, line, _ in lost:
        if (seed, team) in done or time.time() - t0 > 60 * a.minutes:
            continue
        rows = review(nets_of(team), ours, guess, seed, team, line, a, np.random.default_rng([seed, team, 9]))
        with open(out, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        n += 1
        print(n, "lost games reviewed,", len(rows), "decisions,", round(time.time() - t0), "s", flush=True)
    return games, nets_of


def judge_check():
    """fast_games() and playouts() against the judge, one game at a time, for every first seat: same moves, same winner."""
    from junqi import SEATS, judge
    from junqi.agent import pad_legal
    from search_match import deal
    a, b = Fast(7919), Fast(6007)
    nets_of = lambda team: (a, b) if team == 0 else (b, a)
    decided = set()
    for seed, team, line, w in fast_games(nets_of, [(s, t) for s in range(132900, 132912) for t in (0, 1)]):
        g = judge.game_from_layouts(deal(seed), first=seed % SEATS, allow_pass=True, direction=1)
        at = len(line) // 2
        for ply, m in enumerate(line):
            obs = judge.observe_for(g, int(g.turn), history_limit=1, canonical=True)
            ids = np.asarray(g.legal_actions(canonical=True))
            own = nets_of(team)[int(g.turn) % 2].predict(obs, ids, np.array([0, len(ids)]))[1][0]
            assert int(ids[int(np.argmax(own[:len(ids)]))]) == m, "another network moved here than the seat's own"
            if ply == at:
                assert list(playouts(nets_of(team), [judge.replay(**judge.record(g))], [m], [seed % SEATS], np.random.default_rng(0), 0)) == [w]
            g.step(int(m), canonical=True)
        real = -1 if int(g.winner) < 0 else int(g.winner) % 2
        assert g.done and real == w, (seed % SEATS, real, w)
        if w >= 0:
            decided.add(seed % SEATS)
    assert decided == {0, 1, 2, 3}, decided
    print("winner and movers agree with the judge for all four first seats", flush=True)


def selftest():
    rng = np.random.default_rng(0)

    def fake(truth, guess, n=600, k=24):
        return [dict(game=i // 10, ply=100, truth=(rng.random((3, k)) < np.array(truth)[:, None]).astype(float).tolist(),
                     guess=(rng.random((3, k)) < np.array(guess)[:, None]).astype(float).tolist()) for i in range(n)]
    even = [.4, .4, .4]
    assert summary(fake(even, even))["verdict"] == "NO DECISION"                      # luck alone must not look like a mistake
    assert summary(fake([.3, .6, .3], [.3, .6, .3]))["all"]["judgement"][0] > .2      # found with the guesses: judgement
    s = summary(fake([.3, .6, .3], [.6, .02, .6]))                                    # good only on the real board: hidden pieces
    assert s["verdict"] == "hidden" and s["all"]["judgement"][0] < .03, s
    assert summary(fake([.3, .6, .3], [.3, .6, .3], n=100))["verdict"] == "NO DECISION"  # too few decisions
    print("summary ok", flush=True)
    judge_check()
    import os
    import tempfile
    os.environ["GUESS_DEVICE"] = "cpu"
    from junqi import SEATS, judge
    from search_match import deal
    with tempfile.TemporaryDirectory() as d:
        a = argparse.Namespace(out=f"{d}/x.jsonl", deals=1, seed=132900, every=10 ** 6, playouts=2, minutes=5, temperature=0.5, after=0)
        games, nets_of = run(a, (Fast(7919), Fast(6007)))
    for seed, team, line, w in games:  # with top moves the play-out from any position must end like the game itself
        g = judge.game_from_layouts(deal(seed), first=seed % SEATS, allow_pass=True, direction=1)
        for m in line[:-20]:
            g.step(m, canonical=True)
        assert list(playouts(nets_of(team), [g], [line[-20]], [seed % SEATS], rng, 0)) == [w], (seed, team, w)
    print("play-outs repeat the real endings", flush=True)
    from guess_sampler import GuessSampler
    seed, team, line, _ = games[0]
    a.every, a.after = 1, len(line) - 8
    rows = review(nets_of(team), nets_of(team)[team], GuessSampler(), seed, team, line, a, rng)
    assert rows and all(np.shape(r[k]) == (len(r["moves"]), 2) and r["seat"] % 2 == team for r in rows for k in ("truth", "guess"))
    summary(rows)
    print("selftest ok,", len(rows), "decisions reviewed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "summary", "selftest"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--deals", type=int, default=60)
    ap.add_argument("--seed", type=int, default=132000)
    ap.add_argument("--every", type=int, default=6)
    ap.add_argument("--playouts", type=int, default=16)
    ap.add_argument("--temperature", type=float, default=0.5)
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--after", type=int, default=0, help="review only from this ply on")
    a = ap.parse_args()
    if a.mode == "summary":
        print(json.dumps(summary([json.loads(x) for x in open(a.file, encoding="utf-8")]), indent=1))
    elif a.mode == "selftest":
        selftest()
    else:
        run(a)
