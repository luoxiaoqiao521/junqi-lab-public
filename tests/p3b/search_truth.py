"""DIAGNOSTIC ONLY (reads hidden truth): can DeepJunqi's one-step search convert information into wins?

usage: search_truth.py <checkpoint> <pairs> <seed0> --out FILE [--worlds-mode truth|rule] [--trigger uncertain|all]
                       [--opponent CKPT] [--device cuda] [--depth 8] [--max-candidates 8] [--worlds 8] [--rollouts 64]
                       [--smoke-plies N]

The searching team runs junqi.search.SearchPolicy over <checkpoint>. The other team plays <opponent> (default: the
same checkpoint) greedily. Layout protocol is tests/p3b/eval_dj.py's: judge.random_layouts(seed0 + i), first seat
(seed0 + i) % 4, passes on, two games per pair with the teams swapped.

--worlds-mode truth  every sampled world is the TRUE game (replay_world on the real layouts), so search sees perfect
                     information. Rollouts are greedy (temperature 0), so one world and one rollout per candidate.
                     This arm reads the hidden truth and must never be used as a player or a promotion candidate.
--worlds-mode rule   DJ's default rule-consistent world sampler (the deployable search), --worlds / --rollouts budget.
--trigger uncertain  search only when at least one of the top --max-candidates moves attacks a piece whose identity
                     (from the mover's view) leaves the combat result uncertain (junqi.search._combat_strata);
                     otherwise play the net's greedy move. --trigger all searches every decision.

Reading: score vs the same net greedy. truth < 0.54 -> DJ search cannot convert even perfect information (close the
search consumer of B1); truth >= 0.60 with rule near 0.50 -> world quality (belief) is the bottleneck.
Output: one JSON line per game (pair, our_team, plies, winner, score, searches, changed) appended to --out; rerunning
skips games already in the file. A summary line is printed (and appended) at the end.
"""
import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

from junqi import judge
from junqi.agent import CheckpointPolicy, four_dark_policy_inputs
from junqi.search import SearchPolicy, WorldSample, _combat_strata, information_state, replay_world


class TruthWorlds:
    """Same signature as junqi.search.sample_worlds; returns the true game replayed to the mover's state."""

    def __init__(self):
        self.layouts = None
        self.failures = 0

    def __call__(self, state, count, rng, *, max_attempts=None):
        games = []
        for _ in range(count):
            game = replay_world(state, self.layouts)
            if game is None:  # cannot happen if the trace is right; counted, never hidden
                self.failures += 1
                break
            games.append(game)
        return WorldSample(games, attempts=count, unsolved=0, rejected=count - len(games))


class TriggeredSearch:
    """SearchPolicy on uncertain-attack decisions only; the net's greedy move elsewhere."""

    def __init__(self, search, trigger):
        self.search = search
        self.trigger = trigger
        self.history_length = search.history_length
        self.searches = 0
        self.changed = 0

    def choose(self, state, rng):
        log_prior, _ = self.search._root(state, None)
        greedy = int(np.argmax(log_prior))
        if self.trigger == "uncertain":
            top = np.argsort(-log_prior)[: self.search.max_candidates]
            if not _combat_strata(state, state.step_actions[top]):
                return int(state.step_actions[greedy])
        probabilities, record = self.search.distribution(state, rng)
        index = int(np.argmax(probabilities))
        if record.get("searched"):
            self.searches += 1
            self.changed += index != greedy
        return int(state.step_actions[index])


def play(searcher, opponent, layouts, first, search_team, truth, rng, smoke_plies):
    g = judge.game_from_layouts(layouts, first=first, allow_pass=True, direction=1)
    if truth is not None:
        truth.layouts = np.asarray(judge.record(g)["layouts"], dtype=np.uint8)
    plies = 0
    while not g.done and not (smoke_plies and plies >= smoke_plies):
        if int(g.turn) % 2 == search_team:
            state = information_state(g, searcher.history_length)
            g.step(searcher.choose(state, rng), canonical=True)
        else:
            view, legal, steps = four_dark_policy_inputs(g, opponent.history_length)
            obs = {k: np.asarray(v)[None] for k, v in view.items()}
            act = opponent(obs, np.asarray(legal), np.array([0, len(legal)], np.int64), rng)
            g.step(int(steps[int(np.flatnonzero(np.asarray(legal) == act[0])[0])]), canonical=True)
        plies += 1
    return (int(g.winner) if g.done else -1), plies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint")
    ap.add_argument("pairs", type=int)
    ap.add_argument("seed0", type=int)
    ap.add_argument("--out", required=True)
    ap.add_argument("--opponent", default="")
    ap.add_argument("--worlds-mode", choices=("truth", "rule"), default="truth")
    ap.add_argument("--trigger", choices=("uncertain", "all"), default="uncertain")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--precision", default="bf16")
    ap.add_argument("--depth", type=int, default=8)
    ap.add_argument("--max-candidates", type=int, default=8)
    ap.add_argument("--worlds", type=int, default=8)
    ap.add_argument("--rollouts", type=int, default=64)
    ap.add_argument("--network-kl", type=float, default=0.05)
    ap.add_argument("--smoke-plies", type=int, default=0, help="test only: stop each game after N plies (scored 0.5)")
    a = ap.parse_args()
    if os.environ.get("OMP_NUM_THREADS"):
        import torch
        torch.set_num_threads(int(os.environ["OMP_NUM_THREADS"]))
    t0 = time.time()
    precision = a.precision if a.device != "cpu" else "fp32"
    net = CheckpointPolicy(a.checkpoint, a.device, True, temperature=0.0, precision=precision)
    opponent = net if not a.opponent else CheckpointPolicy(a.opponent, a.device, True, temperature=0.0,
                                                          precision=precision)
    truth = TruthWorlds() if a.worlds_mode == "truth" else None
    if truth is not None:  # perfect worlds + greedy rollouts: one world, one rollout per candidate
        budget = dict(worlds=1, rollouts=a.max_candidates)
    else:
        budget = dict(worlds=a.worlds, rollouts=a.rollouts)
    search = SearchPolicy(net, depth=a.depth, max_candidates=a.max_candidates, network_kl=a.network_kl,
                          prior_floor=0.01, greedy=True, belief=truth, **budget)
    searcher = TriggeredSearch(search, a.trigger)

    out = Path(a.out)
    done = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "pair" in row:
                done[(row["pair"], row["our_team"])] = row
    with out.open("a", encoding="utf-8") as fh:
        for i in range(a.pairs):
            seed = a.seed0 + i
            layouts = judge.random_layouts(seed)
            for team in (0, 1):
                if (seed, team) in done:
                    continue
                rng = np.random.default_rng([seed, team])
                before = (searcher.searches, searcher.changed)
                started = time.time()
                winner, plies = play(searcher, opponent, layouts, seed % 4, team, truth, rng, a.smoke_plies)
                score = 0.5 if winner < 0 else (1.0 if winner % 2 == team else 0.0)
                row = dict(pair=seed, our_team=team, plies=plies, winner=winner, score=score,
                           searches=searcher.searches - before[0], changed=searcher.changed - before[1],
                           seconds=round(time.time() - started, 1), mode=a.worlds_mode, trigger=a.trigger)
                done[(seed, team)] = row
                fh.write(json.dumps(row) + "\n")
                fh.flush()
                print(json.dumps(row), flush=True)
        rows = [done[(a.seed0 + i, t)] for i in range(a.pairs) for t in (0, 1) if (a.seed0 + i, t) in done]
        pairs = [(done[(a.seed0 + i, 0)]["score"] + done[(a.seed0 + i, 1)]["score"]) / 2 for i in range(a.pairs)
                 if (a.seed0 + i, 0) in done and (a.seed0 + i, 1) in done]
        searches = sum(r["searches"] for r in rows)
        summary = dict(stage="search_truth", checkpoint=a.checkpoint, opponent=a.opponent or a.checkpoint,
                       mode=a.worlds_mode, trigger=a.trigger, depth=a.depth, max_candidates=a.max_candidates,
                       budget=budget, games=len(rows), pairs=len(pairs),
                       score=float(np.mean(pairs)) if pairs else float("nan"),
                       se=float(np.std(pairs, ddof=1) / np.sqrt(len(pairs))) if len(pairs) > 1 else float("nan"),
                       searches=searches, changed_rate=sum(r["changed"] for r in rows) / max(1, searches),
                       truth_failures=truth.failures if truth else None, smoke_plies=a.smoke_plies or None,
                       minutes=round((time.time() - t0) / 60, 1))
        fh.write(json.dumps(summary) + "\n")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
