"""Local, append-only evidence. Never echo layouts, traces or other private input."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import itertools
import json
import os
import re
from pathlib import Path
import subprocess
import time
from build import ROOT, EXE

CFG = ROOT / "config/forge.json"
HOME = ROOT / "data/derived/forge"
RUN = os.environ.get("FG_RUN", "rv2-hour4")
if not re.fullmatch("[a-z0-9_-]+", RUN):
    raise ValueError("invalid run name")
OUT = HOME / RUN
LAYOUTS = ROOT / "data/derived/layout-lib/layouts.txt"
C = json.loads(CFG.read_bytes())
RULES = ROOT / C["rules"]
OBS = ROOT / C["observation"]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache
def metadata():
    OUT.mkdir(parents=True, exist_ok=True)
    if digest(LAYOUTS) != C["layout_sha256"]:
        raise ValueError("Layout library fingerprint differs")
    return dict(schema=1, config_hash=digest(CFG), rules_hash=digest(RULES), observation_hash=digest(OBS),
                layout_hash=C["layout_sha256"], program=digest(EXE),
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())


def invoke(*args, stdin="", config=CFG, exe=EXE):
    result = subprocess.run([exe, config, *map(str, args)], input=stdin, text=True, cwd=ROOT,
                            capture_output=True, timeout=max(1, float(os.environ["FG_DEADLINE"])-time.monotonic()))
    if result.returncode:
        raise RuntimeError(f"native {args[0]} failed: exit {result.returncode}, {result.stderr[:200]}")
    return list(map(json.loads, result.stdout.splitlines()))


def rows(path):
    if not path.is_file():
        return
    with path.open(encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def append(path, data):
    with path.open("a", encoding="utf8", newline="\n") as f:
        for row in data:
            f.write(json.dumps({**metadata(), **row}, separators=(",", ":"), allow_nan=False) + "\n")


def parallel(items, function, store):
    deadline = float(os.environ["FG_DEADLINE"])

    def run_if_time(item):
        if deadline - time.monotonic() < 90:
            raise TimeoutError("block nearly full, resume at next unsaved item")
        return function(item)

    # Consume in input order, but refill each lane as soon as it finishes a short game.
    with ThreadPoolExecutor(C["workers"]) as pool:
        results = pool.map(run_if_time, items)
        for completed, (item, result) in enumerate(zip(items, results, strict=True), 1):
            store(item, result)
            if completed % C["workers"] == 0 or completed == len(items):
                print(f"completed {completed}/{len(items)}", flush=True)


def matches(tag):
    if tag == "aa":
        return [(d, t, "v5rt") for d in range(C["first_aa"], C["first_aa"] + C["aa_deals"]) for t in (0, 1)]
    first = C["first_replay"]
    return [(d, t, b) for b in ("v4", "v3") for d in range(first, first+C["replay_deals"]) for t in (0, 1)]


def references(b):
    filename = {"v3": "final-v5-v3", "v4": "final-v5-v4"}[b]
    data = list(rows(ROOT / f"build/arena/runs/{filename}.jsonl"))
    result = {(r["deal"], r["a_team"]): r for r in data}
    if len(result) != len(data) or len(data) != 200:
        raise ValueError("duplicate or missing reference pair")
    return result


def verify_game(g):
    if g["B"] == "v5rt":
        return
    ref = references(g["B"])[g["deal"], g["a_team"]]
    fields = ("deal", "layouts", "first", "A", "B", "a_team", "result", "end", "plies", "a_score")
    for key in fields:
        if g[key] != ref[key]:
            raise ValueError(f"replay mismatch {g['B']} deal {g['deal']} team {g['a_team']} field {key}")


def generate(tag, schedule=None):
    path = OUT / f"active-{tag}.jsonl"
    done = set()
    for g in rows(path):
        verify_game(g)
        if any(g[k] != v for k, v in metadata().items() if k != "revision"):
            raise ValueError("mixed engine or configuration")
        done.add((g["deal"], g["a_team"], g["B"]))

    def game(item):
        d, t, b = item
        return invoke("play", d, t, "v5rt", b, C["nodes"], C["nodes"])[0]

    def save(item, result):
        verify_game(result)
        append(path, [dict(result, seed=item[0], event=len(done))])
        done.add(item)

    todo = [x for x in matches(tag) if x not in done]
    for label, block in itertools.groupby(todo, lambda x: "S" if x[2]=="v4" and schedule and x[0]<=schedule else x[2]):
        batch = list(block)
        started = time.monotonic()
        parallel(batch, game, save)
        append(OUT / "timings.jsonl", [dict(label=label, seed=batch[0][0], event=len(done),
               games=len(batch), wall_seconds=time.monotonic()-started)])


if __name__ == "__main__":
    from measure import sequential, bins
    metadata()
    stop = sequential("S", bins(references("v4").values()))["pairs"]
    for name in ("aa", "reproduction"):
        generate(name, stop)
