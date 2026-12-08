"""Exercise a bounded JQPV0003 value-only generation without promotion."""
from hashlib import sha256
import os
import subprocess
import sys
from time import perf_counter

from compare_qq_rules import VC
from serial_worker import ROOT, read, write_receipt

FROZEN_PARENT = (ROOT/"build/public-policy-generation"
                 /"separate-observed-value-from-paired-policy-labels-0565691ef42863a0f13f/parent.bin")
STRICT_WORLD_EVIDENCE = (ROOT/"build/public-policy-generation"
                         /"audit-teacher-preferences-across-compatible-worlds-c446c61cf079118a2bdb/evidence.json")


def build_generation(folder):
    sources=("core/board.cpp","core/layout.cpp","core/rules.cpp","core/state.cpp",
             "tests/public_policy_generation.cpp")
    files=" ".join(f'"{ROOT.as_posix()}/{source}"' for source in sources)
    build=f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:generation.exe'
    subprocess.run(f'cmd.exe /d /s /c "{build}"',cwd=folder,check=True,timeout=90)
    return folder/"generation.exe"


def audit_roots(exe, rules, folder, started):
    prior = FROZEN_PARENT
    work=subprocess.run([exe,rules,prior,"--root-audit"],capture_output=True,text=True,timeout=130)
    if work.returncode:
        raise RuntimeError(work.stderr.strip() or "root selection diagnostic failed")
    fields="family actor desk budget shared regular_natural triggered_natural regular_diff triggered_diff regular_urgent triggered_urgent regular_reply_plies triggered_reply_plies".split()
    rows=[]
    for line in work.stdout.splitlines():
        tag,*values=line.split()
        if tag!="ROOTS":
            raise ValueError("invalid root selection row")
        rows.append(dict(zip(fields,map(int,values),strict=True)))
    keys={(r["family"],r["actor"],r["desk"]) for r in rows}
    if len(rows)!=64 or keys!={(b,s,d) for b in range(8) for s in range(4) for d in range(2)}:
        raise ValueError("source layout, physical seat and opponent were not fully crossed")
    if any(not (0<=r['shared']<=r['budget'] and
                0<=r['regular_diff']<=r['regular_natural']<=r['budget'] and
                0<=r['triggered_diff']<=r['triggered_natural']<=r['budget']) for r in rows):
        raise ValueError('root selection counts violate fixed probe budget')
    meters=fields[3:]
    counts={k:sum(r[k] for r in rows) for k in meters}
    write_receipt(folder/"evidence.json",dict(rows=rows,counts=counts,seconds=round(perf_counter()-started,3),
                  parent_sha256=sha256(prior.read_bytes()).hexdigest(),training_updates=0))
    print("ROOT_SELECTION "+str(counts))
    print("JUNQI_RESEARCH "+("refuted" if counts["triggered_diff"]<=counts["regular_diff"] else "inconclusive"))
    print("JUNQI_VERDICT accepted")


def main(audit=False):
    started=perf_counter()
    folder=ROOT/"build/public-policy-generation"/os.environ["JUNQI_SERIAL_KEY"]
    folder.mkdir(parents=True,exist_ok=True)
    exe=build_generation(folder)
    rules=ROOT/"config/ruleset-selfplay.json"
    if audit:
        audit_roots(exe,rules,folder,started)
        return
    parent,child=folder/"parent.bin",folder/"child.bin"
    work=subprocess.run([exe,rules,parent,child],capture_output=True,text=True,timeout=130)
    if work.returncode:
        raise RuntimeError(work.stderr.strip() or "JQPV0001 generation failed")
    lines=work.stdout.splitlines()
    require={"LESSONS","UPDATES","ALIASES","TARGETS","POLICY_UPDATES"}
    if not require.issubset({line.split()[0] for line in lines}):
        raise ValueError("missing native generation evidence")
    pairs=[list(map(int,line.split()[1:])) for line in lines if line.startswith("PAIR ")]
    lessons=[list(map(int,line.split()[1:])) for line in lines if line.startswith("LESSONS ")]
    updates=sum(int(line.split()[1]) for line in lines if line.startswith("UPDATES "))
    strategy_updates=[int(line.split()[1]) for line in lines if line.startswith("POLICY_UPDATES ")]
    reference=read(FROZEN_PARENT.with_name("evidence.json"))
    witnesses=[r for r in read(STRICT_WORLD_EVIDENCE)["roots"] if r["hidden_reversal"]]
    if (len(lessons)!=1 or lessons!=reference["lessons"] or strategy_updates!=[0] or
            not witnesses or any(r["agreement"] for r in witnesses)):
        raise ValueError("mask changed the frozen sample or accepted a single-world preference")
    if len(pairs)!=12 or updates!=2*lessons[0][2] or parent.read_bytes()!=FROZEN_PARENT.read_bytes():
        raise ValueError("generation reloaded or held-out pair evidence incomplete")
    if [(p[0],p[2],p[4]) for p in pairs]!=[(p[0],p[2],p[4]) for p in reference["pairs"]]:
        raise ValueError("locked parent comparison no longer reproduces")
    if any(changed or a!=b or a_plies!=b_plies for _,changed,a,b,a_plies,b_plies in pairs):
        raise ValueError("value-head-only fit did not preserve the parent trajectory")
    natural=[(a,b) for _,_,a,b,_,_ in pairs if a>=0 and b>=0]
    difference=sum((b-a)*.5 for a,b in natural)/len(natural) if natural else None
    compared,truncated,value_rows,withheld,old_max_bias=lessons[0]
    if not (0<=old_max_bias<=withheld<=value_rows<=compared and 0<=truncated<=compared):
        raise ValueError("generation label counts do not match the mask contract")
    stats=dict(lessons=lessons,updates=updates,changed=sum(p[1]>0 for p in pairs),
               value_only=value_rows,policy_rows=0,withheld_single_world_rows=withheld,
               optimistic_old_value_rows=old_max_bias,direction_reversal_controls=len(witnesses),
               confirmed=len(natural),difference=difference,pairs=pairs,seconds=round(perf_counter()-started,3),
               encodings="JQPV0003",value_fit="head-only",hybrid_teacher=False,promotion=False)
    stats["sha256"]={p.name:sha256(p.read_bytes()).hexdigest() for p in (exe,rules,parent,child) if p.exists()}
    write_receipt(folder/"evidence.json",stats)
    print(work.stdout,end="")
    print("JUNQI_RESEARCH supported")
    print("JUNQI_VERDICT accepted")


if __name__=="__main__":
    main(sys.argv[1:]==["audit"])
