"""Run the two fixed J2 panels only after the sealed tactical gate passes."""

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import mean
import sys

from verify import CONFIG, MODEL_SHA, ROOT, SEARCH, WORK, configuration, j1, passes_judgment
import c2_paired_evidence as c2
from arena_runner import Peer
from c2_paired_evidence import PLAYER, V3, build, labels, paired_interval
from chain_h_t1_regenerate import freeze_inputs
from p0_3c_certified_paired import score_bounds
from sprt import fixed, paired_blocks, sequential
from t1_live_panel import validate

PANEL = WORK / "v3-panel"
BINARY = PANEL / "c2_evidence_match.exe"
ARMS = {"belief": "flag-route-belief", "search": SEARCH}


def panel_inputs():
    record = j1.read(WORK / "judgment.json")
    if (not record["gates"]["judgment"] or not passes_judgment(record["judgment"]["t1"]) or
            record["model_sha256"]!=MODEL_SHA or record["config_sha256"]!=j1.digest(CONFIG)):
        raise ValueError("J2 judgment gate has not passed with this configuration")
    _, keys, baseline = freeze_inputs()
    if j1.digest(PLAYER)!=V3:
        raise ValueError("J2 frozen v3 hash differs")
    return list(dict.fromkeys((profile, seed) for profile, seed, _ in keys)), baseline


def configured_referee(command, folder):
    # The protocol runner keeps its sanitized environment for all v3 peers.
    launcher = ("import os,subprocess,sys; "
                "os.environ['JUNQI_SEARCH_CONFIG']=sys.argv[1]; "
                "sys.exit(subprocess.call(sys.argv[2:]))")
    return Peer([sys.executable, "-B", "-c", launcher, str(CONFIG), *command], folder)


def leg(profile, seed, seat, original):
    rules = ROOT / "config" / j1.PROFILES[profile]
    row = c2.play(BINARY, rules, seed, seat, SEARCH, PANEL, j1.PRIOR, live_audit=True)
    row.update(profile=profile, arm="search")
    validate(row, profile, seed, seat, "search", original, arms=ARMS, reference_arm="belief")
    fields = ("type", "profile", "seed", "focal", "arm", "policy", "result", "end_reason", "plies")
    return [{field: result[field] for field in fields} for result in (original, row)]


def block(index, out, heartbeat):
    keys, baseline = panel_inputs()
    profile, seed = keys[int(index)]
    c2.Peer = configured_referee
    with ThreadPoolExecutor(max_workers=4) as executor:
        games = [executor.submit(leg, profile, seed, seat, baseline[profile, seed, seat]) for seat in range(4)]
        for completed, game in enumerate(as_completed(games), 1):
            game.result()
            Path(heartbeat).write_text(json.dumps(dict(completed=completed)), encoding="ascii")
    rows = [row for game in games for row in game.result()]
    Path(out).write_bytes(b"".join(json.dumps(row, sort_keys=True).encode("ascii")+b"\n" for row in rows))


def summarize(rows):
    result = {}
    for profile in j1.PROFILES:
        blocks = {}
        for row in rows:
            if row["profile"]==profile:
                blocks.setdefault(row["seed"], []).append(row)
        diffs, truncated = paired_blocks(rows, "belief", "search", profile)
        if len(blocks)!=79 or len(diffs)!=79 or any(len(block)!=8 for block in blocks.values()):
            raise ValueError("J2 v3 panel retained a partial layout family")
        edges = []
        for block in blocks.values():
            base, search = (score_bounds([row for row in block if row["arm"]==arm]) for arm in ARMS)
            edges.append((search[0]-base[1], search[1]-base[0]))
        lows, highs = zip(*edges, strict=True)
        counts = {arm: Counter(labels(row)[0] for block in blocks.values() for row in block if row["arm"]==arm)
                  for arm in ARMS}
        result[profile] = dict(sprt=sequential(diffs), fixed=fixed(diffs), truncated=truncated,
                               counts=counts, score_delta_bounds=[mean(lows), mean(highs)],
                               score_ci95=[paired_interval(lows)[0], paired_interval(highs)[1]])
    return result


def panel():
    configuration()
    keys, _ = panel_inputs()
    PANEL.mkdir(parents=True, exist_ok=True)
    if not BINARY.exists():
        build(PANEL)
    pins = (CONFIG, BINARY, PLAYER, j1.PRIOR, j1.BB.MODEL, WORK / "judgment.json",
            ROOT / "docs/review_inputs/t1-live-panel.jsonl", *j1.RULES, *j1.OBSERVATIONS)
    spec = dict(program="tests/j2/panel.py", sha256=j1.digest(Path(__file__)),
                sources=["core", "observe", "belief", "strategy", "sim", "config", "tests/j2",
                         "tests/c2_evidence_match.cpp", "tests/c2_paired_evidence.py", "tests/t1_live_panel.py"],
                pins={str(path): j1.digest(path) for path in pins},
                command=["block", "{start}", "{output}", "{heartbeat}"],
                blocks=[dict(seed=seed, start=i, stop=i+1) for i, (_, seed) in enumerate(keys)],
                output_dir=str(PANEL), heartbeat="progress.json", timeout_seconds=3600, idle_seconds=240,
                retries=1, min_free_bytes=536870912, max_isolation_rate=0.02, max_consecutive_failures=2, canary_every=12)
    j1.freeze(PANEL / "spec.json", spec)
    run = j1.run(spec)
    if run["isolated"] or run["sealed"]!=len(keys):
        raise ValueError("J2 v3 panel contains unsealed blocks")
    rows = [json.loads(line) for index in range(len(keys))
            for line in (PANEL / f"block-{index:06d}.bin").read_bytes().splitlines()]
    result = summarize(rows)
    j1.atomic(PANEL / "aggregate.json", result)
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        if sys.argv[1:2]==["block"]:
            block(*sys.argv[2:])
        elif len(sys.argv)==1:
            panel()
        else:
            sys.exit(2)
    except Exception as issue:
        sys.exit(f"J2 v3 panel failed ({type(issue).__name__})")
