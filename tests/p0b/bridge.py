"""P0b DeepJunqi bridge: our referee + HV11 (tests/p0b/serve.h via <exe> serve) and DeepJunqi's referee + policy, in
lockstep on the same layouts. Run with build/venv-dj python from the repo root. Aggregates only.

  bridge.py lockstep <exe> <games> <split> <begin> [immediate 0|1]
      random legal moves for all four seats; every ply compares the mover's legal set, collision outcome, result,
      flag reveals, eliminations and the next seat between the two referees. Prints one JSON line per game.
  bridge.py match <exe> <split> <begin> <pairs> <out.jsonl> [immediate 0|1] [opp]
      HV11 (our side) vs DeepJunqi policy gen18118 greedy (opp 'policy', default) or a DJ heuristic (strong,
      railguard, ...), each deal played twice with sides swapped. [ours_code]: EXT1a pool player on our side (1 HV11
      default, 4 E4 marshal-holder, 5 E5 bomb-bait moves without its forward-bomb layout).

Mapping (tests/p0b/STATE.md; verified by edge sets): our node 30*s+5*r+c -> DJ 30*SEAT[s]+5*r+(4-c), centre as is;
seats ours S0 E1 N2 W3 -> DJ 2 1 0 3; ranks by name; outcomes share the order (move, attacker, defender, both).
"""
import json
import subprocess
import sys
import time

import numpy as np

Q = "D:/junqi-lab/build/quarantine/deepjunqi"
sys.path[:0] = [Q + "/build", Q + "/src/DeepJunqi-main/src", Q + "/src/DeepJunqi-main"]
import junqi_four_dark as jf  # noqa: E402

SEAT = {0: 2, 1: 1, 2: 0, 3: 3}
INV_SEAT = {v: k for k, v in SEAT.items()}
# ours: Flag0 Mine1 Bomb2 Engineer3 Platoon4 Company5 Battalion6 Regiment7 Brigade8 Division9 Corps10 Marshal11
RANK = {0: 11, 1: 9, 2: 10, 3: 0, 4: 1, 5: 2, 6: 3, 7: 4, 8: 5, 9: 6, 10: 7, 11: 8}
# our Result: Ongoing0 Team0Wins1 Team1Wins2 Draw3 Truncated4; our team 0 = seats S,N = DJ seats 2,0 = DJ team 0
RESULT_WINNER = {1: 0, 2: 1, 3: -1}


def to_dj(n):
    if n >= 120:
        return n
    s, r, c = n // 30, (n % 30) // 5, n % 5
    return 30 * SEAT[s] + 5 * r + (4 - c)


FROM_DJ = {to_dj(n): n for n in range(129)}


class Ours:
    def __init__(self, exe):
        self.p = subprocess.Popen([exe, "serve", "data/derived/hv3/b3-1.bin", "D:/junqi-lab/build/b7/runs/mixadj/net.bin"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def ask(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        out = self.p.stdout.readline().split()
        if not out:
            raise RuntimeError(f"serve died after: {line}")
        return out

    def close(self):
        try:
            self.p.stdin.write("quit\n")
            self.p.stdin.flush()
        except OSError:
            pass
        self.p.wait(timeout=30)


def dj_game(ranks120, first_ours, immediate):
    cells = jf.board()["deployment_cells"]
    kind_at = {}
    for n, rk in enumerate(ranks120):
        if rk >= 0:
            kind_at[to_dj(n)] = RANK[rk]
    layouts = [[kind_at[c] for c in cells[seat]] for seat in range(4)]
    from junqi import judge
    return judge.game_from_layouts(layouts, first=SEAT[first_ours], immediate_no_move_elimination=bool(immediate),
                                   direction=1)


def dj_legal_ours(g):
    return sorted((FROM_DJ[a // 129], FROM_DJ[a % 129]) for a in g.legal_actions())


def compare(ev, g, seen):
    """ev = our reply to move; returns list of differences against the DJ game after the same move."""
    out, res, ply, tomove, flags, outs = map(int, ev[1:7])
    h = g.observe(history_limit=1)["history"][-1]
    diffs = []
    if int(h[3]) != out:
        diffs.append(f"outcome ours {out} dj {int(h[3])}")
    dj_done = bool(g.done)
    if dj_done != (res != 0):
        diffs.append(f"done ours {res} dj {dj_done}")
    elif dj_done and res in RESULT_WINNER and RESULT_WINNER[res] != int(g.winner):
        diffs.append(f"winner ours {res} dj {int(g.winner)}")
    if not dj_done and SEAT[tomove] != int(g.turn):
        diffs.append(f"to_move ours {tomove} dj {int(g.turn)}")
    for j, x in enumerate(h[4:8]):  # flag disclosures by DJ seat on this event (cell or -1); kept cumulative
        if int(x) >= 0:
            seen.add(j)
    for s in range(4):
        if bool(flags >> s & 1) != (SEAT[s] in seen):
            diffs.append(f"flag seat {s} ours {flags >> s & 1} dj {int(SEAT[s] in seen)}")
    alive = [int(x) for x in g.observe(history_limit=0)["global"][6:10]]  # DJ alive flags by DJ seat (cumulative)
    for s in range(4):
        if bool(outs >> s & 1) != (alive[SEAT[s]] == 0):
            diffs.append(f"out seat {s} ours {outs >> s & 1} dj alive {alive[SEAT[s]]}")
    return diffs


def lockstep(exe, games, split, begin, immediate=1):
    ours = Ours(exe)
    rng = np.random.default_rng(20261219)
    bad = 0
    for i in range(int(games)):
        idx = int(begin) + i
        r = ours.ask(f"game {split} {idx}")
        first, ranks = int(r[1]), [int(x) for x in r[2:]]
        g = dj_game(ranks, first, int(immediate))
        diffs, plies, seen = [], 0, set()
        while True:
            lg = ours.ask("legal")
            mine = sorted((int(lg[3 + 2 * k]), int(lg[4 + 2 * k])) for k in range(int(lg[2])))
            theirs = dj_legal_ours(g)
            if mine != theirs:
                diffs.append(f"ply {plies} legal sets differ: ours {len(mine)} dj {len(theirs)} "
                             f"only ours {sorted(set(mine) - set(theirs))[:4]} only dj {sorted(set(theirs) - set(mine))[:4]}")
                break
            f, t = mine[int(rng.integers(len(mine)))]
            ev = ours.ask(f"move {f} {t}")
            g.step(jf.action_id(to_dj(f), to_dj(t)))
            plies += 1
            d = compare(ev, g, seen)
            if d:
                diffs += [f"ply {plies}: {x}" for x in d]
                break
            if int(ev[2]) != 0:
                break
        bad += bool(diffs)
        print(json.dumps(dict(game=idx, plies=plies, result=int(ev[2]) if plies else None, diffs=diffs[:3])), flush=True)
    ours.close()
    print(json.dumps(dict(stage="lockstep", games=int(games), with_differences=bad)), flush=True)


def match(exe, split, begin, pairs, out_path, immediate=1, opp="policy", ours_code=1):
    from junqi.agent import make_policy, four_dark_policy_inputs
    import torch
    torch.set_num_threads(1 if opp.startswith("model:") else 4)  # P3B confirmation runs many bridges in parallel
    net = None
    if opp.startswith("model:"):  # P3B checkpoint of ours (greedy), tests/p3b/eval_vs.py
        sys.path.insert(0, "D:/junqi-lab/tests/p3b")
        import eval_vs
        net = eval_vs.load_net(opp[6:])
    else:
        spec = Q + "/weights/junqi-policy-gen18118-obs256.pt" if opp == "policy" else opp  # or a DJ heuristic name
        pol = make_policy(spec, "cpu", greedy=(opp == "policy"))
    rng = np.random.default_rng(0)
    ours = Ours(exe)
    with open(out_path, "a", encoding="utf-8") as fo:
        for i in range(int(pairs)):
            idx = int(begin) + i
            for hv_team in (0, 1):
                r = ours.ask(f"game {split} {idx}")
                first, ranks = int(r[1]), [int(x) for x in r[2:]]
                g = dj_game(ranks, first, int(immediate))
                ms = {0: [], 1: []}
                diffs, plies, res, seen = [], 0, 0, set()
                while True:
                    tm = INV_SEAT[int(g.turn)]
                    t0 = time.perf_counter()
                    if tm % 2 == hv_team:
                        a = ours.ask(f"ask {int(ours_code)}")
                        f, t = int(a[1]), int(a[2])
                        ms[0].append(float(a[3]))
                    else:
                        if net is not None:
                            g.step(eval_vs.ours_move(net, g), canonical=True)
                        else:
                            view, mids, jids = four_dark_policy_inputs(g, pol.history_length)
                            obs = {k: np.asarray(v)[None] for k, v in view.items()}
                            act = pol(obs, np.asarray(mids, np.int32), np.array([0, len(mids)], np.int64), rng)
                            k = int(np.where(mids == act[0])[0][0])
                            g.step(int(jids[k]), canonical=True)
                        h = g.observe(history_limit=1)["history"][-1]
                        f, t = FROM_DJ[int(h[1])], FROM_DJ[int(h[2])]
                        ms[1].append((time.perf_counter() - t0) * 1000)
                    ev = ours.ask(f"move {f} {t}")
                    if tm % 2 == hv_team:
                        g.step(jf.action_id(to_dj(f), to_dj(t)))
                    plies += 1
                    d = compare(ev, g, seen)
                    if d:
                        diffs = [f"ply {plies}: {x}" for x in d]
                        break
                    res = int(ev[2])
                    if res != 0:
                        break
                score = 0.5 if res in (3, 4) else float((res == 1) == (hv_team == 0)) if res else None
                row = dict(opp=opp, ours_code=int(ours_code), split=int(split), index=idx, hv_team=hv_team, result=res, hv11_score=score, plies=plies,
                           hv11_ms=round(float(np.mean(ms[0])), 1) if ms[0] else None,
                           dj_ms=round(float(np.mean(ms[1])), 1) if ms[1] else None, diffs=diffs)
                fo.write(json.dumps(row) + "\n")
                fo.flush()
                print(json.dumps(row), flush=True)
    ours.close()


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    {"lockstep": lockstep, "match": match}[cmd](*args)
