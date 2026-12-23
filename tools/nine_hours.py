"""The 9-hour run (register row TRAIN-nine-hours): better layouts first, then moves trained on them, then layouts for the new network.

usage: python tools/nine_hours.py agree "WORDS OF THE USER"    stores the agreement; only the user's own words, never another session's
       python tools/nine_hours.py run                          resumable: the same command continues after a stop or crash
       python tools/nine_hours.py status | selftest
Stop: create build/nine/stop (training is saved after the update in progress, the layout search after every 1,024 games).

1 layouts   2.7 h of layout search for djh1 (layout_choice.py grow): library layouts and legal swaps, kept by games won against djh1, gen18118 and HV16
2 moves     2.75 h of training from djh1, trainer settings as in tools/generation.py except
              opponents  3/8 of the games against itself, the rest against gen18118 and the frozen djh1 in equal parts (both play their top move)
              layouts    in those matches our two seats play 70% chosen and 30% library layouts; everywhere else 15% chosen, 65% library, 20% random.
                         Both kinds of games contain both kinds of layouts, so a layout does not tell the network who the opponent is
              step size  2e-6 falling to 1e-7 over DECAY updates: a constant step stopped gaining (djt4), falling steps made HV16
            half way 300 deals against the examiner: if the network lost more than 0.04 there, training ends and the time goes into step 3
3 layouts   the same search for the new network, starting from everything learned in step 1 (for djh1 instead, if training was ended)
4 exam      900 fresh deals per opponent (djh1, gen18118, gen11916), opponents on ordinary layouts of no library. gen11916 never trains and never
            chooses layouts: it is the independent examiner. Players: djh1 with the 48 layouts of 2026-12-23 01:45 (the player to beat), djh1 with
            the layouts of step 1, the newest network with the layouts of step 3
5 match     the working player with DeepJunqi's search (belief v4, shown on 2026-12-23: 0.615 +- 0.031) and every certain win (full_player.py) against gen18118
            and gen11916, 100 deals each, compared with djh1 as it was yesterday on the same deals. This measures, it does not decide
Fixed before the run: a player becomes the working player only if its mean gain over the player to beat is at least 1.96 SE above 0 (two players are
tried) and its gain on gen11916 alone is not negative. If both pass, the new network must also beat the other one, otherwise djh1 stays.
The champion never changes here: that needs tools/promote.py and the user.
"""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generation as G  # noqa: E402
from safe_file import write_json  # noqa: E402

OUT = G.ROOT / "build/nine"
STATE = OUT / "state.json"
RUN = OUT / "run"
TRAIN_SECONDS, DECAY = 9900, 28
SEARCH = {1: (100000, 170), 2: (20000, 35)}                    # games and at most minutes of the two layout searches
START_CHOICE, EXPLORED = G.ROOT / "build/layouts/choice.json", G.ROOT / "build/layouts/explore.npz"
SELF_POOL, MATCH_POOL = OUT / "pool-self.json", OUT / "pool-match.json"   # read by the trainer
SHARE = {SELF_POOL: 0.15 / 0.8, MATCH_POOL: 0.7}              # share of chosen layouts; the trainer replaces 20% of the games of the first pool by random ones
CHECK, FINAL, PAIRS = 160000, 161000, 900                     # deals 160000-160299 and 161000-161899
G.OUT, G.EVAL_POOL = OUT, "human-eval-clean.json"


def save(st):
    st["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_json(STATE, st)


def load():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else dict(step="not started")


def arguments():
    a = [*G.s16.COMMON, "--setup-policy", str(SELF_POOL), "--random-setup-fraction", "0.2", "--learner-setup-policy", str(MATCH_POOL),
         "--lr", "2e-6", "--lr-end", "1e-7", "--lr-decay-updates", str(DECAY)]
    a[a.index("--greedy-fraction") + 1] = "0.625"
    return [*a, "--opponent-pool", G.OUTSIDE["gen18118"], G.START, "--opponent-greedy"]


def pools(choice):
    """The two layout files of the trainer: the chosen layouts and the whole library, weighted."""
    library = json.loads((G.LAYOUTS / "human-train.json").read_text(encoding="utf-8"))
    chosen = json.loads(Path(choice).read_text(encoding="utf-8"))["layouts"]
    for path, share in SHARE.items():
        w = [share / len(chosen)] * len(chosen) + [(1 - share) / len(library["layouts"])] * len(library["layouts"])
        write_json(path, dict(library, layouts=chosen + library["layouts"], weights=w), indent=None)


def command(resume):
    source = ["--resume", str(RUN / "latest.pt")] if resume else ["--warm-start", G.START, "--seed", "20261223", *arguments()]
    return [G.s16.PY_DJ, "-X", "utf8", "-m", "junqi.move_train", "--ruleset", "four-dark-v1", "--output-dir", str(RUN), "--device", "cuda",
            "--threads", "8", "--updates", "0", "--checkpoint-every", "1", "--snapshot-weights-only", "--stop-file", str(RUN / "stop"), *source]


def train(seconds):
    """Train until `seconds` of training time in total or DECAY updates; returns the newest snapshot."""
    RUN.mkdir(parents=True, exist_ok=True)
    fails = 0
    while True:
        used, rows = G.spent(RUN)
        bad = rows and (G.unhealthy(rows[-1]) or G.miscounted(rows[-1]))
        if bad:
            raise RuntimeError(f"health check failed at update {len(rows)}: {({k: rows[-1][k] for k in ('entropy', 'draws', 'games')})}")
        if used >= seconds or len(rows) >= DECAY:
            return str(sorted(RUN.glob("checkpoint_*.pt"))[-1])
        if (OUT / "stop").exists():
            raise G.Stopped
        (RUN / "stop").unlink(missing_ok=True)
        with open(OUT / "train.log", "a", encoding="utf-8") as log:
            p = subprocess.Popen(command((RUN / "latest.pt").exists()), stdout=log, stderr=subprocess.STDOUT,
                                 env=dict(os.environ, **G.ENV), creationflags=G.s16.NO_WINDOW)
            while p.poll() is None:
                time.sleep(10)
                now, new = G.spent(RUN)
                if now >= seconds or len(new) >= DECAY or (OUT / "stop").exists() or (new and (G.unhealthy(new[-1]) or G.miscounted(new[-1]))):
                    (RUN / "stop").touch()
        fails = 0 if len(G.spent(RUN)[1]) > len(rows) else fails + 1
        if fails >= 2:
            raise RuntimeError(f"no progress (exit {p.returncode}); see {OUT / 'train.log'}")


def layouts(mode, *args, log):
    """layout_choice.py on the GPU; a crash in any GPU process ends the others too, so one more try."""
    for wait in (0, 60):
        time.sleep(wait)
        if (OUT / "stop").exists():
            raise G.Stopped
        p = G.s16.spawn([G.s16.PY_DJ, "-W", "ignore", "-X", "utf8", str(G.ROOT / "tests/p3b/layout_choice.py"), mode, *map(str, args)], OUT / f"{log}.log", G.EVAL_ENV)
        code = p.wait()                          # grow looks for the stop file itself after every batch of games
        if (OUT / "stop").exists():
            raise G.Stopped
        if code == 0:
            return
    raise RuntimeError(f"layout_choice.py {mode} failed twice; see {OUT / log}.log")


def search(n, model, after):
    """Layout search n; the second one starts from the games of the first."""
    games, out = OUT / f"games-{n}.npz", OUT / f"choice-{n}.json"
    total, minutes = SEARCH[n]
    if n == 2:
        if not games.exists():
            shutil.copy(OUT / "games-1.npz", games.with_suffix(".part"))
            os.replace(games.with_suffix(".part"), games)
        total += SEARCH[1][0]
    if not out.exists():
        layouts("grow", EXPLORED, games, "--choice", out, "--games", total, "--minutes", minutes, "--model", model, "--after", after, "--seed", 172000 + n, log=f"search-{n}")
    return str(out)


def played(model, choice, pairs, seed, tag):
    f = OUT / f"player-{tag}-{seed}.json"
    if not f.exists():
        layouts("player", choice, f, "--model", model, "--deals", pairs, "--seed", seed, log=f"player-{tag}")
    return json.loads(f.read_text(encoding="utf-8"))["scores"]


def compare(new, old):
    """Gain of one player over another, paired by deal: the mean of the three opponents, the two outside models, each alone."""
    d = {k: [x - y for x, y in zip(new[k], old[k])] for k in new}
    total = G.mean_se([sum(x) / len(x) for x in zip(*d.values())])
    outside = G.mean_se([sum(x) / len(x) for x in zip(*(d[k] for k in G.OUTSIDE))])
    return dict(gain=round(total[0], 4), se=round(total[1], 4), outside=round(outside[0], 4), parts={k: [round(x, 4) for x in G.mean_se(v)] for k, v in d.items()},
                scores={k: round(G.mean_se(v)[0], 4) for k, v in new.items()})


def complete(model, choice):
    """The two matches of full_player.py side by side: a search keeps one processor thread busy, the GPU has room for both."""
    script, logs = [G.s16.PY_DJ, "-W", "ignore", "-X", "utf8", str(G.ROOT / "tests/p3b/full_player.py")], {k: OUT / f"full-{k}.jsonl" for k in G.OUTSIDE}
    for wait in (0, 60):
        time.sleep(wait)
        run = [G.s16.spawn([*script, "match", k, str(f), "--model", model, "--choice", choice], OUT / f"full-{k}.log", G.EVAL_ENV) for k, f in logs.items()]
        codes = [p.wait() for p in run]
        if not any(codes):
            break
    else:
        raise RuntimeError(f"full_player.py failed twice; see {OUT}/full-*.log")
    if G.s16.spawn([*script, "report", str(OUT / "full-player.json"), *map(str, logs.values())], OUT / "full-report.log", G.EVAL_ENV).wait():
        raise RuntimeError("full_player.py report failed")
    return json.loads((OUT / "full-player.json").read_text(encoding="utf-8"))


def adopt(first, new, new_over_first):
    """Which player to work with: gains over the player to beat; new_over_first: the newest network with its layouts against djh1 with the layouts of step 1."""
    good = lambda r: r["gain"] - 1.96 * r["se"] > 0 and r["parts"]["gen11916"][0] >= 0
    if good(new) and (not good(first) or new_over_first["gain"] > 0):
        return "new"
    return "first" if good(first) else "none"


def agree(words):
    if not words or not words.strip():
        sys.exit("agree needs the user's own words")
    OUT.mkdir(parents=True, exist_ok=True)
    save(load() | dict(user_agreed=words, step="agreed, not started"))


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "stop").unlink(missing_ok=True)
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    st = load()
    st.pop("error", None)

    def step(key, text, fn):
        if key not in st:
            st["step"] = text
            save(st)
            st[key] = fn()
            save(st)
        return st[key]
    try:
        first = step("choice1", "1 layout search for djh1", lambda: search(1, G.START, START_CHOICE))
        step("pools", "layout files for the trainer", lambda: pools(first) or "written")
        half = step("half", "2 training, first half", lambda: train(TRAIN_SECONDS / 2))
        check = step("check", "2 half-way check against the examiner", lambda: G.gain(half, G.START, 300, CHECK, "half", f"base-{CHECK}"))
        model = G.START if check["parts"]["gen11916"][0] < -0.04 else step("model", "2 training, second half", lambda: train(TRAIN_SECONDS))
        second = step("choice2", "3 layout search for the newest network", lambda: search(2, model, first))
        exam = {}
        for tag, m, c in (("before", G.START, START_CHOICE), ("first", G.START, first), ("new", model, second)):
            exam[tag] = step(f"exam-{tag}", f"4 exam: {tag}", lambda: played(m, c, PAIRS, FINAL, tag))
        network = step("network", "4 exam: the network alone", lambda: G.gain(model, G.START, 450, FINAL, "final", f"base-{FINAL}")) if model != G.START else None
        r = dict(first=compare(exam["first"], exam["before"]), new=compare(exam["new"], exam["before"]), new_over_first=compare(exam["new"], exam["first"]))
        st["final"] = dict(adopt=adopt(**r), model=model, choice1=first, choice2=second, network=network, **r)
        m, c = dict(new=(model, second), first=(G.START, first), none=(G.START, str(START_CHOICE)))[st["final"]["adopt"]]
        step("full", "5 the complete player against DeepJunqi's models", lambda: complete(m, c))
        st["step"] = st["result"] = f"finished, working player: {dict(new='the newest network with its layouts', first='djh1 with the layouts of step 1', none='unchanged')[st['final']['adopt']]}"
    except G.Stopped:
        st["step"] = "stopped by request at " + st["step"]
    except Exception as e:
        st["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        save(st)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def status():
    st = load()
    used, rows = G.spent(RUN)
    print(st["step"], "|", st.get("updated", ""), "|", st.get("error", ""), f"| {used / 3600:.1f} h trained, {len(rows)} updates")
    for n in SEARCH:
        log = OUT / f"search-{n}.log"
        if log.exists():
            print(f"  layout search {n}:", next((x for x in reversed(log.read_text(encoding="utf-8", errors="replace").splitlines()) if "games" in x), ""))
    if "check" in st:
        print("  half way, network alone:", st["check"]["parts"])
    if "final" in st:
        for k in ("first", "new", "new_over_first"):
            r = st["final"][k]
            print(f"  {k:14}: gain {r['gain']:+.4f} +- {r['se']:.4f}", r["parts"], r["scores"])
        print("  network alone:", st["final"]["network"])
    if "full" in st:
        print("  complete player:", json.dumps({n: {x: r[x] for x in ("full", "bare", "gain_over_bare")} if isinstance(r, dict) else r for n, r in st["full"].items()}))


def selftest():
    r = lambda gain, examiner=.02, se=.01: dict(gain=gain, se=se, parts=dict(gen11916=[examiner, .02]))
    assert adopt(r(.03), r(.05), r(.02)) == "new" and adopt(r(.03), r(.05), r(-.01)) == "first" and adopt(r(.01), r(.05), r(-.01)) == "new"
    assert adopt(r(.01), r(.015), r(.01)) == "none" and adopt(r(.03, -.01), r(.05, -.01), r(.02)) == "none" and adopt(r(.03), r(.05, -.01), r(.02)) == "first"
    c = compare(dict(djh1=[1, .5], gen18118=[1, 1], gen11916=[.5, .5]), dict(djh1=[.5, .5], gen18118=[.5, .5], gen11916=[.5, 0]))
    assert abs(c["gain"] - 1 / 3) < 1e-3 and abs(c["outside"] - .375) < 1e-3 and c["parts"]["gen18118"][0] == .5, c
    a = arguments()
    pool = a[a.index("--opponent-pool") + 1:a.index("--opponent-greedy")]
    assert len(pool) == 2 and G.OUTSIDE["gen11916"] not in a and all(Path(p).is_file() for p in [*pool, G.START, G.OUTSIDE["gen11916"], EXPLORED])
    games = round(int(a[a.index("--envs") + 1]) * .625)
    assert games % (2 * len(pool)) == 0 and (G.LAYOUTS / G.EVAL_POOL).is_file()
    global OUT, SHARE
    keep, OUT = (OUT, SHARE), Path(tempfile.mkdtemp())
    SHARE = {OUT / k.name: v for k, v in SHARE.items()}
    try:                                                                      # the shares the trainer will really deal
        pools(START_CHOICE)
        code = ("import sys, json, numpy as np; from junqi.agent import load_setup_policy; own = {bytes(x) for x in json.load(open(sys.argv[1], encoding='utf-8'))['layouts']}; "
                "print(*[round(float(np.mean([bytes(x) in own for x in load_setup_policy(p).sample(np.random.default_rng(1), 20000)])), 3) for p in sys.argv[2:]])")
        got = subprocess.run([G.s16.PY_DJ, "-X", "utf8", "-c", code, str(START_CHOICE), *map(str, SHARE)], env=dict(os.environ, **G.ENV), capture_output=True, text=True, creationflags=G.s16.NO_WINDOW)
        assert got.returncode == 0 and all(abs(float(x) - v) < .015 for x, v in zip(got.stdout.split(), SHARE.values())), (got.stdout, got.stderr[-500:])
    finally:
        shutil.rmtree(OUT)
        OUT, SHARE = keep
    # the trainer must know every argument (--ruleset is read in junqi.judge; all earlier runs used it)
    code = ("import sys, junqi.move_train as m; from dataclasses import fields; s = open(m.__file__, encoding='utf-8').read(); "
            "bad = [x for x in sys.argv[1:] if x.startswith('--') and x != '--ruleset' and x not in s and x[2:].replace('-', '_') not in {f.name for f in fields(m.Config)}]; "
            "sys.exit(f'unknown arguments {bad}' if bad else 0)")
    r = subprocess.run([G.s16.PY_DJ, "-X", "utf8", "-c", code, *command(False)[5:]], env=dict(os.environ, **G.ENV), capture_output=True, text=True, creationflags=G.s16.NO_WINDOW)
    assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
    print("selftest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("agree", "run", "status", "selftest"))
    ap.add_argument("words", nargs="?")
    a = ap.parse_args()
    if a.mode == "run":
        if not load().get("user_agreed"):
            sys.exit("this run occupies the PC for about 9 hours: it needs the user's agreement first (nine_hours.py agree \"their words\")")
        run()
    elif a.mode == "agree":
        agree(a.words)
    else:
        dict(status=status, selftest=selftest)[a.mode]()
