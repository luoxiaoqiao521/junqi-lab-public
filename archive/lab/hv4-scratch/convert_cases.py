"""Pick conversion-test cases from the v2 judge-labelled data (aggregates only on stdout).
Failed conversion: a team first reaches judge win probability >= 0.8 and the game does not end in its win.
Targeted case: the leader's largest same-depth judge-value loss decision after that point.
Control case: a random leader decision after that point where the judge's move differs from the one played.
Usage: convert_cases.py <dark> <out_targeted.txt> <out_control.txt>"""
import sys
import numpy as np

W = "D:/junqi-lab/data/derived/hv4/"
POS = 8 + 129 * 24 + 17
SLOPE = {0: (.0409, .0436, .0121), 1: (.0337, .0438, .0086)}


def winp(v, ply, dark):
    a = np.select([ply < 60, ply < 160], [SLOPE[dark][0], SLOPE[dark][1]], SLOPE[dark][2])
    return 1 / (1 + np.exp(-a * np.clip(v, -400, 400)))


def main():
    dark = int(sys.argv[1])
    rng = np.random.default_rng(11)
    targeted, control, failed, leads = [], [], 0, 0
    for tag, folder in (("train", "g1"), ("dev", "h2")):
        P = np.fromfile(f"{W}v2-{tag}-{dark}.pos", dtype="<f4").reshape(-1, POS)[:, :8].astype(float)
        C = np.fromfile(f"{W}v2-{tag}-{dark}.cand", dtype="<f4").reshape(-1, 16)
        loss = {}
        for pid in np.unique(C[:, 0]):
            c = C[C[:, 0] == pid]
            b, p = c[c[:, 5] == 1], c[c[:, 7] == 1]
            if len(b) and len(p) and p[0, 5] == 0:
                loss[int(pid)] = (b[0, 3] - p[0, 3]) if b[0, 4] == p[0, 4] else None
        for g in np.unique(P[:, 1]):
            rows = P[P[:, 1] == g]
            rows = rows[np.argsort(rows[:, 2])]
            team = rows[:, 3].astype(int) % 2
            p0 = np.where(team == 0, winp(rows[:, 6], rows[:, 2], dark), 1 - winp(rows[:, 6], rows[:, 2], dark))
            hit = np.flatnonzero((p0 >= .8) | (p0 <= .2))
            if not len(hit):
                continue
            leads += 1
            k = hit[0]
            lead = 0 if p0[k] >= .8 else 1
            mine = rows[team == lead]
            if not len(mine) or mine[0, 7] == 1:
                continue
            failed += 1
            after = [r for r in rows[k:] if int(r[3]) % 2 == lead and int(r[0]) in loss]
            same = [(loss[int(r[0])], r) for r in after if loss[int(r[0])] is not None]
            if same:
                worst = max(same, key=lambda x: x[0])[1]
                targeted.append(f"{folder} {int(worst[1])} {int(worst[2])}")
            if after:
                pick = after[rng.integers(len(after))]
                control.append(f"{folder} {int(pick[1])} {int(pick[2])}")
    open(sys.argv[2], "w").write("\n".join(targeted) + "\n")
    open(sys.argv[3], "w").write("\n".join(control) + "\n")
    print(f"dark {dark}: games with a >= 80% leader {leads}; failed conversions {failed}; targeted cases {len(targeted)}; control cases {len(control)}")


if __name__ == "__main__":
    main()
