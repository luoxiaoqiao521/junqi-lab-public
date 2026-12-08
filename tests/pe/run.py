"""Measure PE on sealed D1 inputs and emit only pooled results and diagnostics."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "d1"))
from run import BUILD, CFG, PANEL_SHA, PRIOR, PROFILES, RULES, trace_path, wire, panel_inputs
from chain_h_factors import HUMAN, human_games, peak_memory
from chain_h_t1_regenerate import setup
from frozen_gates import frozen_gates


NATIVE = BUILD / "pe_economy.exe"
BOOTSTRAP_SEED, REPLICATES = 194963, 2000
GROUPS = ("t1", "v3", "human")
TRACE_SHA = "d0db29eb1852022dfedee25adf1bb8cceb1896351f44574415b359c4391ba463"
TIMELINES = ("engineer_death_", "engineer_retired_", "guard_")


class EvidenceError(ValueError):
    """A fixed diagnostic that is safe to expose for sealed replay inputs."""


def require(condition, issue):
    if not condition:
        raise EvidenceError(issue)


def verify_inputs():
    locked, _ = setup()
    digest = sha256()
    for profile in PROFILES:
        for seed in locked["seeds"]:
            for focal in range(4):
                digest.update(sha256(trace_path(profile, seed, focal).read_bytes()).digest())
    require(digest.hexdigest() == TRACE_SHA, "frozen trace digest differs")


def inputs():
    for row in panel_inputs():
        tag = "D" if row["profile"] == "dark" else "R"
        header = (row["seed"], row["opening"], row["first"])
        events = (number for event in row["events"] for number in event)
        yield tag, row["seed"], row["focal"], row["result"], row["plies"], (*header, *events)
    for game in human_games():
        yield "G", game.family, None, game.result, game.plies, (*game.wire[1:4], game.wire[-1])


def native_rows():
    meta, requests = [], []
    for seq, (source, family, focal, result, plies, body) in enumerate(inputs()):
        meta.append((source, family, focal, result, plies))
        requests.append(wire((source, seq, result, plies, *body)))
    outputs = subprocess.run([NATIVE, *RULES], input=b"".join(requests),
                             capture_output=True, timeout=180)
    require(outputs.returncode == 0, "native replay rejected input")
    for seq, ((source, family, focal, result, plies), line) in enumerate(
            zip(meta, outputs.stdout.splitlines(), strict=True)):
        index, ending, length, *seats = json.loads(line)
        require((index, ending, length) == (seq, result, plies) and len(seats) == 4,
                "native replay shape differs")
        require(sum(row.get("turns", (0, 0))[0] for row in seats) == plies,
                "seat hand counts do not cover replay")
        yield source, family, focal, result, plies, seats


def add_game(block, seats):
    attacks = 0
    for row in seats:
        attacks += row.get("attack_no_engineer", (0, 0))[1]
        for name, (count, total) in row.items():
            if name.startswith(("no_gain_", "bomb_", "assist_", *TIMELINES[:2])) or name == "engineer_next_probe":
                require(0 <= count <= total, "bounded native metric outside its denominator")
            block[name][0] += count
            block[name][1] += total
    require(attacks in (0, 1), "more than one first attack in a game")
    block["attack_games"][0] += attacks
    block["attack_games"][1] += 1


def collect():
    families = {name: defaultdict(lambda: defaultdict(lambda: [0, 0])) for name in GROUPS}
    games, plies, outcomes, bombs = Counter(), Counter(), defaultdict(Counter), defaultdict(Counter)
    for source, family, focal, result, length, seats in native_rows():
        games[source] += 1
        plies[source] += length
        outcomes[source][result] += 1
        if focal is None:
            groups = {"human": seats}
        else:
            groups = {"t1": [seats[focal]], "v3": [row for s, row in enumerate(seats) if s != focal]}
        for name, rows in groups.items():
            add_game(families[name][family], rows)
            if name != "v3":
                for row in rows:
                    bombs[source].update(dict(enumerate(row.get("bomb_large", (0, 0)))))
    require(games == {"D": 316, "R": 316, "G": 913} and
            plies == {"D": 56299, "R": 57334, "G": 186742}, "replay totals differ from H2")
    require(sum(o[3] for o in (outcomes["D"], outcomes["R"])) == 11 and
            sum(o[4] for o in (outcomes["D"], outcomes["R"])) == 2 and outcomes["G"][3] == 46,
            "outcomes differ from D1")
    require({name: len(blocks) for name, blocks in families.items()} == {"t1": 79, "v3": 79, "human": 913},
            "layout family counts differ from H2")
    require(families["t1"].keys() == families["v3"].keys(), "panel families do not pair")
    require(bombs == {"D": {0: 71, 1: 339}, "R": {0: 74, 1: 321}, "G": {0: 1949, 1: 3642}},
            "large bomb labels differ from B1")
    for blocks in families.values():
        for block in blocks.values():
            for engineers in range(7):
                for mines in range(4):
                    block[f"attack_joint_{engineers}_{mines}"][1] = block["attack_engineers"][1]
            block["bomb_other"] = [block["bomb_large"][1]-block["bomb_large"][0], block["bomb_large"][1]]
    return families, dict(games=games, plies=plies, outcomes=outcomes,
                          b1_labels={k: [v[0], v[1]] for k, v in bombs.items()})


def weights(size, rng):
    indices = range(size)
    rows = []
    for _ in range(REPLICATES):
        counts = [0]*size
        for index in rng.choices(indices, k=size):
            counts[index] += 1
        rows.append(counts)
    return rows


def estimate(rows, draws):
    count, total = map(sum, zip(*rows, strict=True))
    active = [(i, n, d) for i, (n, d) in enumerate(rows) if d]
    fractions = []
    for draw in draws:
        n = d = 0
        for i, count_i, total_i in active:
            w = draw[i]
            n += w*count_i
            d += w*total_i
        fractions.append(n/d if d else None)
    return dict(numerator=count, denominator=total, estimate=count/total if total else None,
                families_with_denominator=len(active), **interval(fractions)), fractions


def interval(fractions):
    observed = sorted(value for value in fractions if value is not None)
    n = len(observed)
    # Late rounds with insufficient at-risk blocks can be undefined in a resample.
    bounds = [observed[int(.025*n)], observed[n-1-int(.025*n)]] if n >= .95*len(fractions) else None
    return dict(ci95=bounds, bootstrap_defined=n)


def differences(values, samples):
    gaps = {}
    for name in ("v3", "human"):
        a, b = values["t1"]["estimate"], values[name]["estimate"]
        estimate = a-b if a is not None and b is not None else None
        differences = [x-y if x is not None and y is not None else None
                       for x, y in zip(samples["t1"], samples[name], strict=True)]
        stats = interval(differences)
        bounds = stats["ci95"]
        gaps[name] = dict(estimate=estimate, excludes_zero=bool(bounds and bounds[0]*bounds[1]>0), **stats)
    return gaps


def summarize(families):
    rng = Random(BOOTSTRAP_SEED)
    panel, human = weights(len(families["t1"]), rng), weights(len(families["human"]), rng)
    resamples = dict(t1=panel, v3=panel, human=human)
    blocks = {name: [rows[key] for key in sorted(rows)] for name, rows in families.items()}
    keys = set().union(*(block.keys() for group in blocks.values() for block in group))
    counts = {k: {name: sum(row.get(k, (0, 0))[0] for row in group) for name, group in blocks.items()}
              for k in ("turns", "engineer_next_censored")}
    metrics = {}
    for key in sorted(keys-counts.keys()):
        values, samples = {}, {}
        for name, group in blocks.items():
            rows = [block.get(key, (0, 0)) for block in group]
            values[name], samples[name] = estimate(rows, resamples[name])
        metrics[key] = dict(sources=values, t1_minus=differences(values, samples))
    return metrics, counts


def main():
    start = perf_counter()
    verify_inputs()
    families, coverage = collect()
    metrics, counts = summarize(families)
    elapsed = perf_counter()-start
    gates = frozen_gates()
    passed = len(gates) == 11 and all(row["pass"] for row in gates.values())
    hashes = {path.name: sha256(path.read_bytes()).hexdigest()
              for path in (NATIVE, BUILD / "junqi.exe", PRIOR, *RULES,
                           CFG / "observation.json", CFG / "observation-reveal.json")}
    hashes.update(human_seal=sha256(HUMAN.read_bytes()).hexdigest(), panel=PANEL_SHA, traces=TRACE_SHA)
    result = dict(schema_version=1, bootstrap_seed=BOOTSTRAP_SEED, bootstrap_replicates=REPLICATES,
                  gates=dict(coverage=True, seals=True, b1_labels=True, native_fixture=True, frozen=passed),
                  coverage=coverage,
                  frozen=gates, metrics=metrics, counts=counts, sha256=hashes, new_games=0,
                  replay_and_bootstrap_seconds=elapsed, python_peak_bytes=peak_memory())
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except EvidenceError as error:
        raise SystemExit(f"PE verification failed ({error})") from None
    except Exception as error:
        raise SystemExit(f"PE verification failed ({type(error).__name__})") from None
