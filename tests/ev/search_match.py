"""Paired, resumable EV matches on the registered V5 layout library."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from statistics import median
import subprocess
from time import monotonic

from build import ENGINE, HERE, ROOT
from run import digest, fingerprint, positive_int, read, require, write_report
from statistics_ev import LOOKS, NORMAL, boundary_constant, estimate

TREATMENT = "v5-value"


def engine_command(cfg, spec, seed, operation):
    return [ENGINE, ROOT / cfg["rules"], operation, str(seed), spec["base"], TREATMENT,
            ROOT / cfg["search"], str(spec["nodes"])]


def preflight(cfg, spec, seeds, deadline):
    for seed in seeds:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return False
        try:
            subprocess.run(engine_command(cfg, spec, seed, "match-check"), cwd=ROOT,
                           check=True, timeout=remaining)
        except subprocess.TimeoutExpired:
            return False
    return True


def collect(cfg, spec, seeds, path, pins, lanes, deadline):
    def play(seed):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return None
        try:
            data = subprocess.check_output(engine_command(cfg, spec, seed, "match"), cwd=ROOT,
                                           timeout=remaining)
        except subprocess.TimeoutExpired:
            return None
        row = json.loads(data)
        require([g["team"] for g in row["games"]] == [0, 1], "missing V5 match leg")
        return dict(row, schema="EVV50001", mode="match", seed=seed, provenance=pins)

    with path.open("a", encoding="utf-8", newline="\n") as stream, ThreadPoolExecutor(lanes) as pool:
        # Bound in-flight deals so the saved prefix can be resumed at a block boundary.
        for start in range(seeds.start, seeds.stop, lanes):
            for row in pool.map(play, range(start, min(start + lanes, seeds.stop))):
                if row is None:
                    return
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                stream.flush()
                yield row


def summarize(rows, spec, z, forecast):
    hypothesis = dict(mode="match", subset="all", delta_pp=spec["delta_pp"])
    score = estimate(rows, hypothesis, z, formal_layouts=forecast)
    unchanged = sum(a["trajectory"] == b["trajectory"] for a, b in (row["games"] for row in rows))
    counts = Counter({name: 0 for name in ("win", "draw", "loss", "truncated")})
    for transition, n in score["transitions"].items():
        for label in transition.split("->"):
            counts[label] += n
    durations = [game["move_ms"] for row in rows for game in row["games"]]
    return dict(score, score_pct=None if score["estimate_pp"] is None else 50 + score["estimate_pp"],
                score_ci_pct=None if score["ci_pp"] is None else [50 + x for x in score["ci_pp"]],
                games=2 * len(rows), same_trajectories=unchanged, outcomes=dict(counts),
                median_game_move_ms=[median(col) for col in zip(*durations)] if durations else [],
                positive_gate=spec["gate"])


def compare(cfg, phase, spec, path, pins, lanes, deadline, treatment_nodes):
    settings = cfg[phase]
    start, count = settings["first_seed"], settings["deals"]
    is_confirm = phase == "confirm"
    looks = LOOKS if is_confirm else (1.0,)
    alpha = cfg["alpha"] / sum(comp["gate"] for comp in cfg["comparisons"]) if is_confirm and spec["gate"] else cfg["alpha"]
    boundary = boundary_constant(alpha) if is_confirm else NORMAL.inv_cdf(1 - alpha / 2)
    forecast = None if is_confirm else cfg["confirm"]["deals"]
    same_arm = spec["base"] == TREATMENT and spec["nodes"] in (0, treatment_nodes)
    rows = read(path) if path.exists() else []
    require(len(rows) <= count and all(r["seed"] == start + i and r["provenance"] == pins
                                      for i, r in enumerate(rows)), "incompatible EV match resume")
    readings = []
    checked = False
    for fraction in looks:
        stop = int(count * fraction)
        if len(rows) < stop and monotonic() < deadline:
            if not checked:
                checked = preflight(cfg, spec, range(start + len(rows), min(start + len(rows) + 10, start + count)), deadline)
                if not checked:
                    break
            rows.extend(collect(cfg, spec, range(start + len(rows), start + stop), path, pins, lanes, deadline))
        if len(rows) < stop:
            break
        result = summarize(rows[:stop], spec, boundary / fraction ** .5, forecast)
        if same_arm:
            require(result["same_trajectories"] == stop and result["ci_pp"] == [0, 0], "V5 self-match differs")
        else:
            require(result["same_trajectories"] < stop, f"all EV match trajectories identical for {spec['id']}")
        readings.append(dict(result, fraction=fraction))
        if is_confirm and spec["gate"] and result["status"] in ("positive", "equivalent"):
            return dict(complete=True, readings=readings, collected=len(rows))
    return dict(complete=len(rows) == count, readings=readings, collected=len(rows))


def run_match(config_path, output, phase, lanes=None, *, block_limit=None):
    started = monotonic()
    cfg = json.loads(config_path.read_bytes())
    settings = cfg[phase]
    search = json.loads((ROOT / cfg["search"]).read_bytes())
    library = ROOT / search["layout_library"]
    require(cfg["schema"] == "EVV50001" and digest(library) == cfg["layout_sha256"], "unregistered V5 match inputs")
    require(positive_int(settings["first_seed"]) and positive_int(settings["deals"]) and
            settings["first_seed"] + settings["deals"] <= 2**64, "invalid V5 seed range")
    require(phase != "confirm" or settings["deals"] % 4 == 0, "invalid V5 confirmation looks")
    require(positive_int(cfg["block_seconds"]) and cfg["block_seconds"] <= 1100 and
            positive_int(cfg["confirm_seconds"]) and cfg["confirm_seconds"] <= 9000, "invalid V5 time budget")
    lanes = cfg["lanes"] if lanes is None else lanes
    require(positive_int(lanes), "invalid V5 lane count")
    ids = [spec["id"] for spec in cfg["comparisons"]]
    require(len(set(ids)) == len(ids) and all(name.isidentifier() for name in ids) and
            any(spec["gate"] for spec in cfg["comparisons"]) and 0 < cfg["alpha"] < 1,
            "invalid V5 comparison suite")
    pins = fingerprint(cfg, config_path)
    pins["sha256"].update({path.name: digest(path) for path in (ROOT / cfg["search"], library,
                             ROOT / "sim/v5_search.h", HERE / "search_match.py")})
    pins.update(phase=phase, treatment=TREATMENT)
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "provenance.json"
    if manifest.exists():
        require(json.loads(manifest.read_bytes()) == pins, "EV match provenance changed")
    else:
        write_report(manifest, pins)
    runtime = output / "runtime.jsonl"
    held = sum(row["seconds"] for row in read(runtime)) if runtime.exists() else 0
    budget = cfg["block_seconds"]
    if block_limit is not None:
        require(positive_int(block_limit), "invalid external EV hold budget")
        budget = min(budget, block_limit)
    if phase == "confirm":
        budget = min(budget, cfg["confirm_seconds"] - held)
    require(budget > 0, "V5 confirmation consumed the approved hold budget")
    deadline = started + budget
    comparisons = {}
    try:
        for spec in cfg["comparisons"]:
            name = spec["id"]
            comparisons[name] = compare(cfg, phase, spec, output / f"{name}.jsonl",
                                        dict(pins, comparison=spec), lanes, deadline, search["nodes"])
    finally:
        seconds = monotonic() - started
        with runtime.open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(lanes=lanes, seconds=seconds)) + "\n")
    complete = all(c["complete"] for c in comparisons.values())
    report = dict(schema=cfg["schema"], phase=phase, complete=complete,
                  cumulative_seconds=held + seconds, comparisons=comparisons)
    write_report(output / "report.json", report)
    print(json.dumps(dict(phase=phase, complete=complete, seconds=seconds,
                          deals={name: item["collected"] for name, item in comparisons.items()})))
    if phase == "pilot":
        require(complete, "V5 pilot incomplete; resume with the same output directory")
    return report
