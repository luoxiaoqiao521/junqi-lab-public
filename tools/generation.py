"""Self-iteration loop: branches compete from the same base, the best one that wins becomes the next base, then an
exploiter is trained against it and, if it finds a weakness, joins the opponents of the next generation.

usage: JUNQI_PLAN=<plan> python tools/generation.py run [--generations 1] [--moves 9] [--exploit-moves 6] [--branches ...]
       python tools/generation.py status | selftest
State: build/generations/state.json (every step is saved; a restart continues, training resumes from latest.pt).
Stop cleanly after the current update: create build/generations/stop.

One generation
  train     every branch gets the same number of played moves from the same base (moves, not minutes, so that checks can use
            the GPU gaps at the end of each play phase without making the comparison unfair):
              longreturn the djh1 recipe with --return-lambda 0.8: the real result still counts 11% ten own moves back (0.1% before)
              attack     longreturn + 25% of games start from positions where a team is fighting in an enemy home area
                         (openings-visible.npz: chosen by visible facts, never by what happened later)
              selfplay   the djh1 recipe
              openings   + 25% of games start 3-10 own moves before a human flag capture
              league     + 25% of games against the pool (exploiters found so far and earlier bases)
            at half time 150 deals vs the base drop a branch that is already proven worse
  screen    "gain" of each branch, 300 deals per opponent: the mean over three opponents of how much better the branch does
            than the base: against the base itself (minus 0.5), gen18118 and gen11916 (never trained on here), same deals
  confirm   the branch with the best gain, 450 fresh deals per opponent: gain - 1.645 SE > 0, and against the two outside
            models alone not worse by more than 0.02. Generation 1 adopted a branch that beat its parent (0.561) but lost
            0.031 +- 0.016 against outsiders over 900 deals; it was reverted, and this rule replaced the old one.
  exploit   only after an adoption: a copy trained only to beat the new base; >= 0.55 on 200 deals puts it in the pool
Only full-game results decide. This loop changes its own working base, never the project champion: that still needs
tools/promote.py. The tactic table is measured for every new base.
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s16  # noqa: E402

ROOT = s16.ROOT
OUT = ROOT / "build/generations"
STATE = OUT / "state.json"
START = str(ROOT / "build/djtrain/djh1/checkpoint_0014.pt")
LAYOUTS = ROOT / "data/derived/layouts-dj"
OPENINGS = str(ROOT / "data/derived/human-dj/openings-visible.npz")  # chosen by visible facts only; no test layouts, also after mirroring
EVAL_POOL = "human-eval.json"
OUTSIDE = {"gen18118": str(ROOT / "build/quarantine/deepjunqi/weights/junqi-policy-gen18118-obs256.pt"),
           "gen11916": str(ROOT / "build/quarantine/deepjunqi/weights-dl/junqi-policy-gen11916-obs256.pt")}
CODE = "D:/junqi-dj/src;D:/junqi-dj/build;D:/junqi-lab/tests/p3b"
# AOTriton attention kernels are opt-in on this card (gfx1101): measured 2026-12-22 on the real network, bf16:
# play 2,680 -> 4,800 positions/s, training 985 -> 1,333 samples/s, peak memory 9.3 -> 6.1 GB, same error vs fp32.
FAST = dict(TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL="1")
ENV = dict(s16.ENV, PYTHONPATH=CODE, PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True", **FAST)
EVAL_ENV = dict(s16.ENV, **FAST)
LR = ["--lr", "1.25e-6", "--lr-end", "1.25e-6"]
SEED0 = 120000  # generation g uses SEED0 + 2000 g ... + 1999
Z, OUTSIDE_LOSS, EXPLOIT = 1.645, 0.02, 0.55


class Stopped(Exception):
    pass


def save(st):
    st["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def load():
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return dict(base=START, base_name="djh1", generation=1, pool=[], done={}, history=[])


def spent(run):
    """(GPU seconds, finished updates) of a training directory."""
    p = run / "metrics.jsonl"
    rows = []
    if p.exists():
        for x in p.read_text(encoding="utf-8").splitlines():
            if '"stage": "ppo"' in x:
                try:
                    rows.append(json.loads(x))
                except ValueError:
                    pass  # a line still being written
    return sum(r["rollout_seconds"] + r["optimize_seconds"] for r in rows), rows


def branch_args(name, st):
    common = [*s16.COMMON, "--setup-policy", str(LAYOUTS / "human-train.json"), "--random-setup-fraction", "0.2"]
    if name == "exploiter":  # learns only from its own seats; the frozen base plays its top move, as in evaluation
        common[common.index("--greedy-fraction") + 1] = "1.0"
        return [*common, "--lr", "5e-6", "--lr-end", "5e-6", "--opponent", st["base"], "--opponent-greedy"]
    if name == "longreturn":
        return [*common, *LR, "--return-lambda", "0.8"]
    if name == "attack":
        return [*common, *LR, "--return-lambda", "0.8", "--replay-start-library", OPENINGS, "--replay-start-fraction", "0.25"]
    if name == "openings":
        return [*common, *LR, "--replay-start-library", OPENINGS, "--replay-start-fraction", "0.25"]
    if name == "league":
        common[common.index("--greedy-fraction") + 1] = "0.25"
        return [*common, *LR, "--opponent-pool", *st["pool"][-4:], "--opponent-greedy"]
    return [*common, *LR]


def unhealthy(row):
    return not 1.5 <= row["entropy"] <= 2.1 or row["draws"] / row["games"] > 0.18


def miscounted(row):
    """Draws that are not no-capture draws are rare (about 1-2% of games); more means unfinished games were scored as
    draws, as happened in g1-openings (2026-12-22). That is a bug to fix, not a branch that lost."""
    return row["draws"] - row["quiet_draws"] > 0.05 * row["games"]


def reached(rows, amount):
    """True at the update nearest to the budget of played moves (millions)."""
    played = sum(r["plies"] for r in rows)
    return bool(rows) and played + played / len(rows) / 2 >= 1e6 * amount


def train(name, st, amount):
    """Train one branch for `amount` million played moves; returns its newest snapshot, or None if its health check failed."""
    run = OUT / f"g{st['generation']}-{name}"
    run.mkdir(parents=True, exist_ok=True)
    fails = 0
    while True:
        used, rows = spent(run)
        if any(miscounted(r) for r in rows):
            raise RuntimeError(f"{name}: draws are miscounted, the training results are wrong; fix the sampler first")
        if rows and unhealthy(rows[-1]):
            return None
        if reached(rows, amount):
            break
        if (OUT / "stop").exists():
            raise Stopped
        (run / "stop").unlink(missing_ok=True)
        latest = run / "latest.pt"
        source = ["--resume", str(latest)] if latest.exists() else \
            ["--warm-start", st["base"], "--seed", str(20261222 + st["generation"]), *branch_args(name, st)]
        cmd = [s16.PY_DJ, "-X", "utf8", "-m", "junqi.move_train", "--ruleset", "four-dark-v1", "--output-dir", str(run),
               "--device", "cuda", "--threads", "8", "--updates", "0", "--checkpoint-every", "1", "--snapshot-weights-only",
               "--stop-file", str(run / "stop"), *source]
        before = len(rows)
        with open(OUT / f"g{st['generation']}-{name}.log", "a", encoding="utf-8") as log:
            p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, **ENV),
                                 creationflags=s16.NO_WINDOW)
            while p.poll() is None:
                time.sleep(10)
                used, rows = spent(run)
                if (OUT / "stop").exists() or (rows and (reached(rows, amount) or unhealthy(rows[-1]) or miscounted(rows[-1]))):
                    (run / "stop").touch()  # finishes the current update and saves
        fails = 0 if len(spent(run)[1]) > before else fails + 1
        if fails >= 2:
            raise RuntimeError(f"{name}: training makes no progress (exit {p.returncode}); see g{st['generation']}-{name}.log")
    return str(sorted(run.glob("checkpoint_*.pt"))[-1])


def scores(a, b, pairs, seed, tag):
    """Pair scores of a vs b on held-out human deals seed .. seed + pairs - 1 (chunks of 150 deals, cached in logs)."""
    m = []
    for lo in range(0, pairs, 150):
        n = min(150, pairs - lo)
        path = OUT / f"eval-{tag}-{seed + lo}.log"
        for wait in (0, 60, None):  # a crash in any GPU process resets the driver and ends the others too: play the part again
            text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
            if '"stage": "eval_dj"' in text:
                break
            if wait is None:
                raise RuntimeError(f"evaluation failed twice: {path}")
            time.sleep(wait)
            path.unlink(missing_ok=True)
            s16.spawn([s16.PY_DJ, "-X", "utf8", str(ROOT / "tests/p3b/eval_dj.py"), a, str(n), str(seed + lo), b,
                       "--batch", "--precision", "bf16", "--layouts", str(LAYOUTS / EVAL_POOL)], path, EVAL_ENV).wait()
        g = [json.loads(x)["score"] for x in text.splitlines() if x.startswith('{"pair"')]
        m += [(g[i] + g[i + 1]) / 2 for i in range(0, len(g), 2)]
        if (OUT / "stop").exists():
            raise Stopped
    return m


def mean_se(m):
    mean = sum(m) / len(m)
    return mean, (sum((x - mean) ** 2 for x in m) / (len(m) - 1) / len(m)) ** 0.5


def match(a, b, pairs, seed, tag):
    mean, se = mean_se(scores(a, b, pairs, seed, tag))
    return dict(score=round(mean, 4), se=round(se, 4), pairs=pairs, seed0=seed)


def gain(new, base, pairs, seed, tag, basetag):
    """How much better `new` does than `base`: against the base itself and against each outside model, paired by deal."""
    diffs = [[x - 0.5 for x in scores(new, base, pairs, seed, f"{tag}-vs-base")]]
    for k, o in OUTSIDE.items():
        old = scores(base, o, pairs, seed, f"{basetag}-vs-{k}")
        diffs.append([x - y for x, y in zip(scores(new, o, pairs, seed, f"{tag}-vs-{k}"), old)])
    total = mean_se([sum(d) / len(d) for d in zip(*diffs)])          # one number per deal keeps shared-deal correlation
    outside = mean_se([sum(d) / len(d) for d in zip(*diffs[1:])])
    return dict(gain=round(total[0], 4), se=round(total[1], 4), outside=round(outside[0], 4), outside_se=round(outside[1], 4),
                pairs=pairs, seed0=seed, parts={k: [round(x, 4) for x in mean_se(d)] for k, d in zip(["base", *OUTSIDE], diffs)})


def decide(c):
    """(adopt, reason) from the confirmation gain."""
    if c["gain"] - Z * c["se"] <= 0:
        return False, "no proven gain over the base across the three opponents"
    if c["outside"] < -OUTSIDE_LOSS:
        return False, f"beats its parent but is worse against outside models by {-c['outside']:.3f}"
    return True, "better across the base and the outside models"


def losing(r):
    """Halfway check: drop a branch only if it is already proven worse than the base."""
    return r["score"] + Z * r["se"] < 0.5


def branch(name, st, base, amount, seed):
    """Train to half time, check against the base, then finish; None if unhealthy or clearly losing."""
    g = st["generation"]
    half = step(st, f"half-{name}", lambda: train(name, st, amount / 2))
    if not half:
        return None
    check = step(st, f"check-{name}", lambda: match(half, base, 150, seed, f"g{g}-{name}-half"))
    return None if losing(check) else step(st, f"train-{name}", lambda: train(name, st, amount))


def step(st, key, fn):
    if key not in st["done"]:
        st["step"] = key
        save(st)
        st["done"][key] = fn()
        save(st)
    return st["done"][key]


def generation(st, amount, exploit_amount):
    g = st["generation"]
    base = st.setdefault("base_before", st["base"])  # stays the parent even if a restart happens after adoption
    s = SEED0 + 2000 * g
    names = st.get("branches") or ["selfplay", "openings"] + (["league"] if st["pool"] else [])
    if "adopted" not in st["done"]:
        models = {n: branch(n, st, base, amount, s + 1850) for n in names}
        models = {n: m for n, m in models.items() if m}
        screen = {n: step(st, f"screen-{n}", lambda m=m, n=n: gain(m, base, 300, s, f"g{g}-{n}", f"g{g}-base"))
                  for n, m in models.items()}
        control = models.get("selfplay") or st.get("control")  # same start and GPU minutes, normal starts only
        for a, b in (("openings", control), ("longreturn", control), ("attack", models.get("longreturn"))):
            if a in models and b:  # one change at a time: each branch against the one that differs from it by a single thing
                step(st, f"{a}-direct", lambda a=a, b=b: match(models[a], b, 450, s + 300, f"g{g}-{a}-direct"))
        best = max(screen, key=lambda n: screen[n]["gain"]) if screen else None
        adopt, why = False, "every branch failed a check"
        if best:
            adopt, why = decide(step(st, "confirm", lambda: gain(models[best], base, 450, s + 750, f"g{g}-{best}-confirm",
                                                                 f"g{g}-base")))
        st["done"]["adopted"] = dict(adopt=adopt, branch=best, why=why)
        if adopt:
            st["pool"].append(base)
            st["base"], st["base_name"] = models[best], f"g{g}-{best}"
        save(st)
    if st["done"]["adopted"]["adopt"]:
        step(st, "tactics", lambda: s16.spawn([s16.PY_DJ, "-W", "ignore", "-X", "utf8", str(ROOT / "tests/p3b/tactics.py"),
                                               "model", st["base"], st["base_name"]], OUT / f"g{g}-tactics.log", EVAL_ENV).wait())
        exploiter = step(st, "train-exploiter", lambda: train("exploiter", st, exploit_amount))
        if exploiter:
            score = step(st, "exploit", lambda: match(exploiter, st["base"], 200, s + 1650, f"g{g}-exploiter-vs-base"))
            if score["score"] >= EXPLOIT and exploiter not in st["pool"]:
                st["pool"].append(exploiter)
    st["history"].append(dict(generation=g, base_before=base, base_after=st["base"], pool=list(st["pool"]), **st["done"]))
    st.pop("base_before")
    st.update(generation=g + 1, done={}, step="idle")
    save(st)


def status():
    st = load()
    print(f"generation {st['generation']} | base {st['base_name']} | pool {len(st['pool'])} | step {st.get('step')} | "
          f"{st.get('updated')} {st.get('error', '')}")
    for run in sorted(p for p in OUT.glob(f"g{st['generation']}-*") if p.is_dir()):
        used, rows = spent(run)
        if rows:
            r = rows[-1]
            print(f"  {run.name}: {used / 60:.0f} min, {len(rows)} updates, entropy {r['entropy']:.2f}, "
                  f"draws {r['draws'] / r['games']:.3f}")
    for h in st["history"] + [st["done"]]:
        print("  ", json.dumps({k: v for k, v in h.items() if k not in ("base_before", "base_after", "pool")
                                and not k.startswith("train")}))


def selftest():
    assert decide(dict(gain=0.03, se=0.01, outside=0.01))[0]
    assert not decide(dict(gain=0.015, se=0.01, outside=0.01))[0]                 # not proven
    assert not decide(dict(gain=0.03, se=0.01, outside=-0.031))[0]                # generation 1's failure
    assert losing(dict(score=0.44, se=0.025)) and not losing(dict(score=0.47, se=0.025))
    st = dict(base="B", generation=1, pool=["p1", "p2"])
    x = branch_args("exploiter", st)
    assert x[x.index("--greedy-fraction") + 1] == "1.0" and "--opponent-greedy" in x and x[x.index("--opponent") + 1] == "B"
    assert s16.COMMON[s16.COMMON.index("--greedy-fraction") + 1] == "0"           # the shared recipe is not modified
    assert "0.8" in branch_args("attack", st) and OPENINGS in branch_args("attack", st) and OPENINGS not in branch_args("longreturn", st)
    assert reached([dict(plies=6e5)] * 15, 9.0) and not reached([dict(plies=6e5)] * 14, 9.0) and not reached([], 9.0)
    y = branch_args("league", st)
    assert y[y.index("--opponent-pool") + 1:y.index("--opponent-pool") + 3] == ["p1", "p2"]
    assert all(384 % (2 * n) == 0 for n in (1, 2, 3, 4))                          # pool games split evenly
    assert unhealthy(dict(entropy=1.2, draws=10, games=1000)) and not unhealthy(dict(entropy=1.7, draws=100, games=1536))
    assert miscounted(dict(draws=561, quiet_draws=44, games=1536)) and not miscounted(dict(draws=165, quiet_draws=139, games=1536))
    for p in (START, OPENINGS, *OUTSIDE.values()):
        assert Path(p).is_file(), p
    print("selftest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "status", "selftest"))
    ap.add_argument("--generations", type=int, default=1)
    ap.add_argument("--moves", type=float, default=9.0, help="million played moves per branch; g1-selfplay had 9.0")
    ap.add_argument("--exploit-moves", type=float, default=6.0)
    ap.add_argument("--branches", nargs="+", help="branches of the generations started by this call")
    a = ap.parse_args()
    if a.mode != "run":
        sys.exit(status() if a.mode == "status" else selftest())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "stop").unlink(missing_ok=True)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    st = load()
    st.pop("error", None)
    end = st["generation"] + a.generations
    if a.branches and not st["done"]:
        st["branches"] = a.branches
    try:
        while st["generation"] < end:
            generation(st, a.moves, a.exploit_moves)
        st["step"] = "finished"
    except Stopped:
        st["step"] = "stopped by request at " + str(st.get("step"))
    except Exception as e:
        st["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        save(st)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
