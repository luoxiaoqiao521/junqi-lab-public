"""Verify VP1 local evidence, the product and the packaged practice entry under the CPU lock."""
from collections import Counter
import json
from math import log10, isfinite
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/vp1"))
import run as vp
from run import CFG, OUT, P, SEARCH, check, digest, load

PACKAGE = ROOT / "dist/junqi-mvp"


def launch(root, dest, mode, shell="pwsh", explicit=True):
    return subprocess.run([shell,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass",
                           "-File",root / "start-mvp.ps1","-Seed","42","-NoOpen","-RunDirectory",dest,
                           "-Mode",mode,*(["-Policy","v5"] if explicit else [])],
                          cwd=dest.parent, capture_output=True, timeout=300)


def launched(root, dest, shell):
    result = launch(root,dest,"four-full",shell)
    check(result.returncode == 0, f"{shell} launch failed: {result.stderr[:200]!r}")
    path, = dest.glob("*/game.jsonl")
    header, _, *frames = load(path)
    meta, *trace = load(path.with_name("game.jsonl.v5.jsonl"))
    h = 14695981039346656037
    for byte in SEARCH.read_bytes():
        h = ((h ^ byte)*1099511628211) % 2**64
    prior = (ROOT / "data/derived/c3-human-layout-prior/marginal.json").exists()
    check(meta["team"] == 1 and meta["config_hash"] == str(h) and
          header["policy"] == ("flag-route-belief" if prior else "flag-route") and
          all(meta[k] == header[k] for k in ("rules_hash","observation_hash","first","seed")) and
          header["observation"]["enemy_identity_visible"] and len(frames)==len(trace)>0 and
          {r["actor"] for r in trace} == set(range(4)), "wrong launcher settings")
    for i, (r,f) in enumerate(zip(trace,frames,strict=True)):
        check(r["ply"] == i and [r["actor"],*r["move"]] == f["event"][:3], "wrong replay")
        if r["actor"] in (1,3):
            check(0 < r["nodes"] <= CFG["nodes"] and r["root_value"] is not None, "missing V5 choice")
        else:
            check(r["nodes"] == r["depth"] == 0, "V5 on friendly seat")
    check(max(r["nodes"] for r in trace) == CFG["nodes"] and
          path.with_name("demo.js").stat().st_size > 0, "wrong launch budget or export")
    return dict(plies=len(trace), log=digest(path), trace=digest(path.with_name("game.jsonl.v5.jsonl")))


def launcher():
    check(digest(PACKAGE/"junqi.exe")==digest(ROOT/"build/junqi.exe") and
          digest(PACKAGE/"start-mvp.ps1")==digest(ROOT/"start-mvp.ps1") and
          not (PACKAGE/"config/v5-search.json").exists() and not (PACKAGE/"data").exists(), "package")
    with TemporaryDirectory(dir=OUT) as temp:
        base = Path(temp)
        for mode in ("single-dark","four-dual","four-dark"):
            result = launch(ROOT,base/"reject",mode)
            check(result.returncode and b"v5 requires four-full" in result.stderr and
                  not (base/"reject").exists(), "non-full mode accepted")
        standalone = base/"standalone"
        shutil.copytree(PACKAGE,standalone)
        for missing in ("config","layout"):
            result = launch(standalone,base/"reject","four-full")
            check(result.returncode and b"requires the local repository" in result.stderr and
                  not (base/"reject").exists(), "missing V5 assets accepted")
            if missing=="config":
                shutil.copyfile(SEARCH,standalone/"config/v5-search.json")
        result = launch(PACKAGE,base/"default","four-full",explicit=False)
        check(result.returncode==0 and not list((base/"default").glob("*/*.v5.jsonl")), "default enabled V5")
        a = launched(ROOT,base/"source","pwsh")
        b = launched(PACKAGE,base/"local-dist","powershell.exe")
        check(a==b,"source and local dist differ")
        return a


def records(name):
    rows = load(OUT/(name+".jsonl"))
    pins = vp.pins(name=="dark")
    check(all(x["event"]==i and all(x[k]==v for k,v in pins.items()) and
              len(set(x["layouts"]))==4 and x["first"] in range(4) for i,x in enumerate(rows)), "invalid "+name)
    return rows


def panel():
    bank = load(vp.BANK)
    trials = records("pilot")+records("extra")
    check(len(trials)==1200 and vp.summary(trials)==CFG["nodes"]>20000, "wrong selected budget")
    table = {}
    for i,budget in enumerate(P["budgets"]):
        batch = trials[200*i:200*(i+1)]
        for x,ref in zip(batch,bank,strict=True):
            c = x["choice"]
            check(x["position"]==ref["position"] and x["seed"]==ref["deal"] and x["budget"]==budget and
                  x["layouts"]==ref["layouts"] and x["first"]==ref["first"] and
                  c["actor"]==ref["seat"] and c["ply"]==ref["ply"] and
                  0<c["nodes"]<=budget and isfinite(c["root_value"]) and 0<x["ms"]<float("inf"), "pilot root")
        changed = sum(x["choice"]["move"]!=r["choice"]["move"] for x,r in zip(batch,trials))
        table[budget] = dict(ms=vp.times([x["ms"] for x in batch]), changed=changed)
    games = records("replay")
    check(len(games)==20 and all(g["seed"]==P["replay_seed"]+i and g["result"] in range(1,5)
          and 0 < g["nodes"]<=20000*g["plies"] and int(g["trace"]) for i,g in enumerate(games)), "replay count")
    return dict(timing=table, games=len(games), plies=sum(g["plies"] for g in games))


def puzzles():
    rows, dev = records("dev"), load(vp.DEV)
    check(len(rows)==70 and len(dev)==35, "dev count")
    for i,r in enumerate(rows):
        ref = dev[i//2]
        check(r["seed"]==ref["seed"] and r["position"]==ref["hash"] and r["team"]==ref["team"] and
              r["choice"]["ply"]==ref["ply"] and r["budget"]==(CFG["nodes"] if i%2 else 20000) and
              0<r["choice"]["nodes"]<=r["budget"] and r["pass"] in (-1,0,1), "wrong dev root")
    return dict(old=Counter(x["pass"] for x in rows[::2]), new=Counter(x["pass"] for x in rows[1::2]),
                transitions=Counter(f"{a['pass']} to {b['pass']}" for a,b in zip(rows[::2],rows[1::2])))


def series(mode):
    rows = records(mode)
    check(0<len(rows)<=P[mode+"_cap"], "series size")
    old, new = (250000,P["proof_nodes"]) if mode=="dark" else (20000,CFG["nodes"])
    stats = {old:[], new:[]}
    outcomes = Counter()
    for i,r in enumerate(rows):
        check(r["seed"]==P[mode+"_seed"]+i and [g["team"] for g in r["games"]]==[0,1], "wrong pair")
        for g in r["games"]:
            check(len(g["moves"])==g["plies"] and g["moves"][0]["actor"]==r["first"] and
                  g["result"] in range(1,5) and g["score"] in (0,.5,1), "broken leg")
            outcomes["truncated" if g["result"]==4 else {1:"win",.5:"draw",0:"loss"}[g["score"]]] += 1
            for j,m in enumerate(g["moves"]):
                budget = new if m["actor"]%2==g["team"] else old
                check(m["ply"]==j and m["budget"]==budget and 0<=m["nodes"]<=budget and
                      isfinite(m["ms"]) and m["ms"]>=0 and (mode=="dark" or m["nodes"]>0), "move budget")
                stats[budget].append(m)
        decision = vp.sprt(mode,rows[:i+1])
        check(all(r[k]==v for k,v in decision.items()) and decision["pairs"]==i+1, "SPRT mismatch")
    check(decision["decision"] or len(rows)==P[mode+"_cap"], "incomplete series")
    points = sum(v*i for i,v in enumerate(decision["bins"]))/(len(rows)*4)
    timing = {b:dict(ms=vp.times([m["ms"] for m in moves]), n=len(moves),
                     **{k:sum(m[k] for m in moves) for k in ("attempted","exhausted","overrode")})
              for b,moves in stats.items()}
    different = sum([m["move"] for m in a["moves"]]!=[m["move"] for m in b["moves"]]
                    for a,b in (r["games"] for r in rows))
    return dict(decision, outcomes=outcomes, timing=timing, different=different,
                elo=round(400*log10(points/(1-points)),2) if 0<points<1 else None)


def main():
    vp.validate()
    check(vp.invoke("lost-flag")==[{"passed":True}], "stale flag table")
    report = dict(panel=panel(), puzzles=puzzles(), full=series("full"), dark=series("dark"), launcher=launcher())
    cs1 = json.loads((OUT/"cs1.log").read_text(encoding="utf-8-sig").splitlines()[-1])
    check(all(cs1["gates"].values()) and cs1["speed"]["nodes_per_root"]==20000 and
          cs1["search_sha256"]==digest(SEARCH) and cs1["speed"]["positions"]==200, "CS1 parity")
    check("PASS product matches frozen prototype in 40/40 games" in
          (OUT/"v5.log").read_text(encoding="utf-8-sig"), "legacy parity")
    gates = dict.fromkeys([*report,"cs1","legacy","frozen","configuration","lost_flag"],True)
    print(json.dumps(dict(gates=gates, **report, frozen=cs1["frozen_sha256"], search=digest(SEARCH),
                          program=digest(vp.EXE), engine=digest(ROOT/"build/junqi.exe"),
                          evidence={p.stem:digest(p) for p in OUT.glob("*.jsonl")})))


if __name__ == "__main__":
    main()
