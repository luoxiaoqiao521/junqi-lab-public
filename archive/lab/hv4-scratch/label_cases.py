"""D1 label validity: decisions where HV1's recorded move differs from the judge's (same search depth), binned by the
judge's own loss estimate; up to N per bin. Writes cases for convert_test (substitute the judge's move, continue HV1)
plus the recorded score of the mover's team. Usage: label_cases.py <dark> <per_bin> <out_cases.txt> <out_meta.txt>"""
import sys
import numpy as np

W = "D:/junqi-lab/data/derived/hv4/"
POS = 8 + 129 * 24 + 17
BINS = ((0, 1), (1, 3), (3, 10), (10, 1e9))


def main():
    dark, per_bin = int(sys.argv[1]), int(sys.argv[2])
    rng = np.random.default_rng(23)
    pools = {b: [] for b in BINS}
    for tag, folder in (("train", "g1"), ("dev", "h2")):
        P = np.fromfile(f"{W}v2-{tag}-{dark}.pos", dtype="<f4").reshape(-1, POS)[:, :8]
        C = np.fromfile(f"{W}v2-{tag}-{dark}.cand", dtype="<f4").reshape(-1, 16)
        head = {int(p[0]): p for p in P}
        order = np.argsort(C[:, 0], kind="stable")
        C = C[order]
        cuts = np.flatnonzero(np.diff(C[:, 0])) + 1
        for c in np.split(C, cuts):
            b, p = c[c[:, 5] == 1], c[c[:, 7] == 1]
            if not len(b) or not len(p) or p[0, 5] == 1 or b[0, 4] != p[0, 4]:
                continue
            loss = float(b[0, 3] - p[0, 3])
            h = head[int(c[0, 0])]
            for lo, hi in BINS:
                if lo <= loss < hi:
                    pools[(lo, hi)].append((folder, int(h[1]), int(h[2]), loss, float(h[7])))
    cases, meta = [], []
    for b, items in pools.items():
        pick = rng.permutation(len(items))[:per_bin]
        for i in pick:
            f, g, t, loss, score = items[i]
            cases.append(f"{f} {g} {t}")
            meta.append(f"{f} {g} {t} {loss:.4f} {score}")
        print(f"dark {dark} bin {b}: pool {len(items)}, sampled {min(per_bin, len(items))}")
    open(sys.argv[3], "w").write("\n".join(cases) + "\n")
    open(sys.argv[4], "w").write("\n".join(meta) + "\n")


if __name__ == "__main__":
    main()
