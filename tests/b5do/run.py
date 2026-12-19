"""B5-DO runner: one registered arena call under the shared CPU lock, then statistics.
  python tests/b5do/run.py arena <name> <stage> <args after the b3 path...>   (check/play also get chosen.txt)
  python tests/b5do/run.py table <group> <begin> <end>                         -> build/b5do/<group>_deals.jsonl
  python tests/b5do/run.py selftable                                           j2 deals table from all self runs
  python tests/b5do/run.py stats <name> [<name> ...]                           (cumulative over the listed runs)
  python tests/b5do/run.py repro <name>
Outputs: D:/junqi-lab/build/b5do/runs/<name>.jsonl, <name>.run.json, <name>.stats.json."""
from hashlib import sha256
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/b5do")
RUNS = WORK / "runs"
TAG = "b5d1"
EXE = WORK / f"{TAG}.exe"
B3 = Path("D:/junqi-lab/data/derived/hv3/b3-0.bin")
TERM = Path("D:/junqi-lab/data/derived/hv2/v1-0-gbdt.model")
CHOSEN = WORK / "chosen.txt"
PINS = {B3: "5c6699b77251ab8423bbdafd1ef2f923978dde5be3fe4250d647ac893d52d111",
        TERM: "f5f684236d15a3e28b5034dd417ec107ad6d91bc3d2dc74b9184f336c39719bc"}
LOOKS = {150: (2.91, .50), 300: (2.06, .515), 450: (1.68, None)}
CLEAN = ("HV3_", "OPT_", "NODE_SCALE", "VOI_", "NO_REFINE", "BELIEF_TAU", "READER_PUB", "INFO", "TIE_", "CONCEAL_K",
         "ANTI_", "BLUFF_EPS", "FOCUS_K", "THREAT_EXT", "RISK", "KNOWN_WIDTH", "SKIP_PARITY")


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def chosen_pin():
    pin = HERE / "pins.json"
    return json.loads(pin.read_text())["chosen_txt_sha256"] if pin.exists() else None


def arena(name, stage, args):
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{name}.jsonl"
    assert not out.exists(), "new name per run"
    pins = dict(PINS)
    pins[EXE] = json.loads((WORK / f"{TAG}.build.json").read_text())["exe"]
    extra = []
    if stage in ("check", "play"):
        pins[CHOSEN] = chosen_pin()
        assert pins[CHOSEN], "pin chosen.txt in tests/b5do/pins.json before any check or game"
        extra = [str(CHOSEN)]
    hashes = {str(p): digest(p) for p in pins}
    assert all(hashes[str(p)] == h for p, h in pins.items()), hashes
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(CLEAN)}
    cmd = [sys.executable, "D:/junqi-lab/tools/cpu_lock.py", "--", str(EXE), stage, str(B3), *extra, *args]
    t0 = time.time()
    with out.open("xb") as f, (RUNS / f"{name}.err").open("wb") as err:
        rc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=err, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    seconds = time.time() - t0
    meta = dict(name=name, stage=stage, cmd=[str(c) for c in cmd], hashes=hashes, seconds=seconds, rc=rc,
                output_sha256=digest(out), lines=len(out.read_text().splitlines()),
                git=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (RUNS / f"{name}.run.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(dict(name=name, rc=rc, seconds=round(seconds, 1), lines=meta["lines"])))
    if rc:
        sys.exit(rc)


def table(group, begin, end):
    out = WORK / f"{group}_deals.jsonl"
    assert not out.exists()
    pins = {EXE: json.loads((WORK / f"{TAG}.build.json").read_text())["exe"]}
    assert digest(EXE) == pins[EXE]
    raw = subprocess.check_output([str(EXE), "table", group, begin, end], cwd=ROOT,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out.write_bytes(raw)
    print(group, len(raw.splitlines()) - 1, "games")


def selftable():
    """j2 deals table = the rows printed by the self-play batches (the records in data/derived/hv2/j2 hold the
    same games; `table j2` re-derives them independently and must agree)."""
    head = (WORK / "g3_deals.jsonl").read_text().splitlines()[0]
    rows = []
    for meta in sorted(RUNS.glob("self-*.run.json")):
        m = json.loads(meta.read_text())
        assert m["rc"] == 0 and m["stage"] == "self"
        rows += [json.loads(s) for s in (RUNS / f"{m['name']}.jsonl").read_text().splitlines() if s.strip()]
    rows.sort(key=lambda r: r["g"])
    assert len({r["g"] for r in rows}) == len(rows)
    keep = ("g", "split", "first", "idx", "result", "plies")
    text = head + "\n" + "".join(json.dumps({k: r[k] for k in keep}, separators=(",", ":")) + "\n" for r in rows)
    (WORK / "j2_deals.jsonl").write_text(text, newline="\n")
    ms = sum(r["ms"] for r in rows) / sum(r["moves"] for r in rows)
    nodes = sum(r["nodes"] for r in rows) / sum(r["moves"] for r in rows)
    res = np.array([r["result"] for r in rows])
    print(json.dumps(dict(games=len(rows), first=rows[0]["g"], last=rows[-1]["g"], ms_per_move=ms,
                          nodes_per_move=nodes, results={int(k): int((res == k).sum()) for k in np.unique(res)})))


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
    a_ms, b_ms = a[:, 1].sum() / a[:, 0].sum(), b[:, 1].sum() / b[:, 0].sum()
    res = dict(runs=names, pairs=n, games=len(rows), score=score, se=se, z=z,
               elo=float(-400 * math.log10(1 / min(max(score, 1e-6), 1 - 1e-6) - 1)),
               wdl=[int(sum(r["units"] == 2 for r in rows)), int(sum(r["units"] == 1 for r in rows)),
                    int(sum(r["units"] == 0 for r in rows))],
               truncated=int(sum(r["result"] == 4 for r in rows)),
               pair_units=np.bincount((ps * 4).astype(int), minlength=5).tolist(),
               a_ms=a_ms, b_ms=b_ms, ratio=a_ms / b_ms,
               a_nodes=a[:, 2].sum() / a[:, 0].sum(), b_nodes=b[:, 2].sum() / b[:, 0].sum(),
               mean_plies=float(np.mean([r["plies"] for r in rows])))
    if n in LOOKS and rows[0]["opponent"] == "hv6" and rows[0]["split"] == 1:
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
    sys.path.insert(0, str(ROOT / "tests/an"))
    from common import library, features
    head = json.loads((WORK / "g3_deals.jsonl").read_text().splitlines()[0])
    f = features(library(), head)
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
    fnv = {r["chosen_fnv"] for r in rows}
    return dict(manip=dict(candidate_in_chosen=float(np.mean([c in chosen for c in cand])),
                           opponent_in_pool=float(np.mean([o in pools[split] for o in opp])),
                           candidate_in_split_pool=float(np.mean([c in pools[split] for c in cand])),
                           chosen_fnv=sorted(fnv),
                           candidate_distinct=int(len(set(cand.tolist()))), opponent_distinct=int(len(set(opp.tolist()))),
                           candidate=dist(cand), opponent=dist(opp)))


def repro(names):
    """Compare the reproduction run with frozen HV6 confirm rows (build/s2/p.jsonl, m1a.exe split 2 4000-4449)."""
    ref = {(r["pair"], r["swap"]): r for r in
           (json.loads(s) for s in Path("D:/junqi-lab/build/s2/p.jsonl").read_text().splitlines())}
    keys = lambda q: (q["result"], q["units"], q["plies"], q["first_loss"], q["hv2"][0], q["hv2"][2], q["hv1"][0],
                      q["hv1"][2])
    rows = load(names)
    bad = [r for r in rows if keys(r) != keys(ref[(r["pair"], r["swap"])])]
    res = dict(games=len(rows), identical=len(rows) - len(bad), mismatched=[(r["pair"], r["swap"]) for r in bad],
               reference="build/s2/p.jsonl", reference_sha256=digest("D:/junqi-lab/build/s2/p.jsonl"))
    (RUNS / f"{names[-1]}.repro.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    cmd, rest = sys.argv[1], sys.argv[2:]
    {"arena": lambda a: arena(a[0], a[1], a[2:]), "table": lambda a: table(*a), "selftable": lambda a: selftable(),
     "stats": stats, "repro": repro}[cmd](rest)
