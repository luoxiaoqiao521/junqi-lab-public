"""16-hour session s16 (plan ops/plans/s16.json): fork A/B from djt4, pick and confirm the winner, continue it, then B1.

usage: python tools/s16.py            (resumable: every finished step is recorded in build/s16/state.json and skipped)
Steps (all on the one GPU, one at a time, keep-awake held throughout):
  fork      stop djt4 after its current update; fork point = its newest checkpoint_*.pt
  arm_<X>   for each arm in ARMS: warm start from the fork point with the arm's overrides, UPDATES updates, panel running
  decide    winner by eval_dj --batch on fresh seeds: each arm vs HV15 (200 pairs, same deals) and B vs A (200 pairs)
  confirm   winner's last checkpoint vs HV15, 450 pairs (3 x 150); promotion is done by the trunk (iso + promote.py)
  main      continue the winner until MAIN_END (resume from its latest.pt), panel running
  final     newest main checkpoint vs HV15, 200 pairs; 450-pair confirmation if >= 0.53
  belief    B1 (tools/belief_b1.py --now) if time remains before END
Results: build/s16/state.json and build/s16/s16.done. Stop early: create build/s16/stop (checked between steps;
it also stops the running arm via its stop file).
"""
import calendar
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from safe_file import write_json

ROOT = Path("D:/junqi-lab")
BASE = ROOT / "build/djtrain"
OUT = ROOT / "build/s16"
STATE = OUT / "state.json"
PY_SYS = sys.executable
PY_DJ = str(ROOT / "build/venv-rocm/Scripts/python.exe")
PY_PANEL = str(ROOT / "build/venv-train/Scripts/python.exe")
ENV = {"PYTHONPATH": "D:/junqi-dj/src;D:/junqi-dj/build;D:/junqi-lab/tests/p3b", "TORCH_BLAS_PREFER_HIPBLASLT": "0",
       "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}
NO_WINDOW = 0x08000000
HV15 = "D:/junqi-lab/data/derived/hv15/dj-checkpoint_0044.pt"
COMMON = ["--envs", "1536", "--minibatch", "512", "--epochs", "1", "--damping", "0.005", "--damping-end", "0.005",
          "--target-kl", "0.1", "--entropy", "0.004", "--greedy-fraction", "0", "--quiet-draw-penalty", "0.5",
          "--quiet-draw-penalty-basis", "opponent-pieces", "--max-plies", "800", "--length-penalty-start", "500",
          "--length-penalty", "0.4", "--terminal-material", "1.0", "--headquarters-material", "0.0",
          "--opening-plies", "20", "--opening-weight", "4.0", "--allow-pass", "--precision", "bf16"]
ARMS = {"A": ["--lr", "1.25e-6", "--lr-end", "1.25e-6"],   # control: djt4 as it runs
        "B": ["--lr", "3e-6", "--lr-end", "3e-6", "--grad-accum", "4"]}  # DJ step shape (2,048 per step) + lr 3e-6
UPDATES = 30
SEED_SCREEN, SEED_DIRECT, SEED_CONFIRM, SEED_FINAL, SEED_FINAL_CONFIRM = 74000, 74200, 74400, 74850, 75050
START = time.time()
MAIN_END = START + 3600 * 15.4     # arms + decide take about 7.5 h; main continues to 15.4 h, then final evals
END = START + 3600 * 16.0


def log(state, **kw):
    state.update(kw, updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    write_json(STATE, state)


def stopped():
    return (OUT / "stop").exists()


def alive(needle1, needle2):
    ps = (f"Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object {{ $_.CommandLine -match '{needle1}' "
          f"-and $_.CommandLine -match '{needle2}' }} | Measure-Object | Select-Object -ExpandProperty Count")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=NO_WINDOW)
    try:
        return int(r.stdout.strip() or 0) > 0
    except ValueError:
        return True


def spawn(cmd, logfile, env=None):
    f = open(logfile, "a", encoding="utf-8")
    return subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=str(ROOT), env=dict(os.environ, **(env or {})),
                            creationflags=NO_WINDOW)


def train(run_id, session, panel_extra=()):
    """Run djservice + panel for one run directory until both end; returns the .done reason."""
    run = BASE / run_id
    run.mkdir(parents=True, exist_ok=True)
    done = BASE / f"{run_id}.done"
    if alive("djservice", run_id):  # orchestrator restarted mid-run: attach to the running service, do not duplicate it
        class Attached:
            def __init__(self, a, b):
                self.a, self.b = a, b

            def poll(self):
                return None if alive(self.a, self.b) else 0
        svc, pan = Attached("djservice", run_id), Attached("panel\\.py", run_id)
    else:
        (run / "stop").unlink(missing_ok=True)
        (run / "stop-panel").unlink(missing_ok=True)
        write_json(run / "session.json", session)
        done.unlink(missing_ok=True)
        svc = spawn([PY_SYS, "-X", "utf8", str(ROOT / "tools/djservice.py"), run_id], OUT / f"{run_id}-svc.log")
        pan = spawn([PY_PANEL, "-X", "utf8", str(ROOT / "tests/p3b/panel.py"), str(run), "--dj", "--plan", "s16"] + list(panel_extra),
                    OUT / f"{run_id}-panel.log")
    while svc.poll() is None or pan.poll() is None:
        time.sleep(60)
        if stopped():
            (run / "stop").touch()
        if svc.poll() is not None and pan.poll() is None and done.exists() and time.time() - done.stat().st_mtime > 1800:
            (run / "stop-panel").touch()  # panel stuck for 30 min after training ended
    return done.read_text(encoding="utf-8").strip() if done.exists() else "no done file"


def evaluate(model, opp, pairs, seed0, tag):
    path = OUT / f"eval-{tag}.log"
    p = spawn([PY_DJ, "-X", "utf8", str(ROOT / "tests/p3b/eval_dj.py"), str(model), str(pairs), str(seed0), str(opp),
               "--batch"], path, ENV)
    p.wait()
    games = [json.loads(l)["score"] for l in open(path, encoding="utf-8", errors="replace") if l.startswith('{"pair"')]
    games = games[-2 * pairs:]
    if len(games) != 2 * pairs:
        raise RuntimeError(f"{tag}: {len(games)} of {2 * pairs} games, see {path}")
    pm = [(games[i] + games[i + 1]) / 2 for i in range(0, len(games), 2)]
    m = sum(pm) / len(pm)
    se = (sum((x - m) ** 2 for x in pm) / (len(pm) - 1) / len(pm)) ** 0.5
    return dict(score=round(m, 4), se=round(se, 4), pairs=pairs, seed0=seed0), pm


def confirm(model, seed0, tag):
    allpm, chunks = [], []
    for k in range(3):
        r, pm = evaluate(model, HV15, 150, seed0 + 150 * k, f"{tag}-{k}")
        allpm += pm
        chunks.append(r)
    m = sum(allpm) / len(allpm)
    se = (sum((x - m) ** 2 for x in allpm) / (len(allpm) - 1) / len(allpm)) ** 0.5
    return dict(model=str(model), score=round(m, 4), se=round(se, 4), pairs=len(allpm), chunks=chunks,
                logs=f"build/s16/eval-{tag}-*.log")


def newest(run_id):
    snaps = sorted((BASE / run_id).glob("checkpoint_*.pt"))
    return snaps[-1] if snaps else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"plan": "s16"}
    state.setdefault("started", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    state.setdefault("done_steps", [])
    log(state, step="start")
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)

    if "fork" not in state["done_steps"]:
        log(state, step="fork: stopping djt4")
        (BASE / "djt4" / "stop").touch()
        while not (BASE / "djt4.done").exists() or alive("djservice", "djt4"):
            time.sleep(30)
        t0 = time.time()
        while alive("panel\\.py", "djt4") and time.time() - t0 < 1200:
            time.sleep(30)
        (BASE / "djt4" / "stop-panel").touch()
        state["fork_point"] = str(newest("djt4"))
        state["done_steps"].append("fork")
        log(state)

    for arm, over in ARMS.items():
        key = f"arm_{arm}"
        if key in state["done_steps"] or stopped():
            continue
        run_id = f"s16-{arm}"
        run = BASE / run_id
        run.mkdir(parents=True, exist_ok=True)
        (run / "fresh.json").write_text(json.dumps(["--warm-start", state["fork_point"]] + COMMON + over), encoding="utf-8")
        log(state, step=f"{key}: training {UPDATES} updates")
        reason = train(run_id, dict(focus=f"s16 arm {arm}", start=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    start_snapshot=None, end_games=UPDATES * 1536, end_time=END,
                                    rest_every_hours=2.0, rest_minutes=10.0))
        state[key] = dict(reason=reason, last=str(newest(run_id)), overrides=over)
        state["done_steps"].append(key)
        log(state)

    ra = None
    if "decide" not in state["done_steps"] and not stopped():
        log(state, step="decide")
        if state["arm_B"]["last"] in (None, "None") or state["arm_A"]["last"] in (None, "None"):
            ok = "A" if state["arm_A"]["last"] not in (None, "None") else "B"
            state["decide"] = dict(winner=ok, rule="one arm produced no checkpoint", A=state["arm_A"], B=state["arm_B"])
            state["done_steps"].append("decide")
            log(state)
            ra = None
        else:
            ra = True
    if ra is True:
        a, b = Path(state["arm_A"]["last"]), Path(state["arm_B"]["last"])
        ra, _ = evaluate(a, HV15, 200, SEED_SCREEN, "A-vs-HV15")
        rb, _ = evaluate(b, HV15, 200, SEED_SCREEN, "B-vs-HV15")
        rd, _ = evaluate(b, a, 200, SEED_DIRECT, "B-vs-A")
        # B replaces the control only with evidence: direct score above 0.5 by one se and not worse vs HV15
        winner = "B" if rd["score"] > 0.5 + rd["se"] and rb["score"] >= ra["score"] - 0.01 else "A"
        state["decide"] = dict(A_vs_HV15=ra, B_vs_HV15=rb, B_vs_A=rd, winner=winner,
                               rule="B if B-vs-A > 0.5 + se and B-vs-HV15 >= A-vs-HV15 - 0.01, else A")
        state["done_steps"].append("decide")
        log(state)

    if "confirm" not in state["done_steps"] and not stopped():
        w = state["decide"]["winner"]
        log(state, step=f"confirm arm {w}")
        state["confirm"] = confirm(Path(state[f"arm_{w}"]["last"]), SEED_CONFIRM, f"confirm-{w}")
        state["done_steps"].append("confirm")
        log(state)

    if "main" not in state["done_steps"] and not stopped():
        w = state["decide"]["winner"]
        run_id = f"s16-{w}"
        log(state, step=f"main: continue arm {w} until {time.strftime('%H:%MZ', time.gmtime(MAIN_END))}")
        reason = train(run_id, dict(focus="s16 main", start=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    start_snapshot=Path(state[f"arm_{w}"]["last"]).name, end_time=MAIN_END,
                                    rest_every_hours=2.0, rest_minutes=10.0))
        state["main"] = dict(run=run_id, reason=reason, last=str(newest(run_id)))
        state["done_steps"].append("main")
        log(state)

    if "final" not in state["done_steps"] and not stopped() and state.get("main", {}).get("last"):
        log(state, step="final")
        run = BASE / state["main"]["run"]
        curve = [json.loads(l) for l in open(run / "curve.jsonl", encoding="utf-8")] if (run / "curve.jsonl").exists() else []
        start_it = int(Path(state[f"arm_{state['decide']['winner']}"]["last"]).stem.split("_")[1])
        pts = {r["snapshot"]: r["score"] for r in curve if r.get("opponent") == "HV15" and "score" in r
               and int(r["snapshot"].split("_")[1][:4]) > start_it}
        cands = list(dict.fromkeys([max(pts, key=pts.get)] if pts else []) | {Path(state["main"]["last"]).name: None}.keys())
        screens = {}
        for c in cands:
            screens[c], _ = evaluate(run / c, HV15, 200, SEED_FINAL, f"final-{Path(c).stem}")
        best = max(screens, key=lambda c: screens[c]["score"])
        state["final"] = dict(screens=screens, best=best)
        if screens[best]["score"] >= 0.53:
            state["final"]["confirm"] = confirm(run / best, SEED_FINAL_CONFIRM, "final-confirm")
        state["done_steps"].append("final")
        log(state)

    if False and "belief" not in state["done_steps"]:  # B1 deferred (trunk 2026-12-20): GPU stays on the policy line
        hours = round(min(6.0, (END - time.time()) / 3600 - 1.5), 1)
        log(state, step=f"belief B1 for {hours} h")
        src = (ROOT / "tools/belief_b1.py").read_text(encoding="utf-8")
        env = dict(os.environ, B1_HOURS=str(hours))
        p = subprocess.Popen([PY_SYS, "-X", "utf8", str(ROOT / "tools/belief_b1.py"), "--now"], cwd=str(ROOT), env=env,
                             creationflags=NO_WINDOW)
        p.wait()
        st = json.loads((ROOT / "build/belief/b1-state.json").read_text(encoding="utf-8"))
        state["belief"] = {k: st.get(k) for k in ("step", "train_end", "rows", "ig_b1", "ig_v4_bomb_info", "error")}
        state["done_steps"].append("belief")
        log(state)
    log(state, step="done" if not stopped() else "stopped by build/s16/stop")
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        log(st, step="error", error=repr(e))
        raise
    finally:
        (OUT / "s16.done").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
