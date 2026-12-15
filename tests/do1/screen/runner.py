"""One locked block per invocation. Only aggregate results leave build/."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PILOT = runpy.run_path(str(ROOT / "tests/verify/do1-belief-search.py"))
from fast_check import CORE, FLAGS, compiler_env
from measure import require, pilot
from series import allowance, check_stops, path, summary

WORK = ROOT / "build/do1"
CFG = json.loads(PILOT["PLAN"].read_bytes())
FROZEN = json.loads((HERE.parent / "evidence.json").read_bytes())
BUDGET = CFG["nodes"]
LANES = 8
digest = PILOT["digest"]


def common():
    os.chdir(ROOT)
    check_stops()
    PILOT["validate"](CFG)
    require(PILOT["inputs"](CFG) == FROZEN["hashes"] and BUDGET == FROZEN["budget"], "pilot code/config drift")
    return dict(schema="DO1-S-1", hashes=FROZEN["hashes"], nodes=BUDGET,
                rule=FROZEN["metadata"]["rules"], observation=FROZEN["metadata"]["observation"],
                prior=FROZEN["metadata"]["prior"], elo=[0,60], alpha=.05, beta=.05, unit="deal")


def prefix():
    matches = [p for p in WORK.glob("pilot-*.jsonl") if digest(p)==FROZEN["ledger_sha256"]]
    require(len(matches)==1, "missing original pilot receipt")
    head, *rows = [json.loads(line) for line in matches[0].read_bytes().splitlines()]
    require(head["metadata"]==FROZEN["metadata"] and head["hashes"]==FROZEN["hashes"] and
            head["budget"]==BUDGET and head["exe"]==FROZEN["exe"], "pilot provenance")
    require(pilot(rows,CFG)==FROZEN["pilot"] and path(rows,200)["verdict"]=="pending", "pilot replay")
    return rows


def source_hash(files):
    h = sha256()
    for p in files:
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def compile_native(source, extra=()):
    WORK.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    require(driver and native, "native v3 and MSVC required")
    exe = WORK / (source.stem+".exe")
    subprocess.run([driver,*FLAGS,"/MP4","/O2","/MT","/I"+str(ROOT/"core"),*extra,source,
                    *CORE,*native,f"/Fe:{exe}","/link","/STACK:8388608"],
                   cwd=WORK,env=env,check=True,timeout=160)
    return exe


def journal(header):
    filename = WORK / ("series-"+header["arm"]+".jsonl")
    rows = prefix() if header["arm"]=="B" else []
    if filename.exists():
        old, *blocks = [json.loads(s) for s in filename.read_bytes().splitlines()]
        require(old==header, "screen provenance drift")
        for block in blocks:
            require(block["seq"]==len(rows)//2, "invalid sequence")
            rows += block["games"]
            require(path(rows,header["cap"])==block["look"], "changed look")
    else:
        with filename.open("x",encoding="utf8") as f:
            f.write(json.dumps(header)+"\n")
    return filename, rows


def start(stack, exe, header, args):
    processes = [stack.enter_context(subprocess.Popen([exe,*args],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                 cwd=ROOT,text=True,bufsize=1)) for _ in range(LANES)]
    ready = [json.loads(p.stdout.readline()) for p in processes]
    meta = ready[0]
    require(all(r==meta for r in ready) and meta["isolation"]==16 and meta["budget"]==BUDGET and
            meta["rules"]==header["rule"] and meta["observation"]==header["observation"] and
            meta["prior"]==header["prior"], "native isolation/configuration")
    print("Native ready",json.dumps(meta),flush=True)
    return processes,meta


def play_batch(pool, processes, n, count):
    jobs = []
    for j,proc in enumerate(processes[:2*count]):
        proc.stdin.write(f"{n+j//2} {j%2}\n")
        proc.stdin.flush()
        jobs.append(pool.submit(proc.stdout.readline))
    return [json.loads(job.result(timeout=300)) for job in jobs]


def block(header, exe, args=()):
    filename, rows = journal(header)
    cap = header["cap"]
    prior_count = len(rows)//2
    decision = path(rows,cap)
    if decision["verdict"]!="pending":
        print("Already stopped",decision)
        return
    start_time = monotonic()
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=LANES) as pool:
        processes,meta = start(stack,exe,header,args)
        while decision["verdict"]=="pending" and monotonic()-start_time<800:
            n = decision["n"]
            k = allowance(n,decision["lo"],decision["hi"],cap,LANES//2)
            batch = play_batch(pool,processes,n,k)
            for j in range(k):
                games = batch[2*j:2*j+2]
                for r in games:
                    if header["arm"]=="B":
                        r["seed"] = CFG["pilot_seed"]+r["deal"]
                    require(r["max_nodes"]<=BUDGET and r["d1"]["max_ms"]<=2000, "D1 budget")
                rows.extend(games)
                decision = path(rows,cap)
                with filename.open("a",encoding="utf8") as f:
                    f.write(json.dumps(dict(seq=n+j,games=games,look=decision,exe=digest(exe)))+"\n")
            print(decision, "elapsed", round(monotonic()-start_time,1),flush=True)
        for proc in processes:
            proc.stdin.close()
            require(proc.wait(timeout=20)==0, "native driver")
    if decision["verdict"]!="pending":
        result = summary(rows,cap,BUDGET)
        result.update(header=header,native=meta,ledger=digest(filename))
        print(json.dumps(result),flush=True)
        (WORK/f"result-{header['arm']}.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print("Played deals",decision["n"]-prior_count,flush=True)


def b_header():
    return dict(common(),arm="B",opponent="gate",cap=200,seed=CFG["pilot_seed"],
                prefix=FROZEN["ledger_sha256"],driver=source_hash([HERE/"continue.cpp",HERE/"series.py",Path(__file__)]))


if __name__=="__main__":
    b = b_header()
    block(b,compile_native(HERE/"continue.cpp"))
