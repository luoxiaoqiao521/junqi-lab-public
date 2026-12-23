"""Search over whole own-seat plans instead of single moves (TACTICS-plan-search).

DeepJunqi's search forces only the first move; the rest of the rollout is the network's habit. Here a candidate is a
sequence of up to PLAN own moves. No tactic is scored or named: plans are proposed by the network's own sampled play
and compared only by win value.
  1 propose  each candidate first move is rolled out in the selection worlds, own seat sampled, everyone else greedy
  2 select   the best proposals per first move are replayed as fixed scripts in ALL selection worlds (a plan may not use
             knowledge of one world); the best mean wins
  3 verify   the finalists and the network's own line are replayed in fresh worlds, paired by world. The network's move
             is replaced only if the paired gain exceeds MARGIN standard errors and MIN_GAIN.
A script step is cancelled for good (the network takes over) once it is illegal or its target square is no longer in the
state (empty / occupied) it had when the plan was made.

probe: plan_search.py probe <checkpoint> --games N --seed S --out FILE [--minutes M]
  positions: greedy self-play on human-train layouts, decisions where a top-8 move attacks a piece of uncertain identity.
  Arms: rule24 / belief24 (DeepJunqi search, 24 plies, rule or belief-v4 worlds), plan24 (this file, belief worlds),
  truth24 (positive control: DeepJunqi search in the true world; reads hidden truth, never a player).
  Score: from the true position every arm's line is played out by the network at all seats, minus the network's own line.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from junqi import CELLS, NO_ACTION, PASS_ACTION, SEATS, judge
from junqi.agent import CheckpointPolicy, four_dark_batch_policy_inputs, pad_legal, select_rows
from junqi.search import BeliefSampler, SearchPolicy, WorldSample, _combat_strata, _outcome_value, information_state, replay_world, sample_worlds

V4 = "D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt"
PLAN, DEPTH, MARGIN, MIN_GAIN = 6, 24, 1.0, 0.02


def simulate(policy, games, seat, first, direction, depth, forced=None, script=None, occ=None, explore=None, rng=None):
    """Roll games forward with the network at every seat. Row arrays: seat (whose plan it is), first (absolute first seat).
    forced: first move now. script/occ [rows, PLAN]: later own moves and the expected occupancy of their target.
    explore: rows whose own moves are sampled at temperature 1. Returns (value for seat's team, own moves, their occ)."""
    n = len(games)
    b = judge.batch_from_games(games)
    if forced is not None:
        b.step(np.asarray(forced, np.int32), canonical=True)
    seat, first = np.broadcast_to(seat, n), np.broadcast_to(first, n)
    leaf, used = np.zeros(n), np.zeros(n, int)
    seq, seen = np.full((n, PLAN), -1, np.int64), np.zeros((n, PLAN), bool)
    alive = np.full(n, script is not None)
    for step in range(depth):
        obs = b.observe(history_limit=policy.history_length, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            break
        ids, off = b.legal_actions(canonical=True)
        rows, rid, roff = select_rows(obs, ids, off, act)
        actor = (first[act] - obs["global"][act, 11]) % SEATS
        mrows, mids = four_dark_batch_policy_inputs(rows, rid, direction)
        _, logits, value = policy.predict(mrows, mids, roff)
        if step == depth - 1:
            leaf[act] = np.where(actor % 2 == seat[act] % 2, 1.0, -1.0) * _outcome_value(value, 0.0)
            break
        pad = pad_legal(rid, roff)
        logits = np.asarray(logits, np.float64)
        own = actor == seat[act]
        if explore is not None:
            r = np.flatnonzero(own & explore[act] & (used[act] < PLAN))
            logits[r] += rng.gumbel(size=(len(r), logits.shape[1]))
        move = pad[np.arange(len(act)), logits.argmax(1)]
        for j in np.flatnonzero(own):
            i, k = act[j], used[act[j]]
            if k >= PLAN:
                continue
            if alive[i]:
                a = script[i, k]
                ok = a >= 0 and a in pad[j]
                if ok and a < PASS_ACTION:
                    ok = bool(obs["cells"][i, a % CELLS, 1] >= 0) == bool(occ[i, k])
                if ok:
                    move[j] = a
                else:
                    alive[i] = False
            seq[i, k] = move[j]
            seen[i, k] = move[j] < PASS_ACTION and obs["cells"][i, move[j] % CELLS, 1] >= 0
            used[i] += 1
        x = np.full(n, NO_ACTION, np.int32)
        x[act] = move
        b.step(x, canonical=True)
    g = b.observe(history_limit=0)["global"]
    end = np.where(g[:, 5] < 0, 0.0, np.where(g[:, 5] == seat % 2, 1.0, -1.0))
    return np.where(g[:, 4] != 0, end, leaf), seq, seen


class PlanSearch:
    def __init__(self, policy, belief, *, candidates=5, proposals=2, finalists=3, worlds=8, depth=DEPTH):
        self.policy, self.belief = policy, belief
        self.c, self.p, self.f, self.w, self.depth = candidates, proposals, finalists, worlds, depth
        self.history_length = max(policy.history_length, getattr(belief, "history_length", 0))
        self.root = SearchPolicy(policy, greedy=True)

    def _run(self, state, worlds, first_moves, scripts, occs, **kw):
        """All (line, world) combinations; returns values [lines, worlds]."""
        L, W = len(first_moves), len(worlds)
        v, s, o = simulate(self.policy, worlds * L, state.seat, state.first, state.direction, self.depth,
                           np.repeat(first_moves, W), None if scripts is None else np.repeat(scripts, W, 0),
                           None if occs is None else np.repeat(occs, W, 0), **kw)
        return v.reshape(L, W), s.reshape(L, W, -1), o.reshape(L, W, -1)

    def choose(self, state, rng):
        """Returns (first move, script, occ, info). script is all -1 when the network's own line is kept."""
        lp, _ = self.root._root(state, None)
        top = np.argsort(-lp)[: self.c]
        top = top[np.exp(lp[top]) >= min(0.01, np.exp(lp[top[0]]))]
        moves = np.asarray(state.step_actions)[top].astype(np.int64)
        none, empty = np.full(PLAN, -1, np.int64), np.zeros(PLAN, bool)
        keep = (int(moves[0]), none, empty)
        W = self.belief(state, 2 * self.w, rng).games
        if len(W) < 4:
            return (*keep, dict(worlds=len(W)))
        A, B = W[: len(W) // 2], W[len(W) // 2:]
        v, s, o = self._run(state, A, moves, None, None, explore=np.ones(len(moves) * len(A), bool), rng=rng)
        lines = []
        for i in range(len(moves)):
            got = set()
            for j in np.argsort(-v[i], kind="stable"):
                key = tuple(s[i, j])
                if key not in got and len(got) < self.p:
                    got.add(key)
                    lines.append((i, s[i, j], o[i, j]))
        first = np.array([moves[i] for i, _, _ in lines])
        S, O = np.stack([x for _, x, _ in lines]), np.stack([x for _, _, x in lines])
        v2, _, _ = self._run(state, A, first, S, O)
        order = np.argsort(-v2.mean(1))[: self.f]
        # line 0 = the network's own move and own continuation (no script)
        v3, _, _ = self._run(state, B, np.r_[moves[0], first[order]], np.vstack([none[None], S[order]]), np.vstack([empty[None], O[order]]))
        d = v3[1:] - v3[0]
        gain, se = d.mean(1), d.std(1, ddof=1) / np.sqrt(d.shape[1])
        k = int(np.argmax(gain - MARGIN * se))
        info = dict(worlds=len(W), gain=float(gain[k]), se=float(se[k]), select_gain=float(v2.mean(1)[order[k]] - v2[[i for i, l in enumerate(lines) if l[0] == 0]].mean()))
        if gain[k] > MIN_GAIN and gain[k] > MARGIN * se[k]:
            return int(first[order[k]]), S[order[k]], O[order[k]], dict(info, override=True)
        return (*keep, dict(info, override=False))


class Truth:
    layouts = None

    def __call__(self, state, count, rng, *, max_attempts=None):
        g = replay_world(state, self.layouts)
        return WorldSample([g] if g is not None else [], 1, 0, 0 if g is not None else 1)


def selfplay(policy, layouts, first):
    """Greedy self-play in one batch; the canonical actions of each game."""
    b = judge.batch_from_games([judge.game_from_layouts(x, first=f, allow_pass=True, direction=1) for x, f in zip(layouts, first)])
    lines = [[] for _ in layouts]
    while True:
        obs = b.observe(history_limit=policy.history_length, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            return lines
        ids, off = b.legal_actions(canonical=True)
        rows, rid, roff = select_rows(obs, ids, off, act)
        _, logits, _ = policy.predict(rows, rid, roff)
        x = np.full(len(layouts), NO_ACTION, np.int32)
        x[act] = pad_legal(rid, roff)[np.arange(len(act)), logits.argmax(1)]
        b.step(x, canonical=True)
        for i in act:
            lines[i].append(int(x[i]))


def summarize(rows, arms):
    out = {}
    for a in arms:
        r = [x for x in rows if a in x["diff"]]
        by = {}
        for x in r:
            by.setdefault(x["game"], []).append(x["diff"][a])
        v = np.array([[sum(z), len(z)] for z in by.values()], float)
        n = sum(x["n_arms"].get(a, 0) for x in rows)
        if len(v) < 2:
            out[a] = dict(positions=n, changed=len(r))
            continue
        bi = np.random.default_rng(0).integers(len(v), size=(1000, len(v)))
        out[a] = dict(positions=n, changed=len(r), mean=round(v[:, 0].sum() / v[:, 1].sum(), 3),
                      se=round(float((v[bi, 0].sum(1) / v[bi, 1].sum(1)).std()), 3),
                      better=sum(x["diff"][a] > 0 for x in r), worse=sum(x["diff"][a] < 0 for x in r))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("probe",))
    ap.add_argument("checkpoint")
    ap.add_argument("--games", type=int, default=100)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--every", type=int, default=11)
    ap.add_argument("--arms", default="rule24,belief24,plan24,truth24")
    a = ap.parse_args()
    t0 = time.time()
    net = CheckpointPolicy(a.checkpoint, "cuda", True, temperature=0.0, precision="bf16")
    v4, truth = BeliefSampler.load(V4, "cuda", precision="bf16"), Truth()
    base = dict(depth=DEPTH, max_candidates=8, prior_floor=0.01, greedy=True)
    plain = dict(rule24=SearchPolicy(net, worlds=8, rollouts=64, belief=sample_worlds, **base),
                 belief24=SearchPolicy(net, worlds=8, rollouts=64, belief=v4, **base),
                 truth24=SearchPolicy(net, worlds=1, rollouts=8, belief=truth, **base))
    plan = PlanSearch(net, v4)
    arms = a.arms.split(",")
    pool = np.asarray(json.load(open("D:/junqi-lab/data/derived/layouts-dj/human-train.json"))["layouts"], np.uint8)
    secs, rows, jobs = {k: 0.0 for k in arms}, [], []
    none, empty = np.full(PLAN, -1, np.int64), np.zeros(PLAN, bool)
    fh = open(a.out, "a", encoding="utf-8")

    def flush():
        if not jobs:
            return
        v, _, _ = simulate(net, [j["game"] for j in jobs], np.array([j["seat"] for j in jobs]), np.array([j["first"] for j in jobs]),
                           1, 700, np.array([j["move"] for j in jobs]), np.stack([j["script"] for j in jobs]), np.stack([j["occ"] for j in jobs]))
        ref = {j["row"]: x for j, x in zip(jobs, v) if j["arm"] == "net"}
        for j, x in zip(jobs, v):
            if j["arm"] != "net":
                rows[j["row"]]["diff"][j["arm"]] = float(x - ref[j["row"]])
        for r in sorted({j["row"] for j in jobs}):
            fh.write(json.dumps(rows[r]) + "\n")
        fh.flush()
        jobs.clear()

    rng = np.random.default_rng(a.seed)
    seeds = [a.seed + i for i in range(a.games)]
    deals = [pool[np.random.default_rng(s).choice(len(pool), 4, replace=False)] for s in seeds]
    lines = selfplay(net, deals, [s % 4 for s in seeds])
    print("self-play", a.games, "games", round(time.time() - t0), "s", flush=True)
    for gi, s in enumerate(seeds):
        if time.time() - t0 > 60 * a.minutes:
            break
        g = judge.game_from_layouts(deals[gi], first=s % 4, allow_pass=True, direction=1)
        truth.layouts = np.asarray(judge.record(g)["layouts"], np.uint8)
        wait = int(rng.integers(a.every))
        for ply, move in enumerate(lines[gi]):
            wait -= 1
            if wait <= 0 and not g.done:
                state = information_state(g, plan.history_length)
                lp, _ = plan.root._root(state, None)
                if len(lp) > 1 and _combat_strata(state, np.asarray(state.step_actions)[np.argsort(-lp)[:8]]):
                    wait = a.every
                    move = int(state.step_actions[int(np.argmax(lp))])
                    row = dict(game=s, ply=ply, seat=int(g.turn), diff={}, n_arms={}, info={})
                    rows.append(row)
                    todo = [("net", move, none, empty)]
                    for k in arms:
                        t = time.time()
                        if k == "plan24":
                            m, sc, oc, info = plan.choose(state, rng)
                            row["info"] = info
                        else:
                            q, _ = plain[k].distribution(state, rng)
                            m, sc, oc = int(state.step_actions[int(np.argmax(q))]), none, empty
                        secs[k] += time.time() - t
                        row["n_arms"][k] = 1
                        if m != move or sc[0] >= 0:
                            todo.append((k, m, sc, oc))
                    copy = judge.replay(**judge.record(g)) if len(todo) > 1 else None
                    jobs += [dict(row=len(rows) - 1, arm=k, move=m, script=sc, occ=oc, game=copy, seat=int(g.turn),
                                  first=int(state.first)) for k, m, sc, oc in todo if copy is not None]
                    if len(jobs) >= 192:
                        flush()
            g.step(int(lines[gi][ply]), canonical=True)
        if gi % 5 == 4:
            print(gi + 1, "games", len(rows), "positions", round(time.time() - t0), "s", json.dumps(summarize(rows, arms)), flush=True)
    flush()
    print(json.dumps(dict(stage="plan_probe", games=gi + 1, positions=len(rows), seconds=round(time.time() - t0),
                          sec_per_position={k: round(x / max(1, len(rows)), 2) for k, x in secs.items()}, arms=summarize(rows, arms))), flush=True)


if __name__ == "__main__":
    main()
