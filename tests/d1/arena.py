"""Generate D1 trajectories with the existing arena and compact its samples."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sim"))
from selfplay_arena_samples import read_samples

BUILD = ROOT / "build"
WORK = BUILD / "d1"
CFG = ROOT / "config"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
T1 = "flag-route-belief"
EVIDENCE = "flag-route-evidence"
HEURISTIC = "heuristic-3-all"
ARMS = {
    "t1-prior": ([T1]*4, PRIOR),
    "t1-none": ([T1]*4, "none"),
    "heuristic-3": ([HEURISTIC]*4, "none"),
    "mixed": ([T1, EVIDENCE]*2, PRIOR),
}


def observation_signature(cells):
    value = 14695981039346656037
    for seat, rank in cells:
        cell = 0 if seat < 0 else 1 + seat*13 + rank+1
        value = ((value ^ cell)*1099511628211) & ((1 << 64)-1)
    return value


def compact(source, directory, game):
    meta, rows = read_samples(directory / f"{game['index']}.jqas")
    if (meta["result"], meta["plies"]) != (game["result"], game["plies"]):
        raise ValueError("arena sample settlement mismatch")
    events = []
    for row in rows:
        selected = row["actions"][row["selected"]]
        gap = max(sum(a[2:]) for a in row["actions"])-sum(selected[2:])
        events.append([row["seat"], *selected[:2], row["quiet_clock"], row["revealed_flags"],
                       observation_signature(row["cells"]), gap])
    return dict(game, version=1, source=source, **{k: v for k, v in meta.items()
                if k.endswith("_hash")}, actions=events)


def generate(source, offset, count):
    policies, prior = ARMS[source]
    seed = 1700000+offset
    path = WORK / f"{source}-{offset:03d}.jsonl"
    if path.exists():
        raise FileExistsError("D1 arena block already exists")
    with TemporaryDirectory(dir=WORK) as scratch:
        directory = Path(scratch) / "samples"
        cmd = [BUILD / "junqi.exe", "selfplay-arena", str(seed), str(count),
               CFG / "ruleset-selfplay.json", CFG / "observation.json",
               *policies, "--prior", prior, "--threads", "12", "--samples", directory]
        results = list(map(json.loads, subprocess.check_output(cmd, timeout=1070).splitlines()))
        if len(results) != count:
            raise ValueError("arena block incomplete")
        pending = path.with_suffix(".partial")
        with pending.open("x", encoding="ascii", newline="\n") as output:
            for i, game in enumerate(results):
                if (game["index"], int(game["seed"]), game["policies"]) != (i, seed+i, policies):
                    raise ValueError("arena block identity mismatch")
                output.write(json.dumps(compact(source, directory, game))+"\n")
        pending.rename(path)
    print(source, offset, count, flush=True)


if __name__ == "__main__":
    offset = int(sys.argv[1])
    for source in sys.argv[2:] or ARMS:
        generate(source, offset, min(20, 200-offset))
