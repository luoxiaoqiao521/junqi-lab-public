"""Describe paired admissions, continuation disagreement and independent-family team scores."""
from collections import Counter
from statistics import mean, median

from serial_public_value_calibration import paired_interval
from serial_stepa import ARCHIVE, PROFILES, TRIAL, WORK, digest, read, write_receipt


def wins_over(base,alt,arm):
    return 0<=base[arm]<2 and alt[arm]==2


def attribution(root):
    base=root["actions"][root["chosen"]]["score"]
    provisional=[a for a in root["actions"] if all(wins_over(base,a["score"],i) for i in (0,1))]
    robust=[a for a in provisional if len(a["held"])==2 and all(
        all(wins_over(ref,alt,i) for i in (0,1)) for ref,alt in zip(root["held_controls"],a["held"],strict=True))]
    assert len(robust)==sum(a["robust"] for a in root["actions"])
    if not robust:
        if not provisional:
            label="no_two_continuation_win"
        else:
            label="missing_held_worlds" if len(root["held_controls"])<2 else "held_world_failed"
    elif not root["scheduled"]:
        label="search_off"
    elif not root["searched"]:
        label="search_abstained"
    else:
        tags=set()
        for a in robust:
            if a["in_k"]:
                tags.add("ranking")
            else:
                tags.add({1:"nomination",0:"nomination_and_ranking",-1:"insert_abstained"}[a["inserted_selected"]])
        label="+".join(sorted(tags))
    return base,provisional,robust,label


def fork_report():
    ledgers=sorted(WORK.glob("roots-*.json"))
    assert {p.name[6:] for p in ledgers}=={p.name for p in ARCHIVE.glob("*-a2.json") if read(p)["score"]==1}
    classes,control,locations,available=Counter(),Counter(),Counter(),Counter()
    outcomes=[Counter(),Counter()]
    roots_with_win=[0,0]
    roots_with_control_nonwin=[0,0]
    joint_cases,robust_cases=0,0
    roots_by_profile={p:Counter() for p in PROFILES}
    illustrative=[]
    for path in ledgers:
        row=read(path)
        assert row["source"]==digest(ARCHIVE/path.name[6:])
        available["expected"]+=2
        for root in row["roots"]:
            base,provisional,robust,label=attribution(root)
            actions=root["actions"]
            classes[label]+=1
            roots_by_profile[row["profile"]][label]+=1
            available["scheduled" if root["scheduled"] else "off"]+=1
            available[f'held_world_count_{len(root["held_controls"])}']+=1
            available["searched"]+=root["searched"]
            control[str(base)]+=1
            joint_cases+=bool(provisional)
            robust_cases+=bool(robust)
            for i in (0,1):
                outcomes[i].update(str(a["score"][i]) for a in actions)
                alternatives=[a for a in actions if wins_over(base,a["score"],i)]
                roots_with_win[i]+=bool(alternatives)
                roots_with_control_nonwin[i]+=0<=base[i]<2
                if i==1 and alternatives:
                    if not root["scheduled"]:
                        k="off"
                    elif not root["searched"]:
                        k="abstained"
                    else:
                        k="in_and_out" if any(a["in_k"] for a in alternatives) and any(not a["in_k"] for a in alternatives) else (
                          "in_only" if all(a["in_k"] for a in alternatives) else "out_only")
                    locations[k]+=1
                    if len(illustrative)<3:
                        pick=alternatives[0]
                        actual=actions[root["chosen"]]
                        illustrative.append(dict(seed=row["seed"],rule=row["profile"],team=row["team"],zero_based_ply=root["ply"],
                            actual=[actual["from"],actual["to"]],actual_score=base,alt=[pick["from"],pick["to"]],alt_score=pick["score"],
                            in_k=pick["in_k"],scheduled=root["scheduled"]))
    return dict(source_draws=len(ledgers),available=available,classes=classes,by_profile=roots_by_profile,
                scored_actions=sum(outcomes[0].values()),target_win_rows=outcomes,control=control,
                single_policy_winning_roots=roots_with_win,single_policy_at_risk=roots_with_control_nonwin,
                m1_only_locations=locations,two_policy_winning_roots=joint_cases,held_winning_roots=robust_cases,
                examples=illustrative)


def phase(ply):
    return "1-40" if ply<=40 else "41-120" if ply<=120 else "121+"


def arm_report(rows):
    counts=Counter(r["score"] for r in rows)
    natural=[r for r in rows if r["score"]>=0 and not r["technical"]]
    lost=[r for r in natural if r["score"]==0]
    fam={}
    for seed in sorted({r["seed"] for r in natural}):
        mirrors=[r for r in natural if r["seed"]==seed]
        if len(mirrors)==2:
            fam[str(seed)]=mean(50*r["score"] for r in mirrors)
    return dict(wdl=[counts[2],counts[1],counts[0]],natural=len(natural),technical=sum(r["technical"] for r in rows),
                truncations=sum(r["score"]<0 and not r["technical"] for r in rows),
                win_pct=100*counts[2]/len(natural),score_pct=mean(fam.values()),score_ci=paired_interval(list(fam.values())),
                families=fam,loss_first_exit=Counter(phase(r["first_exit"]) for r in lost if r["first_exit"]>0),
                loss_exit_causes=Counter(r["exit_reason"] for r in lost),loss_terminal=Counter(phase(r["plies"]) for r in lost),
                loss_median_first_exit=median(r["first_exit"] for r in lost),loss_median_end=median(r["plies"] for r in lost))


def anchor_report():
    ledger={}
    paired=0
    for p in sorted(TRIAL.glob("anchor-*.json")):
        row=read(p)
        old=read(WORK/p.name)
        assert not row["technical"] and row["episode"]==1 and old["episode"]==old["seed"]
        assert all(row[k]==old[k] for k in ("trace","opening","score","plies","first_exit","exit_reason","end_reason"))
        key=row["profile"],row["seed"],row["team"],row["arm"]
        assert key not in ledger
        ledger[key]=row
        paired+=1
    assert paired==64
    fingerprints={s:{ledger[p,s,t,a]["opening"] for p in PROFILES for t in (0,1) for a in (0,2)}
                  for s in range(1112200,1112208)}
    assert all(len(v)==1 for v in fingerprints.values()) and len({next(iter(v)) for v in fingerprints.values()})==8
    rules={}
    for p in PROFILES:
        arms=[arm_report([r for (rule,s,t,a),r in ledger.items() if rule==p and a==arm]) for arm in (0,2)]
        assert all(row["natural"]==16 for row in arms)
        differences=[arms[1]["families"][seed]-x for seed,x in arms[0]["families"].items()]
        rules[p]=dict(bare=arms[0],search=arms[1],paired_points=mean(differences),paired_ci=paired_interval(differences))
    return dict(rules=rules,verified_transcripts=paired,independent_families=len(fingerprints))


def summarize():
    roots,anchor=fork_report(),anchor_report()
    assert roots["available"]["expected"]==roots["source_draws"]*2
    result=dict(roots=roots,anchor=anchor,root_seal=read(WORK/"seal.json"),anchor_seal=read(TRIAL/"seal.json"))
    full=list(WORK.glob("roots-*.json"))+list(TRIAL.glob("anchor-*.json"))
    result["receipts"]={p.relative_to(WORK).as_posix():digest(p) for p in full}
    write_receipt(WORK/"evidence.json",result)
