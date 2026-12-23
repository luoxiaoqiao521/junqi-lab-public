"""s16, last part (plan ops/plans/djh1.json): train on the user's human layouts from HV16, panel on held-out human layouts.

usage: python tools/s16e.py   (resumable via build/s16/state-e.json)
Why: rr2 (2026-12-21) on held-out human layouts: HV16 vs gen18118 0.485 +- 0.023, against 0.628 on random layouts.
The random-layout fine-tune does not transfer to human layouts. This run deals human-train layouts (9,895; 20% of games
keep DJ random layouts) via move_train --setup-policy, everything else as djt4. Panel: HV16 128 pairs and gen18118 64
pairs on held-out human layouts. At the end: last snapshot vs HV16 and vs gen18118, 200 pairs each on held-out
human layouts (seeds 82200+), so the result is comparable with rr2.
"""
import calendar
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s16  # noqa: E402
from safe_file import write_json  # noqa: E402

ROOT, BASE, OUT = s16.ROOT, s16.BASE, s16.OUT
STATE = OUT / "state-e.json"
HV16 = "D:/junqi-lab/data/derived/hv16/dj-soup-cool.pt"
GEN18118 = "D:/junqi-lab/build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt"
TRAIN_LAYOUTS = str(ROOT / "data/derived/layouts-dj/human-train.json")
EVAL_LAYOUTS = str(ROOT / "data/derived/layouts-dj/human-eval.json")
END = calendar.timegm(time.strptime("2026-12-21T04:05:00", "%Y-%m-%dT%H:%M:%S"))
ARGS = ["--lr", "1.25e-6", "--lr-end", "1.25e-6", "--setup-policy", TRAIN_LAYOUTS, "--random-setup-fraction", "0.2"]
SEED_END = 82200


def log(state, **kw):
    state.update(kw, updated=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    write_json(STATE, state)


def evaluate(model, opp, pairs, seed0, tag):
    path = OUT / f"eval-{tag}.log"
    s16.spawn([s16.PY_DJ, "-X", "utf8", str(ROOT / "tests/p3b/eval_dj.py"), str(model), str(pairs), str(seed0), opp,
               "--batch", "--layouts", EVAL_LAYOUTS], path, s16.ENV).wait()
    g = [json.loads(l)["score"] for l in open(path, encoding="utf-8", errors="replace") if l.startswith('{"pair"')][-2 * pairs:]
    pm = [(g[i] + g[i + 1]) / 2 for i in range(0, len(g), 2)]
    m = sum(pm) / len(pm)
    se = (sum((x - m) ** 2 for x in pm) / (len(pm) - 1) / len(pm)) ** 0.5
    return dict(score=round(m, 4), se=round(se, 4), pairs=len(pm), seed0=seed0, layouts="human-eval")


def main():
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"plan": "djh1", "done_steps": []}
    log(state, step="start")
    s16.ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    if "train" not in state["done_steps"] and not s16.stopped():
        run = BASE / "djh1"
        run.mkdir(parents=True, exist_ok=True)
        (run / "fresh.json").write_text(json.dumps(["--warm-start", HV16] + s16.COMMON + ARGS), encoding="utf-8")
        log(state, step="train on human layouts until 04:05Z")
        reason = s16.train("djh1", dict(focus="human layouts", start=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                        start_snapshot=None, end_time=END, rest_every_hours=2.0, rest_minutes=10.0),
                           panel_extra=["--plan", "djh1", "--layouts", EVAL_LAYOUTS])
        state["train"] = dict(reason=reason, last=str(s16.newest("djh1")))
        state["done_steps"].append("train")
        log(state)
    if "end" not in state["done_steps"] and state.get("train", {}).get("last") not in (None, "None"):
        last = state["train"]["last"]
        state["end"] = dict(vs_HV16=evaluate(last, HV16, 200, SEED_END, "djh1-vs-HV16"),
                            vs_gen18118=evaluate(last, GEN18118, 200, SEED_END, "djh1-vs-gen18118"))
        state["done_steps"].append("end")
        log(state)
    log(state, step="done")
    s16.ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        log(st, step="error", error=repr(e))
        raise
    finally:
        (OUT / "s16e.done").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
