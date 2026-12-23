"""The network's player plus an attack solver: "this side is open, can one piece go through to the flag?" (user 2026-12-22)

Each own turn: 16 boards drawn by guess_sampler.py from what the seat sees; raid.cpp lists, on every board, the first moves of flag captures
within 3 own moves that both enemies cannot stop. The best such move replaces the network's move if it works on at least SHARE of the boards
and beats the network's own move there. With --verify the attack is only a proposal: it and the network's move are both played to the end on
the same boards (the attack is carried through with the solver, everything else by the network), and it is played only if it wins more
there: the enemy may reach our flag first, or one flag may not be enough. No tactic is rewarded: the player must win games (search_match.py).
Player side: it reads only the seat's information state. The real board is never used.

Certain wins (user 2026-12-23: the blow that surely wins is never missed), before everything else and without any win-rate comparison: with one
enemy seat left, 64 boards are drawn from the rules alone; a first move that forces the last flag on ALL of them is played (win_chain). Fewer
than all is not certain. Checked again from new boards at every turn. ChainPlayer = the network's top move plus this rule, nothing else.

usage: attack_player.py winchain [--device cuda|cpu|stand-in] [--threads 16] [--part I --parts N]      finish test of WIN-chain-never-missed
       attack_player.py build | selftest | match OUT --deals N [--seed S] [--part I --parts N] [--layouts new|library] [--verify] [--opponent djh1]   (deals twice, teams swapped)
       attack_player.py score OUT...
"""
import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
EXE = HERE.parents[1] / "build/raid/attack.exe"
VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
ENGINE = r"D:\junqi-dj\src\native\engine\four_dark"
BOARDS, SHARE, REACH, NODES, FIRST_PLY = 16, 0.75, 3, 100000, 30
CERTAIN, SCREEN, TRIES = 64, (2, 6), 100  # boards that must all agree; boards looked at first (most turns end there); draws per board
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def build():
    EXE.parent.mkdir(parents=True, exist_ok=True)
    bat = EXE.with_suffix(".bat")
    bat.write_text(f'@call "{VCVARS}" >nul 2>nul\n@cd /d "{EXE.parent}"\n@cl /nologo /std:c++20 /utf-8 /O2 /EHsc /I{ENGINE} "{HERE / "raid.cpp"}" {ENGINE}\\board.cpp /Fe:{EXE.name}\n')
    r = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, creationflags=QUIET)
    assert r.returncode == 0 and EXE.exists(), r.stdout[-800:]


def ready():
    if not EXE.exists() or EXE.stat().st_mtime < (HERE / "raid.cpp").stat().st_mtime:
        build()


def record(game):
    from junqi import judge
    b = judge.snapshot(game)["board"]
    alive = sum(1 << s for s in range(4) if ((b[:, 0] == s) & (b[:, 1] == 11)).any())
    return np.concatenate([b[:, 0], b[:, 1], [int(game.turn), alive]]).astype(np.int8).tobytes()


def solver(mode, boards, *args):
    """One line of raid.cpp per board; boards: games or their records."""
    data = b"".join(b if isinstance(b, bytes) else record(b) for b in boards)
    return subprocess.run([str(EXE), mode, "-", *map(str, args)], input=data, capture_output=True, creationflags=QUIET,
                          check=True).stdout.decode().split("\n")[:len(boards)]


def attacks(boards):
    """Per board {(from, to): own moves needed}; absolute cells. Fast: replies far from the route are skipped, so 3-move attacks can be wrong."""
    return [{(int(a), int(b)): int(c) for a, b, c in (x.split(":") for x in line.split())} for line in solver("all", boards, REACH, NODES)]


def forced(boards, move, within=REACH):
    """Does this first move win within so many own moves against EVERY first enemy reply, on every one of the boards? Complete up to 3 own moves
    (checked on the judge, build/winchain/probe3.py); beyond that raid.cpp would skip replies again."""
    return all(int(x) for x in solver("one", boards, within, NODES, *move))


def shortest(boards, moves, quiet, seats):
    """(move, own moves needed) of the shortest win that is forced on all boards, or None. quiet: moves without a capture so far, seats: seats
    alive. The game is drawn at QUIET_LIMIT such moves, so a chain that starts without a capture must finish before that."""
    from junqi import QUIET_LIMIT
    taken = np.frombuffer(boards[0], np.int8)[:129] >= 0  # occupied squares are public
    for k in range(1, REACH + 1):
        for m in sorted(moves):
            if (taken[m[1]] or quiet + (k - 1) * seats < QUIET_LIMIT) and forced(boards, m, k):
                return m, k
    return None


def draw(state, rng):
    """Records of CERTAIN boards that fit all the seat has seen, in the portions of win_chain; the last portion is short if the rules allow too few."""
    from junqi.search import sample_worlds
    for n in (*SCREEN, CERTAIN - sum(SCREEN)):
        yield [record(g) for g in sample_worlds(state, n, rng, max_attempts=TRIES * n).games]


def cells(action, seat):
    from junqi import CELLS, PASS_ACTION, transform_action
    return divmod(int(transform_action(int(action), seat)), CELLS) if action < PASS_ACTION else None


def win_chain(state, rng):
    """(canonical action, own moves needed) of a certain win, or None. No network is asked. The partner is taken to stand still: on 46 chains of
    2-3 moves no pair of partner move and enemy reply broke one (34,136 pairs)."""
    g = np.ravel(state.observation["global"])
    if g[7] + g[9] != 1 or state.rules["last_flag_draw"]:  # one enemy seat left, and its flag ends the game as a win
        return None
    boards, common = [], None
    for new in draw(state, rng):
        boards += new
        if len(boards) == CERTAIN:
            found = shortest(boards, common, int(g[3]), int(g[6:10].sum()))
            return found and (next(int(a) for a in state.step_actions if cells(a, state.seat) == found[0]), found[1])
        votes = attacks(new) or [{}]
        common = set.intersection(*map(set, votes), *([common] if common is not None else []))
        if not common:
            return None
    return None  # too few boards could be drawn


def top_move(policy, state):
    legal = np.asarray(state.step_actions)
    lg = policy.predict({k: v[None] for k, v in state.observation.items()}, state.model_actions, np.array([0, len(legal)]))[1]
    return int(legal[int(np.argmax(lg[0][:len(legal)]))])


class ChainPlayer:
    """The network's top move, except that a certain win is always taken. For whole games: search_match.py screen attack_player:chain."""

    def __init__(self, policy=None, device="cuda"):
        from junqi.agent import CheckpointPolicy
        from junqi.concurrent_search import SharedPolicy
        from search_match import BASE
        self.shared = SharedPolicy(policy or CheckpointPolicy(BASE, device, True, temperature=0.0, precision="bf16" if device == "cuda" else "fp32"))
        self.log = []
        ready()

    def choose(self, state, rng):
        sure = win_chain(state, rng)
        if sure:
            self.log.append(dict(ply=len(state.actions), seat=int(state.seat), certain=sure[1]))
            return sure[0]
        return top_move(self.shared, state)


def chain():
    return ChainPlayer()


def carry_on(policy, games, forced, seat, first, attack, rng, repeats=2, temperature=0.5):
    """Mean result (0 .. 1, for seat's team) of playing each board to the end after `forced`; attack: the seat follows the solver."""
    from junqi import judge
    from junqi.agent import pad_legal, select_rows
    from loss_review import playouts
    from junqi import CELLS, transform_action
    live = [judge.replay(**judge.record(g)) for g in games for _ in range(repeats)]
    for g in live:
        g.step(int(forced), canonical=True)
    for _ in range(4 * (REACH - 1) if attack else 0):  # the rest of the attack: solver for the attacker, network for all others
        play = [g for g in live if not g.done]
        if not play:
            break
        b = judge.batch_from_games(play)
        obs = b.observe(history_limit=policy.history_length, canonical=True)
        ids, off = b.legal_actions(canonical=True)
        o, i, f = select_rows(obs, ids, off, np.arange(len(play)))
        lg = np.asarray(policy.predict(o, i, f)[1], np.float64)
        act = pad_legal(i, f)[np.arange(len(play)), (lg + temperature * rng.gumbel(size=lg.shape)).argmax(1)]
        mine = [k for k, g in enumerate(play) if int(g.turn) == seat]
        for k, found in zip(mine, attacks([play[k] for k in mine]) if mine else ()):
            if found:
                s, d = min(found, key=found.get)
                act[k] = int(transform_action(s * CELLS + d, -seat % 4))
        for g, a in zip(play, act):
            g.step(int(a), canonical=True)
    done = [g for g in live if g.done]
    left = [g for g in live if not g.done]
    win = [int(g.winner) for g in done]
    if left:
        b = judge.batch_from_games(left)
        obs = b.observe(history_limit=policy.history_length, canonical=True)
        ids, off = b.legal_actions(canonical=True)
        o, i, f = select_rows(obs, ids, off, np.arange(len(left)))
        lg = np.asarray(policy.predict(o, i, f)[1], np.float64)
        act = pad_legal(i, f)[np.arange(len(left)), (lg + temperature * rng.gumbel(size=lg.shape)).argmax(1)]
        win += list(playouts((policy, policy), left, act, np.full(len(left), first), rng, temperature))
    return float(np.mean([.5 if w < 0 else float(w % 2 == seat % 2) for w in win]))


class AttackPlayer:
    def __init__(self, guess=None, share=SHARE, verify=False):
        from guess_sampler import GuessSampler
        self.guess, self.share, self.verify, self.log = guess or GuessSampler(), share, verify, []
        self.policy = self.guess.policy

    def choose(self, state, rng):
        sure = win_chain(state, rng)  # nothing below may veto a certain win
        if sure:
            self.log.append(dict(ply=len(state.actions), seat=int(state.seat), certain=sure[1]))
            return sure[0]
        own = top_move(self.policy, state)
        if len(state.actions) < FIRST_PLY:
            return own
        boards = self.guess(state, BOARDS, rng).games
        if len(boards) < BOARDS:
            return own
        votes = defaultdict(list)
        for found in attacks(boards):
            for m, k in found.items():
                votes[m].append(k)
        if not votes:
            return own
        best = max(votes, key=lambda m: (len(votes[m]), -np.mean(votes[m])))
        share, mine = len(votes[best]) / BOARDS, len(votes.get(cells(own, state.seat), ())) / BOARDS
        move = next((int(a) for a in state.step_actions if cells(a, state.seat) == best), None)
        if share < self.share or mine >= share or move is None:
            return own
        row = dict(ply=len(state.actions), seat=int(state.seat), share=share, network_share=mine, moves=float(np.mean(votes[best])))
        if self.verify:
            a, b = (carry_on(self.policy, boards, m, int(state.seat), int(state.first), m == move, rng) for m in (move, own))
            row.update(attack=round(a, 3), network=round(b, 3), played=a > b)
        self.log.append(row)
        return move if row.get("played", True) else own


def factory():
    return AttackPlayer(verify=True)


def match(a):
    import search_match as S
    from junqi.agent import CheckpointPolicy
    # new: layouts the guesser has never seen; library: all four seats play layouts it knows
    name = dict(new="human-eval-clean", library="human-train")[a.layouts]
    pool = np.asarray(json.load(open(HERE.parents[1] / f"data/derived/layouts-dj/{name}.json", encoding="utf-8"))["layouts"], np.uint8)
    S.deal = lambda seed: pool[np.random.default_rng(seed).choice(len(pool), size=4, replace=False)]
    out, player = Path(a.out), AttackPlayer(verify=a.verify)
    base = CheckpointPolicy(S.BASE if a.opponent == "djh1" else S.OUTSIDE[a.opponent], "cuda", True, temperature=0.0, precision="bf16")
    done = {(r["seed"], r["team"]) for r in map(json.loads, open(out, encoding="utf-8"))} if out.exists() else set()
    t0 = time.time()
    for s in range(a.seed, a.seed + a.deals)[a.part::a.parts]:
        for team in (0, 1):
            if (s, team) not in done and time.time() - t0 < 60 * a.minutes:
                player.log = []
                tmp = open(out.with_suffix(f".tmp{a.part}"), "w+", encoding="utf-8")
                S.play(base, base, player, [(s, team)], tmp, "attack")
                tmp.seek(0)
                with open(out, "a", encoding="utf-8") as f:
                    f.write(json.dumps(json.loads(tmp.readline()) | dict(changed=player.log)) + "\n")
                tmp.close()


def score(files):
    rows = [json.loads(x) for f in files for x in open(f, encoding="utf-8")]
    sure = sum("certain" in c for x in rows for c in x["changed"])
    for x in rows:
        x["changed"] = [c for c in x["changed"] if "certain" not in c]
    r = {(x["seed"], x["team"]): x["score"] for x in rows}
    m = np.array([(r[s, 0] + r[s, 1]) / 2 for s in sorted({k[0] for k in r}) if (s, 0) in r and (s, 1) in r])
    return dict(deals=len(m), score=round(float(m.mean()), 4), se=round(float(m.std(ddof=1) / len(m) ** .5), 4) if len(m) > 1 else None,
                games=len(rows), certain_wins_played=sure, games_changed=sum(any(c.get("played", True) for c in x["changed"]) for x in rows),
                proposed=sum(len(x["changed"]) for x in rows), moves_changed=sum(c.get("played", True) for x in rows for c in x["changed"]),
                seconds_per_game=round(float(np.mean([x["player_seconds"] for x in rows])), 1))


def selftest():
    """Red line 4: other hidden truth, same choice. And: never changing a move must reproduce the network exactly."""
    from junqi import judge
    from junqi.search import information_state
    import search_match as S
    ready()
    p = AttackPlayer(share=2.0)
    q = AttackPlayer(p.guess, share=0.05, verify=True)
    g = judge.game_from_layouts(S.deal(130999), first=3, allow_pass=True, direction=1)
    bare = lambda s: top_move(p.policy, s)
    n = same = 0
    while not g.done and n < 240:
        s = information_state(g, 256)
        if n >= 100 and n % 20 == 0 and len(q.log) < 3 and not win_chain(s, np.random.default_rng(n)):
            assert p.choose(s, np.random.default_rng(n)) == bare(s)
            other = q.guess(s, 1, np.random.default_rng(n + 7)).games[0]          # a board with other hidden pieces, same observations
            assert (judge.snapshot(other)["board"][:, 1] != judge.snapshot(g)["board"][:, 1]).any()
            assert q.choose(information_state(other, 256), np.random.default_rng(n)) == q.choose(s, np.random.default_rng(n))
            same += 1
        g.step(bare(s), canonical=True)
        n += 1
    assert same >= 2 and q.log and all(0 <= c["attack"] <= 1 for c in q.log), (same, q.log)
    print("selftest ok:", same, "positions, same choice when only hidden pieces differ; without the solver equal to the network")


def winchain(a):
    """Positions of 120 games with one enemy seat left, as far as the solver once saw a win on 75% or more of 32 boards. Fails (exit 1) if
    missed    a move is forced on all 64 boards, and the player plays something else, or asks the network first (AttackPlayer --verify included)
    loose     a move is called certain though it fails on one of its boards; also tried with one board spoiled by hand
    wrong     the real board does not confirm a win the player called certain
    leak      another board with the same observations gives another choice
    Where nothing is certain the player must play the network's own move."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from junqi import judge
    from junqi.search import information_state, sample_worlds
    import search_match as S
    t0, data, want, cases = time.time(), HERE.parents[1] / "build/tactics", defaultdict(dict), []
    for x in json.load(open(data / "win-chain-positions.json", encoding="utf-8")):
        want[x["game"]][x["ply"]] = x["share"]
    for i, x in enumerate(map(json.loads, open(data / "loss-review.games.jsonl", encoding="utf-8"))):
        g = judge.game_from_layouts(S.deal(x["seed"]), first=x["seed"] % 4, allow_pass=True, direction=1)
        for ply, act in enumerate(x["line"] if i in want else ()):
            if ply in want[i]:
                cases.append(((i, ply), want[i][ply], information_state(g, 256), judge.replay(**judge.record(g))))
            g.step(int(act), canonical=True)
    cases = cases[a.part::a.parts]
    player = ChainPlayer(S.StandIn() if a.device == "stand-in" else None, a.device)
    kinds = lambda g: judge.snapshot(g)["board"][:, 1]
    careful = AttackPlayer(SimpleNamespace(policy=None), verify=True)  # without a network it can only play a certain win

    def facts(c):
        """What must happen, worked out without win_chain's shortcut: the solver on all 64 boards, then the complete check of every agreed move."""
        key, _, s, true = c
        boards = [b for part in draw(s, np.random.default_rng(key)) for b in part]
        g = np.ravel(s.observation["global"])
        agreed = set.intersection(*map(set, attacks(boards))) if len(boards) == CERTAIN else set()
        sound = {m for m in agreed if forced(boards, m)}
        late = bool(sound) and shortest(boards, sound, int(g[3]), int(g[6:10].sum())) is None
        got, r = win_chain(s, np.random.default_rng(key)), dict(boards=len(boards), refused=len(agreed - sound), late=late, bad=[])
        other = sample_worlds(s, 1, np.random.default_rng((*key, 7)), max_attempts=TRIES * CERTAIN).games[0]
        r.update(got=got, other=information_state(other, 256), differs=bool((kinds(other) != kinds(true)).any()))
        if sound and not late and not got:
            r["bad"].append("missed")
        if got:
            if careful.choose(s, np.random.default_rng(key)) != got[0]:
                r["bad"].append("missed")
            m = cells(got[0], s.seat)
            spoiled = np.frombuffer(boards[-1], np.int8).copy()
            spoiled[129:258][(spoiled[:129] % 2 != s.seat % 2) & (spoiled[129:258] == 11)] = 9  # on one board a mine stands where the flag was
            if not forced(boards, m) or shortest(boards[:-1] + [spoiled.tobytes()], {m}, 0, 2):
                r["bad"].append("loose")
            after = judge.replay(**judge.record(true))
            after.step(got[0], canonical=True)
            if not forced([true], m) or (got[1] == 1 and not (after.done and int(after.winner) % 2 == s.seat % 2)):
                r["bad"].append("wrong")
        return r

    with ThreadPoolExecutor(a.threads) as pool:
        R = list(pool.map(facts, cases))
    run = lambda f, states: player.shared.run([lambda s=s, c=c: f(s, np.random.default_rng(c[0])) for s, c in zip(states, cases)], a.threads)
    own = run(lambda s, _: top_move(player.shared, s), [c[2] for c in cases])
    asked = player.shared.rows
    choice = run(player.choose, [c[2] for c in cases])
    asked = player.shared.rows - asked
    again = run(player.choose, [r["other"] for r in R])
    for r, o, x, y in zip(R, own, choice, again):
        r["bad"] += ["missed"] * (x != (r["got"][0] if r["got"] else o)) + ["leak"] * (x != y)
    sure = [(c, r, o) for c, r, o in zip(cases, R, own) if r["got"]]
    if asked != len(cases) - len(sure):
        R[0]["bad"].append("missed")  # the network was asked although a win was certain
    bad = [(*c[0], *r["bad"]) for c, r in zip(cases, R) if r["bad"]]
    print(json.dumps(dict(
        ok=not bad, positions=len(cases), certain=len(sure), played=sum(x == r["got"][0] for r, x in zip(R, choice) if r["got"]),
        own_moves_needed={k: sum(r["got"][1] == k for _, r, _ in sure) for k in range(1, REACH + 1)}, real_board_confirms=sum("wrong" not in r["bad"] for _, r, _ in sure),
        network_alone_misses=sum(not forced([c[3]], cells(o, c[2].seat)) if cells(o, c[2].seat) else True for c, _, o in sure),
        same_choice_other_hidden_pieces=f"{sum(x == y for x, y in zip(choice, again))} of {len(cases)}, pieces really differ in {sum(r['differs'] for r in R)}",
        agreed_but_refused_by_complete_check=sum(r["refused"] > 0 and not r["got"] for r in R), too_close_to_the_draw=sum(r["late"] for r in R),
        too_few_boards=sum(r["boards"] < CERTAIN for r in R), of_the_old_certain_ones=f"{sum(c[1] == 1 for c, _, _ in sure)} of {sum(c[1] == 1 for c in cases)}",
        device=a.device, seconds=round(time.time() - t0))))
    if bad:
        sys.exit(f"FAILED (game, ply, why): {bad}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("build", "selftest", "match", "score", "winchain"))
    ap.add_argument("files", nargs="*")
    ap.add_argument("--deals", type=int, default=150)
    ap.add_argument("--seed", type=int, default=134000)
    ap.add_argument("--part", type=int, default=0)
    ap.add_argument("--parts", type=int, default=1)
    ap.add_argument("--layouts", choices=("new", "library"), default="new")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--opponent", choices=("djh1", "gen18118", "gen11916"), default="djh1")
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--device", choices=("cuda", "cpu", "stand-in"), default="cuda")
    ap.add_argument("--threads", type=int, default=16)
    a = ap.parse_args()
    if a.mode == "match":
        a.out = a.files[0]
        match(a)
    elif a.mode == "winchain":
        winchain(a)
    elif a.mode == "score":
        print(json.dumps(score(a.files)))
    else:
        dict(build=build, selftest=selftest)[a.mode]()
