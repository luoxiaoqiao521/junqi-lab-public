"""J1 sealed offline judgment commission. Run under tools/cpu_lock.py."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from hashlib import sha256
from importlib import import_module
from itertools import islice
import json
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from chain_h_factors import HUMAN, HUMAN_STATS, PROFILES, ROOT, engine_games, human_games
from chain_h_t1_regenerate import PANEL_SHA, PRIOR, PRIOR_HASH

sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/verify")]
from run_job import JobError, atomic, digest, progress, run

B1 = import_module("b1-bomb-value")
BB = import_module("bb-behaviour-likelihood")
WORK = ROOT / "build/j1-judgment-bench"
BUILT_ENGINE = ROOT / "build/j1_judgment.exe"
ENGINE = WORK / "j1_judgment.exe"
RULES = (ROOT / "config/ruleset.json", *(ROOT / "config" / PROFILES[name] for name in ("dark", "reveal")))
OBSERVATIONS = tuple(ROOT / f"config/{name}" for name in ("observation.json", "observation-reveal.json"))
SEED = 20261207
HUMAN_GAMES, TOTAL, BLOCK = 913, 1545, 48
POLICIES = ("flag-route", "flag-route-evidence", "flag-route-belief")
VERSIONS = dict(format=1, seed=SEED, scan=[4, 50000], root=[6, 500000], moves=[5, 200000])


def read(path):
    return json.loads(path.read_bytes())


def games(start, stop):
    if start < HUMAN_GAMES:
        yield from enumerate(islice(human_games(), start, min(HUMAN_GAMES, stop)), start)
    if stop > HUMAN_GAMES:
        pos = max(start, HUMAN_GAMES)
        yield from enumerate(islice(engine_games(required=True), pos-HUMAN_GAMES, stop-HUMAN_GAMES), pos)


def native(stage, seed, policy, request, prefix, output, heartbeat):
    with output.open("wb") as stream:
        status = subprocess.run([ENGINE, *RULES, PRIOR, stage, heartbeat, seed, policy],
                                input=("\n".join(prefix + request)+"\n").encode("ascii"), stdout=stream,
                                stderr=subprocess.DEVNULL, check=False)
    return status.returncode


def parallel_native(stage, seed, policy, request, prefix, output, heartbeat, workers):
    step = (len(request) + workers - 1) // workers
    with TemporaryDirectory(dir=output.parent) as work, ThreadPoolExecutor(max_workers=workers) as pool:
        parts = []
        for i, offset in enumerate(range(0, len(request), step)):
            target, beat = Path(work) / f"part-{i}", Path(work) / f"beat-{i}.json"
            done = pool.submit(native, stage, seed, policy, request[offset:offset+step], prefix, target, beat)
            parts.append((done, target, beat))
        pending = {done for done, _, _ in parts}
        last = 0
        while pending:
            _, pending = wait(pending, timeout=.2)
            completed = sum(progress(beat) for _, _, beat in parts)
            if completed > last:
                heartbeat.write_text(json.dumps(dict(completed=completed)), encoding="ascii")
                last = completed
        if any(done.result() for done, _, _ in parts):
            return 4
        with output.open("wb") as combined:
            for _, target, _ in parts:
                with target.open("rb") as stream:
                    shutil.copyfileobj(stream, combined)
    return 0


def block(stage, seed, start, stop, output, heartbeat, roots_file, policy, workers=1):
    select = read(Path(roots_file)) if roots_file else {}
    request = []
    prefix = []
    if stage == "pick":
        prefix.extend(" ".join(map(str, weights)) for weights in read(BB.MODEL)["weights"])
    for index, game in games(start, stop):
        roots = select.get(str(index), [])
        if stage != "scan" and not roots:
            continue
        request.append(" ".join(map(str, (game.wire[0], index, BB.fold(game), len(roots), *roots, *game.wire[1:]))))
    output, heartbeat = Path(output), Path(heartbeat)
    if workers > 1 and len(request) > 1:
        return parallel_native(stage, seed, policy, request, prefix, output, heartbeat, workers)
    return native(stage, seed, policy, request, prefix, output, heartbeat)


def freeze(path, data):
    if path.exists():
        if read(path) != data:
            raise JobError("frozen study artifact changed")
    else:
        atomic(path, data)
    return digest(path)


def prepare():
    B1.verify_trace_seal()
    model_hash = digest(BB.MODEL)
    model = read(BB.MODEL)
    panel = dict(human=read(HUMAN_STATS)["seal"], t1=B1.TRACE_SHA, panel=PANEL_SHA, prior=PRIOR_HASH)
    if (not model_hash.startswith("e48ed3ffc6c9") or model["seals"] != panel or
            digest(HUMAN) != panel["human"] or digest(PRIOR) != PRIOR_HASH):
        raise JobError("J1 input seal differs")
    acceptance = read(BB.WORK / "aggregate.json")
    if acceptance["model_sha256"] != model_hash or not acceptance["isolation"]["pass"]:
        raise JobError("BB reconstruction receipt mismatch")
    for source, expected in (("human", [7.47, 5.20, 9.75]), ("dark", [10.97, 6.45, 15.45])):
        result = acceptance["groups"][source]["pick"]["big_pick"]
        if [round(v, 2) for v in [result["difference_pp"], *result["ci95_pp"]]] != expected:
            raise JobError("BB reconstruction misses frozen metrics")
    metadata = {str(index): [game.group, game.family, game.result, game.plies] for index, game in games(0, TOTAL)}
    tally = Counter(row[0] for row in metadata.values())
    if tally != dict(human=913, dark=316, reveal=316):
        raise JobError("J1 input panel count differs")
    if len({row[1] for row in metadata.values() if row[0] == "human"}) != 913 or len(
            {row[1] for row in metadata.values() if row[0] != "human"}) != 79:
        raise JobError("J1 layout family count differs")
    header = dict(**VERSIONS, input_hashes=dict(**panel, bb=model_hash), program=digest(ENGINE),
                  rules=[digest(path) for path in RULES], observation=[digest(path) for path in OBSERVATIONS])
    freeze(WORK / "panel.json", dict(header=header, games=metadata))
    return header, metadata


def stage(name, verb, meta, selection=None, policy=""):
    directory = WORK / name
    ranges = []
    for start in range(0, TOTAL, BLOCK):
        stop = min(TOTAL, start+BLOCK)
        if selection is None or any(str(i) in selection for i in range(start, stop)):
            ranges.append(dict(seed=SEED, start=start, stop=stop))
    if not ranges:
        return {}, 0.0
    roots = None if selection is None else WORK / f"{name}-selection.json"
    pins = {str(ENGINE): digest(ENGINE), str(PRIOR): PRIOR_HASH, str(HUMAN): read(HUMAN_STATS)["seal"]}
    if roots is not None:
        pins[str(roots)] = freeze(roots, selection)
    if verb == "pick":
        pins[str(BB.MODEL)] = digest(BB.MODEL)
    pins.update({str(path): digest(path) for path in RULES})
    spec = dict(program="tests/j1_bench.py", sha256=digest(Path(__file__)), pins=pins,
                sources=["core", "observe", "belief", "strategy", "sim", "config", "tests/j1_judgment.cpp",
                         "tests/chain_h_factors.py", "tests/chain_h_t1_regenerate.py", "tests/bb_replay.h",
                         "tests/b1_bomb_opportunity.h", "tests/k1_posterior_replay.h", "tools/run_job.py"],
                command=["block", verb, "{seed}", "{start}", "{stop}", "{output}", "{heartbeat}",
                         str(roots) if roots else "", policy, "4" if name in ("scan", "label") else "1"],
                blocks=ranges, output_dir=str(directory),
                heartbeat="progress.json", timeout_seconds=3600, idle_seconds=120, retries=1,
                min_free_bytes=536870912, max_isolation_rate=0.02, max_consecutive_failures=2, canary_every=12)
    freeze(WORK / f"{name}-job.json", spec)
    started = perf_counter()
    result = run(spec)
    if result["isolated"] or result["sealed"] != len(ranges):
        raise JobError("J1 stage has unsealed blocks")
    rows = {}
    for index, bounds in enumerate(ranges):
        load_block(directory / f"block-{index:06d}.bin", rows, bounds, meta, selection)
    elapsed = perf_counter()-started
    recorded = directory / "timing.json"
    if recorded.exists():
        elapsed = read(recorded)["seconds"]
    else:
        atomic(recorded, dict(seconds=elapsed, skipped=result["skipped"]))
    return rows, elapsed


def load_block(path, rows, bounds, meta, selection):
    done = set()
    for line in path.read_text(encoding="ascii").splitlines():
        if line.startswith("D "):
            done.add(line[2:])
            continue
        game, ply, result, actual, *fields = map(int, line.split())
        key = str(game), ply
        reference = meta[str(game)]
        if key in rows or result != reference[2] or not 20 <= ply < reference[3] or ply % 5:
            raise JobError("J1 scoring row differs from panel")
        rows[key] = [result, actual, *fields]
    expected = {str(i) for i in range(bounds["start"], bounds["stop"])
                if selection is None or str(i) in selection}
    if done != expected:
        raise JobError("J1 native replay coverage differs")
    if selection is not None and any((game, ply) not in rows for game in expected for ply in selection[game]):
        raise JobError("J1 native replay missed a frozen root")


def candidates(scanned, cap):
    by_game = defaultdict(list)
    for key, row in scanned.items():
        by_game[key[0]].append((key[1], row))
    rng = Random(SEED)
    selected = {}
    for game, rows in by_game.items():
        strata = [[ply for ply, r in rows if r[2]], [ply for ply, r in rows if r[6]],
                  [ply for ply, r in rows if not r[2]]]
        taken = set()
        for name, pool, limit in zip(("tactical", "bomb", "quiet"), strata, (cap, 2, 2), strict=True):
            available = [ply for ply in pool if ply not in taken]
            for ply in rng.sample(available, min(limit, len(available))):
                selected[(game, ply)] = name
                taken.add(ply)
    return selected


def index_roots(keys):
    out = defaultdict(list)
    for game, ply in keys:
        out[game].append(ply)
    return {game: sorted(plies) for game, plies in out.items()}


def decode_labels(scanned, labels):
    out = {}
    for key, row in labels.items():
        result, actual, proof, depth, nodes, capped, count, *actions = row
        if ((result, actual) != tuple(scanned[key][:2]) or not proof or not 0 < depth <= 6 or
                not 0 < nodes <= 500000 or capped not in (0, 1) or len(actions) != count*4):
            raise JobError("tactical root lost its verified proof")
        marks = {}
        for at in range(0, len(actions), 4):
            action, label, searched, exceeded = actions[at:at+4]
            if action in marks or label not in (-1, 0, 1, 2) or not 0 < searched <= 200000 or exceeded not in (0, 1):
                raise JobError("invalid tactical move label")
            marks[action] = [label, searched, exceeded]
        if actual not in marks:
            raise JobError("label set missed the recorded legal action")
        out[key] = [proof, depth, nodes, capped, marks]
    return out


def intervals(families):
    blocks = list(families.values())
    n, hits, unknown = map(sum, zip(*blocks, strict=True))
    rng = Random(SEED)
    sampled = []
    if n:
        for _ in range(2000):
            nn, hh, _ = map(sum, zip(*rng.choices(blocks, k=len(blocks)), strict=True))
            if nn:
                sampled.append(hh/nn)
    sampled.sort()
    ci = [sampled[int((len(sampled)-1)*p)] for p in (.025, .975)] if sampled else None
    return dict(n=n, hits=hits, unknown=unknown, rate=hits/n if n else None, ci95=ci, draws=len(sampled))


def metric(groups, group, family, name, n, hit, unknown=0):
    for source in (group,) if group == "human" else (group, "t1"):
        counts = groups[source][name][family]
        counts[0] += n
        counts[1] += hit
        counts[2] += unknown


def score(meta, selected, labels, choices, picks):
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0, 0])))
    for key in selected:
        source, family, _, _ = meta[key[0]]
        row = choices[key]
        _, actual, chosen = row
        if source == "human":
            metric(groups, source, family, "human_top1", 1, chosen == actual)
        n, k1, bb = picks[key][2:]
        metric(groups, source, family, "k1_big_pick", n, k1, not n)
        metric(groups, source, family, "bb_big_pick", n, bb, not n)
        if key not in labels:
            continue
        moves = labels[key][-1]
        mark = moves[chosen][0]
        possible = {value[0] for value in moves.values()}
        if labels[key][0] == 1:
            metric(groups, source, family, "miss_win", mark != 0, mark in (-1, 2), mark == 0)
        if possible & {1, 2}:
            metric(groups, source, family, "enter_loss", mark != 0, mark == -1, mark == 0)
    by_source = defaultdict(set)
    for source, family, _, _ in meta.values():
        by_source[source].add(family)
        if source != "human":
            by_source["t1"].add(family)
    for source, metrics in groups.items():
        for families in metrics.values():
            for family in sorted(by_source[source]):
                families.setdefault(family, [0, 0, 0])
    return {source: {name: intervals(families) for name, families in metrics.items()}
            for source, metrics in groups.items()}


def panel_scores():
    docs = ROOT / "docs/review_inputs"
    old, live = [read(docs / f"{name}.json") for name in ("t0-calibration-summary", "t1-live-summary")]
    if any(old["plan"][key] != live["plan"][key] for key in ("seeds", "rules", "player", "prior", "cap")):
        raise JobError("V3 panel plans differ")
    result = {}
    for source in ("dark", "reveal"):
        previous, current = old["profiles"][source]["counts"], live["profiles"][source]["arms"]
        if previous["C"] != current["certified"]["counts"]:
            raise JobError("V3 certified bridge counts differ")
        result[source] = {}
        for policy, counts in zip(POLICIES, [previous["A"], previous["B"], current["belief"]["counts"]], strict=True):
            n = sum(counts.values())
            base = counts.get("win", 0)+0.5*counts.get("draw", 0)
            result[source][policy] = dict(n=n, bounds=[base/n, (base+counts.get("unknown", 0))/n])
    return result


def ranking(results, panel):
    orders = {}
    for source, reference in panel.items():
        arms = sorted(POLICIES, key=lambda arm: reference[arm]["bounds"])
        orders[source] = {}
        for metric in ("miss_win", "enter_loss"):
            comparisons = {}
            for i, a in enumerate(arms):
                for b in arms[i+1:]:
                    first = results[a]["scores"].get(source, {}).get(metric, {}).get("rate")
                    second = results[b]["scores"].get(source, {}).get(metric, {}).get("rate")
                    status = "panel_overlap" if reference[a]["bounds"][1] >= reference[b]["bounds"][0] else (
                        "unscored" if first is None or second is None else
                        "agrees" if first > second else "reverses" if first < second else "ties")
                    comparisons[f"{a}/{b}"] = status
            orders[source][metric] = comparisons
    return orders


def evaluate(policy):
    header, meta = prepare()
    root_file = WORK / "roots.json"
    roots = read(root_file)
    moves = read(WORK / "labels.json")
    if roots["header"] != header or moves["root_sha256"] != digest(root_file):
        raise JobError("policy evaluation needs the sealed original roots")
    selected = {(game, ply): kind for game, ply, kind, _, _ in roots["roots"]}
    labels = {(game, ply): [proof, depth, nodes, capped, {int(k): v for k, v in marks.items()}]
              for game, ply, proof, depth, nodes, capped, marks in moves["rows"]}
    selection = index_roots(selected)
    picks, _ = stage("pick", "pick", meta, selection)
    name = "policy-" + sha256(policy.encode("utf-8")).hexdigest()[:16]
    choices, seconds = stage(name, "choose", meta, selection, policy)
    print(json.dumps(dict(policy=policy, seconds=seconds, scores=score(meta, selected, labels, choices, picks)),
                     sort_keys=True))


def study():
    WORK.mkdir(parents=True, exist_ok=True)
    if not ENGINE.exists():
        temporary = ENGINE.with_suffix(".tmp")
        shutil.copyfile(BUILT_ENGINE, temporary)
        temporary.replace(ENGINE)
    header, meta = prepare()
    scanned, scan_seconds = stage("scan", "scan", meta)
    candidate = candidates(scanned, 4)
    tactical = sorted(key for key, kind in candidate.items() if kind == "tactical")
    if not tactical:
        raise JobError("locked scan found no proved tactical roots")
    pilot = Random(SEED).sample(tactical, min(len(tactical), 48))
    _, probe_seconds = stage("cost-probe", "label", meta, index_roots(pilot))
    estimate = probe_seconds*len(tactical)/len(pilot)
    cap = 2 if estimate > 7200 else 4
    selected = candidates(scanned, cap) if cap == 2 else candidate
    tact = index_roots(key for key, kind in selected.items() if kind == "tactical")
    projected = estimate*sum(map(len, tact.values()))/len(tactical)
    if projected > 7200:
        raise JobError("two tactical roots per game still exceed the label time limit")
    root_sha = freeze(WORK / "roots.json", dict(header=header, cap=cap, roots=[
        [*key, kind, *scanned[key][:2]] for key, kind in sorted(selected.items())]))
    label_rows, label_seconds = stage("label", "label", meta, tact)
    labels = decode_labels(scanned, label_rows)
    label_sha = freeze(WORK / "labels.json", dict(root_sha256=root_sha, budgets=VERSIONS,
                       rows=[[game, ply, *row[:-1], {str(k): v for k, v in row[-1].items()}]
                             for (game, ply), row in sorted(labels.items())]))
    selection = index_roots(selected)
    picks, pick_seconds = stage("pick", "pick", meta, selection)
    results, decisions = {}, {}
    for index, policy in enumerate(POLICIES):
        choices, seconds = stage(f"policy-{index}", "choose", meta, selection, policy)
        results[policy] = dict(seconds=seconds, scores=score(meta, selected, labels, choices, picks))
        decisions[policy] = len(choices)
    panel = panel_scores()
    summary = dict(gates={"j1b": True}, root_sha256=root_sha, label_sha256=label_sha, panel=header,
                   scans=len(scanned), scan_seconds=scan_seconds, probe_seconds=probe_seconds,
                   projected_label_seconds=projected, tactical_cap=cap, label_seconds=label_seconds,
                   pick_seconds=pick_seconds, roots_by_class=dict(Counter(selected.values())),
                   decisions=decisions, policies=results, v3_team_score=panel, ranking=ranking(results, panel))
    atomic(WORK / "aggregate.json", summary)
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["block"]:
            _, _, verb, seed, first, last, output, heartbeat, selection, policy, workers = sys.argv
            sys.exit(block(verb, seed, int(first), int(last), output, heartbeat, selection, policy, int(workers)))
        if len(sys.argv) == 3 and sys.argv[1] == "evaluate":
            evaluate(sys.argv[2])
            sys.exit(0)
        if sys.argv[1:] != ["study"]:
            sys.exit("usage: j1_bench.py study | evaluate POLICY")
        study()
    except JobError as issue:
        sys.exit(f"J1 failed: {issue}")
    except Exception as issue:
        sys.exit(f"J1 failed ({type(issue).__name__})")
