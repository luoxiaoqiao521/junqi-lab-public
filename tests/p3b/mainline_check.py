"""Finish tests of the main line (approved MAINLINE-guess-search): is the idea in the running code, not only on paper?

usage: mainline_check.py guesser <module:factory>   do guesses react to what an opponent does, not only to the rules?
       mainline_check.py player <module:factory>    after a scout has died, does the player use what was learned?
       mainline_check.py selftest                   a reacting guesser must pass, the rule sampler must fail
       mainline_check.py games <file.json>          were whole games played on human layouts against base and outside models?
Exit 0 = built. A pass says that the parts are connected; only the whole games say whether they win.
guesser: factory() returns a sampler like junqi.search.sample_worlds. On quiet stretches (8 plies without any collision) of held-out human
  games, enemy pieces that neither moved nor fought are guessed before and after. Their guesses must move more than sampling noise, by
  more than the plain rule sampler's do, and give the true kind more probability than the rules (each 2 SE, paired by stretch).
player: factory() returns an object with choose(state, rng) -> canonical action and .last = dict(boards=[layouts], considered=[actions]).
  Positions: the mover's team has just lost a platoon, company or battalion commander to a piece X that still stands and can be attacked
  now. Every board must respect the fight (X beats the scout), an attack on X must be among the moves considered in at least 90% of the
  positions, and the choice must differ from the network's own move in at least 5%. No follow-up rate is demanded: winning decides.
"""
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), "D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
import numpy as np  # noqa: E402


def make(spec):
    if spec == "junqi.search:rules_only":
        from junqi.search import sample_worlds
        return sample_worlds
    module, factory = spec.split(":")
    return getattr(importlib.import_module(module), factory)()


def slots():
    """initial cell -> index in the flattened [seat, slot] layout"""
    import junqi_four_dark as jf
    out = np.full(129, -1)
    for s, cells in enumerate(np.asarray(jf.board()["deployment_cells"])):
        out[cells] = s * 25 + np.arange(len(cells))
    return out


def clockwise(h):
    """The same human game mirrored to clockwise play, as training sees it (recorded games run counterclockwise)."""
    from junqi import PASS_ACTION, transform_action
    from junqi.move_train import mirror_four_dark_openings
    plain = next((i for i, a in enumerate(h["actions"]) if a > PASS_ACTION), len(h["actions"]))  # stop at a resignation
    can = np.array([[transform_action(int(a), -int(s) % 4) for a, s in zip(h["actions"][:plain], h["seats"][:plain])]], np.int32)
    L, f, c = mirror_four_dark_openings(np.asarray(h["layouts"], np.uint8)[None].copy(), np.array([h["first"]], np.uint8), can)
    return dict(layouts=np.asarray(L)[0], first=int(f[0]), actions=np.asarray(c)[0])


def walk(h):
    """Yields (ply, game before the move, uid per cell, move) through a clockwise game with canonical actions."""
    from junqi import CELLS, PASS_ACTION, judge, transform_action
    g, uid = judge.game_from_layouts(h["layouts"], first=h["first"], direction=1, allow_pass=True), np.arange(129)
    for ply, a in enumerate(h["actions"]):
        a = int(transform_action(int(a), int(g.turn))) if int(a) < PASS_ACTION else int(a)
        b = judge.snapshot(g)["board"]
        s, d = a // CELLS, a % CELLS
        yield ply, g, uid, (a, s, d, b) if a < PASS_ACTION else None
        g.step(a)
        if a < PASS_ACTION:
            n = judge.snapshot(g)["board"]
            if n[d, 0] == b[s, 0] and n[d, 1] == b[s, 1]:
                uid[d] = uid[s]


def kinds(sampler, game, pieces, rng, boards=48):
    from junqi import judge
    from junqi.search import information_state
    out = sampler(information_state(game, 256), boards, rng).games
    if len(out) < boards // 2:
        return None
    k = np.stack([np.asarray(judge.record(w)["layouts"]).reshape(-1)[pieces] for w in out])
    return np.stack([(k == x).mean(0) for x in range(12)], 1)


def guesser(spec, stretches=30):
    import human_games
    from junqi import judge
    from junqi.search import sample_worlds
    slot, new, rng = slots(), make(spec), np.random.default_rng(0)
    H, rows = human_games.load("eval"), []
    for i in np.random.default_rng(3).permutation(len(H)):
        if len(rows) == stretches:
            break
        h = clockwise(H[i])
        if len(h["actions"]) < 90:
            continue
        start, hold, moved = int(rng.integers(40, len(h["actions"]) - 40)), None, set()
        for ply, g, uid, m in walk(h):
            if ply < start:
                continue
            if hold is None:
                hold = (ply, judge.replay(**judge.record(g)), uid.copy(), int(g.turn))
                moved = set()
            elif ply - hold[0] >= 8 and int(g.turn) == hold[3]:
                t0, before, u, seat = hold
                sup = judge.observe_for(g, seat, history_limit=1, canonical=False)["piece_support"]
                b = judge.snapshot(g)["board"]
                cells = [c for c in np.flatnonzero((b[:, 0] >= 0) & (b[:, 0] % 2 != seat % 2)) if int(sup[c]) & (int(sup[c]) - 1) and int(uid[c]) not in moved]
                if len(cells) >= 5:
                    p = slot[[int(uid[c]) for c in cells]]
                    truth = np.asarray(h["layouts"]).reshape(-1)[p]
                    if hasattr(new, "layouts"):
                        new.layouts = h["layouts"]    # only for the artificial positive control in --selftest
                    q = [[kinds(f, x, p, np.random.default_rng([int(i), j])) for j, x in enumerate((before, before, g))] for f in (new, sample_worlds)]
                    if all(x is not None for f in q for x in f):
                        tv = [np.abs(f[0] - f[2]).sum(1).mean() / 2 - np.abs(f[0] - f[1]).sum(1).mean() / 2 for f in q]
                        hit = [f[2][np.arange(len(p)), truth].mean() for f in q]
                        rows.append((tv[0], tv[1], hit[0], hit[1]))
                break
            if m:
                if m[3][m[2], 0] >= 0:
                    hold = None                      # a collision: start a new stretch
                    continue
                moved.add(int(uid[m[1]]))
    r = np.array(rows)
    d1, d2 = r[:, 0] - r[:, 1], r[:, 2] - r[:, 3]
    z = [float(x.mean() / (x.std(ddof=1) / len(x) ** 0.5 + 1e-12)) for x in (r[:, 0], d1, d2)]
    ok = all(x >= 2 for x in z)
    print(json.dumps(dict(stretches=len(r), change_above_noise=round(float(r[:, 0].mean()), 4), same_for_rules=round(float(r[:, 1].mean()), 4),
                          truth_probability=round(float(r[:, 2].mean()), 3), rules_truth_probability=round(float(r[:, 3].mean()), 3),
                          z=dict(change=round(z[0], 1), change_vs_rules=round(z[1], 1), truth_vs_rules=round(z[2], 1)), built=ok)))
    return ok


def player(spec, positions=40):
    import human_games
    from junqi import CELLS, judge, transform_action
    from junqi.search import SearchPolicy, information_state
    who, slot = make(spec), slots()
    root = SearchPolicy(who.policy, greedy=True)
    H, n, bad, looked, changed = human_games.load("eval"), 0, 0, 0, 0
    for i in np.random.default_rng(4).permutation(len(H)):
        if n >= positions:
            break
        last = None
        for ply, g, uid, m in walk(clockwise(H[i])):
            if last and ply - last[0] <= 3 and int(g.turn) % 2 == last[1] and ply > last[0]:
                hits = [int(a) for a in g.legal_actions(canonical=False) if int(a) % CELLS == last[2] and int(a) < CELLS * CELLS]
                if hits and judge.snapshot(g)["board"][last[2], 0] == last[4]:
                    state = information_state(g, 256)
                    lp, _ = root._root(state, None)
                    a = int(who.choose(state, np.random.default_rng([int(i), ply])))
                    beats = np.array([np.asarray(w).reshape(-1)[last[3]] for w in who.last["boards"]])
                    bad += not len(beats) or bool(np.any((beats < 9) & (beats <= last[5])))
                    seen = {int(transform_action(int(x), int(g.turn))) for x in who.last["considered"] if int(x) < CELLS * CELLS}
                    looked += bool(seen & set(hits))
                    changed += a != int(state.step_actions[int(np.argmax(lp))])
                    n, last = n + 1, None
                    if n >= positions:
                        break
            if m:
                a, s, d, b = m
                k, x = int(b[s, 1]), int(b[d, 1])
                if b[d, 0] >= 0 and k in (1, 2, 3) and x < 9 and x > k:
                    last = (ply, int(b[s, 0]) % 2, d, int(slot[int(uid[d])]), int(b[d, 0]), k)
    ok = n >= 20 and bad == 0 and looked >= 0.9 * n and changed >= 0.05 * n
    print(json.dumps(dict(positions=n, boards_ignore_the_fight=bad, follow_up_considered=looked, differs_from_network=changed, built=ok)))
    return ok


def games(path):
    f = Path(path)
    r = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    ok = r.get("layouts") == "human-eval.json" and r.get("pairs", 0) >= 450 and set(r.get("parts", {})) >= {"base", "gen18118", "gen11916"}
    print(json.dumps(dict(file=str(path), found=f.is_file(), gain=r.get("gain"), se=r.get("se"), built=ok)))
    return ok


def reacting():
    """Positive control: knows more true pieces after the quiet stretch than before it. Must pass, or the test proves nothing."""
    from accuracy_curve import Partial

    class Reacting(Partial):
        layouts, seen = None, None

        def __call__(self, state, count, rng, **k):
            n = len(state.actions)
            if self.seen is None or not 0 <= n - self.seen <= 12:
                self.seen = n
            self.arm = "0.2" if n == self.seen else "0.6"
            return super().__call__(state, count, rng, **k)
    return Reacting("0.2")


if __name__ == "__main__":
    sys.modules["mainline_check"] = sys.modules["__main__"]
    if sys.argv[1:] == ["selftest"]:
        sys.exit(0 if guesser("mainline_check:reacting") and not guesser("junqi.search:rules_only") else 1)
    try:
        done = dict(guesser=guesser, player=player, games=games)[sys.argv[1]](sys.argv[2])
    except (ImportError, AttributeError) as e:
        print(f"NOT BUILT: {e}")
        done = False
    if sys.argv[1] == "player":  # written only here, never by hand; a failing run removes it. The hash ties it to the tested code.
        import hashlib
        f, code = HERE.parents[1] / "build/mainline/player.json", HERE / (sys.argv[2].split(":")[0] + ".py")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.unlink(missing_ok=True)
        if done:
            f.write_text(json.dumps(dict(built=True, player=sys.argv[2], code_sha256=hashlib.sha256(code.read_bytes()).hexdigest())), encoding="utf-8")
    sys.exit(0 if done else 1)
