"""Rebuild D1 at its historical source revision. Run each command under cpu_lock."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/bl"
SOURCE = BUILD / "d1-source"
REVISION = "7756a9d"
ARMS = ("t1-prior", "t1-none", "heuristic-3", "mixed")
DRAWS = (6, 191, 200, 12, 11, 46)
MISSED = (3, 184, 194, 8, 1, 0)
SOURCES = (*ARMS, "panel", "human")
PRIOR = "data/derived/c3-human-layout-prior/marginal.json"
ASSETS = (PRIOR, "data/derived/chain-h/teacher.jsonl.gz", "data/derived/chain-h/h1-aggregate.json",
          "build/private/grandmaster_v3.py")
VCVARS = Path("C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Auxiliary/Build/vcvars64.bat")
sys.path.insert(0,str(ROOT / "tools"))
from run_job import atomic, digest, run


def initialize():
    if not SOURCE.exists():
        SOURCE.mkdir(parents=True)
        with (BUILD / "d1-source.tar").open("xb") as archive:
            subprocess.run(["git", "archive", REVISION, "belief", "config", "core", "docs/review_inputs",
                            "observe", "sim", "strategy", "tests", "tools"], cwd=ROOT, stdout=archive, check=True)
        with tarfile.open(BUILD / "d1-source.tar") as archive:
            archive.extractall(SOURCE, filter="data")
        for relative in ASSETS:
            path = SOURCE / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, path)
        traces = SOURCE / "build/chain-h-t1-regenerated"
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(traces),
                        str(ROOT / "build/chain-h-t1-regenerated")], check=True, stdout=subprocess.DEVNULL)
    panel_seeds = SOURCE / "ops/iteration-panel-seeds.json"
    if not panel_seeds.exists():
        panel_seeds.parent.mkdir(exist_ok=True)
        panel_seeds.write_bytes(subprocess.check_output(
            ["git","show",f"{REVISION}:ops/iteration-panel-seeds.json"],cwd=ROOT))
    script = SOURCE / "build/compile-d1.cmd"
    for target, file in (("junqi", "sim/main.cpp"), ("d1_autopsy", "tests/d1/autopsy.cpp"),
                         ("c2_evidence_tests", "tests/c2_evidence_tests.cpp"),
                         ("p0_3b_certified_win", "tests/p0_3b_certified_win.cpp"),
                         ("decision_tie_audit", "tests/decision_tie_audit.cpp")):
        if (script.parent / f"{target}.exe").exists():
            continue
        command = (f'@call "{VCVARS}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
                   f'../core/board.cpp ../core/rules.cpp ../core/state.cpp ../core/layout.cpp ../{file} /Fe:{target}.exe')
        script.write_text(command+"\n",encoding="ascii")
        subprocess.run(["cmd", "/d", "/c", str(script)], cwd=script.parent, check=True)
    (SOURCE / "build/d1").mkdir(exist_ok=True)


def generate(offset, output, heartbeat):
    if offset not in range(0, 200, 20):
        raise ValueError("invalid block offset")
    sys.path.insert(0,str(SOURCE / "tests/d1"))
    import arena
    with TemporaryDirectory(dir=SOURCE / "build") as temporary:
        arena.WORK=Path(temporary)
        for index, source in enumerate(ARMS, 1):
            arena.generate(source,offset,20)
            atomic(Path(heartbeat),dict(completed=index))
        with ZipFile(output,"x") as archive:
            for source in ARMS:
                name=f"{source}-{offset:03d}.jsonl"
                archive.writestr(ZipInfo(name),(arena.WORK / name).read_bytes())


def regenerate(repetition):
    if repetition not in ("first", "second"):
        raise ValueError("invalid repetition")
    jobs = BUILD / f"d1-job-{repetition}"
    spec = dict(program="tests/bl/rebuild_d1.py",sha256=digest(Path(__file__)),
                sources=["tests/bl/rebuild_d1.py","tools/run_job.py"],
                pins={str(path):digest(path) for path in (SOURCE / "build/junqi.exe",
                      SOURCE / "tests/d1/arena.py", SOURCE / PRIOR)},
                blocks=[dict(seed=1700000+offset,start=offset,stop=offset+20) for offset in range(0,200,20)],
                command=["block","{start}","{output}","{heartbeat}"],output_dir=str(jobs),
                heartbeat="progress.json",timeout_seconds=4400,idle_seconds=1150,retries=1,
                min_free_bytes=536870912,max_isolation_rate=0,max_consecutive_failures=1,canary_every=20)
    result=run(spec)
    if result["sealed"]!=10 or result["isolated"]:
        raise ValueError("D1 regeneration has missing sealed blocks")
    directory=SOURCE / "build/d1"
    for index, offset in enumerate(range(0,200,20)):
        with ZipFile(jobs / f"block-{index:06d}.bin") as archive:
            for source in ARMS:
                name=f"{source}-{offset:03d}.jsonl"
                with (directory / name).open("xb") as output:
                    output.write(archive.read(name))
    seal(repetition)


def seal(repetition):
    directory = SOURCE / "build/d1"
    for depth in (6, 4):
        pending = [source for source in SOURCES if not (directory / f"{source}-depth{depth}-summary.jsonl").exists()]
        if pending:
            subprocess.run([sys.executable, "tests/d1/run.py", str(depth),*pending], cwd=SOURCE, check=True)
    primary = {}
    for source, draws, missed in zip(SOURCES, DRAWS, MISSED, strict=True):
        row = json.loads((directory / f"{source}-depth6-summary.jsonl").read_bytes())
        primary[source] = row
        outcomes = Counter({int(k): v for k, v in row["outcomes"].items()})
        expected = (632, 2) if source == "panel" else (913, 0) if source == "human" else (200, 0)
        if (sum(outcomes.values()), outcomes[3], outcomes[4], row["reasons"].get("missed_win",0)) != (
                expected[0], draws, expected[1], missed):
            raise ValueError(f"D1 historical aggregate differs for {source}")
    verify_aggregates(primary,directory)
    output = subprocess.check_output([sys.executable, "tests/d1/run.py", "verify"], cwd=SOURCE)
    verification = json.loads(output.splitlines()[-1])
    if not all(verification["gates"].values()):
        raise ValueError("D1 historical gates failed")
    (directory / "verification.json").write_text(json.dumps(verification, sort_keys=True), encoding="ascii")
    directory.rename(BUILD / f"d1-{repetition}")
    directory.mkdir()


def verify_aggregates(primary,directory):
    if (sum(row["probes"][0] for row in primary.values()),
        sum(row["probes"][3] for row in primary.values()),
        sum(row["reasons"].get("blocked",0) for row in primary.values()),
        primary["human"]["static_draws"]) != (3077,3077,0,8):
        raise ValueError("D1 historical availability or quiet draws differ")
    for depth, expected in ((6,((77,70),(137,79),(42,31))),(4,((77,14),(137,6),(42,8)))):
        for source, pair in zip(("panel","human","t1-prior"),expected,strict=True):
            row = json.loads((directory / f"{source}-depth{depth}-summary.jsonl").read_bytes())
            if tuple(row["probes"][:2])!=pair:
                raise ValueError(f"D1 historical tactical budget aggregate differs for {source}")
    swing_rates = {"t1-none":(21.5,11.5),"t1-prior":(6.9,20.0),
                   "heuristic-3":(17.1,10.1),"human":(16.0,29.0)}
    for source, pair in swing_rates.items():
        for posture, rate in zip((1,-1),pair,strict=True):
            measures = [values for *_,phase,form,values in primary[source]["measures"] if (phase,form)==(3,posture)]
            n = sum(values[0] for values in measures)
            hits = sum(values[4] for values in measures)
            if not n or round(100*hits/n,1)!=rate:
                raise ValueError(f"D1 historical swing aggregate differs for {source}")
    margins = [(int(gap),n) for source in ("t1-prior","t1-none","mixed")
               for gap,n in primary[source]["margins"].items()]
    if (sum(n for _,n in margins),sum(n for gap,n in margins if gap<=3))!=(761,751):
        raise ValueError("D1 historical replacement margin differs")


def verify_twice():
    first, second = (BUILD / f"d1-{name}" for name in ("first", "second"))
    hashes = {}
    for source in ARMS:
        for offset in range(0, 200, 20):
            name = f"{source}-{offset:03d}.jsonl"
            original, repeated = (first / name).read_bytes(), (second / name).read_bytes()
            if original != repeated:
                raise ValueError(f"D1 regenerated block differs for {source}, offset {offset}")
            hashes[name] = sha256(original).hexdigest()
    if (first / "verification.json").read_bytes() != (second / "verification.json").read_bytes():
        raise ValueError("D1 regenerated diagnostics differ")
    manifest = dict(revision=REVISION, blocks=hashes, historic_input_bytes_verified=False)
    with (BUILD / "d1-rebuilt.json").open("x", encoding="ascii") as output:
        json.dump(manifest, output, sort_keys=True)
    print(f"PASS D1 independently regenerated {len(hashes)} blocks and both depth diagnostics")


def twice():
    initialize()
    for repetition in ("first","second"):
        if not (BUILD / f"d1-{repetition}" / "verification.json").is_file():
            regenerate(repetition)
    verify_twice()


if __name__ == "__main__":
    commands = {"initialize": initialize, "block": lambda: generate(int(sys.argv[2]),*sys.argv[3:]),
                "regenerate": lambda: regenerate(sys.argv[2]),"seal": lambda: seal(sys.argv[2]),
                "verify": verify_twice,"twice": twice}
    commands[sys.argv[1]]()
