"""CS1 on Windows. Run under python tools/cpu_lock.py -- after the ticket build."""
import argparse
import filecmp
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env
from frozen_gates import frozen_gates

BASE = "6d4f9e72460f27b3ac14fe79d92cee262e2e0a57"
WORK = ROOT / "build/cs1"
PROBE = ROOT / "tests/cs1"
SEARCH = ROOT / "config/v5-search.json"
HEADERS = ["sim/" + name + ".h" for name in ("v5_search", "visible_terminal", "config", "log", "settlement")]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(name):
    work = WORK / name
    work.mkdir(parents=True, exist_ok=True)
    src, probe = ROOT, PROBE
    flags = [*FLAGS, "/O2", "/MT", "/MP"]
    if name == "after":
        flags.append("/DCS1_CANDIDATE")
    else:
        # Each translation unit, including V5's inline functions, sees the opening moves.h.
        src, probe = work, work / "tests/cs1"
        blob = subprocess.check_output(["git", "archive", "--format=zip", BASE, "core", "observe", *HEADERS], cwd=ROOT)
        with ZipFile(BytesIO(blob)) as archive:
            archive.extractall(src)
        shutil.copytree(PROBE, probe, dirs_exist_ok=True)
    if name == "profile":
        flags.extend(["/DCS1_PROFILE", f"/I{probe}"])
        path = src / "core/state.cpp"
        text = '#include "profile.h"\n' + path.read_text(encoding="utf8")
        for function, counter in (("StepInfo step(", "whole"), ("bool advance_turn(", "turn"), ("bool team_lost(", "lost")):
            require(text.count(function) == 1, f"missing profiling anchor {function}")
            start = text.index("{", text.index(function)) + 1
            text = text[:start] + " cs1::Timer timer{cs1::" + counter + "};" + text[start:]
        path.write_text(text, encoding="utf8")
    env = {k.upper(): v for k, v in compiler_env().items()}
    exe = work / "probe.exe"
    driver = shutil.which("cl.exe", path=env["PATH"])
    sources = [src / "core" / path.name for path in CORE]
    subprocess.run([driver, *flags, *sources, probe / "probe.cpp", f"/Fe:{exe}"], cwd=work, env=env, check=True)
    if name != "profile":
        objects = [p.stem + ".obj" for p in sources]
        subprocess.run([driver, *FLAGS, "/O2", "/MT", probe / "count.cpp", *objects, "probe.obj", "/Fe:count.exe"],
                       cwd=work, env=env, check=True)
    return exe


def run(exe, *args):
    return json.loads(subprocess.check_output([exe, *args], cwd=ROOT, timeout=600))


def measure(exe, count=200):
    row = run(exe, "search", str(count))
    roots = row.pop("roots")
    require(len(roots) == count and all(r["nodes"] == 20000 for r in roots), "wrong search panel or budget")
    row["nps"] = sum(r["nodes"] for r in roots) / row["seconds"]
    row["choices_sha256"] = sha256(json.dumps(roots, sort_keys=True).encode()).hexdigest()
    print(exe.parent.name, json.dumps(row), flush=True)
    return row, roots


def differential(engines):
    with TemporaryDirectory(dir=WORK) as folder:
        files = [Path(folder) / name for name in engines]
        rows = []
        for exe, path in zip(engines.values(), files, strict=True):
            row = run(exe.with_name("count.exe"), "trace", path)
            print(exe.parent.name, json.dumps(row), flush=True)
            require(row["states"] == 200000 and path.stat().st_size == row["states"] * row["record_bytes"],
                    "short differential trace")
            require(all(row[key] > 0 for key in ("skipped", "exhausted", "no_legal_move", "flags", "revealed")),
                    "missing retirement, skip, capture or reveal coverage")
            rows.append(row)
        require(filecmp.cmp(*files, shallow=False), "State or StepInfo bytes differ")
        before, after = [r.pop("allocations") for r in rows]
        require(rows[0] == rows[1] and before > 0 and after == 0, "coverage mismatch or step allocation")
        return dict(**rows[0], differences=0, trace_sha256=digest(files[0]),
                    allocations_per_step=[n / 200000 for n in (before, after)])


def speed(engines):
    rates = {name: [] for name in engines}
    reference = None
    for index in range(5):
        order = list(engines) if index % 2 == 0 else list(reversed(engines))
        for name in order:
            row, roots = measure(engines[name])
            if reference is None:
                reference = roots
            require(row["panel"] == 4978258198402104450 and roots == reference,
                    "V5 roots, moves, node counts, depths or values differ")
            rates[name].append(row["nps"])
    medians = {name: median(runs) for name, runs in rates.items()}
    gain = 100 * (medians["after"] / medians["before"] - 1)
    return dict(positions=len(reference), nodes_per_root=20000, choices_sha256=row["choices_sha256"],
                panel=row["panel"], rules_hash=row["rules_hash"], median_nps=medians, gain_pct=gain,
                verdict="no material gain" if gain < 5 else "material gain")


def verify(config):
    engines = {name: build(name) for name in ("before", "after")}
    diff = differential(engines)
    perf = speed(engines)
    frozen = frozen_gates()
    gates = {name: result["pass"] for name, result in frozen.items()}
    gates.update(differential=True, allocations=True, v5=True)
    hashes = {name: result["sha256"] for name, result in frozen.items() if "sha256" in result}
    print(json.dumps(dict(gates=gates, baseline=BASE, differential=diff, speed=perf, frozen_sha256=hashes,
                          search_sha256=digest(SEARCH), observation_sha256=digest(ROOT / "config/observation-full.json"),
                          layout_sha256=digest(ROOT / config["layout_library"])), sort_keys=True))
    if not all(gates.values()):
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    config = json.loads(SEARCH.read_bytes())
    expected = json.loads((ROOT / "config/ev-confirm-v5.json").read_bytes())
    require(type(config["nodes"]) is int and 1 <= config["nodes"] <= 20000000 and
            digest(ROOT / config["layout_library"]) == expected["layout_sha256"],
            "CS1 requires the V5 library and a valid product budget")
    if args.profile or args.pilot:
        row, _ = measure(build("profile"), 3 if args.pilot else 200)
        require(row["advance_pct"] + row["team_pct"] >= 20, "stop before implementation: under 20%")
    else:
        verify(config)


if __name__ == "__main__":
    main()
