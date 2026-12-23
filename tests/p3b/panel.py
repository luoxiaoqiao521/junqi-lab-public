"""Panel evaluator for a long-running PPO run: scores each new numbered snapshot against a fixed panel.

Usage: panel.py <run_dir> [--every N] [--workers W] [--once]
Watches <run_dir>/snap/it######-ema.pt, evaluates every N-th iteration snapshot on CPU against fixed opponents with
fixed seeds (common random numbers across snapshots, so the curve compares like with like), and appends one row
per (snapshot, opponent) to <run_dir>/curve.jsonl. Stops when <run_dir>/stop-panel exists. A curve point is
not a promotion: promotion needs the locked 450-pair confirmation vs the champion on fresh seeds.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from safe_file import write_json  # noqa: E402

ROOT = Path("D:/junqi-lab")
PY = str(ROOT / "build/venv-train/Scripts/python.exe")
HV13 = "D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt"
HV14 = "model:D:/junqi-lab/data/derived/hv14/policy-djw1-seg3-ema.pt"  # current champion
# opponent name -> (eval_vs opponent spec, pairs, first seed); seeds 71000-71999 are reserved for this panel
PANEL = {"HV14": (HV14, 64, 71300), "HV13": (HV13, 32, 71000), "strong": ("strong", 16, 71200)}  # HV13 = DJ gen18118, the external anchor
NO_WINDOW = 0x08000000
# DeepJunqi rules (passes on): DJ-format checkpoints scored by tests/p3b/eval_dj.py on the GPU (venv-rocm)
PY_DJ = str(ROOT / "build/venv-rocm/Scripts/python.exe")
DJ_ENV = {"PYTHONPATH": "D:/junqi-dj/src;D:/junqi-dj/build;D:/junqi-lab/tests/p3b", "TORCH_BLAS_PREFER_HIPBLASLT": "0"}
PANEL_DJ = {"HV16": ("D:/junqi-lab/data/derived/hv16/dj-soup-cool.pt", 128, 71300),  # champion since 2026-12-20 22:10Z
            "HV13": ("D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt", 64, 71000)}
# 'strong' (CPU heuristic, 0.89-0.97) dropped 2026-12-20: saturated and about 4 min of CPU per snapshot


LAYOUTS = []  # --layouts FILE: deal human layouts in every panel game (eval_dj --layouts)


def evaluate(model, spec, pairs, seed0, workers, log_dir, dj=False):
    """Split the pairs over CPU workers; return pooled score, standard error, games and draws."""
    per = -(-pairs // workers)
    procs = []
    for w in range(workers):
        lo = seed0 + w * per
        n = min(per, seed0 + pairs - lo)
        if n <= 0:
            break
        log = open(log_dir / f"w{w}.log", "w")
        env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", **(DJ_ENV if dj else {}))
        # DJ mode: one process, all pairs in one judge batch (batched forwards), so the panel takes the GPU for
        # minutes per snapshot instead of starving training with batch-1 games
        cmd = ([PY_DJ, "-X", "utf8", str(ROOT / "tests/p3b/eval_dj.py"), model, str(n), str(lo), spec, "--batch"] + LAYOUTS if dj else
               [PY, "-X", "utf8", str(ROOT / "tests/p3b/eval_vs.py"), model, str(n), str(lo), spec])
        procs.append((subprocess.Popen(cmd,
                                       stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env,
                                       creationflags=NO_WINDOW), log, log_dir / f"w{w}.log"))
    scores, draws = [], 0
    for p, log, path in procs:
        p.wait()
        log.close()
        for line in open(path, encoding="utf-8", errors="replace"):
            if line.startswith('{"pair"'):
                r = json.loads(line)
                scores.append(r["score"])
                draws += r["score"] == 0.5
    if not scores:
        return None
    # paired games share a deal, so the standard error is taken over pairs
    pair_means = [(scores[i] + scores[i + 1]) / 2 for i in range(0, len(scores) - 1, 2)]
    m = sum(pair_means) / len(pair_means)
    var = sum((x - m) ** 2 for x in pair_means) / max(1, len(pair_means) - 1)
    return dict(score=round(m, 4), se=round((var / len(pair_means)) ** 0.5, 4), games=len(scores), draws=draws)


def session_check(run):
    """Session length (set from the desktop panel in <run>/session.json): when the end time or game count is reached,
    stop training after its current update and log the session once the final snapshot is scored."""
    path = run / "session.json"
    if not path.exists():
        return
    sess = json.loads(path.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in open(run / "metrics.jsonl", encoding="utf-8")] if (run / "metrics.jsonl").exists() else []
    games = sum(r["games"] for r in rows if r.get("stage") == "ppo")
    over = time.time() >= sess.get("end_time", 1e18) or games >= sess.get("end_games", 10 ** 18)
    if over and not sess.get("stop_sent"):
        (run / "stop").touch()
        sess.update(stop_sent=True, games_at_stop=games)
        write_json(path, sess, None)
    if sess.get("stop_sent") and not sess.get("logged"):
        snaps = sorted(run.glob("checkpoint_*.pt"))
        curve = [json.loads(line) for line in open(run / "curve.jsonl", encoding="utf-8")] if (run / "curve.jsonl").exists() else []
        last = snaps[-1].name if snaps else None
        scored = {r["opponent"]: r.get("score") for r in curve if r.get("snapshot") == last and "opponent" in r}
        tried = {r["opponent"] for r in curve if r.get("snapshot") == last and "opponent" in r}
        champ = next(iter(PANEL_DJ))  # the panel's champion opponent (first key)
        if last and champ in tried:  # wait until the final snapshot has been scored (an eval error is logged as None)
            first = next((r.get("score") for r in curve if r.get("opponent") == champ and r.get("snapshot") == sess.get("start_snapshot")), None)
            delta = None if first is None or scored.get(champ) is None else round(scored[champ] - first, 4)
            verdict = "KEEP" if delta is not None and delta > 0.02 else ("REVERT" if delta is not None and delta < -0.04 else "HOLD")
            with open(ROOT / "ops/sessions.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(run=run.name, focus=sess.get("focus", "consolidate"), start=sess.get("start"),
                                        end=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), games=sess.get("games_at_stop"),
                                        start_snapshot=sess.get("start_snapshot"), end_snapshot=last, panel=scored,
                                        delta_vs_champion=delta, champion=champ, verdict=verdict), ensure_ascii=False) + "\n")
            sess["logged"] = True
            write_json(path, sess, None)


def stop_reason(run, plan_id):
    """Machine-checked stop line of a service plan: panel score below a floor on consecutive snapshots, or training
    metrics out of range (mean of the last 5 DJ updates). Returns a reason string or None."""
    rule = json.loads((ROOT / "ops/plans" / f"{plan_id}.json").read_text(encoding="utf-8")).get("stop_rule") or {}
    curve = [json.loads(line) for line in open(run / "curve.jsonl", encoding="utf-8")] if (run / "curve.jsonl").exists() else []
    if rule.get("opponent"):
        pts = [r["score"] for r in curve if r.get("opponent") == rule["opponent"] and "score" in r]
        k = rule.get("consecutive", 2)
        if len(pts) >= k and all(x < rule["below"] for x in pts[-k:]):
            return f"vs {rule['opponent']} below {rule['below']} on {k} consecutive snapshots: {pts[-k:]}"
    rows = [json.loads(line) for line in open(run / "metrics.jsonl", encoding="utf-8")] if (run / "metrics.jsonl").exists() else []
    rows = [r for r in rows if r.get("stage") == "ppo"][-5:]
    if len(rows) == 5:
        ent = sum(r["entropy"] for r in rows) / 5
        draws = sum(r["draws"] / max(1, r["games"]) for r in rows) / 5
        if "entropy_above" in rule and ent > rule["entropy_above"]:
            return f"entropy {ent:.3f} above {rule['entropy_above']}"
        if "entropy_below" in rule and ent < rule["entropy_below"]:
            return f"entropy {ent:.3f} below {rule['entropy_below']}"
        if "draw_rate_above" in rule and draws > rule["draw_rate_above"]:
            return f"training draw rate {draws:.3f} above {rule['draw_rate_above']}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--every", type=int, default=1, help="evaluate snapshots whose iteration is a multiple of this")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--plan", help="plan id whose stop_rule this evaluator enforces (creates <run>/stop when it triggers)")
    ap.add_argument("--dj", action="store_true", help="snapshots are DJ move_train checkpoint_*.pt; convert each before scoring")
    ap.add_argument("--layouts", default="", help="human layout JSON passed to eval_dj (held-out human layouts)")
    a = ap.parse_args()
    if a.layouts:
        LAYOUTS.extend(["--layouts", a.layouts])
    run = Path(a.run)
    curve = run / "curve.jsonl"
    done = set()
    if curve.exists():
        done = {json.loads(line)["snapshot"] for line in open(curve, encoding="utf-8")}
    while not (run / "stop-panel").exists():
        session_check(run)
        if a.dj:
            snaps = sorted(run.glob("checkpoint_*.pt"))
        else:
            snaps = sorted((run / "snap").glob("it*-ema.pt")) if (run / "snap").exists() else []
        todo = [s for s in snaps if s.name not in done and int(re.findall(r"\d+", s.name)[0]) % a.every == 0]
        if not todo:
            # training ended (supervisor wrote <run>.done) and every snapshot is scored: log the session and exit
            # instead of polling forever
            if a.once or (run.parent / f"{run.name}.done").exists():
                session_check(run)
                break
            time.sleep(120)
            continue
        snap = todo[-1]  # newest first: the curve keeps pace with training instead of lagging behind a backlog
        iteration = int(re.findall(r"\d+", snap.name)[0])
        model = snap  # DJ mode scores the DJ checkpoint directly under DJ rules
        log_dir = run / "panel-logs" / snap.stem
        log_dir.mkdir(parents=True, exist_ok=True)
        for name, (spec, pairs, seed0) in (PANEL_DJ if a.dj else PANEL).items():
            t0 = time.time()
            res = evaluate(str(model), spec, pairs, seed0, (1 if a.dj else a.workers), log_dir, dj=a.dj)
            row = dict(snapshot=snap.name, iteration=iteration, opponent=name, pairs=pairs, seed0=seed0,
                       minutes=round((time.time() - t0) / 60, 1), time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            row.update(res or dict(error="no games"))
            with open(curve, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)
        done.add(snap.name)
        reason = stop_reason(run, a.plan) if a.plan else None
        if reason:  # the plan's stop line, enforced: stop training and this evaluator, and say why
            (run / "stop").touch()
            (run / "stop-line").touch()  # tells tools/djservice.py this is not a rest or a pause: do not resume
            (run / "stop-panel").touch()
            with open(curve, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(snapshot=snap.name, iteration=iteration, stop_triggered=reason, plan=a.plan)) + "\n")
            print("STOP LINE: " + reason, flush=True)


if __name__ == "__main__":
    sys.exit(main())
