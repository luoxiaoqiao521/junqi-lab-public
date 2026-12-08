"""Replay sealed T1 traces or one arena sample batch with the native diagnostic."""

from argparse import REMAINDER, ArgumentParser
from hashlib import sha256
from itertools import batched
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "sim")]
from chain_h_t1_regenerate import PANEL, PANEL_SHA, POLICY, PROFILES, check_row, load_trace
from selfplay_arena_samples import read_samples

EXE = ROOT / "build/r2_repetition.exe"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def packet(fields):
    return " ".join(map(str, fields))


def emit(command, games, source, rules, observation, output):
    program = digest(EXE)
    rules_hash = digest(rules)
    obs_hash = digest(observation)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        for chunk in batched(games, 16):
            rows = "\n".join(row for _, _, _, row in chunk) + "\n"
            done = subprocess.run([EXE, *command], input=rows, capture_output=True, text=True,
                                  cwd=ROOT, check=False, timeout=240)
            if done.returncode:
                raise SystemExit(f"R2 native replay failed: {done.stderr.strip()}")
            for (index, seed, artifact, _), line in zip(chunk, done.stdout.splitlines(), strict=True):
                row = json.loads(line)
                if row["index"] != index:
                    raise ValueError("R2 game order differs")
                record = dict(version=1, source=source, seed=seed, trajectory_sha256=artifact,
                              program_sha256=program, rules_sha256=rules_hash,
                              observation_sha256=obs_hash, **row)
                stream.write(json.dumps(record, sort_keys=True) + "\n")


def arena_games(settlement, samples):
    for row in map(json.loads, settlement.read_bytes().splitlines()):
        index, seed = row["index"], int(row["seed"])
        path = samples / f"{index}.jqas"
        header, turns = read_samples(path)
        if (header["result"], header["plies"]) != (row["result"], row["plies"]):
            raise ValueError("arena sample and settlement differ")
        fields = (index, seed, header["rules_hash"], header["observation_hash"], header["prior_hash"],
                  row["plies"], row["result"], row["first"])
        lines = [packet(fields)]
        for turn in turns:
            start, end, *_ = turn["actions"][turn["selected"]]
            lines.append(packet((turn["seat"], turn["revealed_flags"], turn["quiet_clock"], start, end,
                                 *(value for pair in turn["cells"] for value in pair))))
        yield index, seed, digest(path), "\n".join(lines)


def panel_games(traces, profile, offset, limit):
    if digest(PANEL) != PANEL_SHA:
        raise ValueError("frozen T1 settlement digest differs")
    selected = [row for row in map(json.loads, PANEL.read_bytes().splitlines())
                if row["profile"] == profile and row["policy"] == POLICY]
    for index, reference in enumerate(selected[offset:offset + limit], offset):
        seed, focal = reference["seed"], reference["focal"]
        path = traces / f"{profile}-{seed}-{focal}-belief.jsonl.gz"
        row = load_trace(path)
        check_row(row, reference)
        head = packet((index, seed, row["opening"], row["first"], row["result"], row["plies"]))
        yield index, seed, digest(path), "\n".join([head, *map(packet, row["events"])])


def main():
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    arena = modes.add_parser("arena")
    arena.add_argument("settlement", type=Path)
    arena.add_argument("samples", type=Path)
    arena.add_argument("output", type=Path)
    arena.add_argument("arena_args", nargs=REMAINDER)
    panel = modes.add_parser("panel")
    panel.add_argument("traces", type=Path)
    panel.add_argument("output", type=Path)
    panel.add_argument("profile", choices=PROFILES)
    panel.add_argument("--offset", type=int, default=0)
    panel.add_argument("--limit", type=int, default=316)
    options = parser.parse_args()
    if options.mode == "arena":
        args = options.arena_args
        if len(args) < 8:
            parser.error("arena requires SEED COUNT RULES OBS S0 S1 S2 S3")
        emit(["arena", *args], arena_games(options.settlement, options.samples), "arena",
             Path(args[2]), Path(args[3]), options.output)
    else:
        if not 0 <= options.offset < 316 or not 1 <= options.limit <= 316 - options.offset:
            parser.error("panel range must be within one 316-game profile")
        rules = ROOT / "config" / PROFILES[options.profile]
        observation = ROOT / "config" / ("observation-reveal.json" if options.profile == "reveal"
                                         else "observation.json")
        games = panel_games(options.traces, options.profile, options.offset, options.limit)
        emit(["panel", rules], games, options.profile, rules, observation, options.output)


if __name__ == "__main__":
    main()
