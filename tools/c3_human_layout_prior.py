"""Run the frozen C3 opening panel locally and emit aggregate evidence only."""

import argparse
from collections import Counter
from ctypes import Structure, WinDLL, byref, sizeof, c_size_t
from ctypes.wintypes import DWORD, HANDLE
import json
from math import ceil
from pathlib import Path
import random
from statistics import mean
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter

from c3_layout_calibration import (ALPHAS, EXPOSURES, SHRINKAGE, Book, alpha_losses, interval,
                                   opening_metrics, retrieval_metrics, shrinkage_losses)
from c3_layout_data import (OUTPUT, RANKS, Native, build_native, collect, matched_split,
                            seat_templates, source_components, template_key, unique_rows)

INNER_CAP = 64


def output_folder():
    if OUTPUT.resolve()!=OUTPUT:
        raise ValueError("derived directory cannot leave its local root")
    OUTPUT.mkdir(parents=True,exist_ok=True)
    return OUTPUT


def write_bytes(folder, name, data):
    with NamedTemporaryFile(dir=folder,delete=False) as stream:
        stream.write(data)
    Path(stream.name).replace(folder/name)


def save(folder, name, data):
    write_bytes(folder,name,(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii"))


class ProcessMemory(Structure):
    _fields_=[("cb",DWORD),("PageFaultCount",DWORD)]+[(name,c_size_t) for name in (
        "PeakWorkingSetSize","WorkingSetSize","QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage",
        "QuotaPeakNonPagedPoolUsage","QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]


def peak_memory():
    kernel=WinDLL("kernel32")
    kernel.GetCurrentProcess.restype=HANDLE
    get_info=kernel.K32GetProcessMemoryInfo
    get_info.argtypes=(HANDLE,HANDLE,DWORD)
    counters=ProcessMemory()
    counters.cb=sizeof(counters)
    if get_info(kernel.GetCurrentProcess(),byref(counters),sizeof(counters)):
        return int(counters.PeakWorkingSetSize)
    return None


def hygiene(roots, native):
    start=perf_counter()
    families,tables,result=collect(roots,native)
    groups,source_ids=source_components(families)
    components=seat_templates(families,tables,source_ids,len(groups))
    result.update(groups=groups,seconds=perf_counter()-start)
    result["family_counts"]=[0]*len(groups)
    for sources in families.values():
        group,={source_ids[source] for source in sources}
        result["family_counts"][group]+=1
    result["oriented_template_counts"]=[len(rows) for rows in components]
    result["unique_oriented_templates"]=len({row for rows in components for row in rows})
    result["unique_mirror_templates"]=len({template_key(row,native.mirror) for rows in components for row in rows})
    result["peak_working_set_bytes"]=peak_memory()
    return components,result


def select_settings(native, components, development):
    inner=[]
    alpha_scores=[]
    for group in development:
        pool=[i for i in development if i!=group]
        train,test,purged=matched_split(components,pool,[group],native.mirror)
        book=Book([row for _,row in train])
        labels=[row for _,row in test]
        alpha_scores.append(alpha_losses(native,book,labels))
        rng=random.Random(12063500+group)
        selection=labels if len(labels)<=INNER_CAP else rng.sample(labels,INNER_CAP)
        inner.append((book,selection,dict(group=group,purged=purged,train=len(train),check=len(test),
                                         retrieval_check=len(selection))))
    alpha_means={a:mean(row[a] for row in alpha_scores) for a in ALPHAS}
    alpha=min(ALPHAS,key=alpha_means.__getitem__)
    shrink_scores=[shrinkage_losses(native,book,rows,alpha) for book,rows,_ in inner]
    shrink_means={t:mean(row[t] for row in shrink_scores) for t in SHRINKAGE}
    tau=min(SHRINKAGE,key=shrink_means.__getitem__)
    return alpha,tau,dict(alpha=alpha_means,tau=shrink_means,inner=[entry for _,_,entry in inner])


def lateral_signal(rows, mirror):
    pairs=[(a,b) for a,b in enumerate(mirror) if a<b]
    counts=Book([row for _,row in rows]).marginals
    cell=[(a,b,r,(counts[b][r]-counts[a][r])/len(rows)) for a,b in pairs for r in range(RANKS)]
    return cell,sum(gap for _,_,r,gap in cell if r==RANKS-1)


def confirm(native, components, groups, outer, folder, owners=None):
    development=[i for i in range(len(groups)) if i!=outer]
    started=perf_counter()
    alpha,tau,tuning=select_settings(native,components,development)
    train,test,purged=matched_split(components,development,[outer],native.mirror)
    original=len(test)
    if owners is not None:
        test=[(group,row) for group,row in test if owners[row]==outer]
    if not test:
        raise ValueError("component has no assigned confirmation templates")
    book=Book([row for _,row in train])
    if folder is not None:
        with (folder/f"fold-{outer+1:02d}.opened").open("xb"):
            pass
    marginals,differences=opening_metrics(native,book,test,alpha)
    levels,_,times=retrieval_metrics(native,book,test,alpha,tau)
    length=len(times)
    cell,marshal=lateral_signal(test,native.mirror)
    delta,n=differences[outer]
    result=dict(outer=outer+1,confirmation=groups[outer],development=[groups[i] for i in development],
        training=len(train),templates=len(test),purged=purged,duplicate_confirmation=original-len(test),
        alpha=alpha,tau=tau,tuning=tuning,
        marginal=marginals,delta=delta/n,retrieval=dict(levels),times_us=[
            times[ceil(length*p)-1] for p in (0.5,0.95)],queries=length,
        side=cell,marshal_right_minus_left=marshal,seconds=perf_counter()-started)
    return result,times


def aggregate_marginal(folds):
    models={}
    for name in ("uniform","stock","marginal"):
        arms=[f["marginal"][name] for f in folds]
        n=sum(arm["n"] for arm in arms)
        bins=[]
        for i in range(10):
            nonempty=[a["bins"][i] for a in arms if a["bins"][i]["n"]]
            count=sum(b["n"] for b in nonempty)
            bins.append(dict(bin=i,n=count,mean_p=sum(b["mean_p"]*b["n"] for b in nonempty)/count if count else None,
                             frequency=sum(b["frequency"]*b["n"] for b in nonempty)/count if count else None))
        models[name]=dict(n=n,bins=bins,**{
            key:sum(a[key]*a["n"] for a in arms)/n for key in ("nll","brier","top1")})
    return models


def aggregate_retrieval(folds, estimates):
    opening=estimates["marginal"]
    result={0:dict(n=opening["n"],marginal=opening["nll"],retrieval=opening["nll"],delta=0.0,
                   interval=[0.0,0.0],queries=0,fallback=None,small_nonempty=None)}
    for k in EXPOSURES[1:]:
        cells=[f["retrieval"][k] for f in folds]
        before,after,n,queries,empty,small=map(sum,zip(*cells,strict=True))
        deltas=[(row[1]-row[0])/row[2] for row in cells]
        result[k]=dict(n=n,marginal=before/n,retrieval=after/n,delta=mean(deltas),interval=interval(deltas),
                       queries=queries,fallback=empty/queries,small_nonempty=small/(queries-empty) if queries>empty else None)
    return result


def aggregate_lateral(folds):
    values=[tuple(c[3] for c in f["side"]) for f in folds]
    centered=[mean(v) for v in zip(*values,strict=True)]
    rng=random.Random(12063533)
    n=len(values)
    extremes=[]
    for _ in range(6000):
        counts=Counter(rng.choices(range(n),k=n))
        means=[sum(row[i]*counts[j] for j,row in enumerate(values))/n for i in range(len(centered))]
        extremes.append(max(abs(a-b) for a,b in zip(means,centered,strict=True)))
    half=sorted(extremes)[5699]
    i=max(range(len(centered)),key=lambda k:abs(centered[k]))
    a,b,r,_=folds[0]["side"][i]
    marshal=[f["marshal_right_minus_left"] for f in folds]
    return dict(max_gap=dict(left=a,right=b,rank=r,delta=centered[i]),simultaneous_half_width=half,
                beyond_simultaneous_band=sum(abs(gap)>half for gap in centered),
                marshal_right_minus_left=mean(marshal),marshal_interval=interval(marshal))


def run_panel(native, components, hygiene_stats, folder):
    if len(components)!=9:
        raise ValueError("C3 preregistered component count changed")
    if any(folder.glob("fold-*.opened")):
        raise FileExistsError("confirmation was already opened")
    start=perf_counter()
    folds,times=[],[]
    owners={}
    for group in sorted(range(len(components)),key=lambda i:(len(components[i]),i)):
        for row in components[group]:
            owners.setdefault(row,group)
    if len(set(owners.values()))!=len(components):
        raise ValueError("unique confirmation cannot cover all preregistered components")
    for outer in range(len(components)):
        fold,latency=confirm(native,components,hygiene_stats["groups"],outer,folder,owners)
        folds.append(fold)
        times.extend(latency)
        save(folder,f"fold-{outer+1:02d}-aggregate.json",fold)
        print(f"sealed C3 component {outer+1}/{len(components)}",flush=True)
    aggregate=aggregate_marginal(folds)
    final_rows=[row for _,row in unique_rows(components,range(len(components)))]
    if sum(f["templates"] for f in folds)!=len(final_rows):
        raise ValueError("confirmation labels were lost or repeated")
    book=Book(final_rows)
    binary=b"".join(final_rows)
    write_bytes(folder,"book.bin",binary)
    choices=Counter((f["alpha"],f["tau"]) for f in folds)
    selected=min(choices,key=lambda pair:(-choices[pair],pair))
    save(folder,"marginal.json",dict(counts=book.marginals,alpha=selected[0],shrinkage=selected[1]))
    deltas=[f["delta"] for f in folds]
    times.sort()
    result=dict(folds=folds,marginal=aggregate,retrieval=aggregate_retrieval(folds,aggregate),
                macro_delta=mean(deltas),interval=interval(deltas),
                weighted_delta=aggregate["marginal"]["nll"]-aggregate["stock"]["nll"],
                lateral=aggregate_lateral(folds),configuration=list(selected),book_bytes=len(binary),
                book_templates=len(final_rows),elapsed_seconds=perf_counter()-start,peak_working_set_bytes=peak_memory(),
                timing_us=[times[ceil(len(times)*p)-1] for p in (0.5,0.95)],queries=len(times))
    save(folder,"calibration.json",result)
    print("C3 confirmation aggregation saved",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots",type=Path,nargs=2,metavar="SOURCE")
    parser.add_argument("--hygiene-only",action="store_true")
    args=parser.parse_args()
    try:
        folder=output_folder()
        native=Native(build_native())
        components,result=hygiene(args.roots,native)
        save(folder,"hygiene.json",result)
        print(json.dumps(result,sort_keys=True),flush=True)
        if not args.hygiene_only:
            run_panel(native,components,result,folder)
    except Exception as error:
        print("C3 operation failed:",type(error).__name__,file=sys.stderr)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
