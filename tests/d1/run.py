"""Validate replay inputs and produce D1 aggregate evidence and synthetic cards."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
import json
import subprocess
import sys
from time import perf_counter

from arena import ARMS, BUILD, CFG, PRIOR, ROOT, T1, WORK
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from chain_h_factors import HUMAN, human_games
from chain_h_t1_regenerate import PANEL, PANEL_SHA, PROFILES, POLICY, check_row, load_trace, trace_path
from c2_paired_evidence import digest
from frozen_gates import frozen_gates
from t1_live_panel import setup

REASONS = ("missed_win", "leading_swing", "blocked", "weak_hold", "even_hold", "other", "truncated")
PURPOSES = ("attack", "threat", "flag_push", "guard", "escape", "probe", "shift", "relief")
NATIVE = BUILD / "d1_autopsy.exe"
RULES = [CFG / name for name in ("ruleset.json", "ruleset-selfplay.json", "ruleset-selfplay-reveal.json")]
DRAW, TRUNCATED = 3, 4


def wire(parts):
    return (" ".join(map(str, parts)) + "\n").encode("ascii")


def panel_inputs():
    locked, _ = setup()
    if digest(PANEL) != PANEL_SHA:
        raise ValueError("frozen panel seal differs")
    expected = {(r["profile"], r["seed"], r["focal"]): r
                for r in map(json.loads, PANEL.read_bytes().splitlines()) if r["policy"] == POLICY}
    keys = list(product(PROFILES, locked["seeds"], range(4)))
    if len(keys) != 632 or set(keys) != expected.keys():
        raise ValueError("frozen panel keys differ")
    panel_digest = sha256()
    for profile, seed, focal in keys:
        path = trace_path(profile, seed, focal)
        raw = path.read_bytes()
        panel_digest.update(sha256(raw).digest())
        row = load_trace(path)
        check_row(row, expected[profile, seed, focal])
        yield row
    seal = json.loads((trace_path(*keys[0]).parents[1] / "aggregate.json").read_bytes())
    if panel_digest.hexdigest() != seal["trace_sha256"]:
        raise ValueError("frozen panel trace digest differs")


def inputs(sources, smoke=False):
    if "human" in sources:
        games = list(human_games())
        outcomes = Counter(g.result for g in games)
        if len(games) != 913 or outcomes[DRAW] != 46:
            raise ValueError("human corpus aggregate differs from seal")
        requests = [wire(("G", 0, g.result, g.plies, 0, 0, *g.wire[1:4], g.wire[-1]))
                    for g in games if g.result == DRAW]
        yield "human", outcomes, [(None, line) for line in requests]
    if "panel" in sources:
        outcomes, requests = Counter(), []
        for row in panel_inputs():
            profile, seed, focal = (row[k] for k in ("profile", "seed", "focal"))
            outcomes[row["result"]] += 1
            if row["result"] not in (DRAW, TRUNCATED):
                continue
            meta = {k: row[k] for k in ("seed", "first", "profile", "focal", "end_reason", "opening")}
            meta["policies"] = [T1 if s == focal else "v3" for s in range(4)]
            chunks = (v for e in row["events"] for v in e)
            tag = "D" if profile == "dark" else "R"
            requests.append((meta, wire((tag, len(requests), row["result"], row["plies"], 0, 0,
                                        seed, row["opening"], row["first"], *chunks))))
        if sum(outcomes.values()) != 632 or (outcomes[DRAW], outcomes[TRUNCATED]) != (11, 2):
            raise ValueError("panel aggregate differs from seal")
        yield "panel", outcomes, requests
    for source in sources:
        if source not in ARMS:
            continue
        outcomes, requests = Counter(), []
        for offset in range(0, 20 if smoke else 200, 20):
            games = list(map(json.loads, (WORK / f"{source}-{offset:03d}.jsonl").read_bytes().splitlines()))
            if [int(g["seed"]) for g in games] != list(range(1700000+offset, 1700020+offset)):
                raise ValueError("arena block missing locked seeds")
            for g in games:
                outcomes[g["result"]] += 1
                if g["result"] not in (DRAW, TRUNCATED):
                    continue
                seats = sum(1<<s for s, name in enumerate(g["policies"]) if name == T1)
                meta = {k: v for k, v in g.items() if k not in ("actions", "version", "source", "index")}
                chunks = (v for seq, a in enumerate(g["actions"], 1) for v in (seq, *a[:6]))
                requests.append((meta, wire(("A", len(requests), g["result"], g["plies"], seats,
                                             int(source != "t1-none" and seats != 0),
                                             g["seed"], 0, g["first"], *chunks))))
        yield source, outcomes, requests


def native(rows, depth):
    output = subprocess.run([NATIVE, str(depth), *RULES, PRIOR],
                            input=b"".join(line for _, line in rows), capture_output=True, timeout=1060)
    if output.returncode:
        raise ValueError(output.stderr.decode("utf-8", errors="replace").strip())
    return list(map(json.loads, output.stdout.splitlines()))


def merge_counts(target, source):
    for i, count in enumerate(source):
        target[i] = max(target[i], count) if i == 6 else target[i] + count


def human_stats(outputs):
    sums = dict(games=0, plies=0, static_draws=0)
    reasons, probes = [0]*len(REASONS), [0]*6
    measures = defaultdict(lambda: [0]*15)
    for batch in outputs:
        row, = batch
        for name in sums:
            sums[name] += row[name]
        reasons = [a+b for a, b in zip(reasons, row["reasons"], strict=True)]
        probes = [a+b for a, b in zip(probes, row["probes"], strict=True)]
        for seat, stage, posture, values in row["measures"]:
            merge_counts(measures[seat, stage, posture], values)
    return dict(sums, reasons=dict(zip(REASONS, reasons)), probes=probes,
                measures=[[seat, stage, posture, values]
                          for (seat, stage, posture), values in sorted(measures.items())])


def synth_stats(cards, depth):
    measures = defaultdict(lambda: [0]*15)
    cuts = Counter()
    gaps = Counter()
    reasons, probes = Counter(), [0]*6
    for card in cards:
        reasons[REASONS[card["reason"]]] += 1
        streaks = Counter()
        by_seat_phase = defaultdict(lambda: [0]*15)
        for seat, _, stage, tail, posture, repeated, referee, rock, flags, margin in card["moves"]:
            policy = card["policies"][seat]
            empty = not (flags & ~64)
            if margin >= 0 and card["result"] == DRAW:
                gaps[margin] += 1
            for phase in (stage, 3) if tail else (stage,):
                for bin_ in (posture, 2):
                    key = (policy, seat, phase, bin_)
                    streaks[key] = streaks[key]+1 if empty else 0
                    values = [1, empty, repeated, referee, rock, bool(flags & 16), streaks[key],
                              *(bool(flags & (1<<j)) for j in range(len(PURPOSES)))]
                    if bin_ == 2:
                        merge_counts(by_seat_phase[seat, phase], values)
                    if card["result"] == DRAW:
                        merge_counts(measures[key], values)
        card["by_seat_phase"] = [[seat, phase, values] for (seat, phase), values in sorted(by_seat_phase.items())]
        card["ending"] = "truncated" if card["result"] == TRUNCATED else "quiet_draw"
        cuts["plies"] += card["plies"] if card["result"] == TRUNCATED else 0
        for _, value, complete, exhausted, route, visited in card["probes"]:
            probes = [a+b for a, b in zip(probes, (1, exhausted, bool(value), route, complete>=depth, visited))]
    return dict(reasons=dict(reasons), probes=probes, cutoff_plies=cuts["plies"],
                static_draws=sum(c["result"] == DRAW for c in cards),
                margins=dict(sorted(gaps.items())), measures=[[p, s, stage, posture, counts]
                    for (p, s, stage, posture), counts in sorted(measures.items())])


def analyze(source, requests, depth, smoke):
    if smoke:
        requests = requests[:3]
    size = 6 if source == "human" else 4
    chunks = [requests[k:k+size] for k in range(0, len(requests), size)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        outputs = list(pool.map(lambda rows: native(rows, depth), chunks))
    if source == "human":
        return human_stats(outputs), []
    cards = [c for batch in outputs for c in batch]
    if [c["seq"] for c in cards] != list(range(len(requests))):
        raise ValueError("native cards do not match replay order")
    for card, (meta, _) in zip(cards, requests, strict=True):
        if source in ARMS and int(card["rule_hash"]) != meta["rules_hash"]:
            raise ValueError("arena rule hash mismatch")
        card.update(meta, source=source, schema_version=1, ts_depth=depth, ts_nodes=250000)
        card.setdefault("plies", len(card["moves"]))
        if len(card["moves"]) != card["plies"]:
            raise ValueError("incomplete card move list")
    return synth_stats(cards, depth), cards


def save_rows(path, rows):
    temporary = path.with_suffix(".partial")
    with temporary.open("x", encoding="ascii", newline="\n") as output:
        for row in rows:
            output.write(json.dumps(row, sort_keys=True, separators=(",", ":"))+"\n")
    if path.exists():
        raise FileExistsError("D1 report already exists")
    temporary.rename(path)


def run(depth, sources, smoke):
    for source, outcomes, rows in inputs(sources, smoke):
        started = perf_counter()
        stats, cards = analyze(source, rows, depth, smoke)
        if not smoke:
            provenance = dict(native_sha256=digest(NATIVE), rules_sha256={x.name: digest(x) for x in RULES},
                              observation_sha256=digest(CFG / "observation.json"),
                              reveal_observation_sha256=digest(CFG / "observation-reveal.json"),
                              arena_sha256=digest(BUILD / "junqi.exe"), prior_sha256=digest(PRIOR))
            if source == "human":
                provenance["archive_seal"] = digest(HUMAN)
            elif cards:
                for card in cards:
                    card["program_sha256"] = provenance["native_sha256"]
                save_rows(WORK / f"{source}-depth{depth}-cards.jsonl", cards)
            stats.update(outcomes=dict(outcomes), source=source, depth=depth, node_budget=250000,
                         provenance=provenance)
            save_rows(WORK / f"{source}-depth{depth}-summary.jsonl", [stats])
        print(json.dumps(dict(source=source, outcomes=dict(outcomes), probe=stats["probes"],
                              reasons=stats["reasons"], seconds=perf_counter()-started)), flush=True)


def verify():
    subprocess.run([NATIVE, "--fixtures", RULES[1]], check=True)
    e0 = sha256()
    result_fields = ("index", "seed", "first", "policies", "candidate_seat", "plies", "result", "truncated")
    for offset in range(0, 200, 20):
        path = WORK / f"t1-none-{offset:03d}.jsonl"
        for row in map(json.loads, path.read_bytes().splitlines()):
            row["index"] += offset
            compact = {key: row[key] for key in result_fields}
            e0.update((json.dumps(compact, separators=(",", ":"))+"\r\n").encode("ascii"))
    if e0.hexdigest() != "c8ce26e056faad3834b80930262b90f389b6eba9d7644c6aa8aa10c4d4a2d988":
        raise ValueError("E0 no-prior arena parity failed")
    expected = dict.fromkeys(ARMS, 200) | {"panel": 632, "human": 913}
    secondary, artifacts = False, {}
    for depth in (6, 4):
        if depth == 4 and not secondary:
            break
        for source, games in expected.items():
            path = WORK / f"{source}-depth{depth}-summary.jsonl"
            stats = json.loads(path.read_bytes())
            outcomes = stats["outcomes"]
            draws, truncated = outcomes.get("3", 0), outcomes.get("4", 0)
            coverage = sum(stats["reasons"].values())
            if sum(outcomes.values()) != games or coverage != draws+truncated:
                raise ValueError("incomplete D1 aggregate coverage")
            if depth == 6:
                secondary |= stats["probes"][1]*2 > stats["probes"][0]
            cards = WORK / f"{source}-depth{depth}-cards.jsonl"
            if source == "human":
                if cards.exists() or stats["games"] != draws or draws != 46:
                    raise ValueError("invalid archive aggregate coverage")
            else:
                rows = list(map(json.loads, cards.read_bytes().splitlines()))
                if len(rows) != coverage or Counter(r["result"] for r in rows) != {
                        result: count for result, count in ((DRAW, draws), (TRUNCATED, truncated)) if count}:
                    raise ValueError("invalid D1 card coverage")
                artifacts[cards.name] = digest(cards)
            artifacts[path.name] = digest(path)
    frozen = frozen_gates()
    passed = len(frozen) == 11 and all(row["pass"] for row in frozen.values())
    print(json.dumps(dict(gates=dict(fixtures=True, coverage=True, e0_parity=True, frozen=passed),
                          artifacts=artifacts, frozen=frozen, e0_sha256=e0.hexdigest()), sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        if args == ["verify"]:
            sys.exit(verify())
        smoke = "smoke" in args
        run(int(args[0]), [a for a in args[1:] if a != "smoke"] or [*ARMS, "panel", "human"], smoke)
    except Exception as error:
        # Preserve only the error class when operating on local sealed inputs.
        detail = str(error)
        safe_native = isinstance(error, ValueError) and detail.startswith("D1 failed at ")
        raise SystemExit(detail if safe_native else f"D1 verification failed ({type(error).__name__})") from None
