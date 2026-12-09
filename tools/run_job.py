"""Run a deterministic block job. Heavy invocations go through tools/cpu_lock.py.

The JSON spec contains program, sha256, sources (tracked paths), optional
pins (path to SHA-256), command (argv after program), blocks (seed/start/stop
integers), output_dir, heartbeat (basename), timeout_seconds, idle_seconds,
retries, min_free_bytes, max_isolation_rate, max_consecutive_failures and
canary_every. Command arguments can reference {seed}, {start}, {stop},
{output} and {heartbeat}. Each child writes its artifact to {output} and
periodically replaces {heartbeat} with JSON {"completed": integer}.
"""

import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep


ROOT = Path(__file__).resolve().parents[1]
SHA256 = re.compile(r"[0-9a-f]{64}")


class JobError(Exception):
    pass


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def encoded(record):
    return (json.dumps(record, sort_keys=True, allow_nan=False) + "\n").encode("ascii")


def atomic(path, record):
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as stream:
        stream.write(encoded(record))
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)


def append(path, record):
    with path.open("ab") as stream:
        stream.write(encoded(record))
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def exclusive(path):
    with path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def validate(spec):
    for key in ("canary_every", "max_consecutive_failures", "retries", "min_free_bytes"):
        if type(spec[key]) is not int or spec[key] < int(key in ("canary_every", "max_consecutive_failures")):
            raise JobError("invalid integer limit")
    for key in ("timeout_seconds", "idle_seconds", "max_isolation_rate"):
        if type(spec[key]) not in (float, int) or not math.isfinite(spec[key]) or spec[key] < 0:
            raise JobError("invalid watchdog or isolation limit")
    if not 0 < spec["idle_seconds"] <= spec["timeout_seconds"] or spec["max_isolation_rate"] > 1:
        raise JobError("invalid watchdog or isolation limit")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.json", spec["heartbeat"]):
        raise JobError("invalid heartbeat basename")
    if not spec["blocks"] or not isinstance(spec["blocks"], list):
        raise JobError("no blocks")
    for block in spec["blocks"]:
        if (set(block) != {"seed", "start", "stop"} or any(type(x) is not int for x in block.values())
                or block["start"] < 0 or block["start"] >= block["stop"]):
            raise JobError("invalid block coordinates")
    command = spec["command"]
    if (not isinstance(command, list) or any(not isinstance(arg, str) for arg in command)
            or "{output}" not in command or "{heartbeat}" not in command):
        raise JobError("command must receive output and heartbeat paths")


def pinned(spec):
    program = (ROOT / spec["program"]).resolve()
    sources = [(ROOT / source).resolve() for source in spec["sources"]]
    if program.suffix == ".py":
        sources.append(program)
    if not sources or any(not source.is_relative_to(ROOT) or source == ROOT for source in sources):
        raise JobError("program needs tracked source paths")
    paths = [source.relative_to(ROOT).as_posix() for source in sources]
    for args in (["ls-files", "--error-unmatch"], ["status", "--porcelain", "--untracked-files=all"]):
        result = subprocess.run(["git", "--literal-pathspecs", *args, "--", *paths], cwd=ROOT, capture_output=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or (args[0] == "status" and result.stdout):
            raise JobError("program source is untracked or has uncommitted changes")
    pins = {program: spec["sha256"]}
    for path, expected in spec.get("pins", {}).items():
        resolved = (ROOT / path).resolve()
        if resolved in pins:
            raise JobError("duplicate pinned path")
        pins[resolved] = expected
    for path, expected in pins.items():
        if not SHA256.fullmatch(expected) or not path.is_file() or digest(path) != expected:
            raise JobError("pinned program or input SHA-256 mismatch")
    return [sys.executable, str(program)] if program.suffix == ".py" else [str(program)]


def free_space(directory, minimum):
    if shutil.disk_usage(directory).free < minimum:
        raise JobError("disk free space below minimum")


@contextmanager
def windows_job():
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
                    ("flags", wintypes.DWORD), ("min_memory", ctypes.c_size_t), ("max_memory", ctypes.c_size_t),
                    ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateJobObjectW
    create.argtypes, create.restype = [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE
    configure = kernel.SetInformationJobObject
    configure.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    assign = kernel.AssignProcessToJobObject
    assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = create(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not configure(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):  # JobObjectExtendedLimitInformation
            raise ctypes.WinError(ctypes.get_last_error())

        def assign_child(process):
            if not assign(job, int(process._handle)):
                raise ctypes.WinError(ctypes.get_last_error())

        yield assign_child
    finally:
        kernel.CloseHandle(job)


@contextmanager
def child(argv):
    stdio = dict(cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if os.name == "nt":
        # Delay the real program until the launcher is confined to the job.
        launcher = ("import subprocess,sys;"
                    "sys.exit(subprocess.call(sys.argv[1:],stdin=subprocess.DEVNULL)"
                    " if sys.stdin.buffer.read(1)==b'1' else 2)")
        # No console window: detached workers would otherwise open one per block.
        with subprocess.Popen([sys.executable, "-c", launcher, *argv], stdin=subprocess.PIPE,
                              creationflags=subprocess.CREATE_NO_WINDOW, **stdio) as process:
            try:
                with windows_job() as assign:
                    assign(process)
                    process.stdin.write(b"1")
                    process.stdin.close()
                    yield process
            finally:
                process.stdin.close()
                process.wait(timeout=15)
    else:
        with subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True, **stdio) as process:
            try:
                yield process
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=15)


def progress(path):
    try:
        with path.open("rb") as stream:
            record = json.loads(stream.read(1024))
        value = record["completed"]
        return value if type(value) is int else 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def monitor(process, beat, spec, directory):
    started = advanced = monotonic()
    completed = 0
    while process.poll() is None:
        now = monotonic()
        free_space(directory, spec["min_free_bytes"])
        count = progress(beat)
        if count > completed:
            completed, advanced = count, now
        if now - started >= spec["timeout_seconds"]:
            return "timeout"
        if now - advanced >= spec["idle_seconds"]:
            return "heartbeat"
        sleep(min(0.1, spec["idle_seconds"] / 4))
    return "exit"


def redact_stderr(descriptor, error):
    with os.fdopen(descriptor, "rb") as stream:
        while stream.read(4096):
            error["error_tail"] = "[redacted]"


def attempt(spec, command, block, directory, destination=None, expected=None):
    free_space(directory, spec["min_free_bytes"])
    with TemporaryDirectory(prefix="attempt-", dir=directory) as scratch:
        scratch = Path(scratch)
        output, beat = scratch / "result.part", scratch / spec["heartbeat"]
        argv = command + [arg.format_map(dict(block, output=output, heartbeat=beat)) for arg in spec["command"]]
        error = dict(error_tail="")
        reader = None
        try:
            with child(argv) as process:
                reader = Thread(target=redact_stderr, args=(os.dup(process.stderr.fileno()), error), daemon=True)
                reader.start()
                reason = monitor(process, beat, spec, directory)
        finally:
            if reader is not None:
                reader.join()
        error.update(reason=reason, exit_code=process.returncode)
        free_space(directory, spec["min_free_bytes"])
        if reason != "exit" or process.returncode or not output.is_file() or output.is_symlink():
            if reason == "exit" and not process.returncode:
                error["reason"] = "missing artifact"
            return None, error
        checksum = digest(output)
        if expected is not None and expected != checksum:
            raise JobError("sealed block differs on rerun")
        if destination is not None:
            with output.open("r+b") as stream:
                os.fsync(stream.fileno())
            output.replace(destination)
        return checksum, None


def seals(manifest, count):
    artifacts, canaries = {}, set()
    if manifest.exists():
        with manifest.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    raise JobError("incomplete manifest record")
                row = json.loads(line)
                index = row["index"]
                if type(index) is not int or not 0 <= index < count or not SHA256.fullmatch(row["sha256"]):
                    raise JobError("invalid manifest record")
                if row.get("canary"):
                    canaries.add(index)
                else:
                    if index in artifacts and artifacts[index] != row["sha256"]:
                        raise JobError("conflicting sealed block hashes")
                    artifacts[index] = row["sha256"]
    return artifacts, canaries


def run_blocks(spec, command, directory):
    manifest = directory / "manifest.jsonl"
    blocks = spec["blocks"]
    artifacts, canaries = seals(manifest, len(blocks))
    good = skipped = isolated = streak = 0
    for index, block in enumerate(blocks):
        free_space(directory, spec["min_free_bytes"])
        output = directory / f"block-{index:06d}.bin"
        expected = artifacts.get(index)
        if expected and output.is_file() and digest(output) == expected:
            checksum = expected
            skipped += 1
        else:
            for _ in range(spec["retries"] + 1):
                checksum, error = attempt(spec, command, block, directory, output, expected)
                if checksum:
                    append(manifest, dict(index=index, sha256=checksum))
                    artifacts[index] = checksum
                    break
            if not checksum:
                append(directory / "quarantine.jsonl", dict(index=index, **block, **error))
                isolated += 1
                streak += 1
                if isolated / (index + 1) > spec["max_isolation_rate"] or streak >= spec["max_consecutive_failures"]:
                    raise JobError("block failure circuit opened")
                continue
        streak = 0
        good += 1
        if good % spec["canary_every"] == 0 and index not in canaries:
            canary = next(i for i in range(index + 1) if i in artifacts and
                          (directory / f"block-{i:06d}.bin").is_file() and
                          digest(directory / f"block-{i:06d}.bin") == artifacts[i])
            seal, _ = attempt(spec, command, blocks[canary], directory, expected=artifacts[canary])
            if not seal:
                raise JobError("sealed canary failed to rerun")
            append(manifest, dict(index=index, canary=canary + 1, sha256=seal))
    return dict(sealed=good, skipped=skipped, isolated=isolated)


def run(spec):
    validate(spec)
    command = pinned(spec)
    directory = (ROOT / spec["output_dir"]).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    with exclusive(directory / "job.lock"):
        identity = directory / "job.json"
        fingerprint = sha256(encoded({key: value for key, value in spec.items() if key != "output_dir"})).hexdigest()
        if identity.exists() and json.loads(identity.read_bytes()) != {"sha256": fingerprint}:
            raise JobError("job spec changed")
        try:
            free_space(directory, spec["min_free_bytes"])
            if not identity.exists():
                atomic(identity, dict(sha256=fingerprint))
            return run_blocks(spec, command, directory)
        except JobError as issue:
            atomic(directory / "problem.json", dict(reason=str(issue)))
            raise


class LearningGate:
    """Callbacks checkpoint(generation), evaluate(checkpoint), restore(checkpoint)."""

    def __init__(self, max_drop):
        if not math.isfinite(max_drop) or max_drop < 0:
            raise ValueError("invalid rollback threshold")
        self.max_drop = max_drop
        self.accepted = None
        self.previous = self.best = -math.inf
        self.stalled = 0

    def finish(self, generation, checkpoint, evaluate, restore):
        if self.stalled >= 3:
            raise JobError("learning stopped")
        candidate = checkpoint(generation)
        score = evaluate(candidate)
        if not math.isfinite(score):
            raise JobError("invalid judgment score")
        rollback = score < self.previous - self.max_drop
        if rollback:
            restore(self.accepted)
        else:
            self.accepted, self.previous = candidate, score
        if score > self.best:
            self.best, self.stalled = score, 0
        else:
            self.stalled += 1
        return dict(rollback=rollback, stop=self.stalled == 3, score=score)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    args = parser.parse_args()
    try:
        result = run(json.loads(args.spec.read_bytes()))
    except JobError as issue:
        parser.exit(2, f"job stopped: {issue}\n")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as issue:
        parser.exit(2, f"job stopped: {type(issue).__name__}\n")
    print(json.dumps(result, sort_keys=True))
    return int(result["isolated"] > 0)


if __name__ == "__main__":
    sys.exit(main())
