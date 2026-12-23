"""Supervise the local trusted arena. This runner is not an OS sandbox."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Thread
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "config/ruleset-selfplay.json"
OBSERVATION = ROOT / "config/observation.json"
SDK_PLAYER = ROOT / "public_sdk/player.py"
MESSAGES = 262_144
NATIVE = ("random", "heuristic-1", "heuristic-2", "heuristic-3", "flag-route")
PLAYERS = ("first-legal", *NATIVE)
FIELDS = {"version","episode","actor","ply","quiet","visible_flags","seats","ranks","legal","events"}


def ints(row, ranges):
    return isinstance(row,list) and len(row)==len(ranges) and all(
            type(n) is int and low<=n<=high for n,(low,high) in zip(row,ranges,strict=True))


def validate_development_card(card, cohort, recipient):
    if (cohort!="dev" or not isinstance(card,dict) or set(card)!=FIELDS or
            type(card["actor"]) is not int or card["actor"]!=recipient or not 0<=recipient<4):
        raise ValueError("card has a disallowed cohort, recipient or field")
    if not ints([card[k] for k in ("version","episode","actor","ply","quiet","visible_flags")],
                ((1,1),(1,2**31-1),(0,3),(0,3000),(0,3000),(0,15))):
        raise ValueError("invalid header")
    if not ints(card["seats"],[(-1,3)]*129) or not ints(card["ranks"],[(-1,11)]*129):
        raise ValueError("invalid observation arrays")
    for owner,rank in zip(card["seats"],card["ranks"],strict=True):
        if owner!=recipient and rank!=-1 and (owner<0 or rank!=0 or not (card["visible_flags"]&(1<<owner))):
            raise ValueError("another seat has a nonpublic rank")
    legal,events=card["legal"],card["events"]
    if (not isinstance(legal,list) or not 1<=len(legal)<=2500 or
            any(not ints(a,[(0,128)]*2) or a[0]==a[1] or card["seats"][a[0]]!=recipient for a in legal) or
            len({tuple(a) for a in legal})!=len(legal)):
        raise ValueError("invalid legal action rows")
    if not isinstance(events,list) or len(events)>min(8,card["ply"]):
        raise ValueError("invalid event window length")
    for n,e in enumerate(events,card["ply"]-len(events)+1):
        if not ints(e,[(n,n),(0,3),(0,128),(0,128),(0,3),(0,15),(0,15),(0,15)]):
            raise ValueError("invalid or nonpublic event fields")
    return {field:card[field] for field in sorted(FIELDS)}


class PeerFault(Exception):
    pass


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON field")
    return result


class Peer:
    def __init__(self, command, folder):
        env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR") if name in os.environ}
        env.update(PYTHONIOENCODING="utf-8", TEMP=str(folder), TMP=str(folder))
        self.process = subprocess.Popen(
            command, cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.requests = Queue(maxsize=1)
        self.replies = Queue(maxsize=1)
        self.thread = Thread(target=self._io, daemon=True)
        self.thread.start()

    def _io(self):
        while (request := self.requests.get()) is not None:
            data, reply = request
            try:
                if data is not None:
                    self.process.stdin.write(data)
                    self.process.stdin.flush()
                if not reply:
                    self.replies.put(None)
                    continue
                line = self.process.stdout.readline(MESSAGES + 1)
                if not line:
                    raise PeerFault("closed-pipe")
                if len(line) > MESSAGES or not line.endswith(b"\n"):
                    raise PeerFault("oversized-or-incomplete-reply")
                self.replies.put(json.loads(line, object_pairs_hook=unique_fields))
            except (OSError, EOFError):
                self.replies.put(PeerFault("closed-pipe"))
            except (ValueError, RecursionError):
                self.replies.put(PeerFault("malformed-json"))
            except PeerFault as error:
                self.replies.put(error)

    def exchange(self, message=None, *, timeout=5, reply=True):
        if message is None:
            data = None
        else:
            data = (json.dumps(message, separators=(",", ":"), allow_nan=False) + "\n").encode("utf8")
            if len(data) > MESSAGES:
                raise ValueError("outbound message exceeds protocol bound")
        self.requests.put_nowait((data, reply))
        try:
            result = self.replies.get(timeout=timeout)
        except Empty:
            raise PeerFault("timeout") from None
        if isinstance(result, PeerFault):
            raise result
        return result

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=2)
        self.requests.put(None, timeout=2)
        self.thread.join(timeout=2)
        if self.thread.is_alive():
            raise RuntimeError("arena pipe did not close")
        self.process.stdin.close()
        self.process.stdout.close()


def check_reply(reply, turn):
    if not isinstance(reply, dict) or set(reply) != {"type", "version", "episode", "actor", "ply", "move"}:
        raise PeerFault("invalid-reply")
    if reply["type"] != "act" or any(type(reply[k]) is not int or reply[k] != turn[k]
                                        for k in ("version", "episode", "actor", "ply")):
        raise PeerFault("wrong-turn")
    if not ints(reply["move"], [(0, 128)] * 2) or reply["move"] not in turn["legal"]:
        raise PeerFault("illegal-move")
    return reply["move"]


def player_command(name, engine, sdk_player):
    if name == "first-legal":
        return [str(Path(sys.executable).resolve()), "-I", "-B", str(sdk_player)]
    if name in NATIVE:
        return [str(engine), "arena-player", name]
    raise ValueError("only registered trusted players can start")


def match_result(result, reason, *, actor=None):
    if actor is not None:
        return {"kind": "technical", "winner": 1 - actor % 2, "offender": actor,
                "reason": reason, "training_label": None}
    kinds = {1: ("natural", 0), 2: ("natural", 1), 3: ("natural", None), 4: ("truncated", None)}
    kind, winner = kinds[result]
    return {"kind": kind, "winner": winner, "reason": reason,
            "training_label": result if kind == "natural" else None}


def seat_init_packets(init, versions, budget_ms):
    public = dict(init)
    openings = public.pop("own_openings", [None] * 4 if 2 not in versions else None)
    if not isinstance(openings, list) or len(openings) != 4 or "own_opening" in public:
        raise RuntimeError("invalid referee opening transport")
    packets = []
    for actor, (version, opening) in enumerate(zip(versions, openings, strict=True)):
        packet = dict(public, version=version, seat=actor, budget_ms=budget_ms)
        if version == 2:
            nodes = [n for n in range(30 * actor, 30 * (actor + 1)) if public["nodes"][n][2] != 1]
            if (len(nodes) != 25 or not isinstance(opening, list) or len(opening) != 25 or
                    not all(ints(pair, [(n, n), (0, 11)]) for pair, n in zip(opening, nodes, strict=True))):
                raise RuntimeError("invalid seat-scoped opening")
            packet["own_opening"] = opening
        elif opening is not None:
            raise RuntimeError("unexpected opening for v1 seat")
        packets.append(packet)
    return packets


def drive(referee, players, inits, seconds, recipient, own_turns, sent_init):
    events, cursors, latency = [], [0] * 4, [0.0] * 4
    decisions = [0] * 4
    for actor, (peer, init) in enumerate(zip(players, inits, strict=True)):
        try:
            peer.exchange(init, reply=False)
        except PeerFault as fault:
            return match_result(None, str(fault), actor=actor), events, cursors, latency, decisions
        sent_init.append(actor)
    while True:
        card = referee.exchange()
        actor = card["actor"]
        validate_development_card(card, "dev", actor)
        if card["episode"] != inits[actor]["episode"] or card["ply"] != len(events) or card["events"]:
            raise RuntimeError("referee stream lost turn alignment")
        turn = dict(card, type="turn", version=inits[actor]["version"], events=events[cursors[actor]:])
        cursors[actor] = len(events)
        start = perf_counter()
        try:
            move = check_reply(players[actor].exchange(turn, timeout=seconds), turn)
        except PeerFault as fault:
            result = match_result(None, str(fault), actor=actor)
            break
        finally:
            latency[actor] += perf_counter() - start
            decisions[actor] += 1
        step = referee.exchange(dict(episode=card["episode"], ply=card["ply"], move=move))
        event = step["event"]
        next_ply = len(events) + 1
        if (step["type"] != "step" or not ints(event, [(next_ply, next_ply), (actor, actor),
                (move[0], move[0]), (move[1], move[1]), (0, 3), (0, 15), (0, 15), (0, 15)])):
            raise RuntimeError("referee emitted invalid public event")
        if actor == recipient:
            own_turns.append({"card": dict(card, events=events[-8:]), "action": move})
        events.append(event)
        if step["result"]:
            result = match_result(step["result"], step["end_reason"])
            if referee.process.wait(timeout=5) != 0:
                raise RuntimeError("referee process failed after settlement")
            break
    return result, events, cursors, latency, decisions


def run_match(engine, seats, seed, folder, episode=1, budget_ms=1000,
              sdk_player=SDK_PLAYER, *, recipient=None, seat_protocols=(1, 1, 1, 1),
              _fixture=None, _rules=RULES):
    if len(seats) != 4 or not 1 <= budget_ms <= 3000:
        raise ValueError("invalid four-seat roster or budget")
    if recipient is not None and (type(recipient) is not int or not 0 <= recipient < 4):
        raise ValueError("invalid development recipient")
    if len(seat_protocols) != 4 or any(type(v) is not int or v not in (1, 2) for v in seat_protocols):
        raise ValueError("invalid arena seat protocols")
    engine, folder, sdk_player = engine.resolve(), folder.resolve(), sdk_player.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        def open_peer(command):
            peer = Peer(command, folder)
            stack.callback(peer.close)
            return peer

        command = [str(engine), "arena-referee", str(_rules.resolve()), str(OBSERVATION), str(seed), str(episode)]
        if 2 in seat_protocols:
            command.append("".join(map(str, seat_protocols)))
        referee = open_peer(command)
        init = referee.exchange()
        if (init["type"] != "init" or init["version"] != 1 or init["episode"] != episode or
                init["match_kind"] != "four-dark"):
            raise RuntimeError("invalid referee init")
        inits = seat_init_packets(init, seat_protocols, budget_ms)
        commands = [player_command(name, engine, sdk_player) for name in seats]
        if _fixture is not None:
            actor, command = _fixture
            commands[actor] = command
        players = [open_peer(command) for command in commands]
        own_turns, sent_init = [], []
        result, events, cursors, latency, decisions = drive(
            referee, players, inits, budget_ms / 1000, recipient, own_turns, sent_init)
        ended = dict(type="match_end", version=1, episode=episode, ply=len(events),
                     kind=result["kind"], winner=result["winner"], reason=result["reason"])
        delivered = []
        for actor in sent_init:
            if result.get("offender") == actor:
                continue
            peer = players[actor]
            try:
                peer.exchange(dict(ended, version=inits[actor]["version"], seat=actor,
                                   events=events[cursors[actor]:]), reply=False)
                if peer.process.wait(timeout=1) == 0:
                    delivered.append(actor)
            except (PeerFault, subprocess.TimeoutExpired):
                continue
    result = {"result": result, "events": events, "decisions": decisions,
              "match_end_acknowledged_by_exit": delivered,
              "seconds_by_seat": [round(x, 6) for x in latency]}
    if recipient is not None:
        result["development"] = {"recipient": recipient, "episode": episode, "turns": own_turns}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=int)
    parser.add_argument("--rules", type=Path, default=ROOT / "config/ruleset-selfplay-cw.json")
    parser.add_argument("--seats", choices=PLAYERS, nargs=4, default=["first-legal", "flag-route"] * 2)
    parser.add_argument("--budget-ms", type=int, default=1000)
    parser.add_argument("--seat-protocols", type=int, choices=(1, 2), nargs=4, default=(1, 1, 1, 1))
    args = parser.parse_args()
    result = run_match(ROOT / "build/junqi.exe", args.seats, args.seed,
                       ROOT / "build/arena-runtime", budget_ms=args.budget_ms,
                       seat_protocols=args.seat_protocols, _rules=args.rules)
    events = result.pop("events")
    direction = json.loads(args.rules.read_bytes())["experimental"]["turn.order"]
    print(json.dumps(dict(result, plies=len(events), rules={"turn.order": direction},
                          opening_actors=[event[1] for event in events[:4]]), ensure_ascii=False))


if __name__ == "__main__":
    main()
