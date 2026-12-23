"""What is one piece of information worth to this network? (diagnostic: uses the judge's truth, never a player or a label)

usage: info_value.py <checkpoint> --out FILE.jsonl [--games 750] [--seed 99000] [--per-game 4] | info_value.py --summary FILE | --selftest
(PYTHONPATH D:/junqi-dj;D:/junqi-dj/src;D:/junqi-dj/build, TORCH_BLAS_PREFER_HIPBLASLT=0, TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1)
Positions: greedy self-play on human-train layouts where a platoon, company or battalion commander could attack an enemy piece of open
identity (T, drawn at random from such targets). O is the mover's highest piece still open to the enemy. No probe is played: the same
position is continued by the network at all seats under five conditions, scored for the mover's team on -1 (loss) .. 1 (win):
  none     nobody is told anything
  know     the mover alone is told what T is, for as long as T lives
  seen     both enemies are told what O is, for as long as O lives
  both     know + seen
  all      control: the mover is told every enemy piece
Telling = narrowing piece_support to the true kind, following the piece as it moves; a kind that exists once per seat (marshal, corps) is also
struck from that seat's other pieces. Rule, fixed before the run: the control must be >= 3 SE above none, else NO DECISION.
  know >= 0.03 and >= 2 SE       -> the network can use a single identity: train scouting from probe positions
  know + 1.645 SE < 0.03         -> it cannot: teach it to use information first (hidden-piece second task)
  otherwise                      -> UNRESOLVED
Limit: T is told for free and in secret; a real probe also costs the scout and shows it to everybody. SE clustered by game.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
ARMS = ("none", "know", "seen", "both", "all")
SEEDS, CHUNK, MIN_GAIN = (99000, 99999), 125, 0.03
SINGLE = (7, 8)  # corps, marshal: one per seat


def rotations():
    from junqi import CELLS, transform_action
    out = np.zeros((4, CELLS), np.int64)  # [seat][canonical cell] -> absolute cell
    for s in range(4):
        out[s] = [int(transform_action(c * CELLS + (c + 1) % CELLS, s)) // CELLS for c in range(CELLS)]
    return out


def tell(support, owners, told, mover):
    """Narrow one canonical piece_support row. owners: canonical owner per cell (-1 empty); told: canonical cell -> (owner, kind)."""
    for c, (o, k) in told.items():
        bit = 1 << k
        support[c] = bit
        if k in SINGLE:
            for x in np.flatnonzero(owners == (o - mover) % 4):
                if x != c and support[x] & ~bit:
                    support[x] &= ~bit


def playout(policy, games, first, told, team, limit=5000, verify=None):
    """told[i]: seat -> {absolute cell: (absolute owner, kind)}. Greedy play at all seats to the real end.
    verify: copies of the games, stepped along to check every told piece against the judge (used by --verify)."""
    from junqi import CELLS, NO_ACTION, PASS_ACTION, judge
    from junqi.agent import pad_legal, select_rows
    rot = rotations()
    inv = np.argsort(rot, axis=1)
    b, n = judge.batch_from_games(games), len(games)
    first, moved = np.asarray(first), [None] * n
    for _ in range(limit):
        obs = b.observe(history_limit=policy.history_length, canonical=True)
        act = np.flatnonzero(obs["global"][:, 4] == 0)
        if not act.size:
            break
        actor = (first - obs["global"][:, 11]) % 4
        support = np.array(obs["piece_support"], dtype=np.int64)
        for i in act:
            a, own = int(actor[i]), obs["cells"][i, :, 1]
            at = lambda c: -1 if own[inv[a, c]] < 0 else (int(own[inv[a, c]]) + a) % 4
            for seat, d in told[i].items():
                if moved[i]:
                    s, t = moved[i]
                    e = d.pop(s, None)
                    if t in d and at(t) != d[t][0]:
                        d.pop(t)
                    if e and at(t) == e[0]:
                        d[t] = e
                if seat == a:
                    for c in [c for c, (o, _) in d.items() if at(c) != o]:
                        d.pop(c)  # its seat has left the game
                    if verify is not None:
                        truth = judge.snapshot(verify[i])["board"]
                        assert int(verify[i].turn) == a and all((int(truth[c, 0]), int(truth[c, 1])) == v for c, v in d.items()), (i, d)
                        playout.checked += len(d)
                    tell(support[i], own, {int(inv[a, c]): v for c, v in d.items()}, a)
        obs["piece_support"] = support.astype(obs["piece_support"].dtype)
        ids, off = b.legal_actions(canonical=True)
        rows, rid, roff = select_rows(obs, ids, off, act)
        _, logits, _ = policy.predict(rows, rid, roff)
        x = np.full(n, NO_ACTION, np.int32)
        x[act] = pad_legal(rid, roff)[np.arange(len(act)), np.asarray(logits).argmax(1)]
        for i in act:
            if verify is not None:
                verify[i].step(int(x[i]), canonical=True)
            moved[i] = None if x[i] == PASS_ACTION else (int(rot[actor[i], x[i] // CELLS]), int(rot[actor[i], x[i] % CELLS]))
        b.step(x, canonical=True)
    g = b.observe(history_limit=0)["global"]
    if (g[:, 4] == 0).any():
        raise RuntimeError("unfinished game")
    return np.where(g[:, 5] < 0, 0.0, np.where(g[:, 5] == np.asarray(team), 1.0, -1.0))


playout.checked = 0


def positions(policy, seeds, per_game):
    from junqi import CELLS, judge, transform_action
    from plan_search import selfplay
    from probe_payoff import POOL, options, pick
    pool = np.asarray(json.load(open(POOL, encoding="utf-8"))["layouts"], np.uint8)
    deals = [pool[np.random.default_rng(s).choice(len(pool), 4, replace=False)] for s in seeds]
    out = []
    for s, deal, line in zip(seeds, deals, selfplay(policy, deals, [s % 4 for s in seeds])):
        g, found, rng = judge.game_from_layouts(deal, first=s % 4, allow_pass=True, direction=1), {}, np.random.default_rng([s, 11])
        for ply, a in enumerate(line):
            probes, _, quiet = options(g)
            if len(probes) and len(quiet):
                found[ply] = probes
            g.step(a, canonical=True)
        keep = set(pick(list(found), rng, per_game))
        g = judge.game_from_layouts(deal, first=s % 4, allow_pass=True, direction=1)
        for ply, a in enumerate(line):
            if ply in keep:
                m, b = int(g.turn), judge.snapshot(g)["board"]
                t = int(transform_action(int(rng.choice(found[ply])), m)) % CELLS
                enemy = judge.observe_for(g, (m + 1) % 4, history_limit=1, canonical=False)["piece_support"]
                mine = [c for c in np.flatnonzero(b[:, 0] == m) if b[c, 1] <= 8 and int(enemy[c]) & (int(enemy[c]) - 1)]
                if mine:
                    o = max(mine, key=lambda c: b[c, 1])
                    foes = {int(c): (int(b[c, 0]), int(b[c, 1])) for c in np.flatnonzero((b[:, 0] >= 0) & (b[:, 0] % 2 != m % 2))}
                    out.append(dict(game=s, ply=ply, seat=m, first=s % 4, state=judge.replay(**judge.record(g)), T=(t, foes[t]),
                                    O=(int(o), (m, int(b[o, 1]))), foes=foes))
            g.step(a, canonical=True)
    return out


def conditions(p, arm):
    m, t, o = p["seat"], dict([p["T"]]), dict([p["O"]])
    know = {m: dict(t)} if arm in ("know", "both") else {m: dict(p["foes"])} if arm == "all" else {}
    seen = {(m + 1) % 4: dict(o), (m + 3) % 4: dict(o)} if arm in ("seen", "both") else {}
    return {**know, **seen}


def summary(rows):
    games = {g: i for i, g in enumerate(sorted({r["game"] for r in rows}))}
    idx = np.array([games[r["game"]] for r in rows])
    boot = np.random.default_rng(0).integers(len(games), size=(2000, len(games)))

    def est(d, use):
        if use.sum() < 2:
            return None
        s, n = np.bincount(idx[use], d[use], len(games)), np.bincount(idx[use], minlength=len(games))
        return [round(float(d[use].mean()), 4), round(float((s[boot].sum(1) / np.maximum(n[boot].sum(1), 1)).std()), 4), int(use.sum())]
    v = {a: np.array([r[a] for r in rows]) for a in ARMS}
    every = np.ones(len(rows), bool)
    out = {a: est(v[a] - v["none"], every) for a in ARMS[1:]}
    kind = np.array([r["T_kind"] for r in rows])
    out["know_by_target"] = {n: est(v["know"] - v["none"], np.isin(kind, k)) for n, k in
                             dict(bomb=(10,), mine=(9,), engineer=(0,), small=(1, 2, 3), middle=(4, 5), division_up=(6, 7, 8)).items()}
    ply = np.array([r["ply"] for r in rows])
    out["know_by_phase"] = {f"{lo}-{hi}": est(v["know"] - v["none"], (ply >= lo) & (ply < hi)) for lo, hi in ((0, 60), (60, 130), (130, 9999))}
    (k, ks, _), (c, cs, _) = out["know"], out["all"]
    out["verdict"] = ("NO DECISION: the control is not clearly positive" if c < 3 * cs or c <= 0 else
                      "USES IT: train scouting from probe positions" if k >= MIN_GAIN and k >= 2 * ks else
                      "CANNOT USE IT: teach it to use information first" if k + 1.645 * ks < MIN_GAIN else
                      f"UNRESOLVED: {k:+.4f} +- {ks:.4f}")
    return out


def selftest():
    s = np.array([0b111111111111, 0b110000000, 0b100000000, 0b111111111111])
    tell(s, np.array([1, 1, 1, 3]), {0: (1, 8)}, 0)
    assert s[0] == 1 << 8 and s[1] == 1 << 7 and s[2] == 1 << 8 and s[3] == 0b111111111111  # only its own seat, never emptied
    rot = rotations()
    assert all(sorted(r) == list(range(129)) for r in rot) and (rot[0] == np.arange(129)).all()
    mk = lambda k, c: [dict(game=i, ply=9, T_kind=0, none=0.0, seen=0.0, both=0.0, know=k + (-1) ** i * .1, all=c + (-1) ** i * .1) for i in range(400)]
    assert summary(mk(.05, .3))["verdict"].startswith("USES") and summary(mk(0, .3))["verdict"].startswith("CANNOT")
    assert summary(mk(.05, 0))["verdict"].startswith("NO DECISION")
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checkpoint", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--summary")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verify", action="store_true", help="check every told piece against the judge while playing (slow)")
    ap.add_argument("--games", type=int, default=750)
    ap.add_argument("--seed", type=int, default=SEEDS[0])
    ap.add_argument("--per-game", type=int, default=4)
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    read = lambda f: [json.loads(x) for x in open(f, encoding="utf-8")] if Path(f).exists() else []
    if a.summary:
        return print(json.dumps(summary([r for c in read(a.summary) for r in c["rows"]]), indent=1))
    assert SEEDS[0] <= a.seed and a.seed + a.games - 1 <= SEEDS[1]
    from junqi.agent import CheckpointPolicy
    pol = CheckpointPolicy(a.checkpoint, "cuda", True, temperature=0.0, precision="bf16")
    old = read(a.out)
    assert all(c["checkpoint"] == a.checkpoint and c["per_game"] == a.per_game for c in old), "file belongs to another run"
    done, rows, t0 = {c["chunk"] for c in old}, [r for c in old for r in c["rows"]], time.time()
    for lo in range(a.seed, a.seed + a.games, CHUNK):
        seeds = list(range(lo, min(lo + CHUNK, a.seed + a.games)))
        key = f"{seeds[0]}-{seeds[-1]}"
        if key in done:
            continue
        P = positions(pol, seeds, a.per_game)
        from junqi import judge
        V = {arm: playout(pol, [judge.replay(**judge.record(p["state"])) for p in P], [p["first"] for p in P], [conditions(p, arm) for p in P],
                          [p["seat"] % 2 for p in P],
                          verify=[judge.replay(**judge.record(p["state"])) for p in P] if a.verify else None) for arm in ARMS}
        if a.verify:
            print("told pieces checked against the judge:", playout.checked)
        new = [dict(game=p["game"], ply=p["ply"], T_kind=p["T"][1][1], O_kind=p["O"][1][1], **{arm: float(V[arm][i]) for arm in ARMS})
               for i, p in enumerate(P)]
        with open(a.out, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(chunk=key, checkpoint=a.checkpoint, per_game=a.per_game, rows=new)) + "\n")
        rows += new
        print(key, len(rows), "positions", round(time.time() - t0), "s", flush=True)
    print(json.dumps(summary(rows), indent=1))


if __name__ == "__main__":
    main()
