"""Measure four-seat, no-clock protocol-v1 reference games on both CW profiles."""

from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from yardstick import SOURCE


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import arena_runner as arena


FROZEN = "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad"
PROFILES = {"dark": ("ruleset-selfplay-cw.json", "observation.json"),
            "reveal": ("ruleset-selfplay-reveal-cw.json", "observation-reveal.json")}
# Eight pilot seeds, separate from the 200-game parity range and historical panels.
PILOT_FIRST_SEED = 7805663801134101000
BUDGET_MS = 1000
TURN_TIMEOUT = 60


class MeasuredPeer(arena.Peer):
    def __init__(self, folder, timings, comparison=None, mismatches=None, native_timings=None):
        self.timings = timings
        self.comparison = comparison
        self.mismatches = mismatches
        self.native_timings = native_timings
        super().__init__([sys.executable, "-I", "-B", str(Path(__file__).with_name("yardstick.py"))], folder)

    def exchange(self, message=None, *, timeout=5, reply=True):
        start = perf_counter()
        try:
            result = super().exchange(message, timeout=timeout, reply=reply)
        finally:
            if message is not None and message["type"] == "turn":
                self.timings.append((perf_counter() - start, message["actor"], message["ply"]))
        if self.comparison is not None:
            start = perf_counter()
            other = self.comparison.exchange(message, timeout=timeout, reply=reply)
            if message["type"] == "turn":
                self.native_timings.append(perf_counter() - start)
                move = arena.check_reply(other, message)
                if move != result["move"]:
                    self.mismatches.append(dict(ply=message["ply"], seat=message["actor"],
                                                reference=result["move"], native=move))
        return result


def game(engine, folder, profile, seed, episode, native=None):
    rules, obs = (ROOT / "config" / name for name in PROFILES[profile])
    timings, native_timings, mismatches = [], [], []
    with ExitStack() as stack:
        def keep(peer):
            stack.callback(peer.close)
            return peer

        referee = keep(arena.Peer([engine, "arena-referee", rules, obs, str(seed), str(episode)], folder))
        init = referee.exchange()
        if init["version"] != 1 or init["turn_order"] != [0, 3, 2, 1]:
            raise ValueError("unexpected referee settings")
        inits = arena.seat_init_packets(init, (1,) * 4, BUDGET_MS)
        comparisons = [keep(arena.Peer([native], folder)) if native else None for _ in range(4)]
        players = [keep(MeasuredPeer(folder, timings, comparison, mismatches, native_timings))
                   for comparison in comparisons]
        result, events, cursors, _, decisions = arena.drive(referee, players, inits, TURN_TIMEOUT, None, [], [])
        if result["kind"] != "technical":
            for seat, player in enumerate(players):
                player.exchange(dict(type="match_end", version=1, episode=episode, seat=seat,
                                     ply=len(events), events=events[cursors[seat]:],
                                     kind=result["kind"], winner=result["winner"], reason=result["reason"]), reply=False)
                if player.process.wait(timeout=5):
                    raise ValueError(f"v3 rejected final events for {profile}/{seed}/{seat}")
                if native and comparisons[seat].process.wait(timeout=5):
                    raise ValueError(f"native rejected final events for {profile}/{seed}/{seat}")
    worst = max(timings, default=None)
    row = dict(profile=profile, seed=seed, decisions=decisions, result=result, max_turn=worst,
               collisions=sum(event[4] != 0 for event in events),
               captured=sum(2 if event[4] == 3 else int(event[4] != 0) for event in events),
               reveals=sum(event[5].bit_count() for event in events),
               retirements=sum(event[6].bit_count() for event in events),
               rules_sha256=sha256(rules.read_bytes()).hexdigest(),
               observation_sha256=sha256(obs.read_bytes()).hexdigest())
    return row, events, native_timings, mismatches


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=ROOT / "build/junqi.exe")
    args = parser.parse_args()
    if sha256(SOURCE.read_bytes()).hexdigest() != FROZEN:
        raise ValueError("unexpected yardstick SHA-256")
    args.engine = args.engine.resolve(strict=True)
    with TemporaryDirectory(prefix="probe-", dir=ROOT / "build/v3n") as scratch:
        results = []
        for profile in PROFILES:
            for _ in range(4):
                row, _, _, _ = game(args.engine, Path(scratch), profile,
                                    PILOT_FIRST_SEED + len(results), len(results) + 1)
                results.append(row)
                print(json.dumps(row), flush=True)
    passed = all(row["result"]["kind"] != "technical" and all(row["decisions"]) for row in results)
    print(json.dumps(dict(passed=passed, protocol=1, budget_ms=BUDGET_MS, use_clock=False,
                          turn_timeout=TURN_TIMEOUT, reference_sha256=FROZEN,
                          engine_sha256=sha256(args.engine.read_bytes()).hexdigest(),
                          games=len(results), decisions=sum(sum(row["decisions"]) for row in results),
                          max_turn_seconds=max((row["max_turn"][0] for row in results if row["max_turn"]),
                                               default=None))))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
