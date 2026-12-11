"""Verify explicit CW profiles and run the native regression gates."""

import argparse
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
WORK = BUILD / "cw"
ENGINE = BUILD / "junqi.exe"
MIRROR = BUILD / "cw_mirror.exe"
V3 = BUILD / "private/grandmaster_v3.py"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
C12 = "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"
PROFILES = ("ruleset", "ruleset-selfplay", "ruleset-selfplay-reveal")
STATUS = "用户裁定 2026-12-11，人谱佐证，未经 QQ 实测"
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests/cw")]

import arena_runner as arena
from native_support import build, build_rt


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def rule(name, cw=True):
    return ROOT / "config" / (name + ("-cw" if cw else "") + ".json")


def check_profiles():
    result = {}
    for name in PROFILES:
        before, after = rule(name, False), rule(name)
        expected = json.loads(before.read_bytes())
        require(expected["experimental"]["turn.order"] == "ccw", f"{name} lacks CCW control")
        expected["experimental"]["turn.order"] = "cw"
        expected["evidence_status"] = STATUS
        require(json.loads(after.read_bytes()) == expected, f"unexpected {name} config difference")
        result[name] = {"ccw": digest(before), "cw": digest(after),
                        "changed_keys": ["experimental.turn.order", "evidence_status"]}
    return result


def invoke(command, *, cwd=ROOT, code=0):
    result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=900)
    if result.returncode != code:
        print(result.stderr.decode("utf-8", errors="replace"), file=sys.stderr, flush=True)
        raise ValueError(f"{Path(command[0]).name} exited {result.returncode}, expected {code}")
    return result.stdout


def check_mirrors():
    totals = {}
    for name in PROFILES:
        row = json.loads(invoke([MIRROR, rule(name, False), rule(name)]))
        require(row["games"] == 200, f"{name} mirror denominator differs")
        totals[name] = row
        print(f"PASS mirror {name} {row}", flush=True)
    return totals


def v3_game(folder, index):
    seat, episode, seed = index % 4, index + 1, 915601 + index
    profile = PROFILES[1 + index // 4]
    obs = ROOT / "config" / ("observation.json" if index < 4 else "observation-reveal.json")
    with ExitStack() as stack:
        def peer(command):
            client = arena.Peer(command, folder)
            stack.callback(client.close)
            return client

        referee = peer([ENGINE, "arena-referee", rule(profile), obs, str(seed), str(episode), "2222"])
        init = referee.exchange()
        require(init["turn_order"] == [0, 3, 2, 1], "referee used unexpected direction")
        packets = arena.seat_init_packets(init, (2,) * 4, 100)
        players = [peer([sys.executable, "-I", "-B", ROOT / "tests/cw/v3_observer.py", V3]
                        if actor == seat else arena.player_command("flag-route", ENGINE, arena.SDK_PLAYER))
                   for actor in range(4)]
        result, events, cursors, _, decisions = arena.drive(referee, players, packets, 1.0, None, [], [])
        require(result["kind"] != "technical" and decisions[seat] > 0,
                f"v3 smoke game {episode} failed: {result}, v3 exit {players[seat].process.poll()}")
        for actor, player in enumerate(players):
            player.exchange(dict(type="match_end", version=2, episode=episode, seat=actor,
                                 ply=len(events), events=events[cursors[actor]:], kind=result["kind"],
                                 winner=result["winner"], reason=result["reason"]), reply=False)
            require(player.process.wait(timeout=3) == 0, f"v3 smoke game {episode} end sync failed")
    return dict(seed=seed, seat=seat, profile=profile, plies=len(events), v3_turns=decisions[seat],
                terminal=result["kind"], events_sha256=sha256(json.dumps(events).encode()).hexdigest())


def check_v3(work):
    require(digest(V3) == C12, "C12 frozen v3 hash differs")
    rows = []
    for index in range(8):
        rows.append(v3_game(work, index))
        print(f"PASS v3 game {index + 1} plies={rows[-1]['plies']} turns={rows[-1]['v3_turns']}",
              flush=True)
    return rows


def check_native(work):
    build(ROOT, work)
    for name in PROFILES[1:]:
        output = invoke([work / "t1.exe", "--live-fixtures", rule(name)])
        require(b"PASS T1 hidden swaps 16/16; truth-injecting controls 16/16" in output and
                b"PASS arena sample hidden swaps 16/16" in output, "T1 simultaneous controls missing")
    hb = [work / "hb.exe", rule(PROFILES[2])]
    output = invoke(hb)
    for mode, trap in (("fusion", "strategy-fusion"), ("partner", "partner-telepathy")):
        require(f"PASS HB {trap}:".encode() in output, f"missing HB {trap} success")
        broken = subprocess.run([*hb, mode], capture_output=True, timeout=60, cwd=work)
        require(broken.returncode == 1 and f"HB {trap} hidden selector chose A".encode() in broken.stderr,
                f"HB {trap} deliberate control did not fail as expected")
    return {"T1_hidden_per_profile": 16, "T1_positive_per_profile": 16, "HB_traps": 2,
            "HB_negative_controls": 2}


def check_rt(rt, work):
    if (ROOT / "sim/rollout_teacher.h").is_file():
        rt = ROOT
    elif rt is None:
        return None
    else:
        rt = rt.resolve()
    settings = rt / "config/rt-rollout-teacher.json"
    head = invoke(["git", "-C", rt, "rev-parse", "HEAD"]).decode().strip()
    source_check = ["git", "-C", rt, "diff", "--quiet", head, "--",
                    "core", "sim", "observe", "belief", "strategy", "tests/rt", settings.relative_to(rt)]
    invoke(source_check)
    executable = build_rt(rt, work)
    invoke(source_check)
    result = {"exe_sha256": digest(executable), "config_sha256": digest(settings),
              "head": head, "profiles": {}}
    for name in PROFILES[1:]:
        output = invoke([executable, "--isolation", rule(name), PRIOR, settings])
        require(b"PASS RT isolation 16/16, final sampling " in output, "RT isolation evidence missing")
        result["profiles"][name] = output.decode("ascii").strip()
    return result


def check_ladder(work):
    counts = {}
    for level, name in enumerate(PROFILES[:2], 1):
        output = invoke([work / "ladder.exe", rule(name), PRIOR, str(level), "10000"], cwd=work)
        rows = [json.loads(line) for line in output.splitlines()]
        categories = Counter(row["category"] for row in rows)
        wins = sum(bool(row["winning"]) for row in rows)
        require(len(rows) == 10000 and all(row["passed"] for row in rows) and
                sorted(categories.values()) == ([2000] * 5 if level == 1 else [2500] * 4) and
                wins == (6000 if level == 1 else 0), f"L{level} coverage or decision gate did not pass")
        counts[str(level)] = {"cases": dict(categories), "winning_roots": wins,
                              "sha256": sha256(output).hexdigest()}
    return counts


def check_prior():
    permutation = list(map(int, invoke([MIRROR, "--slots"]).split()))
    counts = json.loads(PRIOR.read_bytes())["counts"]
    require(len(counts) == 25 and sorted(permutation) == list(range(25)) and
            all(permutation[j] == i for i, j in enumerate(permutation)), "invalid C3 reflection")
    changed = sum(row != counts[permutation[i]] for i, row in enumerate(counts))
    variation = []
    for row, partner in zip(counts, permutation, strict=True):
        reflected = counts[partner]
        total, reflected_total = sum(row), sum(reflected)
        require(total > 0 and reflected_total > 0, "C3 marginal has an empty row")
        variation.append(sum(abs(a / total - b / reflected_total)
                             for a, b in zip(row, reflected, strict=True)) / 2)
    return {"sha256": digest(PRIOR), "slots": 25, "swapped_pairs": sum(i < j for i, j in enumerate(permutation)),
            "asymmetric_slots": changed, "empirical_tv_max": round(max(variation), 6)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rt-worktree", type=Path, help="RT checkout to test before RT is merged")
    parser.add_argument("--mirror-only", action="store_true")
    args = parser.parse_args()
    started = perf_counter()
    gates, result = {}, {}
    try:
        result["profiles"] = check_profiles()
        gates["profiles"] = True
        result["mirror"] = check_mirrors()
        gates["mirror"] = True
        if not args.mirror_only:
            assets = json.loads((ROOT / "ops/worktree-assets.json").read_bytes())
            require(digest(PRIOR) == assets[PRIOR.relative_to(ROOT).as_posix()], "C3 prior hash differs")
            WORK.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=WORK) as folder:
                scratch = Path(folder)
                result["v3"] = check_v3(scratch)
                result["v3_sha256"] = digest(V3)
                gates["v3"] = True
                result["native"] = check_native(scratch)
                gates["t1_hb"] = True
                rt = check_rt(args.rt_worktree, scratch)
                if rt is None:
                    gates["rt"] = "deferred: RT not merged"
                    print(gates["rt"], flush=True)
                else:
                    result["rt"] = rt
                    gates["rt"] = True
                result["ladder"] = check_ladder(scratch)
                gates["ladder"] = True
                result["c3"] = check_prior()
                gates["c3_diagnostic"] = True
    except (OSError, ValueError, subprocess.SubprocessError, arena.PeerFault, RuntimeError) as error:
        if isinstance(error, (ValueError, RuntimeError)):
            print(error, file=sys.stderr, flush=True)
        result["failure"] = type(error).__name__
    print(json.dumps(dict(gates=gates, seconds=round(perf_counter() - started, 3), **result), sort_keys=True))
    return int("failure" in result)


if __name__ == "__main__":
    sys.exit(main())
