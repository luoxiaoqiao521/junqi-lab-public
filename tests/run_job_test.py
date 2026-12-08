"""Fault injection for the deterministic block runner."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_job


CHILD = r"""
import json, pathlib, subprocess, sys, time
mode, seed, output, heartbeat = sys.argv[1:]
output, heartbeat = map(pathlib.Path, (output, heartbeat))
if mode == 'tree':
    marker = output.parents[1] / 'escaped'
    subprocess.Popen([sys.executable, '-c',
                      'import pathlib,sys,time; time.sleep(2); pathlib.Path(sys.argv[1]).touch()', str(marker)],
                     close_fds=True)
    while True:
        heartbeat.write_text('{"completed":1}')
        time.sleep(.05)
if mode == 'timeout':
    n = 0
    while True:
        n += 1
        heartbeat.write_text(json.dumps(dict(completed=n)))
        time.sleep(.05)
if mode in ('crash', 'partial') and seed == '0':
    if mode == 'partial':
        output.write_text('partial')
    sys.stderr.write('synthetic-private-name')
    sys.exit(7)
if mode == 'retry' and not (output.parents[1] / 'attempted').exists():
    (output.parents[1] / 'attempted').touch()
    sys.exit(8)
output.write_text(str(time.time_ns()) if mode == 'nondeterministic' else seed)
"""


class RunnerTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name)
        mock = patch.object(run_job, "ROOT", root)
        mock.start()
        self.addCleanup(mock.stop)
        self.child = root / "child.py"
        self.child.write_text(CHILD, encoding="ascii")
        for argv in (["init", "-q"], ["add", "child.py"],
                     ["-c", "user.email=local@example.invalid", "-c", "user.name=Fixture",
                      "commit", "-qm", "fixture"]):
            subprocess.run(["git", *argv], cwd=root, check=True, capture_output=True)

    def spec(self, mode="ok", location="out", count=1, **overrides):
        return dict(dict(program="child.py", sha256=run_job.digest(self.child), sources=["child.py"],
                         command=[mode, "{seed}", "{output}", "{heartbeat}"],
                         blocks=[dict(seed=i, start=i, stop=i+1) for i in range(count)],
                         output_dir=location, heartbeat="progress.json", timeout_seconds=5, idle_seconds=2,
                         retries=0, min_free_bytes=0, max_isolation_rate=1, max_consecutive_failures=5,
                         canary_every=100), **overrides)

    def read(self, name):
        return json.loads((self.root / "out" / name).read_bytes())

    def test_hung_process_tree_with_stale_progress(self):
        result = run_job.run(self.spec("tree", idle_seconds=.6))
        self.assertEqual(result["isolated"], 1)
        self.assertEqual(self.read("quarantine.jsonl")["reason"], "heartbeat")
        sleep(2.1)
        self.assertFalse((self.root / "out/escaped").exists())

    def test_advancing_progress_still_obeys_deadline(self):
        result = run_job.run(self.spec("timeout", idle_seconds=.6, timeout_seconds=1))
        self.assertEqual(result["isolated"], 1)
        self.assertEqual(self.read("quarantine.jsonl")["reason"], "timeout")

    def test_crash_and_half_written_output(self):
        for mode in ("crash", "partial"):
            with self.subTest(mode=mode):
                result = run_job.run(self.spec(mode, location=mode, count=2, retries=1))
                directory = self.root / mode
                self.assertEqual(result["isolated"], 1)
                self.assertFalse((directory / "block-000000.bin").exists())
                self.assertEqual((directory / "block-000001.bin").read_text(), "1")
                row = json.loads((directory / "quarantine.jsonl").read_bytes())
                self.assertEqual((row["seed"], row["exit_code"], row["error_tail"]), (0, 7, "[redacted]"))

    def test_retry_recovers(self):
        self.assertEqual(run_job.run(self.spec("retry", retries=1))["sealed"], 1)
        self.assertFalse((self.root / "out/quarantine.jsonl").exists())

    def test_canary_detects_nondeterminism(self):
        with self.assertRaisesRegex(run_job.JobError, "differs"):
            run_job.run(self.spec("nondeterministic", canary_every=1))
        self.assertIn("differs", self.read("problem.json")["reason"])

    def test_disk_limits_before_and_during_child(self):
        with self.assertRaisesRegex(run_job.JobError, "disk"):
            run_job.run(self.spec(min_free_bytes=10**30))
        self.assertFalse((self.root / "out/manifest.jsonl").exists())
        before, after = [type("Disk", (), {"free": value}) for value in (10, 0)]
        with patch.object(run_job.shutil, "disk_usage", side_effect=[before]*3+[after]):
            with self.assertRaisesRegex(run_job.JobError, "disk"):
                run_job.run(self.spec("tree", location="during", min_free_bytes=5))
        self.assertFalse((self.root / "during/manifest.jsonl").exists())

    def test_hash_and_dirty_sources(self):
        with self.assertRaisesRegex(run_job.JobError, "SHA-256"):
            run_job.run(self.spec(sha256="0"*64))
        with self.child.open("a", encoding="ascii") as stream:
            stream.write("\n# Changed locally\n")
        with self.assertRaisesRegex(run_job.JobError, "uncommitted"):
            run_job.run(self.spec())
        self.assertFalse((self.root / "out").exists())

    def test_circuit_breakers(self):
        for mode, limits in (("rate", dict(max_isolation_rate=.4)),
                             ("streak", dict(max_consecutive_failures=1))):
            with self.subTest(mode=mode):
                folder = self.root / mode
                with self.assertRaisesRegex(run_job.JobError, "circuit"):
                    run_job.run(self.spec("crash", mode, count=2, **limits))
                self.assertFalse((folder / "block-000001.bin").exists())
                self.assertEqual(json.loads((folder / "problem.json").read_bytes())["reason"],
                                 "block failure circuit opened")

    def test_resume_matches_single_run_and_repairs_corruption(self):
        spec = self.spec(count=4, canary_every=2)
        original = run_job.attempt

        def interrupted(spec, command, block, *args, **kwargs):
            if block["seed"] == 2:
                raise KeyboardInterrupt
            return original(spec, command, block, *args, **kwargs)

        with patch.object(run_job, "attempt", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                run_job.run(spec)
        self.assertEqual(run_job.run(spec)["skipped"], 2)
        clean = self.root / "clean"
        run_job.run(dict(spec, output_dir=str(clean)))
        for name in ["job.json", "manifest.jsonl", *(f"block-{i:06d}.bin" for i in range(4))]:
            self.assertEqual((self.root / "out" / name).read_bytes(), (clean / name).read_bytes())
        (self.root / "out/block-000001.bin").write_text("corrupt")
        (self.root / "out/block-000002.bin").unlink()
        self.assertEqual(run_job.run(spec)["skipped"], 2)
        for i in range(4):
            self.assertEqual((self.root / f"out/block-{i:06d}.bin").read_bytes(), str(i).encode())

    def test_learning_checkpoint_rollback_and_three_stalls(self):
        gate = run_job.LearningGate(.1)
        scores = [.9, 1., .95, .8, .97]
        restores = []
        results = [gate.finish(i, int, scores.__getitem__, restores.append) for i in range(5)]
        self.assertEqual(restores, [2])
        self.assertEqual([row["stop"] for row in results], [False]*4 + [True])
        self.assertTrue(results[3]["rollback"])
        with self.assertRaisesRegex(run_job.JobError, "stopped"):
            gate.finish(5, int, scores.__getitem__, restores.append)


if __name__ == "__main__":
    unittest.main(verbosity=2)
