"""Run a frozen two-seat M1 laboratory baseline through the serial worker."""
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
import json
import os
import subprocess

from arena_runner import Peer, check_reply, seat_init_packets
from compare_qq_rules import VC
from serial_public_teacher_replies import frozen_v3, validate_teacher_turn
from serial_stepa import CANDIDATE, PLAYER, PROFILES, ROOT, TRIAL, V3, digest, read, write_receipt

WORK = ROOT / "build/b0-frozen-m1"
EXE = WORK / "b0.exe"
OLD = TRIAL.parent / "evidence.json"
PLAN = ROOT / "ops/research-plans/b0-frozen-m1-v3.md"
M1 = "5ce8838dedb61436a3bb9ebb5222c6464cda4d6b5675e44cab36538a611db2a8"


def seal():
    files = [PLAN, ROOT / "tests/b0_m1_anchor.cpp", CANDIDATE, PLAYER, OLD, *PROFILES.values(),
             ROOT / "config/observation.json", ROOT / "config/observation-reveal.json"]
    if digest(PLAYER) != V3 or digest(CANDIDATE) != M1:
        raise ValueError("frozen player hash mismatch")
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in files}


def cmd(mode, profile, *args):
    return list(map(str, (EXE, mode, PROFILES[profile], CANDIDATE, *args)))


def gate():
    sources = ["core/board.cpp", "core/rules.cpp", "core/layout.cpp", "core/state.cpp", "tests/b0_m1_anchor.cpp"]
    files = " ".join(f'"{(ROOT / name).as_posix()}"' for name in sources)
    build = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:b0.exe'
    subprocess.run(f'cmd.exe /d /s /c "{build}"', cwd=WORK, timeout=120, check=True)
    checks = {}
    for profile in PROFILES:
        checks[profile] = json.loads(subprocess.check_output(cmd("gate", profile), timeout=60))
        assert checks[profile] == dict(left_enemy=16, right_enemy=16, ally=16, own_positive=16)
    write_receipt(WORK / "gate.json", dict(inputs=seal(), binary=digest(EXE), isolation=checks))


def create_peers(stack, profile, seed, team):
    ref = Peer(cmd("match", profile, seed, team), WORK)
    stack.callback(ref.close)
    init = ref.exchange(timeout=10)
    assert init["episode"] == 1 and init["version"] == 1 and "own_openings" not in init
    assert init["rules"] == read(PROFILES[profile])["experimental"]
    packets = seat_init_packets(init, (1, 1, 1, 1), 1000)
    peers = []
    for seat in range(4):
        player = Peer(cmd("seat", profile), WORK) if seat % 2 == team else frozen_v3(WORK)
        stack.callback(player.close)
        player.exchange(packets[seat], reply=False)
        peers.append(player)
    assert len({p.process.pid for p in peers}) == 4
    return ref, peers


def play(profile, seed, team):
    times = [[], [], [], []]
    cursor = [0] * 4
    with ExitStack() as stack:
        ref, peers = create_peers(stack, profile, seed, team)
        while True:
            turn = ref.exchange(timeout=10)
            if turn["type"] == "end":
                break
            seat = turn["actor"]
            m1 = seat % 2 == team
            if m1:
                assert turn["type"] == "m1_turn" and turn["episode"] == 1
                assert all(r == -1 or s == seat or r == 0 and turn["visible_flags"] & (1 << s)
                           for s, r in zip(turn["seats"], turn["ranks"]))
            else:
                validate_teacher_turn(turn, 1, seat, cursor[seat])
            cursor[seat] = turn["ply"]
            start = perf_counter()
            response = peers[seat].exchange(turn, timeout=5)
            times[seat].append((perf_counter() - start) * 1000)
            proof = {"decision_hash": response.pop("decision_hash")} if m1 else {}
            move = check_reply(response, turn)
            ref.exchange(dict(episode=1, ply=turn["ply"], move=move, **proof), reply=False)
        for s, player in enumerate(peers):
            player.exchange(dict(type="match_end", version=1, episode=1, seat=s, ply=cursor[s], events=[]), reply=False)
            assert player.process.wait(timeout=4) == 0
        assert ref.process.wait(timeout=5) == 0
    assert sum(map(len, times)) == turn["plies"] == len(turn["events"])
    return dict(turn, latency_ms=times, profile=profile, team=team, seed=seed)


def matches(profile):
    checks = read(WORK / "gate.json")
    assert checks["inputs"] == seal() and checks["binary"] == digest(EXE)
    hashes = read(OLD)["receipts"]
    for seed in range(1112200, 1112208):
        for team in (0, 1):
            path = WORK / f"match-{profile}-{seed}-{team}.json"
            if path.exists():
                existing = read(path)
                assert existing["binary"] == checks["binary"] and not existing["technical"]
                continue
            start = perf_counter()
            try:
                row = play(profile, seed, team)
                for arm in (0, 2):
                    p = TRIAL / f"anchor-{profile}-{seed}-{team}-{arm}.json"
                    assert digest(p) == hashes["opaque-transport/" + p.name] and read(p)["opening"] == row["opening"]
                row.update(technical=False, binary=checks["binary"], seconds=perf_counter()-start)
            except Exception as exc:
                write_receipt(WORK / f"fault-{profile}-{seed}-{team}.json", dict(type=type(exc).__name__, message=str(exc)))
                raise
            write_receipt(path, row)


def main():
    stage_folder = ROOT / "build/serial" / os.environ["JUNQI_SERIAL_KEY"]
    stage, = [r["stage"] for p in stage_folder.glob("[0-9].json") if (r := read(p))["status"] == "running"]
    if stage == "gate":
        gate()
    elif stage in PROFILES:
        matches(stage)
    elif stage == "score":
        from b0_scorecard import summarize
        summarize()
    elif stage.startswith("regression"):
        from serial_wave4_v5 import isolated_check
        isolated_check(WORK, stage)
    else:
        raise ValueError(stage)
    print("JUNQI_RESEARCH inconclusive")
    print("JUNQI_VERDICT accepted")


if __name__ == "__main__":
    main()
