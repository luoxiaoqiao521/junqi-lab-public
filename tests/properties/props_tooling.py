"""Command-line tools: what is recorded, what is run, what is allowed out."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

import numpy as np

from base import TOOLS, prop, source

LOCK, RUNQ, PUBLISH = TOOLS / "cpu_lock.py", TOOLS / "runq.py", TOOLS / "publish_check.py"
REDACT = "        command = cwd = '[redacted]'\n"


@prop("private-paths-only-hidden-in-logs", "a command that names private data runs unchanged; only the records hide the path", lambda: source(LOCK),
      lambda: source(LOCK, (REDACT, REDACT + "        argv = ['[redacted]']\n")), rejects=(AssertionError, OSError))
def redaction(m, rng):
    with tempfile.TemporaryDirectory() as x:
        for i, secret in enumerate(["data/derived/x.npz", "data\\raw\\game.jgs", "plain/file.txt"]):
            lock, out = Path(x) / f"{i}/cpu.lock", Path(x) / f"{i}/out"
            lock.mkdir(parents=True)
            code = "import sys,shutil; open(sys.argv[2],'w').write(sys.argv[1]); shutil.copy(sys.argv[3], sys.argv[2]+'.owner')"
            try:
                m.run_locked(lock, [sys.executable, "-c", code, secret, str(out), str(lock / "owner.json")])
            except SystemExit as e:
                assert e.code == 0
            assert out.read_text() == secret, "the command did not get its real argument"
            logs = Path(str(out) + ".owner").read_text(encoding="utf-8") + (lock.parent / "cpu_lock_holds.jsonl").read_text(encoding="utf-8")
            name = secret.replace("\\", "/").split("/")[-1]
            assert (name in logs) == (i == 2), f"{secret}: {'hidden' if i == 2 else 'written to the log'}"
            assert not lock.exists(), "the lock was left behind"


NEXT = "        return False\n    return True\n\n\ndef hold_report"


@prop("first-come-first-served", "the machine lock goes to the process that has waited longest; dead ones are skipped", lambda: source(LOCK),
      lambda: source(LOCK, (NEXT, NEXT.replace("False", "True", 1))))
def queue_order(m, rng):
    for _ in range(15):
        with tempfile.TemporaryDirectory() as x:
            q, pids = Path(x), [int(p) for p in rng.permutation(np.arange(100, 999))[:int(rng.integers(3, 9))]]
            living = {p for p in pids if rng.random() < .6} | set(pids[-2:])
            tickets = {p: q / f"{int(t):020d}-{p}" for p, t in zip(pids, rng.permutation(10 ** 6)[:len(pids)])}
            for t in tickets.values():
                t.touch()
            m.alive = lambda pid: pid in living
            order = sorted(living, key=lambda p: tickets[p].name)
            for p in order:
                assert [o for o in order if tickets[o].exists() and m.my_turn(q, tickets[o])] == [p], "somebody jumped the queue"
                tickets[p].unlink()


@prop("rows-per-case", "a job that writes several lines per case is complete when all of them are there, and not before", lambda: source(RUNQ),
      lambda: source(RUNQ, (" * j.get('lines_per', 1)", "")))
def rows_per_case(m, rng):
    with tempfile.TemporaryDirectory() as x:
        d = m.ROOT = Path(x)
        for i in range(2):
            cases, per, short = int(rng.integers(2, 9)), int(rng.integers(2, 10)), i % 2
            (d / "in").write_text("x\n" * cases)
            job = dict(id=f"j{i}", cmd=["python", "-c", f"print('y\\n' * {cases * per - short}, end='')"], out=str(d / f"o{i}"), lines_of=str(d / "in"), lines_per=per)
            plan = dict(name="q", question="q", decides=dict(a="b"), power=dict(effect=1, sd=1, n=9), budget_minutes=1, threads=1, jobs=[job])
            (d / "q.json").write_text(json.dumps(plan))
            with contextlib.redirect_stdout(io.StringIO()):
                m.wave(d / "q.json", {job["id"]}, 0)
            assert m.state(job) == ("failed" if short else "done"), f"{cases} cases x {per} lines, {short} missing: {m.state(job)}"


BOM = "DENYLIST.read_text(encoding='utf-8-sig')"


@prop("first-private-term-counts", "every private term is found before publishing, also the first one of a list saved by Notepad (which adds a hidden mark)",
      lambda: source(PUBLISH), lambda: source(PUBLISH, (BOM, BOM.replace("-sig", ""))))
def private_terms(m, rng):
    letters = list("abcdefghijkmnpqrstuvwxyz山水风云星月")
    for mark in ("utf-8-sig", "utf-8"):
        with tempfile.TemporaryDirectory() as x:
            d = Path(x)
            terms = ["".join(rng.choice(letters, size=int(rng.integers(5, 9)))) for _ in range(6)]
            m.DENYLIST = d / "list.txt"
            m.DENYLIST.write_text("\n".join(terms) + "\n", encoding=mark)
            (d / "files").mkdir()
            for i, t in enumerate(terms):
                (d / "files" / f"{i}.txt").write_text(f"x\n，{t}。\n" if rng.random() < .5 else f"({t})", encoding="utf-8")
            (d / "files/none.txt").write_text("nothing here", encoding="utf-8")
            hits = m._python_scan(d / "files", m.denylist(), sorted((d / "files").iterdir()))
            assert set(hits) == {f"{i}.txt" for i in range(len(terms))}, f"{len(terms) - len(hits)} of {len(terms)} terms were missed"
            assert m.find_terms(d / "files", m.denylist()) == hits, "the fast search and the plain one disagree"


@prop("failed-scan-is-not-clean", "if the text search cannot run, the publish check stops; it never reports or remembers the files as clean",
      lambda: source(PUBLISH), lambda: source(PUBLISH, ("out.returncode not in (0, 1)", "False")))
def failed_scan(m, rng):
    with tempfile.TemporaryDirectory() as x:
        d = Path(x)
        (d / "files").mkdir()
        (d / "files/a.txt").write_text("the secretname is here", encoding="utf-8")
        (d / "rg.cmd").write_text(f"@exit /b {int(rng.integers(2, 200))}\n")
        with mock.patch.dict(os.environ, JUNQI_RG=str(d / "rg.cmd")):
            try:
                found = m.find_terms(d / "files", ["secretname"])
            except SystemExit:
                return
    assert found, "the search failed and the file was called clean"


@prop("clean-list-follows-the-terms", "a file found clean once is searched again as soon as the list of private terms changes, and a hit is reported every time",
      lambda: source(PUBLISH), lambda: source(PUBLISH, ("hashlib.sha256('\\0'.join(terms).encode() + ", "hashlib.sha256(")))
def clean_list(m, rng):
    git = lambda *c: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *c], cwd=d / "repo", check=True, capture_output=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as x:
        d = Path(x)
        (d / "repo").mkdir()
        m.DENYLIST, m.CLEAN = d / "terms.txt", d / "clean.txt"
        word = "".join(rng.choice(list("abcdefghijkmnpqrstuvwxyz"), size=9))
        (d / "repo/a.txt").write_text(f"said {word} yesterday", encoding="utf-8")
        git("init", "-q")
        git("add", "a.txt")
        git("commit", "-q", "-m", "x")

        def passes(*terms):
            m.DENYLIST.write_text("\n".join(terms), encoding="utf-8")
            with mock.patch.object(m.sys, "argv", ["x", "--repo", str(d / "repo")]), contextlib.redirect_stdout(io.StringIO()):
                try:
                    m.main()
                except SystemExit:
                    return False
            return True
        assert passes("otherword") and passes("otherword"), "a clean repository was refused"
        assert not passes("otherword", word), "a new private term was not searched for in files already seen"
        assert not passes("otherword", word), "the second run forgot the hit"


@prop("checks-of-one-tool-in-order", "approved.py runs checks side by side, but never two of the same tool at once, and reports the same results as one by one",
      lambda: source(TOOLS / "approved.py"), lambda: source(TOOLS / "approved.py", ("script.group() if script and ' -c ' not in c else c", "c")))
def lanes(m, rng):
    with tempfile.TemporaryDirectory() as x:
        d = Path(x)
        for tool in "ab":
            (d / f"{tool}.py").write_text("import sys,time,os\np=__file__+'.busy'\nsys.exit(9) if os.path.exists(p) else open(p,'w').close()\n"
                                          "time.sleep(.15)\nos.remove(p)\nsys.exit(int(sys.argv[1]))\n")
        m.ROOT = d
        cmds = [f"python {t}.py {int(rng.integers(2))} {i}" for i in range(4) for t in "ab"]
        got = m.run_all(cmds + cmds[:3])
        assert got == {c: c.split()[2] == "0" for c in cmds}, "two checks of the same tool ran at the same time"


@prop("no-half-written-state", "a state file is always the old or the new version, whole: also when the writer is killed or somebody is reading it",
      lambda: source(TOOLS / "safe_file.py"), lambda: source(TOOLS / "safe_file.py", ("open(part, \"w\"", "open(path, \"w\"")), rejects=(AssertionError, OSError, ValueError))
def whole_files(m, rng):
    with tempfile.TemporaryDirectory() as x:
        f, text = Path(x) / "state.json", lambda k: json.dumps(dict(k=k, pad="状" * int(rng.integers(1, 5000))), ensure_ascii=False)
        m.write_text(f, text(0))
        for k in range(1, 6):
            before = f.read_text(encoding="utf-8")
            with mock.patch.object(m.os, "fsync", side_effect=KeyboardInterrupt):  # killed after the text went out, before it was finished
                try:
                    m.write_text(f, text(-k)[: int(rng.integers(5, 400))])
                except KeyboardInterrupt:
                    pass
            assert f.read_text(encoding="utf-8") == before, "a killed writer damaged the file"
            assert not list(Path(x).glob("*.part")), "leftovers"
            with open(f, encoding="utf-8") as reader:  # a reader holds the file for a moment
                threading.Timer(.1, reader.close).start()
                m.write_text(f, text(k))
            assert json.loads(f.read_text(encoding="utf-8"))["k"] == k
