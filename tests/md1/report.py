"""MD1 summary tables from the arena `drops` stage output (one JSON line, aggregates only).

  report.py <run.jsonl>
"""
import json
import math
import sys

CLS = ["a belief miss", "b expected", "e mid belief", "c attacked", "d flag/elim", "d no loss"]
PH = ["<40", "40-99", "100-179", "180+"]
RANKS = ["Flag", "Mine", "Bomb", "Eng", "Plat", "Comp", "Batt", "Regt", "Brig", "Div", "Corps", "Marshal"]


def pct(x, n):
    return f"{100 * x / n:.1f}" if n else "-"


def se(x, n):
    p = x / n if n else 0
    return f"{100 * math.sqrt(p * (1 - p) / n):.1f}" if n else "-"


def table(d, key, title):
    print(f"\n{title}")
    print("| kind | phase | windows | " + " | ".join(CLS) + " |")
    for kind in ("drop", "control"):
        rows = d[kind][key]
        for p, row in enumerate(rows + [[sum(c) for c in zip(*rows)]]):
            n = sum(row)
            name = PH[p] if p < 4 else "all"
            print(f"| {kind} | {name} | {int(n)} | " + " | ".join(f"{pct(x, n)} ({se(x, n)})" for x in row) + " |")
    # control re-weighted to the drop windows' phase mix (per-phase control shares x drop phase counts)
    wd = [sum(r) for r in d["drop"][key]]
    share = [[x / max(sum(r), 1) for x in r] for r in d["control"][key]]
    matched = [sum(wd[p] * share[p][c] for p in range(4)) / sum(wd) for c in range(len(CLS))]
    print("| control, drop phase mix | all | - | " + " | ".join(f"{100 * x:.1f}" for x in matched) + " |")


def ranks(d, key, cls):
    for kind in ("drop", "control"):
        row = d[kind][key][cls]
        n = sum(row)
        top = sorted(range(len(row)), key=lambda k: -row[k])[:5]
        print(f"{kind} {CLS[cls]} n={int(n)}: " + ", ".join(f"{RANKS[k]} {pct(row[k], n)}%" for k in top if row[k]))


def main(path):
    d = json.loads(open(path, encoding="utf-8").read().strip().splitlines()[-1])
    print(json.dumps({k: d[k] for k in ("games", "dropped", "no_control")}))
    table(d, "cls", "main loss incl. eliminations (share %, binomial SE)")
    table(d, "cls_x", "largest collision-piece loss (eliminations excluded)")
    print("\nlost ranks")
    for key in ("lost", "lost_x"):
        for c in (0, 1, 3):
            ranks(d, key, c)
    for kind in ("drop", "control"):
        a, c = d[kind]["a"], d[kind]["c"]
        if a[0]:
            print(f"{kind} (a): n={int(a[0])} mean p(true)={a[1] / a[0]:.3f} mean p(max)={a[2] / a[0]:.3f} "
                  f"gap={(a[2] - a[1]) / a[0]:.3f} mean V-E={a[3] / a[0]:.2f} p<=.2 {pct(a[4], a[0])}% E<.6V {pct(a[5], a[0])}%")
        if c[0]:
            print(f"{kind} (c): n={int(c[0])} seen {int(c[1])} mean loser p(true attacker)="
                  f"{c[2] / max(c[1], 1):.3f} p<=.2 {pct(c[3], c[1])}% public {pct(c[4], c[1])}%")
        if "c_out" in d[kind] and c[0]:
            o, att, w = d[kind]["c_out"], d[kind]["c_att"], d[kind]["c_w"]
            top = sorted(range(len(att)), key=lambda k: -att[k])[:5]
            print(f"{kind} (c) outcome: attacker wins {pct(o[1], c[0])}%, both removed {pct(o[3], c[0])}%; "
                  f"winner attacker p(true defender)={w[0] / c[0]:.3f} (p<=.2 {pct(w[1], c[0])}%); attacker ranks: " +
                  ", ".join(f"{RANKS[k]} {pct(att[k], c[0])}%" for k in top if att[k]))
        names = ["winner moves, winner no loss", "winner moves, winner lost", "loser moves, loser no loss",
                 "loser moves, loser lost"]
        for nm, x in zip(names, d[kind]["col"]):
            if x[0]:
                print(f"{kind} collisions {nm}: n={int(x[0])} mean p(true)={x[1] / x[0]:.3f} p<=.2 {pct(x[2], x[0])}% "
                      f"mean V-E={x[3] / x[0]:.2f} modal {pct(x[4], x[0])}%")
        w = d[kind]["windows"]
        print(f"{kind} gross loss per window [loser, winner] by phase: " +
              ", ".join(f"{PH[p]} {l / max(n, 1):.2f}/{v / max(n, 1):.2f}" for p, ((l, v), n) in
                        enumerate(zip(d[kind]["loss"], w))))


if __name__ == "__main__":
    main(*sys.argv[1:])
