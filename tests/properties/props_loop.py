"""Deciding what counts as stronger, and keeping long runs alive."""
import contextlib
import ctypes
import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np

from base import DATA, P3B, TOOLS, need, prop, source

LOOP = TOOLS / "generation.py"


def folder():
    return tempfile.TemporaryDirectory(prefix="prop-")


@prop("stronger-means-outside-too", "beating its own parent is not enough: a model that got worse against outside models is never adopted",
      lambda: source(LOOP).decide, lambda: lambda c: (c["parts"]["base"][0] - 1.645 * c["parts"]["base"][1] > 0, "beats its parent"))
def outside_too(decide, rng):
    first = dict(gain=round((.0611 - .029 - .034) / 3, 4), se=.0105, outside=-.0314, outside_se=.0157,
                 parts=dict(base=[.0611, .015], gen18118=[-.029, .022], gen11916=[-.034, .022]))
    assert not decide(first)[0], "generation 1 (2026-12-22) would be adopted again"
    adopted = 0
    for _ in range(3000):
        d, e = rng.normal(0, .05, size=3), rng.uniform(.008, .025)
        c = dict(gain=float(d.mean()), se=float(e / 3 ** .5), outside=float(d[1:].mean()), outside_se=float(e / 2 ** .5), parts=dict(base=[float(d[0]), float(e)]))
        yes = decide(c)[0]
        adopted += yes
        assert not yes or (c["outside"] >= -.02 and c["gain"] > 1.6 * c["se"]), f"adopted with {c['outside']:+.3f} against outside models"
        assert not yes or decide(dict(c, gain=c["gain"] + .01, outside=c["outside"] + .01))[0], "a better result was refused"
    assert adopted > 100, "nothing is ever adopted"


@prop("wrong-draws-stop-the-loop", "training whose unfinished games were scored as draws stops with an error; it is not reported as a branch that lost",
      lambda: source(LOOP), lambda: source(LOOP, ("if any(miscounted(r) for r in rows):", "if False:")))
def wrong_draws(m, rng):
    for games in rng.integers(500, 3000, size=12).tolist():
        quiet, double = int(rng.integers(.03 * games, .1 * games)), int(rng.integers(.02 * games))
        row = dict(stage="ppo", games=games, quiet_draws=quiet, entropy=1.8, plies=10 ** 6, rollout_seconds=1, optimize_seconds=1)
        with folder() as d:
            m.OUT = Path(d)
            (m.OUT / "g9-selfplay").mkdir()
            (m.OUT / "g9-selfplay/checkpoint_0001.pt").touch()
            log = m.OUT / "g9-selfplay/metrics.jsonl"
            log.write_text(json.dumps(dict(row, draws=quiet + double)) + "\n", encoding="utf-8")
            assert m.train("selfplay", dict(generation=9, base="B"), .5), "healthy training was refused"
            log.write_text(json.dumps(dict(row, draws=quiet + int(rng.integers(.06 * games, .5 * games)))) + "\n", encoding="utf-8")
            try:
                got = m.train("selfplay", dict(generation=9, base="B"), .5)
            except RuntimeError as e:
                assert "miscounted" in str(e)
            else:
                raise AssertionError(f"the loop went on with wrong draws and returned {'a model' if got else got!r}")


def promotion(*swaps):
    m = source(TOOLS / "promote.py", *swaps)
    m.HUMAN_EVAL = DATA / "layouts-dj/human-eval.json"
    need(m.HUMAN_EVAL)
    m.iso_key = lambda weights: "key"
    return m


def rows(scores, **more):
    return "".join(json.dumps(dict(pair=i // 2, score=float(s), **more)) + "\n" for i, s in enumerate(scores))


@prop("promotion-needs-human-layouts", "a confirmation counts only if every game was dealt from the held-out human layouts", lambda: promotion().layout_error,
      lambda: lambda pattern: "")
def human_layouts(error, rng):
    want = hashlib.sha256((DATA / "layouts-dj/human-eval.json").read_bytes()).hexdigest()[:12]
    with folder() as d:
        for _ in range(60):
            kinds = [[want, "random", None, "0123456789ab"][k] for k in rng.integers(4, size=int(rng.integers(0, 5)))] if rng.random() < .6 else [want] * 3
            for f in Path(d).glob("*.log"):
                f.unlink()
            for i, k in enumerate(kinds):
                (Path(d) / f"{i}.log").write_text(rows(rng.integers(2, size=4), **({} if k is None else dict(layouts=k))), encoding="utf-8")
            ok = bool(kinds) and all(k == want for k in kinds)
            assert (error(str(Path(d) / "*.log")) == "") == ok, f"layouts {kinds}: {'refused' if ok else 'accepted'}"


ENOUGH = "elif c['llr'] < accept and not (c['games'] >= 900 and c['score'] >= 0.53):"


@prop("luck-is-not-strength", "a few lucky games never promote a model: equal models pass in at most 1 of 10 tries, clearly better ones do pass", promotion,
      lambda: promotion((ENOUGH, "elif c['score'] < 0.53:")))
def luck(m, rng):
    want = hashlib.sha256(m.HUMAN_EVAL.read_bytes()).hexdigest()[:12]

    def promoted(scores, d):
        (d / "c.log").write_text(rows(scores, layouts=want), encoding="utf-8")
        argv = ["x", "--name", "T", "--weights", str(d / "w"), "--vs", "V", "--confirm", str(d / "c.log"), "--iso", str(d / "iso"), "--anchor", ".6", "--lever", "l",
                "--license", "clean", "--prior", "p", "--lineage", "l", "--dry-run"]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            try:
                m.main()
            except SystemExit as e:
                assert "sequential test not passed" in str(e), e
                return False
        return True
    with folder() as x:
        d = m.ROOT = Path(x)
        (d / "ops").mkdir()
        (d / "w").touch()
        (d / "iso").write_text(json.dumps(dict(stage="iso_swap", differences=0, compared=9, control=9, control_differences=9)) + "\n", encoding="utf-8")
        for pairs in (20, 60, 150):
            lucky = sum(promoted(rng.integers(2, size=2 * pairs), d) for _ in range(60))
            assert lucky <= 6, f"{lucky} of 60 equal models promoted after {pairs} deals"
        assert sum(promoted(rng.random(900) < .58, d) for _ in range(10)) >= 8, "a model that wins 58% is refused"


PANEL = TOOLS / "datapanel.py"


@prop("panel-refuses-random-layouts", "the desktop panel starts no training on random layouts", lambda: source(PANEL),
      lambda: source(PANEL, ("    if why:\n", "    if False:\n"), ("    return bool(why)\n", "    return False\n")))
def panel_layouts(m, rng):
    import subprocess
    with folder() as x:
        m.ROOT, m.PLAN = Path(x), "p"
        (m.ROOT / "ops/plans").mkdir(parents=True)
        m.RUN, m.TRAIN_DONE, m._running = m.ROOT / "run", m.ROOT / "done", lambda *a, **k: False
        for setup in (None, "", "data/derived/layouts-dj/human-train.json", "data/derived/layouts-dj/library.json", "human-train.json.bak"):
            (m.ROOT / "ops/plans/p.json").write_text(json.dumps(dict(args={} if setup is None else dict(setup_policy=setup))), encoding="utf-8")
            with patch.object(subprocess, "Popen") as started, patch("tkinter.messagebox.showwarning"):
                m.start_training()
            assert started.called == str(setup).endswith("human-train.json"), f"setup {setup!r}: {'started' if started.called else 'refused'}"


FOUND = "subprocess.Popen([PY, '-X', 'utf8', str(SERVICE), PLAN]"


@prop("panel-uses-console-python", "a panel opened from the desktop (pythonw) starts its helpers with python.exe: no windows pop up, and the panel finds them again",
      lambda: source(PANEL), lambda: source(PANEL, (FOUND, FOUND.replace("PY", "sys.executable", 1))))
def console_python(m, rng):
    import subprocess
    with folder() as x:
        m.RUN, m.TRAIN_DONE, m.PANEL_LOG = Path(x) / "run", Path(x) / "done", Path(x) / "log"
        m._running, m.refused = (lambda *a, **k: False), (lambda: False)
        with patch.object(sys, "executable", str(Path(sys.executable).with_name("pythonw.exe"))), patch.object(subprocess, "Popen") as started:
            m.start_training()
            m.start_panel()
        calls = started.call_args_list
        for c in calls:
            if c.kwargs.get("stdout"):
                c.kwargs["stdout"].close()
    names = [Path(c.args[0][0]).name.lower() for c in calls]
    assert names == ["python.exe"] * 2, f"started {names}, but the panel looks only for python.exe"
    assert all(c.kwargs.get("creationflags", 0) & 0x08000000 for c in calls), "a helper opens a window"


AWAKE = "    keep_awake(True)\n"


@prop("stays-awake", "Windows may not fall asleep while an unattended run is going, and may again afterwards", lambda: source(TOOLS / "djservice.py"),
      lambda: source(TOOLS / "djservice.py", (AWAKE, "")))
def awake(m, rng):
    ask = ctypes.windll.kernel32.SetThreadExecutionState
    ask.restype = ctypes.c_uint32
    held = []

    def over(run):
        held.append(ask(0x80000000))      # returns what was asked for until now
        ask(held[-1])
        return True
    with folder() as x:
        m.BASE, m.session_over = Path(x), over
        (m.BASE / "r").mkdir()
        m.main("r")
        after = ask(0x80000000)
        assert held and held[0] & 1, "the machine may sleep during the run"
        assert not after & 1 and (m.BASE / "r.done").read_text(encoding="utf-8").strip() == "session end"
    for f in (TOOLS / "generation.py", P3B / "search_match.py"):   # the other runs that go on for hours
        assert "SetThreadExecutionState(0x80000000 | 0x00000001)" in f.read_text(encoding="utf-8"), f"{f.name} lets Windows sleep"


@prop("crashed-evaluation-is-replayed", "an evaluation killed from outside is played again, on the same deals; one that never works still stops the run",
      lambda: source(LOOP), lambda: source(LOOP, ("in (0, 60, None):", "in (0, None):")), rejects=(RuntimeError, AssertionError))
def replayed(m, rng):
    for crashes in (0, 1, 2):
        n, asked, want = int(rng.integers(2, 8)), [], []

        def spawn(cmd, path, env=None):
            asked.append(cmd[5:9])
            text = rows(want)
            Path(path).write_text(text[: len(text) // 2] if len(asked) <= crashes else text + json.dumps(dict(stage="eval_dj")) + "\n", encoding="utf-8")
            return type("P", (), {"wait": lambda self: int(len(asked) <= crashes)})()
        want[:] = rng.integers(0, 2, 2 * n)
        with folder() as d, patch.object(m.s16, "spawn", spawn), patch.object(m.time, "sleep", lambda t: None):
            m.OUT = Path(d)
            if crashes == 2:
                try:
                    m.scores("a", "b", n, 5, "t")
                except RuntimeError:
                    continue
                raise AssertionError("a run that never works was accepted")
            got = m.scores("a", "b", n, 5, "t")
            assert got == [(want[2 * i] + want[2 * i + 1]) / 2 for i in range(n)], "wrong or half results"
            assert len(asked) == crashes + 1 and len(set(map(tuple, asked))) == 1, "not the same deals"


REGISTER = TOOLS / "approved.py"
NO_TEST = "    if it['status'] == 'pending' and not it.get('done_when'):\n"


def register(m, d, items):
    m.REG = Path(d) / "approved.json"
    m.REG.write_text(json.dumps(dict(items=items)), encoding="utf-8")
    m.run = lambda cmd: cmd == "pass"


@prop("no-compute-without-finish-test", "an agreed direction without a test that says when it is done gets no compute", lambda: source(REGISTER),
      lambda: source(REGISTER, (NO_TEST, "    if False:\n")))
def finish_test_first(m, rng):
    with folder() as d, contextlib.redirect_stdout(io.StringIO()):
        for _ in range(50):
            it = dict(id="A", status=str(rng.choice(["pending", "enforced", "done"])), due="2026-12-29", **({"done_when": ["pass"]} if rng.random() < .5 else {}))
            register(m, d, [it])
            assert (m.ready("A") == 0) == (it["status"] != "pending" or "done_when" in it), it
            assert m.ready("B") == 1


@prop("done-means-tests-pass", "a direction is marked done only by its own finish tests, all of them", lambda: source(REGISTER),
      lambda: source(REGISTER, ("    if left:\n        return 1\n", "")))
def done_by_tests(m, rng):
    with folder() as d, contextlib.redirect_stdout(io.StringIO()):
        for _ in range(50):
            tests = [str(x) for x in rng.choice(["pass", "fail"], p=[.7, .3], size=int(rng.integers(1, 4)))]
            register(m, d, [dict(id="A", status="pending", due="2026-12-29", done_when=tests), dict(id="B", status="pending", due="2026-12-29")])
            code, now = m.finish("A"), json.loads(m.REG.read_text(encoding="utf-8"))["items"]
            ok = "fail" not in tests
            assert (code == 0) == (now[0]["status"] == "done") == ("finished" in now[0]) == ok and now[1]["status"] == "pending", tests
