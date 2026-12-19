"""Read-only recheck of ledgers, manifests and paired match estimates, zero game play."""
import json
import hashlib
import math
from pathlib import Path
from statistics import mean,stdev
from dispatch import BASE,MAIN,history,read

RUNS=BASE/'runs'


def digest(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def recompute(records,summary):
    # Derive scores from referee results, independently of match_stats and
    # the native unit totals. Deduplicate panel keys before any aggregation.
    seen={}
    points=[]
    for g in records:
        key=(g['split'],g['pair'])
        assert g['result'] in (1,2,3,4) and g['swap'] in (0,1)
        points.append(.5 if g['result']>2 else float(g['swap']==g['result']-1))
        assert points[-1]==g['units']/2 and g['fallbacks']==0
        pair=seen.setdefault(key,{})
        assert g['swap'] not in pair
        pair[g['swap']]=points[-1]
    assert all(set(p)=={0,1} for p in seen.values())
    if 'score' in summary:
        assert len(points)==2*summary['pairs']
        weighted=[(p[0]+p[1])*.5 for p in seen.values()]
        se=stdev(weighted)/math.sqrt(len(seen))
        assert abs(mean(weighted)-summary['score'])<1e-12
        assert abs(se-summary['se'])<1e-12
        assert abs((mean(weighted)-.5)/se-summary['z'])<1e-10
        assert [points.count(n) for n in (1,.5,0)]==summary['wdl']
        assert sum(g['result']==4 for g in records)==summary['truncated']
        assert [weighted.count(i/4) for i in range(5)]==summary['pair_units']
        p=mean(weighted)
        assert abs(400*math.log10(p/(1-p))-summary['elo'])<1e-9
        assert abs(p-.5*summary['truncated']/len(points)-summary['pessimistic'])<1e-10
    ma=sum(g['a'][0] for g in records)
    mb=sum(g['b'][0] for g in records)
    a=sum(g['a'][1]+g['trace_ms'] for g in records)/ma
    b=sum(g['b'][1] for g in records)/mb
    assert abs(a/b-summary['inclusive_ratio'])<1e-9
    assert (ma,mb)==(summary['moves_a'],summary['moves_b'])
    assert abs(sum(g['a'][2] for g in records)/ma-summary['a_nodes'])<1e-8
    assert abs(sum(g['b'][2] for g in records)/mb-summary['b_nodes'])<1e-8
    return set(seen)


def protocol_check(cfg,v,row):
    stage=cfg['kind']
    assert v['signature']==cfg['signature'] and v['locked'] and not v['fallbacks']
    assert v['opponent']==cfg['opponent'] and v['split']==cfg['split']
    assert v['work']['cap']==cfg.get('cap',1930) and v['work'].get('opponent_cap',1930)==1930
    assert (v['work']['profile'],v['work']['nodes'])==('long_dark',65536)
    if stage=='timing':
        assert 'score' not in v and v['games']==64
        return
    if row['verdict']=='TIME_HALT':
        assert v['inclusive_ratio']>1.20
        return
    if stage=='screen':
        index=v['pairs']//150-1
        assert v['pairs'] in (150,300,450) and len(cfg['earlier'])==index
        bound=(2.91,2.06,1.68)[index]
        low=(.5,.515,0.)[index]
        expected='SCREEN_CROSSED' if v['z']>=bound else 'SCREEN_FUTILE' if v['score']<low else (
            'SCREEN_FINAL' if index==2 else 'CONTINUE')
        assert row['verdict']==expected and v['z_required']==bound and v['target']==(v['score']>=.53)
    elif stage=='confirm':
        assert (cfg['split'],cfg['start'],v['pairs'])==(2,5000,450)
        assert (row['verdict']=='CONFIRM_PASS')==(v['score']>=.53 and v['z']>=1.644854)
    else:
        assert stage=='anchor' and (cfg['split'],cfg['start'],v['pairs'])==(1,8500,150)
        assert (row['verdict']=='ANCHOR_PASS')==(v['score']>=.549-2*v['se'])


def block(row,used):
    folder=RUNS/row['run']
    cfg=read(folder/'config.json')
    lines=lambda s:[json.loads(x) for x in (RUNS/s/'games.jsonl').read_bytes().splitlines()]
    rows=lines(row['run'])
    assert len(rows)==cfg['pairs']*2
    keys={(cfg['split'],j) for j in range(cfg['start'],cfg['start']+cfg['pairs'])}
    assert {(r['split'],r['pair']) for r in rows}==keys
    assert all(r['opponent']==cfg['opponent'] for r in rows)
    assert not any(s==1 and 9000<=i<9240 for s,i in keys)
    assert not used.intersection(keys)
    used.update(keys)
    before=[x for e in cfg['earlier'] for x in lines(e)]
    v=read(folder/'summary.json')['value']
    assert v==row['value'] and v['games_sha256']==row['sha256']
    recompute(before+rows,v)
    protocol_check(cfg,v,row)
    return len(rows)


def check_train(folder,v,covered):
    from extend import file,BATCHES,prefix
    seal=folder/'files.json'
    assert digest(seal)==v['hash']
    seals=read(seal)
    lo,hi=v['first'],v['end']
    keys=set(range(lo,hi))
    assert (lo,hi) in BATCHES and keys.isdisjoint(covered)
    assert len(seals)==len(keys)==v['games']<=850 and v['dry']==1
    assert sorted(map(int,seals))==list(range(lo,hi))
    kept=prefix(lo)
    assert all(seals[k]==h for k,h in kept.items())
    assert v.get('preserved',0)==len(kept) and v.get('new',v['games'])==len(keys)-len(kept)
    for i in keys:
        assert digest(file(i))==seals[str(i)],i
    covered.update(keys)


def audit(pending=None):
    from extend import prefix
    events=history()
    if pending is not None:
        assert events[-1]['event']=='preregister' and events[-1]['run']==pending
        events=events[:-1]
    seen={}
    registered=set()
    done=games=0
    used=set()
    train=set()
    kept=set()
    bad=[]
    explained={e['run'] for e in events if e['event']=='explanation'}
    for e in events:
        name=e['run']
        if e['event']=='correction':
            record=read(Path(e['evidence']))
            assert hashlib.sha256(record['evidence'].encode()).hexdigest()==record['sha256']==e['source_sha256']
            assert e['hypothesis'] in record['actions']
            if name=='controller02-6':
                kept.update(map(int,prefix(17800)))
        elif e['event']=='preregister':
            assert name not in registered and not seen
            registered.add(name)
            queue=MAIN/'build/queues'/f'b7-{name}.json'
            assert digest(queue)==e['queue_sha256']
            seen[name]=read(queue)['jobs'][0]
            assert all(Path(s).is_absolute() for s in seen[name]['inputs']+[seen[name]['out']])
        elif e['event']=='result':
            job=seen.pop(name)
            path=Path(job['out'])
            manifest=read(Path(str(path)+'.run.json'))
            if e['verdict'].endswith('HALT') or e.get('card',{}).get('drift'):
                assert name in explained
            if e['rc']:
                assert manifest['status']=='failed'
                bad.append(name)
                continue
            assert manifest['status']=='done' and digest(path)==e['sha256'],name
            assert manifest['lines']==job['lines']==sum(1 for line in path.read_bytes().splitlines() if line)
            assert all(digest(Path(k))==h for k,h in manifest['hashes'].items()),name
            if path.name=='games.jsonl':
                games+=block(e,used)
            if e['verdict']=='TRAIN_BLOCK_SEALED':
                check_train(path.parent,e['value'],train)
            if e['verdict']=='ACTIVATION_PASS':
                v=e['value']
                assert v['parity']['parity_roots']>=100 and v['parity']['max_probability_error']<1e-4
                a=v['activation']
                assert a['isolation']==a['repeat']==48 and not a['fallbacks'] and a['rate']>=.05
                assert a['visible_changed'] and a['baseline_agreements']==256
                if 'control' in v:
                    assert v['control']['zero_parity']==64 and v['control']['term_changed']>0
            done+=1
    assert not seen
    return dict(done=done,retained_failures=bad,explained=len(explained),verified_games=games,
                distinct_pairs=len(used),extra_train=len(train),unbatched_train=len(kept-train))


if __name__=='__main__':
    print(json.dumps(audit(),allow_nan=False))
