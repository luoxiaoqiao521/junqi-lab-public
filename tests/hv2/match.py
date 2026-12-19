"""Run HV2 against frozen HV1 and summarise. Aggregates only; ledgers stay in data/derived/hv2.
  dev:  python tests/hv2/match.py dev <label> <exe_tag> <dark> <model> <k_centi> <begin> <deals>
  test: python tests/hv2/match.py test <label> <exe_tag> <dark> <model> <k_centi> <begin> <cap>
Test is the preregistered GSPRT: elo0=0, elo1=+60, alpha=beta=0.05, looks every 8 deals,
pair score = (HV2 units in both games)/4; the first look crossing a bound decides and later
games are not counted; no crossing by the cap is inconclusive."""
import json
import os
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "data/derived/hv2"
BOUND = math.log((1 - 0.05) / 0.05)
S0, S1 = 0.5, 1 / (1 + 10 ** (-60 / 400))
WORKERS = int(os.environ.get("MATCH_WORKERS", "30"))  # node-budgeted games: results do not depend on it; 30 is 1.74x faster than 10 (rq3 probe)
LOCK = [sys.executable, str(ROOT / "tools/cpu_lock.py"), "--"]


def play(label, tag, split, dark, model, k, begin, deals):
    exe = (WORK / f"{tag}.exe").resolve()
    args = [*LOCK, str(exe), "play", str(split), str(dark),
            model, str(k), str(begin), str(deals), str(WORKERS)]
    out = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))  # output is captured; no pop-up
    if out.returncode:
        raise SystemExit(f"arena failed: {out.stderr[-500:]}")
    rows = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    with (WORK / f"{label}.jsonl").open("a", encoding="ascii") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return rows


def pairs(rows):
    by = {}
    for r in rows:
        by.setdefault(r["pair"], {})[r["swap"]] = r
    return [(p, (g[0]["units"] + g[1]["units"]) / 4) for p, g in sorted(by.items()) if len(g) == 2]


def llr(x):
    n = len(x)
    mean = sum(x) / n
    var = max(sum((v - mean) ** 2 for v in x) / n, 1e-3)
    return (S1 - S0) / var * (sum(x) - n * (S0 + S1) / 2)


def elo(s):
    s = min(max(s, 1e-4), 1 - 1e-4)
    return round(-400 * math.log10(1 / s - 1), 1)


def summary(rows, x):
    games = len(rows)
    side = {k: [sum(r[k][i] for r in rows) for i in range(3)] for k in ("hv2", "hv1")}
    wins = sum(r["units"] == 2 for r in rows); losses = sum(r["units"] == 0 for r in rows)
    lost_first = sum(r["first_loss"] == 0 for r in rows)
    return dict(deals=len(x), games=games, w_d_l=[wins, games - wins - losses, losses],
                score=round(sum(x) / len(x), 4), elo=elo(sum(x) / len(x)),
                hv2_ms=round(side["hv2"][1] / side["hv2"][0], 1), hv1_ms=round(side["hv1"][1] / side["hv1"][0], 1),
                hv2_flag_first=lost_first)


def main(stage, label, tag, dark, model, k, begin, count):
    dark, k, begin, count = int(dark), int(k), int(begin), int(count)
    if (WORK / f"{label}.jsonl").exists():
        raise SystemExit("ledger exists; choose a new label")
    if stage == "dev":
        rows = play(label, tag, 1, dark, model, k, begin, count)
        print(json.dumps(dict(label=label, dark=dark, k=k, **summary(rows, [v for _, v in pairs(rows)]))))
        return
    assert stage == "test" and count <= 200
    rows, verdict, used = [], "inconclusive", []
    for start in range(begin, begin + count, 40):
        rows += play(label, tag, 2, dark, model, k, start, min(40, begin + count - start))
        x = [v for _, v in pairs(rows)]
        for look in range(8, len(x) + 1, 8):
            if look <= len(used):
                continue
            used = x[:look]
            value = llr(used)
            if value >= BOUND or value <= -BOUND:
                verdict = "H1 (HV2 stronger)" if value >= BOUND else "H0 (no +60 gain)"
                break
        if verdict != "inconclusive":
            break
    counted = [r for r in rows if r["pair"] < begin + len(used)]
    print(json.dumps(dict(label=label, dark=dark, k=k, verdict=verdict, llr=round(llr(used), 3),
                          bound=round(BOUND, 3), **summary(counted, used))))


if __name__ == "__main__":
    main(*sys.argv[1:])
