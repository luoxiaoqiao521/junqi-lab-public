"""Sequential screen / confirmation of a P3B checkpoint vs an opponent with tests/p3b/eval_vs.py shards under runq.

  screen.py queue <name> <model.pt> <opp> <seed_lo> <seed_hi> [pairs_per_shard 10]   writes build/queues/<name>.json
  screen.py score <log_glob>...                                                      pooled score, pair-level z vs 0.5
Shards: eval_vs.py <model> <k> <seed> <opp> for seeds [seed_lo, seed_hi) in blocks of pairs_per_shard (one pair per seed).
"""
import glob
import json
import math
import sys

PY = "D:/junqi-lab/build/venv-train/Scripts/python.exe"
EV = "tests/p3b/eval_vs.py"


def queue(name, model, opp, lo, hi, per=10):
    jobs = []
    for s in range(lo, hi, per):
        k = min(per, hi - s)
        out = f"build/p3b/screen/{name}-{s}.log"
        jobs.append(dict(id=f"s{s}", cmd=[PY, "-X", "utf8", EV, model, str(k), str(s), opp], out=out, lines=2 * k + 1, threads=2,
                         inputs=[EV, model]))
    q = dict(name=name, item="P3B-0C", ev_row="P3B-0C", question=f"{model} vs {opp}, pairs seeds {lo}-{hi - 1} (DJ referee, greedy)",
             decides={"OBF bound crossed": "next stage (confirm / report)", "futile (z<0)": "stop"},
             power=(dict(effect=0.05, sd=0.5, n=hi - lo, expected=0.05, kind="screen", source="20-pair score vs HV12") if hi - lo >= 400
                    else dict(effect=1, sd=0, n=1, expected=1, kind="probe", source="selection probe / sequential-screen wave")),
             budget_minutes=60, threads=28, jobs=jobs)
    json.dump(q, open(f"build/queues/{name}.json", "w"), indent=1)
    print(f"build/queues/{name}.json jobs {len(jobs)}")


def score(globs):
    pairs = {}
    for g in globs:
        for f in glob.glob(g):
            for line in open(f):
                if '"pair"' in line:
                    r = json.loads(line)
                    pairs.setdefault((f, r["pair"]), []).append(r["score"])
    vals = [sum(v) / len(v) for v in pairs.values() if len(v) == 2]
    n = len(vals)
    m = sum(vals) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / max(1, n - 1))
    se = sd / math.sqrt(n)
    print(json.dumps(dict(pairs=n, score=round(m, 4), se=round(se, 4), z=round((m - 0.5) / se, 2) if se > 0 else None)))


if __name__ == "__main__":
    if sys.argv[1] == "queue":
        queue(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]), int(sys.argv[6]), *(int(x) for x in sys.argv[7:8]))
    else:
        score(sys.argv[2:])
