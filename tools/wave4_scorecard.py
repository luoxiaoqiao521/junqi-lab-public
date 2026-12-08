"""Layout-family paired score and descriptive public-only losses."""
from collections import Counter, defaultdict
from statistics import mean

from serial_public_value_calibration import paired_interval

HQS = {s*30+k for s in range(4) for k in (26,28)}


def points(row,team):
    result=row['result']
    if result['kind']!='natural':
        return None
    return .5 if result['winner'] is None else float(result['winner']==team)


def summary(rows):
    values,bounds_lo,bounds_hi=defaultdict(list),defaultdict(list),defaultdict(list)
    outcomes=Counter()
    for group,a,b in rows:
        outcomes['pairs']+=1
        alo,ahi=(0.,1.) if a is None else (a,a)
        blo,bhi=(0.,1.) if b is None else (b,b)
        bounds_lo[group].append(alo-bhi)
        bounds_hi[group].append(ahi-blo)
        if a is not None and b is not None:
            values[group].append(a-b)
            outcomes['natural_pairs']+=1
            outcomes['positive' if a>b else 'negative' if a<b else 'tied']+=1
    family=[mean(v) for v in values.values()]
    return dict(outcomes,families=len(family),delta=mean(family) if family else None,
                ci=paired_interval(family) if family else None,
                missing_bounds=[mean(mean(v) for v in bound.values()) for bound in (bounds_lo,bounds_hi)])


def mirror(rows):
    pairs=[]
    for group,legs in rows:
        p,q=legs
        pairs.append((group,points(p,0),points(q,0)))
    # Same original seat team in both legs. The sign of the result flips when the
    # candidate switches teams, so the half-sum measures excess over 50 percent.
    return summary(pairs)


def loss_signature(game,team):
    for ply,actor,a,b,collision,reveal,retired,skip in game['events']:
        mine=retired & (0b0101 << team)
        if not mine:
            continue
        if retired&15==15:
            label='simultaneous-retirement'
        elif b in HQS and b//30%2==team and collision in (1,3) and actor%2!=team:
            label='enemy-hit-home-HQ'
        elif actor%2==team and b in HQS and collision==0:
            label='self-entered-HQ-on-retirement'
        elif actor%2==team and collision in (2,3):
            label='self-attack-lost-piece-on-retirement'
        else:
            label='retirement-without-HQ-hit'
        phase='first-40' if ply<=40 else '41-120' if ply<=120 else 'after-120'
        return label,phase,ply
    return 'no-public-retirement','unclassified',None


def mirror_loss_examples(rows):
    """Select the first logged example per public phase and retirement pattern."""
    cases={}
    for row in rows:
        for team,match in enumerate(row['legs']):
            if points(match,team)!=0:
                continue
            label,phase,ply=loss_signature(match,team)
            key='/'.join((row['name'],row['context'],label,phase))
            if key in cases:
                continue
            events=match['events']
            tail=events[max(0,ply-10):ply] if ply is not None else events[-10:]
            cases[key]=dict(table=row['table'],group=row['group'],team=team,retirement_ply=ply,
                            public_prefix_tail=tail)
    return cases


def analyze(games,mirror_games):
    single=defaultdict(list)
    duel=defaultdict(list)
    losses=defaultdict(Counter)
    completion=Counter()
    for r in games:
        group,seat,partner=r['group'],r['seat'],r['context']
        rows=r['matches']
        for name,game in rows.items():
            completion[game['result']['kind']]+=1
            if name=='v3':
                continue
            a,b=points(game,seat%2),points(rows['v3'],seat%2)
            single[partner+'/'+name].append((group,a,b))
            if a==0:
                tag,phase,_=loss_signature(game,seat%2)
                losses[partner+'/'+name][tag+'/'+phase]+=1
    for r in mirror_games:
        legs=r['legs']
        label=r['name']+'/'+r['context']
        duel[label].append((r['group'],legs))
        for team,game in enumerate(legs):
            completion[game['result']['kind']]+=1
            if points(game,team)==0:
                tag,phase,_=loss_signature(game,team)
                losses[label][tag+'/'+phase]+=1
    return dict(single={k:summary(v) for k,v in sorted(single.items())},
                mirrors={k:mirror(v) for k,v in sorted(duel.items())},
                completion=dict(completion),losses=dict(losses))
