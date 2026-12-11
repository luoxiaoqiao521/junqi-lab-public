"""RT paired matches and off-panel cost probes."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
import json
from math import ceil
from pathlib import Path
from statistics import mean
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from c2_paired_evidence import (  # also installs the shared tools import path
    PLAYER, POLICIES, PROFILES, V3, compare, digest, save,
)
from arena_runner import Peer, check_reply, seat_init_packets
from compare_qq_rules import VC
from serial_public_teacher_replies import frozen_v3, validate_teacher_turn

WORK = ROOT / "build/rt/halving"
EXE = WORK / "rt_rollout_teacher.exe"
TRAPS = WORK / "rt_hb_fusion.exe"
CONFIG = ROOT / "config/rt-rollout-teacher.json"
PRIOR = ROOT / "data/derived/c3-human-layout-prior/marginal.json"
PRIOR_HASH = "98fa59622f21b7a6d180aa8b6e7df07aad535c8b0e9b87ee254527cb0aa8ffbf"
STUDENT = "flag-route-belief"
TEACHER = "rt-flag-route-belief"
PROBE_SEEDS = (615851783, 615851784, 615851785)
ATTEMPT_LIMITS = (4, 32)
LANES = 6
RECEIVE = 60


def build(source, executable):
    files = ["core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", source]
    inputs = " ".join(f'"{ROOT / file}"' for file in files)
    command = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {inputs} /Fe:"{executable}"'
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=WORK, timeout=120, check=True)


def verify_assets():
    if not PLAYER.is_file() or digest(PLAYER) != V3:
        raise RuntimeError("missing or mismatched frozen v3")
    if not PRIOR.is_file() or digest(PRIOR) != PRIOR_HASH:
        raise RuntimeError("missing or mismatched C3 aggregate prior")


class MatchRun:
    def __init__(self, profile, seed, focal, policy, companions, config):
        rules = ROOT / "config" / PROFILES[profile]
        self.expected_rules = json.loads(rules.read_bytes())["experimental"]
        self.command = [str(EXE), str(rules), str(seed), str(focal), policy,
                        companions, str(PRIOR), str(config) if config else "-"]
        self.identity = dict(profile=profile, seed=seed, focal=focal, policy=policy, companions=companions)
        self.events, self.roots = [], []
        self.cursor = [0] * 4

    def run(self):
        start = perf_counter()
        with ExitStack() as stack:
            ref = Peer(self.command, WORK)
            stack.callback(ref.close)
            init = self.message(ref)
            if init["type"] != "init" or init["rules"] != self.expected_rules or "own_openings" in init:
                raise RuntimeError("invalid native init")
            players = self.start_players(stack, init)
            first = init["first_actor"]
            end = self.drive(ref, players)
            self.close_players(players)
            if (ref.process.wait(timeout=RECEIVE) or end["plies"] != len(self.events)
                    or not self.events or self.events[0][1] != first):
                raise RuntimeError("native referee did not settle")
        counts = Counter(event[1] for event in self.events)
        return dict(end, **self.identity, first=first, decisions=[counts[i] for i in range(4)],
                    seconds=perf_counter() - start, rt=self.roots)

    def start_players(self, stack, init):
        players = {}
        if self.identity["companions"] in {"v3", "v3-prefix"}:
            for seat, packet in enumerate(seat_init_packets(init, (1, 1, 1, 1), 1000)):
                if seat == self.identity["focal"]:
                    continue
                player = frozen_v3(WORK)
                stack.callback(player.close)
                player.exchange(packet, timeout=RECEIVE, reply=False)
                players[seat] = player
        return players

    def message(self, peer):
        message = peer.exchange(timeout=RECEIVE)
        if message.get("type") == "fault":
            raise RuntimeError(message["reason"])
        return message

    def drive(self, ref, players):
        while True:
            message = self.message(ref)
            kind = message.get("type")
            if kind == "end":
                return message
            if kind == "step":
                event = message["event"]
                if len(event) != 8 or event[0] != len(self.events) + 1:
                    raise RuntimeError("referee step sequence mismatch")
                self.events.append(event)
            elif kind == "rt":
                if message["ply"] != len(self.events):
                    raise RuntimeError("RT root sequence mismatch")
                self.roots.append(message)
            else:
                self.reply(ref, players, message)

    def reply(self, ref, players, turn):
        seat, ply = turn["actor"], turn["ply"]
        if seat not in players or ply != len(self.events):
            raise RuntimeError("wrong external actor or decision index")
        turn = dict(turn, type="turn", events=self.events[self.cursor[seat]:])
        validate_teacher_turn(turn, 1, seat, self.cursor[seat])
        move = check_reply(players[seat].exchange(turn, timeout=RECEIVE), turn)
        self.cursor[seat] = ply
        ref.exchange(dict(episode=1, ply=ply, move=move), timeout=RECEIVE, reply=False)

    def close_players(self, players):
        for seat, peer in players.items():
            peer.exchange(dict(type="match_end", version=1, episode=1, seat=seat, ply=self.cursor[seat], events=[]),
                          timeout=RECEIVE, reply=False)
            if peer.process.wait(timeout=RECEIVE):
                raise RuntimeError("v3 failed at close")


def probe_config(attempts):
    return dict(schema="rollout-teacher-v2", worlds=8, repeats=2, attempts_per_world=attempts,
                proof_nodes=2048, horizon=400, sequential_halving=True, behaviour="uniform",
                screen_worlds=2, confidence_milli=1645)


def percentile(values, frac):
    return sorted(values)[ceil(frac * len(values)) - 1] if values else None


def probe_summary(roots, worlds):
    seconds = [root["ns"] * 1e-9 for root in roots]
    sampled = [root for root in roots if (root["sampled"] or root["empty"]) and not root["exact"]]
    truncated = sum(c[3] for root in roots for c in root["candidates"])
    trials = sum(c[4] for root in roots for c in root["candidates"])
    changed = sum(r["old"] != r["new"] for r in roots)
    empty = sum(r["empty"] for r in roots)
    screening = [round_ for r in roots for round_ in r["screening"]]
    attempted = [r for r in sampled if r["sampled"] or r["attempts"]]
    return dict(roots=len(roots), p50=percentile(seconds, .5), p99=percentile(seconds, .99),
                mean=mean(seconds) if seconds else None, changed=changed, stayed=len(roots)-changed-empty,
                empty=empty, forced=sum(r["forced"] for r in roots), exact=sum(r["exact"] for r in roots),
                insufficient=sum(r["sampled"] < worlds for r in attempted), final_sampled=len(attempted),
                screening_empty=sum(r[0] == 0 for r in screening), screening_rounds=len(screening),
                sampling={k: sum(r[k] for r in roots) + sum(r[i] for r in screening)
                          for i, k in enumerate(("attempts", "rejected", "unresolved", "failed_fill"), 2)},
                truth_proof=dict(Counter(r["truth_proof"] for r in sampled if r["truth_proof"] >= 0)),
                truncated=truncated, trials=trials)


def run_probes():
    for attempts in ATTEMPT_LIMITS:
        save(WORK / f"probe-{attempts}.json", probe_config(attempts))
    with ThreadPoolExecutor(max_workers=LANES) as pool:
        jobs = {}
        for seed in PROBE_SEEDS:
            focal = (seed - PROBE_SEEDS[0]) * 3 % 4
            for attempts in (0, *ATTEMPT_LIMITS):
                config = WORK / f"probe-{attempts}.json" if attempts else None
                match = MatchRun("dark", seed, focal, TEACHER if attempts else STUDENT, "probe", config)
                jobs[pool.submit(match.run)] = (seed, attempts)
        for done in as_completed(jobs):
            seed, attempts = jobs[done]
            row = done.result()
            save(WORK / f"probe-dark-{seed}-{attempts}.json", row)
            numbers = probe_summary(row["rt"], 8) if attempts else {"plies": row["plies"], "seconds": row["seconds"]}
            print(json.dumps(dict(seed=seed, attempts=attempts, **numbers)), flush=True)
    (WORK / "probe-build.sha256").write_text(digest(EXE) + "\n", encoding="ascii")


def v3_baselines():
    with ThreadPoolExecutor(max_workers=LANES) as pool:
        jobs = {pool.submit(MatchRun("dark", seed, seat, STUDENT, "v3", None).run): (seed, seat)
                for seed in PROBE_SEEDS for seat in range(4)}
        for done in as_completed(jobs):
            seed, seat = jobs[done]
            row = done.result()
            save(WORK / f"probe-v3-dark-{seed}-{seat}.json", row)
            print(json.dumps(dict(seed=seed, seat=seat, turns=row["decisions"][seat], seconds=row["seconds"])),
                  flush=True)


def append_jsonl(path, record):
    with path.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record, separators=(",", ":")) + "\n")


def panel_manifest():
    subprocess.run(["git", "ls-files", "--error-unmatch", CONFIG.relative_to(ROOT)], cwd=ROOT,
                   stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", CONFIG.relative_to(ROOT)], cwd=ROOT, check=True)
    seeds_path = ROOT / "ops/iteration-panel-seeds.json"
    seeds = json.loads(seeds_path.read_bytes())
    seed_hash = digest(seeds_path)
    if len(set(seeds)) != 79 or seed_hash != "46742a9974fce134615db7e180d7e908a3098cbba53418e8198bc835c735d92a":
        raise RuntimeError("invalid iteration panel")
    paths = [Path(__file__), ROOT / "tests/rt/match.cpp", ROOT / "sim/rollout_teacher.h", ROOT / "sim/decision.h",
             EXE, CONFIG, *(ROOT / "config" / name for name in PROFILES.values())]
    return dict(schema="rt-panel-v1", seeds=seeds, iteration_sha256=seed_hash, prior_sha256=PRIOR_HASH, v3_sha256=V3,
                inputs={p.relative_to(ROOT).as_posix(): digest(p) for p in paths})


def records(path):
    rows = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            key = (row["seed"], row["focal"], row["policy"])
            if key in rows:
                raise RuntimeError("duplicate RT panel leg")
            rows[key] = row
    return rows


def games(seeds):
    for seed in seeds:
        for seat in range(4):
            arms = (STUDENT, TEACHER) if (seed + seat) % 2 == 0 else (TEACHER, STUDENT)
            for arm in arms:
                yield seed, seat, arm


def validated_blocks(rows, seeds, companions, profile, fingerprint):
    for key, row in rows.items():
        if (key[0] not in seeds or key[1] not in range(4) or key[2] not in {STUDENT, TEACHER} or
                row["profile"] != profile or row["companions"] != companions or
                row["evidence_sha256"] != fingerprint):
            raise RuntimeError("RT leg provenance mismatch")
    blocks = []
    for seed in seeds:
        keys = list(games((seed,)))
        if all(key in rows for key in keys):
            block = [rows[key] for key in keys]
            if len({(row["first"], row["opening"]) for row in block}) != 1:
                raise RuntimeError("RT pairing opening mismatch")
            blocks.append(block)
    return blocks


def run_games(rows, seeds, companions, profile, path, fingerprint):
    with ThreadPoolExecutor(max_workers=LANES) as pool:
        jobs = {}
        for seed, seat, arm in games(seeds):
            key = seed, seat, arm
            if key not in rows:
                match = MatchRun(profile, seed, seat, arm, companions, CONFIG if arm == TEACHER else None)
                jobs[pool.submit(match.run)] = key
        failed = []
        for done in as_completed(jobs):
            key = jobs[done]
            try:
                row = done.result()
            except Exception as exc:
                failed.append((key, str(exc)))
                continue
            row["evidence_sha256"] = fingerprint
            append_jsonl(path, row)
            rows[key] = row
            print(json.dumps(dict(profile=profile, companions=companions, game=key, seconds=row["seconds"])),
                  flush=True)
        if failed:
            raise RuntimeError(f"RT game failures: {failed}")


def panel_summary(blocks, worlds):
    aliases = dict(zip((STUDENT, TEACHER), POLICIES, strict=True))
    score = compare([[dict(row, policy=aliases[row["policy"]]) for row in block] for block in blocks])
    if score is None:
        return None
    score["point_estimate"] = mean(score["delta_bounds"])
    for field in ("counts", "bounds"):
        score[field] = {name: score[field][alias] for name, alias in aliases.items()}
    roots = [root for block in blocks for row in block if row["policy"] == TEACHER for root in row["rt"]]
    score["rt"] = probe_summary(roots, worlds)
    return score


def interim_dark(rows, seeds, fingerprint, worlds):
    first = seeds[:40]
    subset = {key: row for key, row in rows.items() if key[0] in first}
    blocks = validated_blocks(subset, first, "v3", "dark", fingerprint)
    if len(blocks) != 40:
        return None
    summary = panel_summary(blocks, worlds)
    upper = summary["bootstrap95"][1]
    return dict(blocks=40, optimistic_upper=upper, futile=upper < 0)


def run_panel(companions, profile, offset, count):
    manifest = panel_manifest()
    freeze = WORK / "panel.json"
    if freeze.exists():
        if json.loads(freeze.read_bytes()) != manifest:
            raise RuntimeError("RT panel provenance changed")
    else:
        save(freeze, manifest)
    seeds = manifest["seeds"]
    if not 0 <= offset < offset + count <= len(seeds):
        raise RuntimeError("invalid resumable block interval")
    fingerprint = digest(freeze)
    worlds = json.loads(CONFIG.read_bytes())["worlds"]
    dark = companions == "v3" and profile == "dark"
    require_panel_entry(dark, seeds, fingerprint, worlds, offset, count)
    path = WORK / f"{companions}-{profile}.jsonl"
    rows = records(path)
    validated_blocks(rows, seeds, companions, profile, fingerprint)
    run_games(rows, seeds[offset:offset + count], companions, profile, path, fingerprint)
    blocks = validated_blocks(rows, seeds, companions, profile, fingerprint)
    summary = panel_summary(blocks, worlds)
    save(WORK / f"{companions}-{profile}-summary.json", summary)
    if dark and offset <= 39 < offset + count:
        result = interim_dark(rows, seeds, fingerprint, worlds)
        if result is not None:
            print(json.dumps(dict(interim=result)), flush=True)


def require_panel_entry(dark, seeds, fingerprint, worlds, offset, count):
    guard = json.loads((WORK / "isolation.json").read_bytes())
    if guard["config"] != digest(CONFIG) or guard["exe"] != digest(EXE) or not all(guard["gates"].values()):
        raise RuntimeError("RT panel requires passing isolation and both traps for its frozen inputs")
    prior = records(WORK / "v3-dark.jsonl")
    if dark:
        if offset < 40 < offset + count:
            raise RuntimeError("RT batch would cross the preregistered interim boundary")
        if offset >= 40:
            interim = interim_dark(prior, seeds, fingerprint, worlds)
            if interim is None or interim["futile"]:
                raise RuntimeError("RT interim requires 40 complete blocks and no futility stop")
    else:
        blocks = validated_blocks(prior, seeds, "v3", "dark", fingerprint)
        result = panel_summary(blocks, worlds)
        if (len(blocks) != len(seeds) or result["bootstrap95"][0] <= 0 or
                result["rt"]["empty"] / result["rt"]["roots"] > .05):
            raise RuntimeError("RT phase 2 requires a passing dark main gate")


def check_isolation():
    build("tests/inv/hb_fusion.cpp", TRAPS)
    gates = {}
    with ThreadPoolExecutor(max_workers=len(PROFILES)) as pool:
        jobs = {pool.submit(subprocess.run, [EXE, "--isolation", ROOT / "config" / rule, PRIOR, CONFIG],
                            text=True, capture_output=True, cwd=ROOT, timeout=240): profile
                for profile, rule in PROFILES.items()}
        for done in as_completed(jobs):
            result = done.result()
            profile = jobs[done]
            print(f"{profile} {result.stdout}{result.stderr}", end="", flush=True)
            gates[f"isolation_{profile}"] = result.returncode == 0 and "PASS RT isolation 16/16" in result.stdout
    path = ROOT / "config" / PROFILES["dark"]
    trap = subprocess.run([TRAPS, path, "--rt", CONFIG], text=True, capture_output=True, cwd=ROOT, timeout=60)
    print(trap.stdout + trap.stderr, end="", flush=True)
    for name in ("strategy-fusion", "partner-telepathy"):
        gates[name] = f"PASS RT {name}: hidden chooser and legal reveal positive control" in trap.stdout
    result = dict(gates=gates, config=digest(CONFIG), exe=digest(EXE), traps=digest(TRAPS))
    save(WORK / "isolation.json", result)
    print(json.dumps(result), flush=True)
    return all(gates.values())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--isolation", action="store_true")
    parser.add_argument("--panel", nargs=4, metavar=("COMPANIONS", "PROFILE", "OFFSET", "COUNT"))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    verify_assets()
    if args.build:
        build("tests/rt/match.cpp", EXE)
    if args.probe:
        run_probes()
    if args.baseline:
        v3_baselines()
    if args.isolation and not check_isolation():
        raise SystemExit(1)
    if args.panel:
        companions, profile, offset, count = args.panel
        if companions not in {"t1", "v3"} or profile not in PROFILES:
            parser.error("invalid companion or profile")
        run_panel(companions, profile, int(offset), int(count))


if __name__ == "__main__":
    main()
