"""One cycle under a monotonic deadline, including time spent requeueing between bounded CPU blocks."""
import itertools
import json
import os
import subprocess
import sys
import time
from build import build
from cycle_data import P, CANDIDATES, INDEX, QUICK, EPOCH, RESULTS, batch, batch_size, progress, quick
from cycle_report import fit, judge_sample, report, FIT
from records import C, OUT, HOME, rows

WINDOW = list(itertools.accumulate(P["seconds"]))
CONTINUE = 3


def plan():
    latest = progress()
    def needs(name, stage):
        prior = latest.get((name,stage), {})
        cap = P["cap"] if stage=="S" and name!="double" else C[stage]["cap"]
        return 0 if prior.get("decision") else cap-prior.get("pairs",0)

    def rounds(name, stage):
        return latest.get((name,stage), {}).get("pairs",0)//P["batch"]

    accepted = [n for n in CANDIDATES if latest.get((n,"S"),{}).get("decision")==1]
    for n in accepted:
        if (n,"C") not in latest:
            return n, "C", P["batch"]
    available = [n for n in CANDIDATES if needs(n,"S")]
    if available:
        n = min(available, key=lambda name: rounds(name,"S"))
        return n, "S", min(P["batch"], needs(n,"S"))
    spare = [(n,"C") for n in accepted if needs(n,"C")]
    if needs("double","S"):
        spare.append(("double","S"))
    if spare:
        n, stage = min(spare, key=lambda e: rounds(*e))
        return n, stage, min(P["batch"], needs(n,stage))
    return None


def begin():
    start = time.monotonic()
    OUT.mkdir(exist_ok=True, parents=True)
    with EPOCH.open("x", encoding="utf8") as f:
        f.write(json.dumps(dict(start=start, utc=time.time(), durations=P["seconds"]))+"\n")
    os.environ["FG_START"] = str(start)
    os.environ["FG_DEADLINE"] = str(start+WINDOW[0]-2)
    build()
    quick()
    print("build + controls", round(time.monotonic()-start,1), "s", flush=True)
    deadline = min(start+WINDOW[1], time.monotonic()+P["seconds"][1])-3
    for name in ("aa","known"):
        if not batch(name,"S",P[name+"_pairs"],deadline):
            break
    print("sentinel end", round(time.monotonic()-start,1), "s", flush=True)
    return start


def screening(start, block):
    end = start+WINDOW[2]-5
    if ("anchor","S") not in progress() and time.monotonic()<end:
        batch("anchor","S",P["anchor_pairs"],min(block-6,end))
    # The fixed control can finish early. Keep the screen itself within 44 minutes.
    anchor = progress().get(("anchor","S"))
    if anchor:
        end = min(end, start+anchor["elapsed"]+P["seconds"][2]-5)
    while time.monotonic() < end-5:
        spec = plan()
        if not spec:
            return 0
        if block-time.monotonic()<155 and block<end:
            return CONTINUE
        if not batch(*spec, min(block-6,end)):
            return CONTINUE if block<end else 0
    return 0


def locked():
    block = float(os.environ["FG_DEADLINE"])
    os.environ["FG_BLOCK"] = str(block)
    if not EPOCH.exists():
        try:
            start = begin()
        except subprocess.TimeoutExpired:
            print("build/check timeout", flush=True)
            return 0
    else:
        start = next(rows(EPOCH))["start"]
        os.environ["FG_START"] = str(start)
    if not QUICK.exists():
        return 0
    if screening(start, block):
        return CONTINUE
    now = time.monotonic()
    deadline = min(block-6, start+WINDOW[3]-5, now+P["seconds"][3]-4)
    if now >= deadline:
        return 0
    os.environ["FG_DEADLINE"] = str(deadline)
    try:
        if not FIT.exists():
            fit()
        if block-time.monotonic()<120 and block<start+WINDOW[3]-10:
            return CONTINUE
        if time.monotonic() < deadline-5:
            judge_sample()
            from packet import measure_losses
            measure_losses(deadline)
    except subprocess.TimeoutExpired:
        print("calibration timeout", flush=True)
    return 0


def reacquire(start):
    end = start+WINDOW[3]
    if time.monotonic()>end-15 or (HOME/"PAUSE").exists():
        return 0
    command = [sys.executable, "tools/cpu_lock.py", "--", sys.executable, "tests/forge/block.py",
               "--locked", sys.executable, "tests/forge/cycle.py"]
    proc = subprocess.Popen(command, env={**os.environ, "FG_END":str(end)})
    try:
        return proc.wait(timeout=max(1, end+10-time.monotonic()))
    except subprocess.TimeoutExpired:
        # An acquired block has its own earlier kill deadline. A queued lock holder never started a batch.
        proc.terminate()
        proc.wait()
        return 0


def launch():
    if EPOCH.exists() or RESULTS.exists() or INDEX.exists():
        raise ValueError("cycle already started, refuse to reset the wall clock")
    if not batch_size(P["pair_ms"]/1000, P["expected_pairs_centi"]/100) or WINDOW[-1]>3600:
        raise ValueError("cycle too small or over one hour")
    code = subprocess.call([sys.executable, "tests/forge/block.py", sys.executable, "tests/forge/cycle.py"])
    if not EPOCH.exists():
        return code
    start = next(rows(EPOCH))["start"]
    while code==CONTINUE:
        code = reacquire(start)
    report(start)
    from packet import finalize
    finalize()
    if time.monotonic()-start >= WINDOW[-1]:
        raise TimeoutError("cycle exceeded wall clock")
    return code


if __name__ == "__main__":
    if "FG_DEADLINE" not in os.environ:
        raise SystemExit("run forge.py cycle")
    sys.exit(locked())
