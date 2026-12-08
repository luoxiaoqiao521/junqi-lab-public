"""Compare frozen seat choices through one native replay measurement path."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
from hashlib import sha256
import json
from statistics import mean
import subprocess
import sys
from time import perf_counter

from chain_h_t1_regenerate import PROFILES, ROOT, WORK, check_row, freeze_inputs, load_trace, trace_path
from c2_paired_evidence import paired_interval
from c3_human_layout_prior import peak_memory


HUMAN = ROOT / "data/derived/chain-h/teacher.jsonl.gz"
HUMAN_STATS = HUMAN.with_name("h1-aggregate.json")
ENGINE = ROOT / "build/chain_h_factors.exe"
RESULTS = WORK / "h2-factors.json"
KEYS = ("formation", "recognition", "probe", "bomb", "flag", "partner")
FORMATIONS = ("formation_left", "formation_right")
COUNTERS = KEYS + FORMATIONS


@dataclass(frozen=True)
class Game:
    group: str
    family: int
    focal: int | None
    result: int
    plies: int
    wire: tuple


def human_games():
    data = HUMAN.read_bytes()
    stats = json.loads(HUMAN_STATS.read_bytes())
    if sha256(data).hexdigest() != stats["seal"]:
        raise ValueError("H1 teacher seal changed")
    for case in map(json.loads, gzip.decompress(data).splitlines()):
        wire = tuple(case[key] for key in ("first", "ccw", "reveal_profile", "result", "plies", "tape"))
        yield Game("human", case["family"], None, case["result"], case["plies"], ("G", *wire))


def engine_games(required):
    _, keys, expected = freeze_inputs()
    for profile, seed, focal in keys:
        file = trace_path(profile, seed, focal)
        if not file.is_file() and not required:
            continue
        trace = load_trace(file)
        check_row(trace, expected[profile, seed, focal])
        wire = tuple(trace[key] for key in ("seed", "opening", "first", "result", "plies"))
        events = (value for event in trace["events"] for value in event)
        yield Game(profile, seed, focal, trace["result"], trace["plies"],
                   ("R" if profile == "reveal" else "D", *wire, *events))


def native_rows(games, *extra, engine=ENGINE, prefix=""):
    request = [" ".join(map(str, (game.wire[0], i, *game.wire[1:]))) for i, game in enumerate(games)]
    checks = [ROOT / "config/ruleset.json", *(ROOT / "config" / PROFILES[key] for key in ("dark", "reveal"))]
    completed = subprocess.run([engine, *checks, *extra], input=(prefix+"\n".join(request)+"\n").encode("ascii"),
                               capture_output=True, timeout=180)
    if completed.returncode:
        raise ValueError(f"native factors rejected a trace: {completed.stderr.decode('ascii', 'replace').strip()}")
    outputs = completed.stdout.splitlines()
    if len(outputs) != len(games):
        raise ValueError("missing native game counters")
    return zip(outputs, games, strict=True)


def native_counts(games):
    for i, (line, game) in enumerate(native_rows(games)):
        seq, result, plies, *values = map(int, line.split())
        width = len(COUNTERS)*2
        if (seq, result, plies) != (i, game.result, game.plies) or len(values) != 4*width:
            raise ValueError("native factor result mismatch")
        rows = [dict(zip(COUNTERS, zip(values[start:start+width:2], values[start+1:start+width:2], strict=True),
                         strict=True)) for start in range(0, len(values), width)]
        if any(not 0 <= hits <= chances for row in rows for hits, chances in row.values()):
            raise ValueError("native factor counters invalid")
        yield game, rows


def totals(pairs):
    hits, chances = 0, 0
    for numerator, denominator in pairs:
        hits += numerator
        chances += denominator
    return dict(hits=hits, chances=chances, rate=hits/chances if chances else None)


def collect(games):
    counts, plies = Counter(), Counter()
    families = defaultdict(set)
    unpaired, association = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for game, rows in native_counts(games):
        counts[game.group] += 1
        plies[game.group] += game.plies
        families[game.group].add(game.family)
        chosen = rows if game.focal is None else [rows[game.focal]]
        for key in COUNTERS:
            unpaired[game.group][key].extend(row[key] for row in chosen)
        if game.group != "human" or game.result not in (1, 2):
            continue
        winner = game.result-1
        for key in KEYS:
            win, loss = (totals(rows[seat][key] for seat in (side, side+2))["rate"]
                         for side in (winner, 1-winner))
            if win is not None and loss is not None:
                association[key][game.family].append(win-loss)
    return counts, plies, {group: len(ids) for group, ids in families.items()}, unpaired, association


def compare(games):
    counts, plies, families, dataset, pairs = collect(games)
    rates = {key: {group: totals(dataset[group][key]) for group in ("human", "reveal", "dark")}
             for key in KEYS}
    holes = {group: dict(hits=0, chances=0, rate=None) for group in ("human", "reveal", "dark")}
    rates["counterfactual_value"] = holes
    association = {}
    for key in KEYS:
        differences = [mean(observations) for observations in pairs[key].values()]
        association[key] = dict(games=sum(map(len, pairs[key].values())), families=len(differences),
                                difference_pp=100*mean(differences) if differences else None,
                                interval_pp=[100*limit for limit in paired_interval(differences)]
                                if len(differences) >= 2 else None)
    association["counterfactual_value"] = dict(games=0, families=0, difference_pp=None, interval_pp=None)
    gaps = {}
    for key, values in rates.items():
        human = values["human"]["rate"]
        gaps[key] = {group: 100*(human-values[group]["rate"])
                     if human is not None and values[group]["rate"] is not None else None
                     for group in ("reveal", "dark")}
    order = sorted(gaps, key=lambda key: -abs(gaps[key]["reveal"])
                   if gaps[key]["reveal"] is not None else float("inf"))
    orientations = {group: {key: totals(dataset[group][key]) for key in FORMATIONS}
                    for group in ("human", "reveal", "dark")}
    return dict(counts=counts, total_plies=plies, layout_families=families, formation_orientation=orientations,
                rates=rates, gaps_pp=gaps, ranking=order,
                human_decided_association=association)


def run(require_all):
    started = perf_counter()
    games = list(human_games()) + list(engine_games(require_all))
    results = compare(games)
    results.update(seconds=perf_counter()-started, python_peak_working_set_bytes=peak_memory(),
                   new_evaluation_games=0)
    if require_all:
        temporary = RESULTS.with_suffix(".tmp")
        temporary.write_text(json.dumps(results, sort_keys=True)+"\n", encoding="ascii")
        temporary.replace(RESULTS)
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--available", action="store_true", help="smoke-check the currently available traces")
    args = parser.parse_args()
    try:
        print(json.dumps(run(not args.available), sort_keys=True))
    except Exception as error:
        if isinstance(error, ValueError):
            print(str(error), file=sys.stderr)
        raise SystemExit(f"factors failed ({type(error).__name__})") from None
