"""Where are we, what must each next step show, and what happens if it does not? Reads the real result files; nothing is ticked by hand.

usage: python tools/next_steps.py            (approved MAINLINE-guess-search; user 2026-12-22: fill in the next steps and their outcomes)
Pass marks were fixed 2026-12-22 21:10 local time, before the results of steps 1 to 6 existed. Changing one needs a new date here.
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T = ROOT / "build/tactics"
CURVE_POSITIONS = 400  # fewer positions than this decide nothing


def load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def curve(name):
    f = T / name
    if not f.exists():
        return None
    spec = importlib.util.spec_from_file_location("curve", ROOT / "tests/p3b/accuracy_curve.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for c in rows for r in (c["rows"] if "rows" in c else [c]) if "diff" in r]
    return m.summary(rows) if rows else None


def finished(plan):
    return (load(ROOT / f"ops/plans/{plan}.json") or {}).get("status") == "closed"


def step1():
    st = load(ROOT / "build/generations/state.json") or {}
    h = [x for x in st.get("history", []) if x["generation"] == 3]
    if not h:
        return None, f"training, step {st.get('step')}"
    return bool(h[0]["adopted"]["adopt"]), h[0]["adopted"]["why"] + " " + json.dumps(h[0].get("confirm", {}).get("parts", {}))


def step2():
    if not finished("accuracy-curve"):
        return None, "running"
    s = curve("curve-djh1.jsonl")
    if not s:
        return None, "closed, but no result file found"
    m, e = s["arms"]["1"]["per_position"]
    return s["positions"] >= CURVE_POSITIONS and m >= 3 * e, f"{s['positions']} positions, true board {m:+.3f} +- {e:.3f}"


def step3(pattern="curve-*guess*.jsonl"):
    f = [p for p in T.glob(pattern)]
    s = curve(f[0].name) if f else None
    if not s or "guess" not in s["arms"] or s["positions"] < CURVE_POSITIONS:
        return None, "waits for step 2" if not f else "running"
    m, e = s["arms"]["guess"]["per_position"]
    if "1" in s["arms"]:  # a run with its own true-board control decides nothing if that control fails
        cm, ce = s["arms"]["1"]["per_position"]
        if cm < 3 * ce:
            return None, f"NO DECISION: true board only {cm:+.3f} +- {ce:.3f}"
    return m >= 2 * e and m > 0, f"{s['positions']} positions, search with our guesses {m:+.3f} +- {e:.3f}"


def result(name, test):
    r = load(ROOT / "build/mainline" / name)
    return (None, "not started") if r is None else (bool(test(r)), json.dumps({k: r[k] for k in ("score", "gain", "se", "outside", "pairs", "built") if k in r}))


def step4():
    """player.json is written by mainline_check.py on a pass; a later edit of the player's code reopens the step."""
    r = load(ROOT / "build/mainline/player.json")
    if r is None:
        return None, "not started"
    name = str(r.get("player") or r.get("spec") or "")
    f = ROOT / "tests/p3b" / (name.split(":")[0] + ".py")
    if not f.is_file() or not r.get("code_sha256"):
        return None, f"incomplete record: {json.dumps(r)[:200]}"
    if hashlib.sha256(f.read_bytes()).hexdigest() != r["code_sha256"]:
        return None, f"{f.name} was edited after it passed; run mainline_check.py player again"
    return bool(r.get("built", True)), name


REOPENED = ("mark missed, but NOT proof of no gain (corrected 2026-12-23): +-22 per 1000 positions cannot see an edge of about 9 per 1000, the size DeepJunqi measured once (3 to 15; +2.8, not proven, in a second sample). The user reopened the line on 2026-12-23: register row EDGE-selective-search")
STEPS = [
    ("1 last fine-tuning round (generation 3)", step1, "mean gain over base, gen18118, gen11916 at least 1.645 SE above 0, outside models not worse than -0.02",
     "keep djh1 as the base; fine-tuning ends either way"),
    ("2 the search test itself works", step2, "search on the true board at least 3 SE above 0 on 400 or more positions", "no decision; repair the test first"),
    ("3 search gains with OUR guesses", step3, "per position at least 2 SE above 0", REOPENED),
    ("3b search gains when every other seat plays a library layout (added 21:20, before any data)", lambda: step3("curve-known*.jsonl"),
     "per position at least 2 SE above 0 over ALL positions, true board at least 3 SE above 0; an upper limit, not normal play", REOPENED),
    ("4 one player that guesses, searches and reacts", step4, "mainline_check.py player passes", "fix; no games before it passes"),
    ("5 first full games: 150 human deals vs the base", lambda: result("screen.json", lambda r: r["score"] - 1.645 * r["se"] > 0.5),
     "score at least 1.645 SE above 0.5 (needs about 0.54)", "no long run; report"),
    ("6 long run: 450 deals each vs base, gen18118, gen11916 (only after the user agrees)", lambda: result("games.json", step6),
     "mean gain at least 1.645 SE above 0, outside models not worse than -0.02, AND a direct win over DeepJunqi's strongest: score at least 1.645 SE above 0.5 (user, 22:35)", "report that this PC is at its limit (by 2026-12-29)"),
    ("7 champion change", lambda: result("promoted.json", lambda r: True), "tools/promote.py passes AND the user agrees", "nothing changes"),
]


def step6(r):
    """Better than our last version is not enough: it must also beat DeepJunqi's strongest published player directly."""
    m, e = r["direct"]["gen18118"]  # strongest known; replace when dj_watch.py or the calibration finds a stronger one
    return r["gain"] - 1.645 * r["se"] > 0 and r["outside"] >= -0.02 and m - 1.645 * e > 0.5


def cost(seconds_per_search=0.6, searches_per_game=37):
    """Hours for full games with search on one side; both numbers measured 2026-12-21/22 (search_truth.py, plan_search.py)."""
    return {n: round(2 * d * searches_per_game * seconds_per_search / 3600, 1) for n, d in (("step 5", 150), ("step 6, three opponents", 1350))}


def main():
    blocked = False
    for name, f, need, otherwise in STEPS:
        ok, seen = f()
        mark = "PASS" if ok else "FAIL" if ok is False else "blocked" if blocked else "open"
        print(f"[{mark:^7}] {name}\n          needs: {need}\n          now:   {seen}" + (f"\n          so:    {otherwise}" if ok is False else ""))
        blocked |= name.split()[0] in ("2", "3", "4", "5", "6") and ok is not True
    subprocess.run([sys.executable, str(ROOT / "tools/dj_watch.py")], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    print("cost of full games with search, one GPU job at a time:", json.dumps(cost()), "hours")


if __name__ == "__main__":
    sys.exit(main())
