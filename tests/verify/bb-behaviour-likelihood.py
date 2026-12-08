"""Fit and evaluate BB on sealed panels. Only aggregate outputs are persisted."""

from collections import Counter, defaultdict
from hashlib import sha256
from importlib import import_module
import json
from math import isfinite
from pathlib import Path
from random import Random
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

from chain_h_factors import HUMAN_STATS, engine_games, human_games, native_rows, peak_memory
from frozen_gates import fixture_result, frozen_gates
from k2_diag import PER_INDEX, PLIES, RANKS

B1 = import_module("b1-bomb-value")
K1 = import_module("k1-seat-posterior")
WORK = ROOT / "build/bb-behaviour-likelihood"
MODEL = WORK / "model.json"
BASELINE = ROOT / "build/bb_k1_baseline.exe"
GROUPS = (7, 3, 3)
CELLS = sum(GROUPS)
WIDTH = len(PLIES)*len(RANKS)*CELLS
FOLDS = 5
METRICS = ("marshal_top1", "corps_top1", "bomb_top1", "big_pick")


def fold(game):
    return game.family % FOLDS if game.group == "human" else FOLDS


def batches(games):
    for start in range(0, len(games), 64):
        yield games[start:start+64]


def fields(line, index, game, width):
    parts = line.split()
    if tuple(map(int, parts[:3])) != (index, game.result, game.plies) or len(parts) != 3+width:
        raise ValueError("BB replay row metadata differs")
    return parts[3:]


def probabilities(counts):
    result = []
    for row_start in range(0, len(counts), CELLS):
        start = row_start
        masses = []
        for size in GROUPS:
            values = counts[start:start+size]
            masses.append(sum(values))
            result.extend((count+1)/(masses[-1]+size) for count in values)
            start += size
        if min(masses) != max(masses):
            raise ValueError("BB fit feature counts do not share denominators")
    return result


def fit(human, seals):
    counts = [[0]*WIDTH for _ in range(FOLDS)]
    for batch in batches(human):
        rows = native_rows(batch, B1.PRIOR, "--seat-posterior-bb-fit")
        for index, (line, game) in enumerate(rows):
            values = list(map(int, fields(line, index, game, WIDTH)))
            if min(values) < 0:
                raise ValueError("BB fit count below zero")
            acc = counts[fold(game)]
            for i, count in enumerate(values):
                acc[i] += count
    totals = list(map(sum, zip(*counts, strict=True)))
    held_out = [probabilities([a-b for a, b in zip(totals, omit, strict=True)]) for omit in counts]
    model = dict(version=1, seals=seals, weights=[*held_out, probabilities(totals)],
                 fold_games=[sum(fold(g)==k for g in human) for k in range(FOLDS)],
                 fold_families=[len({g.family for g in human if fold(g)==k}) for k in range(FOLDS)],
                 fold_pieces=[sum(row)//len(GROUPS) for row in counts])
    encoded = (json.dumps(model, sort_keys=True)+"\n").encode("ascii")
    if MODEL.exists() and MODEL.read_bytes() != encoded:
        raise ValueError("BB weights differ from the frozen fit")
    if not MODEL.exists():
        pending = MODEL.with_suffix(".tmp")
        pending.write_bytes(encoded)
        pending.replace(MODEL)
    return sha256(encoded).hexdigest()


class Group:
    def __init__(self):
        self.families = defaultdict(lambda: [[0.] * PER_INDEX for _ in PLIES])
        self.ns = ([], [], [])

    def add(self, family, blocks, timing):
        for acc, block in zip(self.families[family], blocks, strict=True):
            for i, value in enumerate(block):
                acc[i] += value
        for a, b in zip(timing[::2], timing[1::2], strict=True):
            if a or b:
                self.ns[0].append(a)
                self.ns[1].append(b)
                self.ns[2].append(b-a)

    def summarize(self):
        plies = [list(map(sum, zip(*(rows[i] for rows in self.families.values()), strict=True)))
                 for i in range(len(PLIES))]
        total = list(map(sum, zip(*plies, strict=True)))
        brier = [[sum(t[1+arm:1+2*len(RANKS):2])/t[0] for arm in range(2)] for t in [total, *plies]]
        by_ply = {ply: dict(pieces=int(t[0]), brier=b, big_pick=list(map(int, t[-3:])))
                  for ply, b, t in zip(PLIES, brier[1:], plies, strict=True)}
        def p99(samples):
            return sorted(samples)[(99*len(samples)+99)//100-1]/1e6
        times = list(map(p99, self.ns))
        return dict(by_ply=by_ply, brier_total=brier[0], families=len(self.families),
                    pick={name: self.bootstrap(1+2*len(RANKS)+j*3) for j, name in enumerate(METRICS)},
                    four_seat_p99_ms=dict(joint=times[0], behaviour=times[1],
                                         difference=times[1]-times[0], paired_delta=times[2]))

    def bootstrap(self, offset):
        blocks = [tuple(sum(row[i] for row in rows) for i in range(offset, offset+3))
                  for rows in self.families.values()]
        count, base, bb = map(sum, zip(*blocks, strict=True))
        pairs = [(n, b-a) for n, a, b in blocks]
        rng = Random(20261207)
        sampled = []
        for _ in range(2000):
            draw = rng.choices(pairs, k=len(pairs))
            n = sum(count for count, _ in draw)
            sampled.append(sum(delta for _, delta in draw)/n)
        sampled.sort()
        return dict(n=int(count), joint_hits=int(base), behaviour_hits=int(bb),
                    difference_pp=100*(bb-base)/count, ci95_pp=[100*sampled[50], 100*sampled[1949]])


def evaluate(games, model):
    groups = defaultdict(Group)
    for k, weights in enumerate(model["weights"]):
        if len(weights) != WIDTH or any(not 0 < w <= 1 for w in weights):
            raise ValueError("BB frozen weight support differs")
        prefix = " ".join(map(str, weights))+"\n"
        for batch in batches([g for g in games if fold(g)==k]):
            rows = native_rows(batch, B1.PRIOR, "--seat-posterior-bb", prefix=prefix)
            for index, (line, game) in enumerate(rows):
                width = len(PLIES)*PER_INDEX
                payload = fields(line, index, game, width+2*len(PLIES))
                values = list(map(float, payload[:width]))
                timing = list(map(int, payload[width:]))
                if not all(isfinite(v) and v>=0 for v in values) or min(timing)<0:
                    raise ValueError("BB replay returned invalid counters")
                blocks = [values[i:i+PER_INDEX] for i in range(0, width, PER_INDEX)]
                for name in ("human",) if k<FOLDS else ("t1", game.group):
                    groups[name].add(game.family, blocks, timing)
    return {name: group.summarize() for name, group in groups.items()}


def k1_bytes(games):
    """Compare all deterministic native verifier fields. Slots 9–24 are nanoseconds."""
    digest = sha256()
    for batch in batches(games):
        old = native_rows(batch, B1.PRIOR, "--seat-posterior", engine=BASELINE)
        new = native_rows(batch, B1.PRIOR, "--seat-posterior")
        for index, ((a, _), (b, game)) in enumerate(zip(old, new, strict=True)):
            K1.read_row(b, index, game)
            left, right = (line.split(b" ", 25) for line in (a, b))
            if left[:9]+left[25:] != right[:9]+right[25:]:
                raise ValueError("K1 deterministic verifier bytes changed")
            digest.update(b" ".join(right[:9]+right[25:])+b"\n")
    return digest.hexdigest()


def main(mode):
    started = perf_counter()
    WORK.mkdir(parents=True, exist_ok=True)
    B1.verify_trace_seal()
    human = list(human_games())
    seals = dict(human=json.loads(HUMAN_STATS.read_bytes())["seal"], t1=B1.TRACE_SHA,
                 panel=B1.PANEL_SHA, prior=B1.PRIOR_HASH)
    if len(human) != 913 or len({g.family for g in human}) != 913:
        raise ValueError("BB human panel incomplete")
    if mode == "fit":
        print(json.dumps(dict(model_sha256=fit(human, seals), seconds=perf_counter()-started,
                              python_peak_working_set_bytes=peak_memory())))
        return
    encoded = MODEL.read_bytes()
    model = json.loads(encoded)
    if model["seals"] != seals or model["version"] != 1 or len(model["weights"]) != FOLDS+1:
        raise ValueError("BB fit seal differs")
    games = human + list(engine_games(required=True))
    if Counter(g.group for g in games) != dict(human=913, dark=316, reveal=316):
        raise ValueError("BB evaluation panel incomplete")
    replay_start = perf_counter()
    groups = evaluate(games, model)
    replay_seconds = perf_counter()-replay_start
    if sum(p["pieces"] for p in groups["human"]["by_ply"].values()) != sum(model["fold_pieces"]):
        raise ValueError("BB fit and score populations diverged")
    if MODEL.read_bytes() != encoded:
        raise ValueError("BB fit changed during evaluation")
    k1 = k1_bytes(games)
    isolation = fixture_result("bb_isolation.exe")
    frozen = {name: row["pass"] for name, row in frozen_gates().items()}
    h = groups["human"]
    result = dict(groups=groups, model_sha256=sha256(encoded).hexdigest(), seals=seals,
                  main_gate=h["pick"]["big_pick"]["ci95_pp"][0]>0, brier_gate=h["brier_total"][1]<=h["brier_total"][0],
                  k1_deterministic_sha256=k1, isolation=isolation, frozen=frozen, new_games=0,
                  replay_seconds=replay_seconds, games_per_second=len(games)/replay_seconds,
                  seconds=perf_counter()-started, python_peak_working_set_bytes=peak_memory())
    pending = WORK / "aggregate.tmp"
    pending.write_text(json.dumps(result, sort_keys=True)+"\n", encoding="ascii")
    pending.replace(WORK / "aggregate.json")
    print(json.dumps(result, sort_keys=True))
    if not isolation["pass"] or len(frozen)!=11 or not all(frozen.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:] not in (["fit"], ["evaluate"]):
        raise SystemExit("usage: bb-behaviour-likelihood.py fit|evaluate")
    try:
        main(sys.argv[1])
    except Exception as error:
        raise SystemExit(f"BB failed ({type(error).__name__})") from None
