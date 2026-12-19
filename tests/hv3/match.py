"""Run HV3 against frozen HV1 and summarise. Aggregates only; ledgers stay in data/derived/hv3.
  dev:  python tests/hv3/match.py dev <label> <exe_tag> <dark> <model.bin> <begin> <deals>
  test: python tests/hv3/match.py test <label> <exe_tag> <dark> <model.bin> <begin> <cap>
Test is HV2's preregistered GSPRT (tests/hv2/match.py): elo0=0, elo1=+60, alpha=beta=0.05,
looks every 8 deals, pair score = (HV3 units in both games)/4; the first look crossing a bound
decides and later games are not counted; no crossing by the cap is inconclusive."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("hv2_match", ROOT / "tests/hv2/match.py")
hv2_match = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hv2_match)
BOUND, pairs, llr, elo = hv2_match.BOUND, hv2_match.pairs, hv2_match.llr, hv2_match.elo

WORK = ROOT / "data/derived/hv3"
WORKERS = int(os.environ.get("MATCH_WORKERS", "30"))  # node-budgeted games: results do not depend on it; 30 is 1.74x faster than 10 (rq3 probe)
LOCK = [sys.executable, str(ROOT / "tools/cpu_lock.py"), "--"]


def play(label, tag, split, dark, model, begin, deals):
    exe = (WORK / f"{tag}.exe").resolve()
    args = [*LOCK, str(exe), "play", str(split), str(dark), model, str(begin), str(deals), str(WORKERS)]
    out = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))  # output is captured; no pop-up
    if out.returncode:
        raise SystemExit(f"arena failed: {out.stderr[-500:]}")
    rows = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    with (WORK / f"{label}.jsonl").open("a", encoding="ascii") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return rows


def summary(rows, x):
    side = {k: [sum(r[k][i] for r in rows) for i in range(3)] for k in ("hv3", "hv1")}
    wins = sum(r["units"] == 2 for r in rows)
    losses = sum(r["units"] == 0 for r in rows)
    return dict(deals=len(x), games=len(rows), w_d_l=[wins, len(rows) - wins - losses, losses],
                score=round(sum(x) / len(x), 4), elo=elo(sum(x) / len(x)),
                hv3_ms=round(side["hv3"][1] / side["hv3"][0], 1), hv1_ms=round(side["hv1"][1] / side["hv1"][0], 1))


def sequential(x):
    """Verdict and deals used under the preregistered looks."""
    for look in range(8, len(x) + 1, 8):
        value = llr(x[:look])
        if abs(value) >= BOUND:
            return ("H1 (HV3 stronger)" if value > 0 else "H0 (no +60 gain)"), look, value
    return "inconclusive", len(x), llr(x) if x else 0.0


def main(stage, label, tag, dark, model, begin, count):
    dark, begin, count = int(dark), int(begin), int(count)
    if (WORK / f"{label}.jsonl").exists():
        raise SystemExit("ledger exists; choose a new label")
    if stage == "dev":
        rows = play(label, tag, 1, dark, model, begin, count)
        print(json.dumps(dict(label=label, dark=dark, **summary(rows, [v for _, v in pairs(rows)]))))
        return
    assert stage == "test" and count <= 200
    rows = []
    for start in range(begin, begin + count, 40):
        rows += play(label, tag, 2, dark, model, start, min(40, begin + count - start))
        verdict, used, value = sequential([v for _, v in pairs(rows)])
        if verdict != "inconclusive":
            break
    kept = {p for p, _ in pairs(rows)[:used]}
    rows = [r for r in rows if r["pair"] in kept]
    print(json.dumps(dict(label=label, dark=dark, verdict=verdict, llr=round(value, 3), bound=round(BOUND, 3),
                          **summary(rows, [v for _, v in pairs(rows)]))))


if __name__ == "__main__":
    main(*sys.argv[1:])
