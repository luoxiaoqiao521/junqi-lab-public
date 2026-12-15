"""Local VP1 study. Run each step via python tools/cpu_lock.py -- python -B tests/vp1/run.py STEP."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
from statistics import median, mean
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env

OUT = ROOT / "build/vp1"
EXE = OUT / "probe.exe"
SEARCH = ROOT / "config/v5-search.json"
BANK = ROOT / "data/derived/forge/rv2-hour2/bank.jsonl"
DEV = ROOT / "data/derived/fgr0/dev.jsonl"
P = json.loads((HERE / "plan.json").read_bytes())
F = json.loads((ROOT / "config/forge.json").read_bytes())
CFG = json.loads(SEARCH.read_bytes())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    with path.open(encoding="utf8") as f:
        return [json.loads(line) for line in f]


def git(path):
    return subprocess.check_output(["git", "show", P["baseline"] + ":" + path], cwd=ROOT)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    check(driver and native, "need MSVC and frozen v3")
    old = git("sim/v5_search.h")
    check(old.count(b"namespace jq::v5 {") == 1, "wrong old header")
    (OUT / "old.h").write_bytes(old.replace(b"namespace jq::v5 {", b"namespace jq::old {"))
    (OUT / "old.json").write_bytes(git("config/v5-search.json"))
    (OUT / "original.cpp").write_text('''
#include "old.h"
#include "v5_search.h"
namespace vp {
jq::v5::Choice original(const jq::Observation& view,const jq::Rules& rules) {
  static const auto cfg=jq::old::load("build/vp1/old.json");
  const auto c=jq::old::choose(view,rules,cfg);
  return {c.move,c.depth,c.nodes,c.value};
}
}
''')
    subprocess.run([driver, *FLAGS, "/O2", "/MT", "/MP8", "/DJQ_V3M_NATIVE", f"/I{ROOT / 'sim'}",
                    f"/I{OUT}", *CORE, *native, OUT / "original.cpp", HERE / "probe.cpp", f"/Fe:{EXE}"],
                   cwd=OUT, env=env, check=True, timeout=180)


def invoke(*args, stdin=""):
    result = subprocess.run([EXE, *map(str, args)], cwd=ROOT, input=stdin, capture_output=True,
                            text=True, timeout=900)
    if result.returncode:
        raise RuntimeError(f"{args[0]} exit {result.returncode}: {result.stderr[:160]}")
    return list(map(json.loads, result.stdout.splitlines()))


def pins(dark=False):
    return dict(schema=1, program=digest(EXE), plan=digest(HERE / "plan.json"),
                rules_hash=digest(ROOT / F["rules"]), layout_hash=F["layout_sha256"],
                observation_hash=digest(ROOT / ("config/observation-reveal.json" if dark else F["observation"])),
                config_hash=digest(ROOT / "config/dp-practice.json" if dark else SEARCH),
                source=digest(ROOT / "sim/v5_search.h"), baseline=P["baseline"])


def save(name, rows):
    meta = pins(name == "dark")
    with (OUT / (name + ".jsonl")).open("x", encoding="ascii") as f:
        for event, row in enumerate(rows):
            f.write(json.dumps(dict(meta, **row, event=event), allow_nan=False) + "\n")


def times(values):
    return [round(median(values), 4), round(sorted(values)[math.ceil(.99*len(values))-1], 4)]


def summary(rows):
    selected = 0
    for b in P["budgets"]:
        part = [x for x in rows if x["budget"] == b]
        check(len(part) == 200, "pilot count")
        ms = [x["ms"] for x in part]
        t = times(ms)
        if median(ms) <= P["median_ms"] and sorted(ms)[197] <= P["p99_ms"]:
            selected = b
        print(b, t, "depth", round(mean(x["choice"]["depth"] for x in part), 3),
              "nps", round(sum(x["choice"]["nodes"] for x in part)*1000/sum(ms)), flush=True)
    return selected


def pilot(name):
    bank = load(BANK)
    check(len(bank) == len({x["position"] for x in bank}) == 200, "bad root bank")
    text = "".join(f"{x['deal']} {x['ply']} {x['position']} " +
                   " ".join(f"{a} {b}" for a,b in x["prefix"]) + "\n" for x in bank)
    rows = invoke(name, stdin=text)
    check(len(rows) == 200*(1 if name=="extra" else len(P["budgets"])-1), "incomplete pilot")
    for i,r in enumerate(rows):
        x = bank[i%200]
        check(r["choice"]["ply"] == x["ply"] and r["choice"]["actor"] == x["seat"], "misaligned pilot")
        r.update(seed=x["deal"], position=x["position"], first=x["first"], layouts=x["layouts"])
    save(name, rows)
    if name=="extra":
        print("chosen", summary(load(OUT/"pilot.jsonl")+rows))


def replays():
    with ThreadPoolExecutor(P["workers"]) as pool:
        games = list(pool.map(lambda seed: invoke("replay", seed)[0],
                              range(P["replay_seed"], P["replay_seed"] + P["replays"])))
    save("replay", games)
    print("matched games",len(games),"plies",sum(g["plies"] for g in games))


def dev():
    sys.path.insert(0, str(ROOT / "tests/fgr0"))
    import study
    data = load(DEV)
    check(len(data) == 35 and len({x["seed"] for x in data}) == 32, "development set")
    cases = study.cases()
    def encode(x):
        ref = cases[x["event"]]
        check(study.header(ref) == study.header(x), "case mapping")
        return study.encode(dict(ref, benchmark=f"{x['ply']} {x['hash']}"))
    rows = invoke("dev", stdin="".join(map(encode, data)))
    check(len(rows) == 70, "missing puzzles")
    for i, r in enumerate(rows):
        x = data[i//2]
        game = study.games()[x["game"]][1]
        check(r["seed"] == x["seed"] and r["choice"]["ply"] == x["ply"], "wrong puzzle")
        r.update(position=x["hash"], team=x["team"], first=game["first"], layouts=game["layouts"])
    save("dev",rows)
    for part in (rows[::2],rows[1::2]):
        print("puzzle",part[0]["budget"],[sum(x["pass"] == val for x in part) for val in (1,-1,0)])


def sprt(mode, rows):
    scores = [int(2*sum(g["score"] for g in x["games"])) for x in rows]
    return invoke("sprt",mode,stdin=" ".join(map(str,scores)))[0]


def match(mode):
    from collections import deque
    cap, first = P[mode+"_cap"], P[mode+"_seed"]
    check(summary(load(OUT/"pilot.jsonl")+load(OUT/"extra.jsonl")) == CFG["nodes"] > 20000 and
          len(load(OUT/"replay.jsonl")) == 20, "need eligible budget and parity")
    path = OUT/(mode+".jsonl")
    meta = pins(mode=="dark")
    rows = load(path) if path.exists() else []
    check(all(x["seed"]==first+i and x["event"]==i and all(x[k]==v for k,v in meta.items())
              for i,x in enumerate(rows)), "changed series")
    stopped = rows and (rows[-1]["decision"] or len(rows) >= cap)
    deadline = time.monotonic()+900
    with ThreadPoolExecutor(P["workers"]) as pool, path.open("a", encoding="ascii") as file:
        queue = deque()
        index = len(rows)
        while True:
            while not stopped and len(queue)<P["workers"] and index<cap and time.monotonic()<deadline:
                queue.append(pool.submit(invoke,mode,first+index))
                index+=1
            if not queue:
                break
            row, = queue.popleft().result()
            if stopped:
                with (OUT/(mode+"-surplus.jsonl")).open("a",encoding="ascii") as extra:
                    extra.write(json.dumps(dict(meta,**row,event=row["seed"]-first))+"\n")
                continue
            check(row["seed"]==first+len(rows), "seed order")
            rows.append(row)
            verdict = sprt(mode,rows)
            check(verdict["pairs"]==len(rows), "late stop")
            file.write(json.dumps(dict(meta,**row,event=len(rows)-1,**verdict))+"\n")
            file.flush()
            stopped = verdict["decision"] or len(rows)==cap
            if stopped or len(rows)%5==0 or len(rows)==1:
                print(mode,verdict,flush=True)
    if not stopped:
        print("resume in a new lock block",mode,flush=True)
        raise SystemExit(2)


def validate():
    check(P["schema"] == 1 and P["budgets"] == [20000,40000,60000,100000,160000,320000] and
          (P["median_ms"], P["p99_ms"], P["replays"], P["full_cap"], P["dark_cap"], P["proof_nodes"]) ==
          (400,1500,20,150,100,500000) and 0 < P["workers"] <= 10 and
          P["test"] == dict(elo0=0,elo1=60,alpha_percent=5,beta_percent=5), "invalid plan")
    check(len({P[k+"_seed"] + i for k,n in (("replay",20),("full",150),("dark",100))
               for i in range(n)}) == 270, "overlapping seeds")
    check(digest(BANK) == P["bank_sha256"] and digest(DEV) == P["dev_sha256"] and
          digest(ROOT / CFG["layout_library"]) == F["layout_sha256"], "inputs changed")
    check(dict(CFG,nodes=20000) == json.loads(git("config/v5-search.json")), "V5 values changed")


if __name__ == "__main__":
    os.chdir(ROOT)
    validate()
    for step in sys.argv[1:]:
        start = time.monotonic()
        if step in ("pilot","extra"):
            pilot(step)
        elif step in ("dark","full"):
            match(step)
        else:
            {"build":build, "replays":replays, "dev":dev}[step]()
        print(step, round(time.monotonic()-start, 2), flush=True)
