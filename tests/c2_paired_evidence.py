"""Run C2 single-seat pairs against three frozen v3 seats and score whole layout blocks."""

from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, variance
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from arena_runner import Peer, check_reply, match_result, seat_init_packets
from compare_qq_rules import VC
from serial_public_teacher_replies import PLAYER, frozen_v3, validate_teacher_turn
from serial_public_value_calibration import paired_interval


WORK = ROOT / "build/c2-evidence/pairs"
POLICIES = ("flag-route", "flag-route-evidence")
PROFILES = {"dark": "ruleset-selfplay.json", "reveal": "ruleset-selfplay-reveal.json"}
SEEDS = range(12062000, 12062024)
V3 = "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def save(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def build(folder):
    inputs = ["core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/c2_evidence_match.cpp"]
    files = " ".join(f'"{ROOT / src}"' for src in inputs)
    executable = folder / "c2_evidence_match.exe"
    command = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:"{executable}"'
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=folder, timeout=120, check=True)
    return executable


def start_peers(stack, ref, rules, focal, folder, audit=None):
    init = ref.exchange(timeout=10)
    expected = json.loads(rules.read_bytes())["experimental"]
    if init["type"] != "init" or init["rules"] != expected or "own_openings" in init:
        raise RuntimeError("referee init mismatch")
    players = {}
    for seat, packet in enumerate(seat_init_packets(init, (1, 1, 1, 1), 1000)):
        if seat != focal:
            player = frozen_v3(folder)
            stack.callback(player.close)
            if audit is not None:
                audit(packet, seat)
            player.exchange(packet, reply=False)
            players[seat] = player
    return players, init["first_actor"]


def play(executable, rules, seed, focal, policy, folder, prior=None, *, windows=False, live_audit=False,
         audit=None, model=None, keep_events=False):
    events, actors, reply_ply = [], [0] * 4, [0] * 4
    start = perf_counter()
    with ExitStack() as stack:
        command = [str(executable), str(rules), str(seed), str(focal), policy]
        if windows:
            command.insert(1, "--windows")
        if live_audit:
            command.insert(1, "--live-audit")
        if prior is not None:
            command.append(str(prior))
        if model is not None:
            command.append(str(model))
        ref = Peer(command, folder)
        stack.callback(ref.close)
        players, first = start_peers(stack, ref, rules, focal, folder, audit)
        first_actor = None
        while True:
            message = ref.exchange(timeout=10)
            if message.get("type") == "end":
                break
            if live_audit and message.get("type") == "fault":
                raise RuntimeError(message["reason"])
            if message.get("type") == "step":
                event = message["event"]
                if len(event) != 8 or event[0] != len(events) + 1:
                    raise RuntimeError("referee step sequence mismatch")
                if not events:
                    first_actor = event[1]
                events.append(event)
                actors[event[1]] += 1
                continue
            seat, ply = message["actor"], message["ply"]
            if seat == focal or ply != len(events):
                raise RuntimeError("wrong external seat or decision index")
            turn = dict(message, type="turn", events=events[reply_ply[seat]:])
            validate_teacher_turn(turn, 1, seat, reply_ply[seat])
            if audit is not None:
                audit(turn, seat)
            move = check_reply(players[seat].exchange(turn, timeout=5), turn)
            reply_ply[seat] = ply
            ref.exchange(dict(episode=1, ply=ply, move=move), reply=False)
        for seat, player in players.items():
            tail = dict(type="match_end", version=1, episode=1, seat=seat, ply=reply_ply[seat], events=[])
            if audit is not None:
                audit(tail, seat)
            player.exchange(tail, reply=False)
            if player.process.wait(timeout=5) != 0:
                raise RuntimeError("v3 failed at close")
        if ref.process.wait(timeout=5) != 0 or message["plies"] != len(events) or first_actor != first:
            raise RuntimeError("referee failed to settle")
    result = dict(message, seed=seed, focal=focal, first=first, policy=policy, decisions=actors,
                  seconds=perf_counter() - start)
    if audit is not None or keep_events:
        result["events"] = events
    return result


def labels(row):
    result = match_result(row["result"], row["end_reason"])
    if result["kind"] == "truncated":
        return "unknown", 0.0, 1.0
    if result["winner"] is None:
        return "draw", 0.5, 0.5
    if result["winner"] == row["focal"] % 2:
        return "win", 1.0, 1.0
    return "loss", 0.0, 0.0


def compare(panels):
    if not panels:
        return None
    rows = {policy: [row for panel in panels for row in panel if row["policy"] == policy] for policy in POLICIES}
    counts = {policy: dict(Counter(labels(row)[0] for row in arm)) for policy, arm in rows.items()}
    bounds = {policy: [mean(labels(row)[i] for row in arm) for i in (1, 2)] for policy, arm in rows.items()}
    block_deltas = []
    for panel in panels:
        old, new = ([labels(row) for row in panel if row["policy"] == policy] for policy in POLICIES)
        block_deltas.append([mean(row[1] for row in new)-mean(row[2] for row in old),
                             mean(row[2] for row in new)-mean(row[1] for row in old)])
    lows, highs = zip(*block_deltas)
    return dict(blocks=len(panels), games_per_arm=len(panels)*4, counts=counts, bounds=bounds,
                delta_bounds=[mean(lows), mean(highs)], bootstrap95=[paired_interval(lows)[0], paired_interval(highs)[1]],
                block_delta_bounds=block_deltas, block_variance=[variance(v) if len(v)>1 else None for v in (lows, highs)])


def matrix(folder, profile, executable, run_missing):
    rules = ROOT / "config" / PROFILES[profile]
    summary, failures, partial = [], [], 0
    for seed in SEEDS:
        panel = []
        for focal in range(4):
            # Alternate leg order without moving either arm's physical seat.
            for policy in POLICIES[::1 if (seed+focal) % 2 == 0 else -1]:
                path = folder / f"{profile}-{seed}-{focal}-{policy}.json"
                fault = path.with_suffix(".fault.json")
                if run_missing and not path.exists() and not fault.exists():
                    try:
                        save(path, play(executable, rules, seed, focal, policy, folder))
                    except Exception as error:
                        save(fault, dict(seed=seed, focal=focal, policy=policy, error=str(error)))
                        raise
                if path.exists():
                    row = json.loads(path.read_bytes())
                    assert (row["seed"], row["focal"], row["policy"]) == (seed, focal, policy)
                    panel.append(row)
                if fault.exists():
                    failures.append(json.loads(fault.read_bytes()))
        if len(panel) == 8:
            assert len({(r["opening"], r["first"]) for r in panel}) == 1
            summary.append(panel)
        else:
            partial += len(panel)
        if run_missing and len(panel) == 8:
            print(f"{profile} block {len(summary)}/{len(SEEDS)} seed={seed}", flush=True)
    assert len({panel[0]["opening"] for panel in summary}) == len(summary)
    return dict(result=compare(summary), planned_blocks=len(SEEDS), partial_games=partial,
                technical=failures, first_seats=[panel[0]["first"] for panel in summary])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--summarize", action="store_true")
    options = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    assert digest(PLAYER) == V3
    manifest = WORK / "panel.json"
    freeze_paths = [Path(__file__), ROOT / "tests/c2_evidence_match.cpp", ROOT / "sim/decision.h",
                    ROOT / "strategy/flag_objective.h", ROOT / "strategy/contact_evidence.h"]
    freeze_paths += [ROOT / "config" / name for name in PROFILES.values()]
    panel = dict(seeds=list(SEEDS), focal_seats=list(range(4)), policies=POLICIES, cap=400, v3=V3,
                 inputs={p.relative_to(ROOT).as_posix(): digest(p) for p in freeze_paths})
    panel["policies"] = list(POLICIES)
    executable = WORK / "c2_evidence_match.exe"
    if manifest.exists():
        sealed = json.loads(manifest.read_bytes())
        assert sealed == dict(panel, executable=digest(executable))
    elif not options.summarize:
        executable = build(WORK)
        save(manifest, dict(panel, executable=digest(executable)))
    start = perf_counter()
    results = {name: matrix(WORK, name, executable, not options.summarize) for name in PROFILES}
    save(WORK / "summary.json", dict(elapsed_seconds=perf_counter()-start, **results))
    print(json.dumps(results))
    if any(row["technical"] for row in results.values()):
        raise SystemExit("The panel contains technical failures")


if __name__ == "__main__":
    main()
