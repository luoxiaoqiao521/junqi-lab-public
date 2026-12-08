"""Separate replay-root vetoes and observation-boundary measurements per operator."""
import json,subprocess,sys
from unittest.mock import patch
from wave7_candidate import PLAYER,ROOT
from wave8_geometry import WORK
from wave8_players import build
from wave4_kernels_audit import load,hidden_invariance
from wave4_arena_runtime import SCRIPTS,fingerprint
from wave6_audit import proxy_swaps,timings
from wave6_schedule import ROSTER,manifest
from wave5_tables import ENGINE
from serial_worker import read,write_receipt


def run(label):
    path=build(label)
    shipped=ROOT/"build/wave7/preflight_delta_gate.py"
    if fingerprint(shipped)!="b4b318168431ecedf35e365a51242c071cc566342c2d3b6f72a36dabc220894a":
        raise ValueError("archived Wave 7 gate differs from its registered fingerprint")
    out={}
    for name,script in (("installed",shipped),("complete",ROOT/"build/wave7/preflight_complete.py")):
        r=subprocess.run([sys.executable,"-B",script,"--repo",ROOT,"--arena-dir",ROOT/"build/wave6/arena",
                          "--baseline",PLAYER,"--candidate",path],capture_output=True,timeout=145)
        if r.returncode not in (0,2):raise RuntimeError(r.stderr.decode(errors="replace")[-1000:])
        out[name]=json.loads(r.stdout)
    module=load(path)
    openings=[p for _,_,p in manifest("fresh")[:4]]
    with patch.dict(SCRIPTS,{"graft":path,"independent":ROSTER["prompt"]}):
        swaps=hidden_invariance(ENGINE,WORK,openings)["graft"]
    ally=proxy_swaps(load(ROSTER["prompt"]),module,openings)["pure"]
    clock={k:timings(k,openings[i],{"test":module.GrandmasterV5})["test"] for i,k in enumerate(("dark","reveal"))}
    ok=all(r["verdict"]=="PASS" and r["p99_ms"]<=40 for r in out.values()) and swaps==ally==16 and all(
        r["p99_ms"]<=40 and r["max_ms"]<680 for r in clock.values())
    write_receipt(WORK/f"gate-{label}.json",dict(**out,swaps=swaps,ally=ally,clock=clock,passed=ok,player=fingerprint(path)))
    return ok
