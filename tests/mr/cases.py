"""Re-measure selected MR roots using the fingerprinted scan generator."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import mean, variance
from time import monotonic
from io import BytesIO
import json
import math
import random
import shutil
import subprocess
import sys
import tarfile

from run import PLAN, ROOT, WORK, append, digest, read, rows
from stats import pairs


OUT = WORK / "cases"
FROZEN = OUT / "source"
CONFIG = Path(__file__).with_suffix(".json")
DRIVER = Path(__file__).with_name("case_replay.cpp")
EXE = OUT / "case_replay.exe"
LINEUPS = ("flag-route-belief", "heuristic-3-all")


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def build(config):
    start = monotonic()
    if (OUT / "build.json").exists():
        raise ValueError("case binary already frozen for this run")
    OUT.mkdir(parents=True, exist_ok=True)
    FROZEN.mkdir(exist_ok=True)
    archive = subprocess.check_output(["git","archive",config["source_base"],
                                       "belief","config","core","observe","sim","strategy"],cwd=ROOT)
    with tarfile.open(fileobj=BytesIO(archive)) as source:
        source.extractall(FROZEN,filter="data")
    subtree = FROZEN / "tests/mr"
    subtree.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DRIVER,subtree / DRIVER.name)
    shutil.copyfile(DRIVER.with_name("review.cpp"),subtree / "review.cpp")
    shutil.copyfile(PLAN,FROZEN / "config" / PLAN.name)
    expected = read(WORK / "scan/inputs.json")["files"]
    dependencies = [*read(WORK / "dependencies.json"), PLAN.relative_to(ROOT).as_posix(),
                    read(PLAN)["rules"], read(PLAN)["observation"]]
    for name in dependencies:
        actual = sha256((FROZEN / name).read_bytes().replace(b"\r\n",b"\n")).hexdigest()
        if expected[name] != actual:
            raise ValueError(f"frozen scan dependency differs: {name}")
    sys.path.insert(0,str(ROOT / "tools"))
    from fast_check import CORE, FLAGS, compiler_env

    env = {key.upper(): value for key, value in compiler_env().items()}
    cl = shutil.which("cl.exe",path=env["PATH"])
    if not cl:
        raise ValueError("MSVC cl.exe unavailable")
    subprocess.run([cl,*FLAGS,"/O2","/MT","/MP",str(subtree / DRIVER.name),
                    *(str(FROZEN / p.relative_to(ROOT)) for p in CORE),f"/Fe:{EXE}"],
                   cwd=OUT,env=env,check=True,timeout=150)
    save(OUT / "build.json",dict(seconds=monotonic()-start,
                                exe=digest(EXE), driver=digest(DRIVER), config=digest(CONFIG),
                                runner=digest(Path(__file__)),
                                dependencies={name:expected[name] for name in dependencies}))


def difference(played, alternate):
    return pairs(played,alternate)


def scan_gain(line):
    delta = difference(line["played"],line["alternative"])
    return Fraction(sum(delta),len(delta)) if delta else -101


def key(row):
    return row["seed"],row["ply"]


def arms(line):
    def rank(i):
        values = difference(line["screen"][0],line["screen"][i])
        return (Fraction(sum(values),len(values)) if values else -101,-i)

    alternatives = sorted(range(1,len(line["screen"])),key=rank,reverse=True)
    if line["best"] and alternatives[0] != line["best"]:
        raise ValueError("source candidate ranking mismatch")
    return [0,*alternatives[:2]]


def selection(roots, config):
    if len({key(row) for row in roots}) != len(roots):
        raise ValueError("duplicate source roots")
    ordered = sorted(roots,key=lambda row:(-max(map(scan_gain,row["lineups"])),*key(row)))
    confirm = ordered[:config["confirmation_roots"]]
    locked = {row["layout"] for row in confirm}
    potential = [row for row in roots if row["layout"] not in locked and len(row["moves"])>1 and
                 all(-101<scan_gain(line)<=1 for line in row["lineups"])]
    rng = random.Random(config["right_seed"])
    rng.shuffle(potential)
    by_layout = defaultdict(list)
    for row in potential:
        by_layout[row["layout"]].append(row)
    right = [group[i] for i in range(max(map(len,by_layout.values()),default=0))
             for group in by_layout.values() if i<len(group)]
    return confirm,right


def validate_source(config):
    for name in ("roots","games"):
        if digest(WORK / "scan" / f"{name}.jsonl") != config[f"source_{name}_sha256"]:
            raise ValueError(f"source {name} fingerprint differs")
    built = read(OUT / "build.json")
    if any(built[name]!=digest(path) for name,path in (("exe",EXE),("driver",DRIVER),("config",CONFIG),
                                                       ("runner",Path(__file__)))):
        raise ValueError("case executable or plan changed")
    return built


def paired(played, alternate, family=False):
    delta = difference(played,alternate)
    if len(delta)<2:
        return None
    n = len(delta)
    z = 2.2414027 if family else 1.959964
    df = n-1
    if df<=3:
        critical = ((25.452,6.205,4.177) if family else (12.706,4.303,3.182))[df-1]
    else:
        critical = z+(z**3+z)/(4*df)+(5*z**5+16*z**3+3*z)/(96*df**2)
    half = critical*math.sqrt(variance(delta)/n)
    # Worst-case paired effect for trials with either score truncated.
    missing = len(played)-n
    lo = ((mean(delta)-half)*n-100*missing)/len(played)
    hi = ((mean(delta)+half)*n+100*missing)/len(played)
    return dict(mean_pp=mean(delta),interval_pp=[max(-100,lo),min(100,hi)],pairs=n,truncated_pairs=missing)


def qualifies_right(row):
    for lineup in row["lineups"]:
        for arm in lineup[1:]:
            test = paired(lineup[0]["outcomes"],arm["outcomes"])
            if test is None or test["truncated_pairs"] or test["mean_pp"]>1:
                return False
    return True


def capture(job, games, deadline):
    stage, seed, roots, spec = job
    log_dir = OUT / "replays"
    log_dir.mkdir(exist_ok=True)
    replay = log_dir / f"{seed}.jsonl"
    with_request = OUT / "requests" / f"{seed}.json"
    save(with_request,dict(seed=str(seed),roots=spec,prove=stage=="confirm"))
    tmp = replay.with_suffix(".tmp")
    remaining = deadline-monotonic()
    if remaining<=0:
        return None
    try:
        process = subprocess.run([EXE,FROZEN / "config" / PLAN.name,CONFIG,with_request,tmp],
                                 cwd=FROZEN,capture_output=True,check=True,timeout=remaining)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        return None
    except subprocess.CalledProcessError as error:
        raise ValueError(error.stderr.decode(errors="replace").strip()) from error
    *items, game = map(json.loads,process.stdout.splitlines())
    if game!=games[seed] or len(items)!=len(roots):
        raise ValueError("original MR trajectory or layout diverged")
    for row, original, request in zip(items,roots,spec,strict=True):
        validate_row(row,original,request)
        row.update(seed=seed,layout=game["layout"],category=original["type"],stage=stage)
    if replay.is_file() and digest(tmp)!=digest(replay):
        raise ValueError("resume replay bytes changed")
    tmp.replace(replay)
    return items


def validate_row(row, original, request):
    if (row["ply"]!=original["ply"] or row["seat"]!=original["seat"] or
            [a["move"] for a in row["actions"]]!=original["moves"] or
            row["actions"][0]["rank"]!=original["rank"]):
        raise ValueError("original MR root or candidate order diverged")
    for lineup, expected in zip(row["lineups"],request["arms"],strict=True):
        if ([arm["arm"] for arm in lineup]!=expected or any(len(arm["outcomes"])!=40 or
                any(code not in (0,1,2,3) for code,_ in arm["outcomes"]) for arm in lineup)):
            raise ValueError("incomplete or invalid confirmation batch")


def collect(stage, panel, existing, games, deadline, pool):
    groups = defaultdict(list)
    for row in panel:
        if key(row) not in existing:
            groups[row["seed"]].append(row)
    jobs = []
    for seed, roots in groups.items():
        roots.sort(key=lambda row:row["ply"])
        spec = [dict(ply=row["ply"],arms=[arms(line) if stage=="confirm" else list(range(len(row["moves"])))
                                         for line in row["lineups"]]) for row in roots]
        jobs.append((stage,seed,roots,spec))
    for batch in pool.map(lambda job:capture(job,games,deadline),jobs):
        if batch:
            append(OUT / "trials.jsonl",batch)
            existing.update((key(row),row) for row in batch)


def run(config):
    start = monotonic()
    built = validate_source(config)
    spent = built["seconds"]+sum(row["seconds"] for row in rows(OUT / "timing.jsonl"))
    # Reserve the final five minutes for replay validation and the ticket checks.
    budget = min(config["block_seconds"],config["seconds"]-spent-300)
    if budget<=5:
        raise ValueError("case CPU budget exhausted")
    deadline = start+budget-5
    roots = rows(WORK / "scan/roots.jsonl")
    games = {row["seed"]:row for row in rows(WORK / "scan/games.jsonl")}
    confirm,right = selection(roots,config)
    existing = {key(row):row for row in rows(OUT / "trials.jsonl")}
    try:
        with ThreadPoolExecutor(max_workers=config["lanes"]) as pool:
            collect("confirm",confirm,existing,games,deadline,pool)
            while all(key(row) in existing for row in confirm) and monotonic()<deadline:
                qualified = [row for row in right if key(row) in existing and qualifies_right(existing[key(row)])]
                if len(qualified)>=config["right_roots"]:
                    break
                need = config["right_roots"]-len(qualified)
                options = [row for row in right if key(row) not in existing]
                if not options:
                    break
                collect("right",options[:max(need,40)],existing,games,deadline,pool)
    finally:
        elapsed = monotonic()-start
        append(OUT / "timing.jsonl",[dict(seconds=elapsed)])
    print(json.dumps(dict(confirm=sum(key(row) in existing for row in confirm),
                          right=sum(qualifies_right(row) for row in existing.values() if row["stage"]=="right"),
                          seconds=elapsed)))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("build","run"))
    stage = parser.parse_args().stage
    config = read(CONFIG)
    (build if stage=="build" else run)(config)
