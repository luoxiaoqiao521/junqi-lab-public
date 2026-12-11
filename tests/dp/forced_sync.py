"""Replay deliberately overridden moves through the native v3 protocol."""

from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/v3n"))
from probe import BUDGET_MS, PROFILES, arena


def replay(folder, profile, seed, episode):
    rules, obs = (ROOT / "config" / name for name in PROFILES[profile])
    with ExitStack() as stack:
        def peer(command):
            connection = arena.Peer(command, folder)
            stack.callback(connection.close)
            return connection

        referee = peer([ROOT / "build/junqi.exe", "arena-referee", rules, obs, str(seed), str(episode)])
        packets = arena.seat_init_packets(referee.exchange(), (1,) * 4, BUDGET_MS)
        native = [peer([ROOT / "build/v3n_protocol.exe"]) for _ in packets]
        deferred = [peer([ROOT / "build/v3n_protocol.exe"]) for _ in packets]
        frozen = [peer([sys.executable, "-I", "-B", ROOT / "tests/v3n/yardstick.py"]) for _ in packets]
        for seats in (native, deferred, frozen):
            for packet, player in zip(packets, seats, strict=True):
                player.exchange(packet, reply=False)

        return dict(profile=profile, seed=seed, **drive(referee, native, deferred, frozen, episode))


def drive(referee, native, deferred, frozen, episode):
    events = []
    cursors = [0] * 4
    deferred_cursors = [0] * 4
    forced = set()
    verified = set()
    choices_after_override = 0
    deferred_differences = 0
    while len(events) < 32:
        card = referee.exchange()
        actor = card["actor"]
        if card["episode"] != episode or card["ply"] != len(events):
            raise ValueError("referee is out of sequence")
        turn = dict(card, type="turn", events=events[cursors[actor]:])
        cursors[actor] = len(events)
        move = arena.check_reply(native[actor].exchange(turn), turn)
        expected = arena.check_reply(frozen[actor].exchange(turn), turn)
        if move != expected:
            raise ValueError(f"native/reference mismatch at {episode}/{card['ply']}")
        already_forced = actor in forced
        if already_forced:
            choices_after_override += 1
            if move != min(card["legal"]):
                verified.add(actor)
        alternate = None if already_forced else next((legal for legal in card["legal"] if legal != move), None)
        if alternate is not None:
            move = alternate
            forced.add(actor)
        else:
            delayed_turn = dict(turn, events=events[deferred_cursors[actor]:])
            delayed_move = arena.check_reply(deferred[actor].exchange(delayed_turn), delayed_turn)
            deferred_cursors[actor] = len(events)
            if delayed_move != move and not already_forced:
                raise ValueError("native control differed before the override")
            deferred_differences += delayed_move != move
        step = referee.exchange(dict(episode=episode, ply=card["ply"], move=move))
        event = step["event"]
        if event[:4] != [len(events) + 1, actor, *move] or step["result"]:
            raise ValueError("unexpected forced replay event or early settlement")
        events.append(event)

    # The private port returns the first sorted legal move if synchronization breaks.
    if len(forced) != 4 or verified != forced:
        raise ValueError("forced replay did not rule out the native sync fallback for every seat")
    return dict(forced=len(forced), native_reference_equal=len(events),
                following_choices=choices_after_override, verified_seats=len(verified),
                differences_if_choose_deferred=deferred_differences)


def main():
    work = ROOT / "build/dp"
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run([ROOT / "build/junqi.exe", "has-policy", "v3-native"], check=True)
    with TemporaryDirectory(prefix="forced-sync-", dir=work) as folder:
        for episode, profile in enumerate(PROFILES, start=1):
            print(json.dumps(replay(Path(folder), profile, 2019127200 + episode, episode)))


if __name__ == "__main__":
    main()
