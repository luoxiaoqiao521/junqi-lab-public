"""Build the native probes locally. The archive path emits aggregate counts only."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter, time_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT/"build/do2"
PLAN = json.loads((HERE/"plan.json").read_bytes())
BASE = json.loads((ROOT/PLAN["settings"]).read_bytes())
LIBRARY = ROOT/json.loads((ROOT/BASE["value_file"]).read_bytes())["layout_library"]
sys.path[:0] = [str(ROOT/d) for d in ("tools", "tests/do1", "tests/vf")]
from fast_check import compiler_env, CORE, FLAGS
from measure import require, controls


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def validate():
    pins = json.loads((ROOT/"ops/worktree-assets.json").read_bytes())
    require(digest(LIBRARY) == pins[LIBRARY.relative_to(ROOT).as_posix()], "library pin")
    require(PLAN["trigger_games"] == 300 and PLAN["pilot_deals"] == 20 and PLAN["screen_cap"] == 150
            and PLAN["ablation_cap"] == 100 and PLAN["probe_positions"] == 200 and
            PLAN["nodes"] == BASE["nodes"] == 65536 and PLAN["max_ms"] == 2000, "panel size")
    ranges = [(PLAN[f"{k}_seed"], PLAN[v]) for k, v in
              [("trigger","trigger_games"), ("probe","probe_reserve"), ("pilot","screen_cap"),
               ("ablation","ablation_cap")]] + [(PLAN["isolation_seed"],16)]
    require(len({s+i for s,n in ranges for i in range(n)}) == sum(n for _,n in ranges), "seed overlap")
    controls()


def stamp(stage):
    files = [HERE/k for k in ("plan.json", "table.h", "run.py", f"{stage}.cpp")]
    files += [ROOT/PLAN["settings"], ROOT/PLAN["archive_file"], ROOT/"tests/bd1/predict.h",
              ROOT/"tests/d1/metrics.h", ROOT/"tests/vf/estimate.py", ROOT/"tests/do1/measure.py"]
    files += [ROOT/v for k,v in BASE.items() if k.endswith("_file")]
    if stage == "trigger":
        files += [ROOT/f"tools/{name}.py" for name in
                  ("chain_h_intake","chain_h_formats","chain_h_sources","audit_human_timing")]
    else:
        files += [p for p in HERE.glob("*.h") if p.name != "table.h"]
    for folder in ("core","observe","belief","sim","private/v3_native","tests/do1"):
        files += [p for p in (ROOT/folder).glob("*") if p.suffix in (".h",".cpp")]
    h = sha256()
    for p in sorted(files):
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(p.read_bytes().replace(b"\r\n",b"\n"))
    return h.hexdigest()


def build(stage):
    validate()
    WORK.mkdir(parents=True,exist_ok=True)
    env = {k.upper(): v for k,v in compiler_env().items()}
    driver = shutil.which("cl.exe",path=env["PATH"])
    native = sorted((ROOT/"private/v3_native").glob("*.cpp"))
    require(driver and native, "MSVC and native v3 required")
    exe = WORK/f"{stage}.exe"
    subprocess.run([driver,*FLAGS,"/MP4","/O2","/MT","/I"+str(ROOT/"core"),HERE/f"{stage}.cpp",
                    *CORE,*native,f"/Fe:{exe}","/link","/STACK:8388608"],
                   cwd=WORK, env=env, check=True, timeout=180)
    return exe


def execute(exe,*args):
    proc = subprocess.run([exe,*map(str,args)],cwd=ROOT,stdout=subprocess.PIPE,timeout=850)
    if proc.returncode:
        print("Incomplete batch",args,len(proc.stdout.splitlines()),flush=True)
        proc.check_returncode()
    return [json.loads(line) for line in proc.stdout.splitlines()]


def human(exe):
    import chain_h_intake as h1
    import chain_h_sources as sources
    main = Path(subprocess.check_output(["git","rev-parse","--path-format=absolute","--git-common-dir"],
                                        cwd=ROOT,text=True).strip()).parent
    sources.ROOTS = tuple(main/p.relative_to(ROOT) for p in sources.ROOTS)
    entries,_,_ = h1.catalog()
    groups = []
    for group in h1.groups(entries):
        qq = [item for item in group if item.format == "jgs"]
        if qq and h1.mode(qq) == "dark":
            groups.append(" ".join(item.wire.split()[2] for item in qq))
    proc = subprocess.run([exe,"archive"],cwd=ROOT,input=("\n".join(groups)+"\n").encode("ascii"),
                          capture_output=True,timeout=240)
    require(proc.returncode == 0, "archive replay failed")
    result = json.loads(proc.stdout)
    require(result["groups"] == len(groups) and result["games"] > 0, "human grouping")
    return result


def ledger(stage,header,rows):
    path = WORK/f"{stage}-{time_ns()}.jsonl"
    with path.open("x",encoding="utf-8") as out:
        out.write(json.dumps(header)+"\n")
        for row in rows:
            out.write(json.dumps(row)+"\n")
    return digest(path)


def trigger():
    start = perf_counter()
    source = stamp("trigger")
    exe = build("trigger")
    try:
        archive = human(exe)
    except Exception as exc:
        raise RuntimeError("private census failed: "+type(exc).__name__) from None
    print("Human aggregate", archive,flush=True)
    count = PLAN["trigger_games"]
    rows = []
    with ThreadPoolExecutor(PLAN["workers"]) as pool:
        for block in pool.map(lambda i: execute(exe,"engine",i,i+5),range(0,count,5)):
            rows.extend(block)
            if len(rows)%50 == 0:
                print("Practice games",len(rows),flush=True)
    require([r["seed"] for r in rows] == list(range(PLAN["trigger_seed"],PLAN["trigger_seed"]+count)),
            "trigger seeds")
    require(all(r["plies"] == r["gate"]["n"] and 1<=r["result"]<=4 for r in rows), "coverage")
    totals = {k:sum(r[k] for r in rows) for k in
              ("games","plies","partners","one","attack","defend","either","recapture","proof_calls","proof_moves")}
    totals.update(truncated=sum(r["result"]==4 for r in rows),
                  avg_ms=sum(r["gate"]["ms"] for r in rows)/totals["plies"])
    require(source == stamp("trigger"), "inputs changed")
    header = dict(schema=PLAN["schema"],source=source,exe=digest(exe),library=digest(LIBRARY),
                  rules=digest(ROOT/BASE["rule_file"]),observation=digest(ROOT/BASE["observation_file"]),
                  visibility="OwnAndPublic",dealer="v5::deal")
    result = dict(**header,archive=archive,practice=totals,ledger=ledger("trigger",header,rows),
                  seconds=perf_counter()-start)
    (WORK/"trigger.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    trigger()
