"""Paired whole-game percentile intervals. All denominators are explicit."""
from collections import Counter
import json
import os
import subprocess
from hashlib import sha256

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np
from blocks import RANGES, SOURCES, DLL, job
from study import ROOT, OUT, PLAN, DO1, require, digest, read, source_hash, config
from estimate import outcome
from run_job import encoded

HEADS = ("endpoint","outcome","hidden","revealed","chosen","declined","ranks",
         "candidate-outcome","candidate-hq","weighted","root","pair","candidate-known")
RANKS = ("flag","mine","bomb","engineer","platoon","company","battalion","regiment",
         "brigade","division","corps","commander")
CLASSES = ("win","loss","both","mine","bomb","flag")
PHASE = ("0-30","31-80","81+")


def provenance(spec, head):
    # Engine blocks were already sealed before the archive-only failure.
    # Recreate their original job inputs from that revision, retaining
    # the old DLL and checking the original run_job receipt unchanged.
    if head["source"]==source_hash(SOURCES):
        require(head["dll"]==digest(DLL),"replay binary drift")
        return
    require(head["stop"]<=400 and head["commit"].startswith(("5b60880","81909ca")), "unknown block revision")
    sha = sha256()
    for p in SOURCES:
        name = p.relative_to(ROOT).as_posix()
        blob = subprocess.check_output(["git","show",head["commit"]+":"+name],cwd=ROOT)
        sha.update(blob)
        if p.name in ("ledger.h","replay.cpp"):
            spec["pins"][name] = sha256(blob).hexdigest()
        else:
            require(sha256(blob).hexdigest()==source_hash([p]),"engine source drift")
    binary = digest(OUT/"engine-frozen.dll")
    require(head["source"]==sha.hexdigest() and head["dll"]==binary,"sealed engine inputs")
    spec["pins"][DLL.relative_to(ROOT).as_posix()] = binary


def load(index):
    spec = job(index)
    folder = ROOT/spec["output_dir"]
    source = folder/"block-000000.bin"
    seal, = [json.loads(s) for s in (folder/"manifest.jsonl").read_bytes().splitlines()]
    require(seal == dict(index=0,sha256=digest(source)), "run_job block seal")
    with source.open("rb") as stream:
        head = json.loads(next(stream))
        provenance(spec,head)
        key = sha256(encoded({k:v for k,v in spec.items() if k!="output_dir"})).hexdigest()
        require(json.loads((folder/"job.json").read_bytes()) == dict(sha256=key),"program or spec drift")
        start,stop = RANGES[index]
        require(head["start"]==start and head["stop"]==stop
                and head["config"]==config() and head["archive"]==read("archive")
                and head["stride"]==read("probe")["stride"], "block provenance")
        for seq,line in enumerate(stream,start):
            row = json.loads(line)
            require(row["seq"]==seq<stop, "missing or duplicated row")
            yield row
        require(seq==stop-1,"short block")


def reconcile(rows):
    for arm, ref in DO1.items():
        group = [r for r in rows if r["arm"]==arm]
        require([(r["deal"],r["team"]) for r in group]==[(i,t) for i in range(ref["n"]) for t in range(2)],
                "DO1 pairing")
        labels = [outcome(r,r["team"]) for r in group]
        transitions = Counter(a+"->"+b for a,b in zip(labels[::2], labels[1::2]))
        first = Counter(str(r["first_flag_lost_by"])+"->"+label for r,label in zip(group,labels))
        stats = ref["stats"]
        require(first==ref["first_flag"] and transitions==ref["transitions"]
                and sum(r["plies"] for r in group)==round(len(group)*ref["mean_plies"])
                and sum(r["contacts"] for r in group)==sum(ref["contacts"])
                and sum(r["nodes"] for r in group)==stats["nodes"]
                and sum(r["nodes_opp"] for r in group)==stats.get("L",{}).get("nodes",0)
                and sum(r["roots"] for r in group)==stats["d1"]["n"]+(arm=="BL")*stats["gate"]["n"]
                and [sum(r["logged"][k] for r in group) for k in (0,1)]==ref.get("queries",[0,0]),
                "DO1 replay differs")
        if arm!="B":
            require(all(r["queries"]==sum(r["logged"]) for r in group),"DO1 candidate count")
    human = [r for r in rows if r["arm"]=="human"]
    archive = read("archive")
    require(len(human)==archive["games"] and all(sum(r[k] for r in human)==archive[k]
            for k in ("contacts","plies")) and all(r["roots"]==r["plies"] for r in human),"human coverage")


def groups(head,phase,label,rel,bits):
    yield head
    yield f"{head}/phase/{phase}"
    if head in ("endpoint","outcome","hidden"):
        yield "combined"
        yield f"combined/phase/{phase}"
    if head=="pair":
        yield f"pair/change/{label}"
        yield f"pair/move/{rel}{bits}"
        return
    yield f"{head}/seat/{rel}"
    if head in ("hidden","revealed","candidate-hq","candidate-known"):
        return
    if head in ("outcome","candidate-outcome"):
        yield f"{head}/class/{CLASSES[label]}"
        yield f"{head}/phase/{phase}/{CLASSES[label]}"
        return
    rank = RANKS[label]
    yield f"{head}/rank/{rank}"
    yield f"{head}/phase/{phase}/{rank}"
    for mask,name in ((1,"low"),(2,"narrowed"),(4,"stale-B"),(8,"stale-L")):
        if bits&mask:
            yield f"{head}/tag/{name}"
    if head=="weighted":
        yield f"cluster/{phase}/{rank}/{bits&3}"


def add_game(cells, size, i, row):
    counts = Counter()
    for code,phase,label,rel,bits,n,b,l,w in row.pop("cells"):
        head = HEADS[code]
        require(n>0 and 0<=phase<=2 and (head=="pair" or (rel in (1,3) and min(b,l,w)>=0)), "cell domain")
        if head=="pair":
            require(l>=abs(b)-1e-8 and (label==1 or l==0), "paired move delta")
        require(head=="weighted" or w==n, "unweighted count")
        counts[head]+=n
        for name in groups(head,phase,label,rel,bits):
            if name not in cells:
                cells[name] = np.zeros((size,4))
            cells[name][i] += (n,b,l,w)
    require(counts["endpoint"]==counts["outcome"]==4*row["contacts"]
            and counts["chosen"]+counts["declined"]==counts["candidate-outcome"]==row["queries"]
            and counts["pair"]==row["sampled"] and counts["chosen"]<=row["contacts"]
            and counts["revealed"]+counts["hidden"]>=counts["endpoint"]
            and counts["candidate-hq"]+counts["candidate-known"]>=row["queries"]
            and counts["ranks"]>=row["queries"], "unscored forecast")
    for category in ("revealed","candidate-known"):
        require(category not in cells or not cells[category][i,1:3].any(), "flag endpoint")
    if row["arm"] in ("human","BL"):
        require(counts["chosen"]==row["contacts"],"missing chosen attack")


def cluster_weights(rows):
    rng = np.random.default_rng(PLAN["bootstrap_seed"])
    weights = np.zeros((PLAN["draws"]+1,len(rows)))
    weights[0]=1
    for arm in sorted({r["arm"] for r in rows}):
        indices = [i for i,r in enumerate(rows) if r["arm"]==arm]
        n = len(indices)
        weights[1:,indices] = rng.multinomial(n, np.full(n,1/n),size=PLAN["draws"])
    require((weights.sum(axis=1)==len(rows)).all(),"cluster resample size")
    return weights


def interval(nums,denoms):
    ok = denoms>0
    if not ok[0]:
        return None
    ratio = nums[ok]/denoms[ok]
    require(np.isfinite(ratio).all(),"invalid estimate")
    if len(ratio)<2:
        return [float(ratio[0]),None,None]
    lo,hi = np.quantile(ratio[1:],[.025,.975])
    return list(map(float,[ratio[0],lo,hi]))


def metrics(rows):
    data = {}
    for i,row in enumerate(rows):
        add_game(data,len(rows),i,row)
    weights = cluster_weights(rows)
    output = {}
    weighted = weights @ data["weighted"]
    for name, values in sorted(data.items()):
        totals = weights @ values
        n,b,l,w = totals.T
        cell = dict(n=int(n[0]),games=int(np.count_nonzero(values[:,0])),
                    empty=int(np.sum(w[1:]==0)),weight=float(w[0]))
        if name.split("/")[0]=="pair":
            cell.update(delta=interval(b,n),absolute=interval(l,n))
        else:
            cell.update(B=interval(b,w),L=interval(l,w),delta=interval(l-b,w))
        if name.startswith(("cluster/","weighted")):
            cell.update(share=interval(l,weighted[:,2]),frequency=interval(n,weighted[:,0]))
        output[name] = cell
    require(sum(v["n"] for k,v in output.items() if k.startswith("cluster/"))==output["weighted"]["n"],
            "weighted partition")
    return output


def collect():
    rows = [r for k in range(len(RANGES)) for r in load(k)]
    reconcile(rows)
    result = {}
    for name in ("engine","human"):
        sample = [r for r in rows if (r["arm"]=="human")==(name=="human")]
        missing = [sum(r.get("missing",[0]*8)[j] for r in sample) for j in range(8)]
        result[name] = dict(games=len(sample), missing=missing, totals={k:sum(r[k] for r in sample) for k in
                            ("contacts","plies","roots","queries","sampled")}, cells=metrics(sample))
    # Independent check against the frozen BD3 analysis on the same humans.
    saved = json.loads((ROOT/"data/derived/bd3/full.json").read_bytes())
    require(saved["library_prior"]==read("archive")["prior"] and saved["weights"]==config()["weights"],
            "BD3 reference drift")
    for key,head in (("combined","overall"),("hidden","hq"),("outcome","attack"),("endpoint","piece")):
        for arm in ("B","L"):
            old = saved["metrics"]["by_mode"]["double_open"][arm+"/"+head]
            new = result["human"]["cells"][key]
            require(new["n"]==old["n"] and abs(new[arm][0]-old["loss"])<1e-6,"BD3 head parity")
    return result
