"""B1 (plan ops/plans/b1-belief.json): retrain DeepJunqi's belief model on HV15 self-play, then measure it.

usage: python tools/belief_b1.py [--now]
1. Wait until build/djtrain/djt4.done exists and the djt4 panel has exited (unless --now), so the GPU is free.
2. Hold a keep-awake power request, then run junqi.belief_train on the GPU for TRAIN_HOURS: games by HV15
   (DJ format), warm start from belief v4, DJ rules with passes, continuous rounds; best weights by validation NLL.
3. Gate measurement: tests/p3b/bomb_info.py with the new belief on HV14 self-play seeds 79200-79249 (fresh;
   v4 was measured on 79000-79199 by the closed bomb-info run), 64 worlds; gate = IG over the rule prior > 0.
Results: build/belief/b1-state.json after each step; build/belief/b1.done at the end. Never trains the policy.
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("D:/junqi-lab")
OUT = ROOT / "build/belief"
STATE = OUT / "b1-state.json"
PY = str(ROOT / "build/venv-rocm/Scripts/python.exe")
ENV = {"PYTHONPATH": "D:/junqi-dj/src;D:/junqi-dj/build;D:/junqi-lab/tests/p3b", "TORCH_BLAS_PREFER_HIPBLASLT": "0",
       "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
NO_WINDOW = 0x08000000
HV15 = "D:/junqi-lab/data/derived/hv15/dj-checkpoint_0044.pt"
HV14 = "D:/junqi-lab/build/djtrain/hv14-dj-pass.pt"
V4 = "D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-belief-v4-best.pt"
TRAIN_HOURS = float(os.environ.get("B1_HOURS", "6.0"))  # s16b passes the hours left
GATE_GAMES, GATE_SEED = 50, 79200


def log(state, **kw):
    state.update(kw, updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")


def panel_alive():
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match "
          "'panel\\.py' -and $_.CommandLine -match 'djt4' } | Measure-Object | Select-Object -ExpandProperty Count")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, creationflags=NO_WINDOW)
    try:
        return int(r.stdout.strip() or 0) > 0
    except ValueError:
        return True


def run(cmd, logname, hours=None):
    with open(OUT / logname, "a", encoding="utf-8") as f:
        p = subprocess.Popen([PY, "-X", "utf8"] + cmd, stdout=f, stderr=subprocess.STDOUT, cwd=str(ROOT),
                             env=dict(os.environ, **ENV), creationflags=NO_WINDOW)
        end = time.time() + 3600 * hours if hours else None
        while p.poll() is None:
            time.sleep(30)
            if end and time.time() > end:
                p.terminate()  # continuous rounds: the time budget ends training; best weights are already saved
                p.wait()
                return "time budget"
    return f"exit {p.returncode}"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    state = dict(plan="b1-belief", started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), step="waiting")
    log(state)
    done = ROOT / "build/djtrain/djt4.done"
    while "--now" not in sys.argv and not (done.exists() and not panel_alive()):
        time.sleep(300)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # keep awake (ops/approved.json RUN-awake-rests)
    log(state, step="training", train_hours=TRAIN_HOURS)
    how = run(["-m", "junqi.belief_train", "--checkpoint", HV15, "--initial", V4, "--output", str(OUT / "b1.pt"),
               "--best-output", str(OUT / "b1-best.pt"), "--allow-pass", "--rounds", "0", "--games", "64",
               "--validation-games", "16", "--device", "cuda"], "b1-train.log", TRAIN_HOURS)
    best = OUT / "b1-best.pt" if (OUT / "b1-best.pt").exists() else OUT / "b1.pt"
    log(state, step="gate", train_end=how, belief=str(best))
    if not best.exists():
        log(state, step="error", error="no belief weights written; see b1-train.log")
        return
    how = run([str(ROOT / "tests/p3b/bomb_info.py"), HV14, str(GATE_GAMES), str(GATE_SEED), "--worlds", "64",
               "--belief", str(best), "--out", str(OUT / "bombinfo-b1.jsonl")], "b1-gate.log")
    rows = [json.loads(l) for l in open(OUT / "bombinfo-b1.jsonl", encoding="utf-8")] if (OUT / "bombinfo-b1.jsonl").exists() else []
    rows = [r for r in rows if "ce_q" in r]
    v4 = [json.loads(l) for f in ("a", "b") for l in open(ROOT / f"build/gap/bombinfo-{f}.jsonl", encoding="utf-8")]
    v4 = [r for r in v4 if "ce_q" in r]
    ig = lambda rs: round(sum(r["ce_q"] - r["ce_p"] for r in rs) / len(rs), 4) if rs else None
    log(state, step="done", gate_end=how, rows=len(rows), ig_b1=ig(rows), ig_v4_bomb_info=ig(v4),
        gate="pass if ig_b1 > 0 (beats the rule prior); trunk reads the CI with bomb_info.py --report-only")
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        log(st, step="error", error=repr(e))
        raise
    finally:
        (OUT / "b1.done").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
