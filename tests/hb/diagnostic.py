"""Measure disagreement inside the frozen J2 search without playing continuation games."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
import json
from pathlib import Path
from random import Random
import subprocess

import recount
from j2 import verify as j2

KEYS = ("roots", "engaged", "multiworld", "best_differs", "comparable_pv", "pv_differs",
        "same_view_pv", "private_pv_differs")


def replay_inputs(source, target):
    recount.local_assets(source)
    j2.j1.WORK = recount.bl.J1
    j2.j1.HUMAN = recount.h1.HUMAN
    j2.j1.PRIOR = recount.t1.PRIOR
    j2.j1.B1.WORK = recount.t1.WORK
    j2.j1.BB.MODEL = source / "build/bb-behaviour-likelihood/model.json"
    j2.WORK = target.parent
    j2.CONFIG = j2.WORK / "j2-search-config.txt"
    env = j2.configuration()
    j2.j1.B1.verify_trace_seal()
    frozen = j2.j1.WORK / "roots.json"
    if j2.j1.digest(frozen) != j2.ROOTS_SHA:
        raise ValueError("HB frozen J2 roots differ")
    plan = j2.j1.read(frozen)
    panel = j2.j1.read(j2.j1.WORK / "panel.json")
    if (plan["header"] != panel["header"] or
            [j2.j1.digest(path) for path in j2.j1.RULES] != plan["header"]["rules"] or
            [j2.j1.digest(path) for path in j2.j1.OBSERVATIONS] != plan["header"]["observation"] or
            j2.j1.digest(j2.j1.HUMAN) != plan["header"]["input_hashes"]["human"] or
            j2.j1.digest(j2.j1.PRIOR) != j2.j1.PRIOR_HASH):
        raise ValueError("HB diagnostic input configuration differs")
    selected = defaultdict(list)
    for game, ply, *_ in plan["roots"]:
        selected[int(game)].append(ply)
    return selected, env, panel["games"]


def work(selected, metadata):
    for game_id, game in j2.j1.games(0, j2.j1.TOTAL):
        if metadata[str(game_id)] != [game.group, game.family, game.result, game.plies]:
            raise ValueError("HB frozen J2 replay metadata differs")
        if game_id not in selected:
            continue
        plies = sorted(selected[game_id])
        fold = j2.j1.BB.fold(game)
        wire = recount.bl.wire((game.wire[0], game_id, game.result, game.plies, fold,
                                 len(plies), *plies, *game.wire[1:4], *game.wire[6:]))
        yield game.group, game.family, len(plies), wire


def native(exe, environment, cases):
    process = subprocess.run([exe, *j2.j1.RULES, "--hb-j2", j2.j1.PRIOR], env=environment,
                             input=b"".join(case[-1] for case in cases), capture_output=True, timeout=1200)
    if process.returncode:
        raise ValueError("HB diagnostic referee rejected a frozen replay")
    return cases, list(map(json.loads, process.stdout.splitlines()))


def interval(rows, numerator, denominator):
    cells = [(row[KEYS.index(numerator)], row[KEYS.index(denominator)]) for row in rows]
    events, eligible = map(sum, zip(*cells, strict=True))
    estimates = []
    rng = Random(j2.j1.SEED)
    for _ in range(j2.DRAWS):
        sample = rng.choices(cells, k=len(cells))
        hits, total = map(sum, zip(*sample, strict=True))
        if total:
            estimates.append(hits / total)
    estimates.sort()
    ci = [estimates[int((len(estimates) - 1) * p)] for p in (.025, .975)] if estimates else None
    return dict(events=events, eligible=eligible, ci95=ci)


def diagnose(source, exe, output):
    selected, environment, metadata = replay_inputs(source, output)
    print(f"HB J2 verified {sum(map(len, selected.values()))} frozen roots", flush=True)
    cohorts = defaultdict(lambda: defaultdict(lambda: [0] * len(KEYS)))
    with ThreadPoolExecutor(max_workers=6) as pool:
        for index, wave in enumerate(batched(batched(work(selected, metadata), 8), 6), 1):
            for cases, counts in pool.map(lambda batch: native(exe, environment, batch), wave):
                for (group, family, count, _), row in zip(cases, counts, strict=True):
                    if len(row) != len(KEYS) or row[0] != count or any(not 0 <= n <= count for n in row):
                        raise ValueError("HB diagnostic coverage differs")
                    tally = cohorts[group][family]
                    for i, value in enumerate(row):
                        tally[i] += value
            if index % 5 == 0:
                print(f"HB J2 completed {index} replay batches", flush=True)
    result = {}
    for name, families in cohorts.items():
        rows = list(families.values())
        result[name] = dict(zip(KEYS, map(sum, zip(*rows, strict=True)), strict=True))
        result[name]["intervals"] = dict(
            best=interval(rows, "best_differs", "multiworld"),
            principal_variation=interval(rows, "pv_differs", "comparable_pv"),
            private_variation=interval(rows, "private_pv_differs", "same_view_pv"))
    if sum(row["roots"] for row in result.values()) != sum(map(len, selected.values())):
        raise ValueError("HB diagnostic did not cover all frozen roots")
    return dict(format=1, root_sha256=j2.ROOTS_SHA, config_sha256=j2.j1.digest(j2.CONFIG),
                executable_sha256=recount.bl.digest(exe), frozen_roots=sum(map(len, selected.values())),
                groups=result)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("exe", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = diagnose(args.source.resolve(), args.exe.resolve(), args.output.resolve())
        with args.output.open("x", encoding="ascii", newline="\n") as out:
            json.dump(result, out, sort_keys=True, indent=2)
            out.write("\n")
    except Exception as error:
        raise SystemExit(f"HB diagnostic failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()
