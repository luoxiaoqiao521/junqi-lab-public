"""B5-0 runner: one registered arena call under the shared CPU lock, then paired statistics.
  python tests/b5/run.py run <name> <arena args after the chosen-list path...>
  python tests/b5/run.py stats <name> [<name> ...]          (cumulative over the listed runs)
Outputs: D:/junqi-lab/build/b5/runs/<name>.jsonl, <name>.run.json, <name>.stats.json."""
from hashlib import sha256
import json
import math
import subprocess
import sys
import time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/b5")
RUNS = WORK / "runs"
EXE = WORK / "b5a.exe"
HV3 = Path("D:/junqi-lab/data/derived/hv3/b3-1.bin")
NET = Path("D:/junqi-lab/build/b7/runs/mixadj/net.bin")
CHOSEN = WORK / "chosen.txt"
PINS = {EXE: None, HV3: "584ea1cecbc42664d2b7f8b62391bf62aaed998a9c5d6e14002c72d8730771d9",
        NET: "f2724a527b986365e3e5c403f1b37d78e06b41bba549ab98ceceb0e42af3048e",
        CHOSEN: "6afcd285dd4a96e3dcc2b7f1802967b6efa9baa3b686bc8aebd8b3775bee433a"}
LOOKS = {150: (2.91, .50), 300: (2.06, .515), 450: (1.68, None)}


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def run(name, args):
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{name}.jsonl"
    assert not out.exists(), "new name per run"
    PINS[EXE] = json.loads((WORK / "b5a.build.json").read_text())["exe"]
    hashes = {str(p): digest(p) for p in PINS}
    assert all(hashes[str(p)] == h for p, h in PINS.items()), hashes
    cmd = [sys.executable, "D:/junqi-lab/tools/cpu_lock.py", "--", str(EXE), args[0], str(HV3), str(NET), str(CHOSEN),
           *args[1:]]
    t0 = time.time()
    raw = subprocess.check_output(cmd, cwd=ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    seconds = time.time() - t0
    out.write_bytes(raw)
    meta = dict(name=name, cmd=[str(c) for c in cmd], hashes=hashes, seconds=seconds, output_sha256=sha256(raw).hexdigest(),
                git=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (RUNS / f"{name}.run.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(dict(name=name, seconds=round(seconds, 1), bytes=len(raw))))


def load(names):
    rows = []
    for n in names:
        rows += [json.loads(s) for s in (RUNS / f"{n}.jsonl").read_text().splitlines() if s.strip()]
    return rows


def stats(names):
    rows = load(names)
    pairs = {}
    for r in rows:
        pairs.setdefault((r["split"], r["pair"]), []).append(r)
    assert all(len(v) == 2 and {x["swap"] for x in v} == {0, 1} for v in pairs.values())
    ps = np.array([sum(x["units"] for x in v) / 4 for v in pairs.values()])
    n = len(ps)
    score, se = float(ps.mean()), float(ps.std(ddof=1) / math.sqrt(n))
    z = (score - .5) / se
    a = np.array([r["a"] for r in rows], float)
    b = np.array([r["b"] for r in rows], float)
    ta = np.array([r["trace_ms"][0] for r in rows]); tb = np.array([r["trace_ms"][1] for r in rows])
    a_ms, b_ms = a[:, 1].sum() / a[:, 0].sum(), b[:, 1].sum() / b[:, 0].sum()
    ai, bi = (a[:, 1].sum() + ta.sum()) / a[:, 0].sum(), (b[:, 1].sum() + tb.sum()) / b[:, 0].sum()
    # Game-level ratio SE (delta method over games).
    res = dict(runs=names, pairs=n, games=len(rows), score=score, se=se, z=z,
               elo=float(-400 * math.log10(1 / min(max(score, 1e-6), 1 - 1e-6) - 1)),
               wdl=[int(sum(r["units"] == 2 for r in rows)), int(sum(r["units"] == 1 for r in rows)),
                    int(sum(r["units"] == 0 for r in rows))],
               pair_units=np.bincount((ps * 4).astype(int), minlength=5).tolist(),
               a_ms=a_ms, b_ms=b_ms, ratio=a_ms / b_ms, inclusive_ratio=ai / bi,
               a_nodes=a[:, 2].sum() / a[:, 0].sum(), b_nodes=b[:, 2].sum() / b[:, 0].sum(),
               mean_plies=float(np.mean([r["plies"] for r in rows])))
    if n in LOOKS and rows[0]["mode"] == "chosen" and rows[0]["opponent"] == "hv5" and rows[0]["split"] == 1:
        zc, fut = LOOKS[n]
        res["look"] = dict(z_required=zc, futility=fut,
                           verdict="CROSSED" if z >= zc else ("FUTILE" if fut is not None and score < fut else
                                                               ("CONTINUE" if n < 450 else "FAIL")))
    if rows[0]["split"] == 2:
        res["confirm"] = "PASS" if score >= .53 and z >= 1.645 else "FAIL"
    res.update(manipulation(rows))
    (RUNS / f"{names[-1]}.stats.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def manipulation(rows):
    if rows[0]["mode"] != "chosen":
        return {}
    sys.path.insert(0, str(ROOT / "tests/an"))
    from common import library, deals, features
    head, _ = deals("j0")
    lib = library()
    f = features(lib, head)
    chosen = set(int(x) for x in CHOSEN.read_text().split())
    pools = [set(p) for p in head["pools"]]
    cand, opp = [], []
    for r in rows:
        for s in range(4):
            (cand if s % 2 == r["swap"] else opp).append(r["rows"][s])
    cand, opp = np.array(cand), np.array(opp)
    split = rows[0]["split"]
    keys = ["R1_4", "R5", "mines_by_flag", "marshal_row", "big_front2", "eng_front2"]
    dist = lambda sel: {k: {str(int(v)): round(float(np.mean(f[k][sel].astype(int) == v)), 4)
                            for v in np.unique(f[k][sel].astype(int))} for k in keys}
    return dict(manip=dict(candidate_in_chosen=float(np.mean([c in chosen for c in cand])),
                           opponent_in_pool=float(np.mean([o in pools[split] for o in opp])),
                           candidate_distinct=int(len(set(cand.tolist()))), opponent_distinct=int(len(set(opp.tolist()))),
                           candidate=dist(cand), opponent=dist(opp)))


def repro(names):
    """Compare a library/hv3 reproduction run with the frozen HV5 confirm2 rows (result, units, plies, moves, nodes)."""
    ref = {(r["pair"], r["swap"]): r for r in
           (json.loads(s) for s in Path("D:/junqi-lab/build/b7/runs/confirm2/games.jsonl").read_text().splitlines())}
    rows = load(names)
    bad = [r for r in rows if not (lambda q: q["result"] == r["result"] and q["units"] == r["units"] and
                                   q["plies"] == r["plies"] and q["a"][0] == r["a"][0] and q["a"][2] == r["a"][2] and
                                   q["b"][0] == r["b"][0] and q["b"][2] == r["b"][2])(ref[(r["pair"], r["swap"])])]
    res = dict(games=len(rows), identical=len(rows) - len(bad), mismatched=[(r["pair"], r["swap"]) for r in bad])
    (RUNS / f"{names[-1]}.repro.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    {"run": lambda a: run(a[0], a[1:]), "stats": stats, "repro": repro}[sys.argv[1]](sys.argv[2:])
