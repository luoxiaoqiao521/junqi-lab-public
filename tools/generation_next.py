"""One-off chain after generation 2: wait, judge its openings branch on test layouts it never saw, undo a tainted adoption,
then start generation 3 (longreturn, attack). usage: JUNQI_PLAN=gen-loop python tools/generation_next.py"""
import json
import subprocess
import sys
import time

import generation as g


def busy():
    st = g.load()
    return st["generation"] < 3 and not st.get("error") and not str(st.get("step")).startswith("stopped")


while busy():
    time.sleep(10)
time.sleep(15)  # the finished process writes its last state
st = g.load()
if st.get("error") or st["generation"] != 3:
    sys.exit(f"generation 2 did not finish cleanly: {st.get('step')} {st.get('error')}")
last = st["history"][-1]
if "clean_check" not in last:
    g.EVAL_POOL = "human-eval-clean.json"  # 686 layouts that are not in the first openings library
    old, new = last["base_before"], last.get("train-openings")
    if new:
        last["clean_check"] = g.gain(new, old, 450, 141000, "clean-g2-openings", "clean-g2-base")
        ok, why = g.decide(last["clean_check"])
        last["clean_verdict"] = why
        if last["adopted"]["adopt"] and last["adopted"]["branch"] == "openings" and not ok:
            st["base"], st["base_name"] = old, "djh1"
            last["reverted"] = "openings passed only on test layouts it had seen: " + why
        g.save(st)
    g.EVAL_POOL = "human-eval.json"
st["control"] = str(g.OUT / "g1-selfplay/checkpoint_0013.pt") if st["base"] == g.START else None
st["pool"] = st["pool"][:4]
g.save(st)
print(json.dumps(last)[:1500], flush=True)
sys.exit(subprocess.run([sys.executable, "-X", "utf8", str(g.ROOT / "tools/generation.py"), "run", "--generations", "1",
                         "--branches", "longreturn", "attack"], creationflags=g.s16.NO_WINDOW).returncode)
