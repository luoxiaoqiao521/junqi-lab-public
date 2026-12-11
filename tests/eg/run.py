"""Measure EG on natural clockwise T1 games and frozen v3 prefixes."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from math import ceil, sqrt
from pathlib import Path
import re
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from arena_runner import Peer, check_reply, seat_init_packets
from compare_qq_rules import VC
from run_job import atomic
from serial_public_teacher_replies import frozen_v3, validate_teacher_turn

CONFIG = ROOT / "config/eg-endgame-ladder.json"
WORK = ROOT / "build/eg"
EXE = WORK / "eg_endgame_ladder.exe"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
V3 = ROOT / "build/private/grandmaster_v3.py"
V3_FINGERPRINT = "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"
PRIOR_FINGERPRINT = "98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(native=False):
    WORK.mkdir(parents=True, exist_ok=True)
    sources = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/eg/ladder.cpp")
    private = sorted((ROOT / "private/v3_native").glob("*.cpp")) if native else []
    inputs = " ".join(f'"{ROOT / source}"' for source in (*sources, *private))
    define = "/DJQ_V3M_NATIVE" if native else ""
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
               f'{define} {inputs} /Fe:"{EXE}"')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=WORK, timeout=180, check=True)


def profiles(reveal, dark):
    name = "selfplay-reveal-cw" if reveal else "selfplay-cw"
    rules = ROOT / f"config/ruleset-{name}.json"
    profile = ROOT / ("config/observation-reveal.json" if reveal else "config/observation.json")
    if dark:
        return rules, profile
    full = WORK / f"{name}-full.json"
    data = json.loads(profile.read_bytes())
    data.update(id="four-full-derived-1", ally_visibility="all", enemy_identity_visible=True)
    full.write_text(json.dumps(data), encoding="utf-8")
    return rules, full


def remaining(deadline, limit=45):
    left = deadline - perf_counter()
    if left <= 0:
        raise TimeoutError("EG stage budget reached")
    return min(left, limit)


def events_v3(ref, players, deadline):
    events, roots, seen = [], [], Counter()
    while True:
        message = ref.exchange(timeout=remaining(deadline, 30))
        kind = message.get("type", "turn")
        if kind == "end":
            assert message["plies"] == len(events)
            return roots, message, events, seen
        if kind == "root":
            assert message["ply"] == len(events)
            roots.append(message)
        elif kind == "step":
            events.append(message["event"])
        else:
            assert kind == "turn" and message["ply"] == len(events)
            seat = message["actor"]
            turn = dict(message, type="turn", events=events[seen[seat]:])
            validate_teacher_turn(turn, 1, seat, seen[seat])
            action = check_reply(players[seat].exchange(turn, timeout=remaining(deadline)), turn)
            seen[seat] = message["ply"]
            ref.exchange(dict(episode=1, ply=turn["ply"], move=action), reply=False)


def prefix(command, focal, rules, deadline):
    with ExitStack() as stack:
        ref = Peer(command, WORK)
        stack.callback(ref.close)
        init = ref.exchange(timeout=30)
        assert init["type"] == "init" and init["rules"] == json.loads(rules.read_bytes())["experimental"]
        players = {}
        for seat, packet in enumerate(seat_init_packets(init, (1, 1, 1, 1), 1000)):
            if seat == focal:
                continue
            players[seat] = frozen_v3(WORK)
            stack.callback(players[seat].close)
            players[seat].exchange(packet, reply=False)
        roots, end, events, seen = events_v3(ref, players, deadline)
        for seat, player in players.items():
            player.exchange(dict(type="match_end", version=1, episode=1, seat=seat, ply=end["plies"],
                                 events=events[seen[seat]:]), reply=False)
            assert player.process.wait(timeout=10) == 0
        assert ref.process.wait(timeout=10) == 0
        return roots, end


def collect(seed, reveal, focal, seconds, policy, generator, rollout, mode="--measure"):
    if focal < 0 and not reveal and "v3-native" in (policy, generator):
        rules = ROOT / "config/ruleset-selfplay-cw.json"
        observation = ROOT / "config/observation-full.json"
    else:
        rules, observation = profiles(reveal, focal >= 0)
    command = [str(path) for path in (EXE, rules, observation, PRIOR, CONFIG, seed, focal,
                                     policy, generator, rollout or "-", mode)]
    if focal < 0:
        output = subprocess.check_output(command, cwd=ROOT, timeout=max(1, seconds), text=True)
        rows = [json.loads(line) for line in output.splitlines()]
        roots, end = rows[:-1], rows[-1]
        assert all(row["type"] == "root" and row["ply"] == ply for ply, row in enumerate(roots))
        assert end["type"] == "end" and end["plies"] == len(roots)
    else:
        roots, end = prefix(command, focal, rules, perf_counter()+seconds)
    return dict(schema="EG0002", seed=seed, reveal=reveal, focal=focal, policy=policy,
                generator=generator, rollout_sha256=digest(rollout) if rollout else None, rules_sha256=digest(rules),
                observation_sha256=digest(observation), exe_sha256=digest(EXE), config_sha256=digest(CONFIG),
                v3_sha256=V3_FINGERPRINT, prior_sha256=PRIOR_FINGERPRINT,
                layout=end["layout"], first=end["first"], plies=end["plies"], result=end["result"], roots=roots)


def percentile(values, fraction):
    return sorted(values)[ceil(len(values)*fraction)-1] if values else None


def wilson(correct, count):
    if not count:
        return None
    rate, z = correct/count, 1.959963984540054
    variance = sqrt(rate*(1-rate)/count+z*z/(4*count*count))
    return [(rate+z*z/(2*count)+sign*z*variance)/(1+z*z/count) for sign in (-1, 1)]


def summary(games, wanted):
    result = {}
    for source, panel in (("full", [g for g in games if g["focal"] < 0]),
                          ("v3", [g for g in games if g["focal"] >= 0])):
        roots = [r for game in panel for r in game["roots"]]
        counts = Counter(row["tier"] for row in roots)
        small = [r for r in roots if r["pieces"] <= 6]
        searched = [r for r in roots if r["nodes"]]
        tactical = [r for r in searched if r["pieces"] > 6]
        levels = []
        for tier in range(4):
            entries = [r for r in roots if r["tier"] == tier]
            scored = entries[:wanted] if source == "full" else entries
            correct = sum(r["correct"] == 1 for r in scored)
            cost = [r["ns"]/1e6 for r in entries]
            attempts = tactical if tier else [r for r in searched if r["pieces"] <= 6]
            depth = (0, 3, 5, 8)[tier]
            unresolved = sum(r["exhausted"] and (not tier or r["depth"] < depth) for r in attempts)
            levels.append(dict(tier=tier, found=counts[tier], positions=len(scored), before=correct,
                               unknown_choice=sum(r["correct"] < 0 for r in scored),
                               attempts=len(attempts), unresolved=unresolved,
                               before_ci=wilson(correct, len(scored)), p50_ms=percentile(cost, .50),
                               p99_ms=percentile(cost, .99)))
        result[source] = dict(games=len(panel), roots=len(roots), at_most_six=len(small),
                              public=sum(r["public"] for r in roots), public_small=sum(r["public"] for r in small),
                              mover_only=sum(r["mover"] and not r["public"] for r in roots) if source == "v3" else 0,
                              mover_only_small=sum(r["mover"] and not r["public"] for r in small) if source == "v3" else 0,
                              immediate=sum(r["immediate"] for r in roots),
                              exhausted=sum(r["exhausted"] for r in roots),
                              search_p99_ms=percentile([r["ns"]/1e6 for r in searched], .99),
                              max_ms=max((r["ns"]/1e6 for r in roots), default=0), levels=levels)
    return result


def run(stage, seconds, resume, policy, generator, rollout, label):
    config = json.loads(CONFIG.read_bytes())
    wanted, base = config[f"{stage}_positions"], config[f"{stage}_seed"]
    assert digest(V3) == V3_FINGERPRINT and digest(PRIOR) == PRIOR_FINGERPRINT
    started = perf_counter()
    destination = label or stage
    artifact = WORK / f"{destination}.jsonl"
    report_path = WORK / f"{destination}.json"
    games = [json.loads(line) for line in artifact.read_bytes().splitlines()] if resume else []
    prior_seconds = json.loads(report_path.read_bytes())["seconds"] if resume and report_path.exists() else 0
    counts = Counter(row["tier"] for game in games if game["focal"] < 0 for row in game["roots"])
    prefixes = 2*config["prefix_games_per_profile"]
    completed_prefixes = sum(g["focal"] >= 0 for g in games)
    engine_hash, config_hash = digest(EXE), digest(CONFIG)
    for game in games:
        assert game["exe_sha256"] == engine_hash and game["config_sha256"] == config_hash
        assert game["policy"] == policy and game["generator"] == (policy if game["focal"] >= 0 else generator)
        assert game["rollout_sha256"] == (digest(rollout) if rollout else None)
    with artifact.open("a" if resume else "x", encoding="utf-8") as log:
        def record(game):
            games.append(game)
            log.write(json.dumps(game, separators=(",", ":")) + "\n")
            log.flush()
            if game["focal"] < 0:
                counts.update(row["tier"] for row in game["roots"])
        for index in range(completed_prefixes, prefixes):
            if perf_counter()-started >= seconds:
                break
            record(collect(base-1-index, index % 2 == 1, index // 2 % 4,
                           seconds-(perf_counter()-started), policy, policy, rollout))
            print(f"EG {stage} v3 prefixes={index+1}/{prefixes}", flush=True)
        index = sum(g["focal"] < 0 for g in games)
        while min(counts[tier] for tier in range(4)) < wanted:
            left = seconds - (perf_counter()-started)
            if left < 2:
                break
            try:
                record(collect(base+index, index % 2 == 1, -1, left, policy, generator, rollout))
            except subprocess.TimeoutExpired:
                break
            index += 1
            if index % 10 == 0:
                print(f"EG {stage} games={index} levels={[counts[i] for i in range(4)]}", flush=True)
    report = dict(seconds=prior_seconds+perf_counter()-started,
                  complete=sum(g["focal"] >= 0 for g in games) == prefixes and
                           all(counts[i] >= wanted for i in range(4)),
                  **summary(games, wanted))
    atomic(report_path, report)
    print(json.dumps(report), flush=True)
    return 0 if report["complete"] else 1


def fixtures():
    for reveal in (False, True):
        rules, observation = profiles(reveal, True)
        command = [EXE, rules, observation, PRIOR, CONFIG, "39532000", "0",
                   "flag-route-belief", "flag-route-belief", "-", "--fixtures"]
        subprocess.run(command, cwd=ROOT, timeout=10, check=True)


def scout(seed, count):
    """Check low-material supply without spending a proving budget."""
    smoke = collect(seed-1, False, -1, 30, "heuristic-3-all", "flag-route-belief", None, "--availability")
    assert smoke["roots"] and smoke["policy"] == "heuristic-3-all"
    print("PASS EG alternate measured policy", flush=True)
    counts = {}
    for index, generator in enumerate(("random", "heuristic-3-all", "flag-route-evidence")):
        games = [collect(seed+100*index+run, run % 2 == 1, -1, 30, "flag-route-belief", generator, None,
                         "--availability") for run in range(count)]
        pieces = [root["pieces"] for game in games for root in game["roots"]]
        counts[generator] = dict(seed=seed+100*index, games=len(games), roots=len(pieces), minimum=min(pieces),
                                 at_most_six=sum(count <= 6 for count in pieces))
    atomic(WORK / "material-scout.json", counts)
    print(json.dumps(counts), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("stage", choices=["build", "fixtures", "scout", "small", "formal"])
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--policy", default="flag-route-belief")
    parser.add_argument("--generator", help="native full-visibility selfplay source, defaults to --policy")
    parser.add_argument("--rollout-config", type=lambda path: Path(path).resolve())
    parser.add_argument("--label", help="separate evidence filename stem when comparing policies")
    parser.add_argument("--scout-seed", type=int)
    parser.add_argument("--scout-games", type=int)
    options = parser.parse_args()
    if options.stage == "build":
        build(native="v3-native" in (options.policy, options.generator))
    elif options.stage == "fixtures":
        fixtures()
    elif options.stage == "scout":
        if options.scout_seed is None or not 0 < (options.scout_games or 0) <= 100:
            parser.error("scout requires --scout-seed and --scout-games (1 to 100)")
        build()
        fixtures()
        scout(options.scout_seed, options.scout_games)
    else:
        if options.resume and options.stage != "formal":
            parser.error("only the formal panel can span lock blocks")
        if options.label and not re.fullmatch(r"[a-z][a-z0-9-]*", options.label):
            parser.error("invalid evidence label")
        raise SystemExit(run(options.stage, options.seconds, options.resume, options.policy,
                             options.generator or options.policy, options.rollout_config, options.label))
