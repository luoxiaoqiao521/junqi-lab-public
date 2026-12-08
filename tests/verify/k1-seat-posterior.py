"""Score paired K1 predictions on sealed trajectories without writing per-game results."""

from collections import Counter, defaultdict
from importlib import import_module
import json
from math import isfinite
from pathlib import Path
from random import Random
from statistics import median
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

from b1_material_fit import RANKS
from chain_h_factors import HUMAN_STATS, engine_games, human_games, native_rows, peak_memory

B1 = import_module("b1-bomb-value")
WORK = ROOT / "build/k1-seat-posterior"
PLIES = (40, 80, 120, 160)
QUERIES = ("bomb_present", "marshal_present", "corps_present",
           *(f"mine_{k}" for k in range(4)), *(f"engineer_{k}" for k in range(4)), "engineer_fraction")
WIDTH = len(PLIES)*len(RANKS)*3
CAL_WIDTH = len(QUERIES)*2*10*4


def read_row(line, index, game):
    fields = line.split()
    if len(fields) != 25+WIDTH+CAL_WIDTH+2:
        raise ValueError("Unexpected K1 output width")
    header = list(map(int, fields[:25]))
    if header[:3] != [index, game.result, game.plies]:
        raise ValueError("K1 replay metadata mismatch")
    visited = [int(ply < game.plies) for ply in PLIES]
    if header[5:9] != visited or any(bool(t) != bool(v) for t, v in zip(
            header[9:25], (v for v in visited for _ in range(4)), strict=True)):
        raise ValueError("K1 snapshot coverage mismatch")
    values = list(map(float, fields[25:]))
    if any(not isfinite(value) or value < 0 for value in values):
        raise ValueError("Invalid K1 statistics")
    for offset in range(WIDTH, WIDTH+CAL_WIDTH, 40):
        if sum(values[offset:offset+40:4]) != header[4]:
            raise ValueError("K1 calibration denominator mismatch")
    return header, values


class Group:
    def __init__(self):
        self.games = 0
        self.families = defaultdict(lambda: [0, 0.])
        self.visited = [0] * 4
        self.seat_timings = [[] for _ in range(4)]
        self.decision_timings = []
        self.fallbacks = 0
        self.scored_seats = 0
        self.values = [0.]*(WIDTH+CAL_WIDTH+2)

    def add(self, family, header, values):
        self.games += 1
        self.fallbacks += header[3]
        self.scored_seats += header[4]
        for index, visited in enumerate(header[5:9]):
            if visited:
                times = header[9+4*index:13+4*index]
                self.visited[index] += 1
                self.decision_timings.append(sum(times))
                for arm, time in zip(self.seat_timings, times, strict=True):
                    arm.append(time)
        self.values = [a+b for a, b in zip(self.values, values, strict=True)]
        losses = values[:WIDTH]
        self.families[family][0] += int(sum(losses[::3]))
        self.families[family][1] += sum(losses[2::3])-sum(losses[1::3])


def estimate(count, independent, joint):
    return dict(n=int(count), independent=independent/count if count else None,
                joint=joint/count if count else None, difference=(joint-independent)/count if count else None)


def bootstrap(families):
    blocks = [(count, total) for count, total in families.values() if count]
    rng = Random(540826)
    estimates = []
    for _ in range(6000):
        sample = rng.choices(blocks, k=len(blocks))
        estimates.append(sum(total for _, total in sample)/sum(count for count, _ in sample))
    estimates.sort()
    return len(blocks), [estimates[150], estimates[5849]]


def quantiles(samples):
    samples = sorted(samples)
    return dict(n=len(samples), p50_ms=median(samples)/1e6,
                p99_ms=samples[(99*len(samples)+99)//100-1]/1e6)


def calibration(group):
    offset = WIDTH
    result = {}
    for query in QUERIES:
        result[query] = {}
        for arm in ("joint", "hard"):
            bins = []
            square = 0.
            for b in range(10):
                n, hits, mass, brier = group.values[offset:offset+4]
                bins.append(dict(bin=b, n=int(n), predicted=mass/n if n else None, observed=hits/n if n else None))
                offset += 4
                square += brier
            result[query][arm] = dict(brier=square/group.scored_seats, bins=bins)
    return result


def summarize(group):
    values = group.values[:WIDTH]
    cells = [tuple(values[i:i+3]) for i in range(0, WIDTH, 3)]
    overall = estimate(*map(sum, zip(*cells, strict=True)))
    families, interval = bootstrap(group.families)
    overall.update(ci95=interval, layout_families=families)
    return dict(games=group.games, reached=dict(zip(PLIES, group.visited, strict=True)), overall=overall,
                by_ply_and_rank={ply: {r: estimate(*cell) for r, cell in zip(
                    RANKS, cells[b*len(RANKS):(b+1)*len(RANKS)], strict=True)} for b, ply in enumerate(PLIES)},
                calibration=calibration(group), scored_enemy_seats=group.scored_seats,
                engineer_count_mse=dict(zip(("joint", "hard"), (value/group.scored_seats
                    for value in group.values[-2:]), strict=True)), matching_fallbacks=group.fallbacks,
                timing=dict(by_seat={i: quantiles(t) for i, t in enumerate(group.seat_timings)},
                            per_seat=quantiles(sum(group.seat_timings, [])), four_seats=quantiles(group.decision_timings)))


def main():
    start = perf_counter()
    B1.verify_trace_seal()
    groups = defaultdict(Group)
    games = list(human_games()) + list(engine_games(required=True))
    if Counter(g.group for g in games) != dict(human=913, dark=316, reveal=316):
        raise ValueError("Incomplete K1 panel")
    replay_start = perf_counter()
    for batch_start in range(0, len(games), 64):
        batch = games[batch_start:batch_start+64]
        for index, (line, game) in enumerate(native_rows(batch, B1.PRIOR, "--seat-posterior")):
            header, values = read_row(line, index, game)
            groups[game.group].add(game.family, header, values)
            if game.group != "human":
                groups["t1"].add(game.family, header, values)
    replay_seconds = perf_counter()-replay_start
    results = {source: summarize(group) for source, group in groups.items()}
    result = dict(new_games=0, bootstrap_draws=6000, nll_gate=all(
        results[source]["overall"]["ci95"][1] < 0 for source in ("human", "t1")), groups=results,
        prior_sha256=B1.PRIOR_HASH, t1_trace_sha256=B1.TRACE_SHA, t1_panel_sha256=B1.PANEL_SHA,
        human_sha256=json.loads(HUMAN_STATS.read_bytes())["seal"],
        replay_seconds=replay_seconds, replay_games_per_second=len(games)/replay_seconds,
        seconds=perf_counter()-start, python_peak_working_set_bytes=peak_memory())
    WORK.mkdir(parents=True, exist_ok=True)
    temporary = WORK / "aggregate.tmp"
    temporary.write_text(json.dumps(result, sort_keys=True)+"\n", encoding="ascii")
    temporary.replace(WORK / "aggregate.json")
    print(json.dumps(dict(gate=result["nll_gate"], overall={k: v["overall"] for k, v in results.items()},
                          replay_seconds=replay_seconds, new_games=0), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if isinstance(error, ValueError) and error.args:
            print(error.args[0], file=sys.stderr)
        raise SystemExit(f"K1 verification failed ({type(error).__name__})") from None
