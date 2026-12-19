"""Check all local queue outputs, preserving explicit interrupted-job exceptions.

The two abandoned streams never supply training examples. The first partial
class run failed its inventory assertion and contributed no scored decision.
"""
from hashlib import file_digest,sha256
from pathlib import Path
from datetime import datetime,timedelta
import json
import subprocess
import sys

ROOT = Path.cwd()
WORK = ROOT/'build/c6h'
LAB = ROOT/'archive/lab/codex-6h/run'
OLD = {'build/c6h/g3.json','build/c6h/g3-pool.json','build/c6h/belief/4.jsonl'}
SEAL = LAB/'checksums.json'


def load(p):
    return json.loads(Path(p).read_bytes())


def sha(p):
    with Path(p).open('rb') as f:
        return file_digest(f,'sha256').hexdigest()


def inspect():
    manifests = sorted(WORK.rglob('*.run.json'))
    assert manifests
    complete,partial=[],[]
    for manifest in manifests:
        m=load(manifest)
        out=manifest.relative_to(ROOT).as_posix()[:-9]
        if out in OLD:
            assert m['status']=='failed' and not m['lines']
            partial.append(out)
        else:
            complete.append(out)
    for names,rc in [(complete,0),(partial,1)]:
        if not names:
            continue
        check=subprocess.run([sys.executable,'tools/runq.py','check',*names],capture_output=True,text=True)
        if check.returncode!=rc:
            raise RuntimeError('unexpected runq check: '+check.stdout+check.stderr)
        if rc==1:
            assert set(check.stdout.splitlines())=={f'runq: {p}: failed' for p in names}
    assert set(partial)==OLD
    assert (WORK/'belief/4.jsonl.err').read_text().strip()=='inconsistent simulated inventory'
    join=load(WORK/'joined.json')
    for name,proof in zip(['leaf-g3.pos','leaf-g3-pool.pos'],join['matched'],strict=True):
        assert proof['bytes']==(WORK/name).stat().st_size and proof['sha256']==sha(WORK/name)
    return complete,partial


def validate_schedule():
    b=load(WORK/'session_budget.json')
    t0=datetime.fromisoformat(b['t0'])
    first=datetime.fromisoformat(b['b1_end'])
    end=datetime.fromisoformat(b['hard_stop'])
    assert first==t0+timedelta(minutes=150)
    assert end==datetime.fromisoformat(b['b2_end'])==t0+timedelta(minutes=330)
    entries=[json.loads(x) for x in (WORK/'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
    required={'hypothesis','pre_mortem','primary_metric','value','SE','minutes','cumulative_minutes','verdict','next'}
    for r in entries:
        assert required<=r.keys()
    starts,stops={},{}
    for p in WORK.rglob('*.run.json'):
        m=load(p)
        start,stop=[datetime.fromisoformat(m[k]) for k in ('start','end')]
        assert t0<=start<=stop<=end
        starts[m['queue']]=min(start,starts.get(m['queue'],start))
        stops[m['queue']]=max(stop,stops.get(m['queue'],stop))
    events=sorted((t,q) for q,t in starts.items())
    assert stops['speed1']-starts['speed0']<=timedelta(minutes=25)
    assert stops['speed1']-stops['speed0']<=timedelta(minutes=20)
    assert stops['c6-ol1-shards']-starts['c6-ol1']<=timedelta(minutes=45)
    assert stops['headroom-witness']-starts['headroom']<=timedelta(minutes=50)
    joint=datetime.fromisoformat('2026-12-15T18:47:03Z')
    assert stops['joint-fit']-joint<=timedelta(minutes=55)
    assert max(stops.values())-joint<=timedelta(minutes=110)
    if 'joint-screen' in stops:
        assert stops['joint-screen']-starts['joint-probe']<=timedelta(minutes=55)
    for i,(time,name) in enumerate(events):
        q=load(ROOT/'build/queues'/(name+'.json'))
        assert q['name']==name and q['threads']==32 and 0<q['budget_minutes']<=60
        assert q['question'] and q['power'] and q['decides']
        assert stops[name]-time<=timedelta(minutes=q['budget_minutes'])
        assert stops[name]<=(first if q['c6h_block']==1 or time<first else end)
        records=[r for r in entries if r.get('queue',r.get('run'))==name]
        assert len(records)==1,(name,len(records))
        assert datetime.fromisoformat(records[0]['time'])+timedelta(seconds=1)>=stops[name],name
        if i+1<len(events):
            assert datetime.fromisoformat(records[0]['time'])<=events[i+1][0],name
    return events,entries


def panel_evidence():
    from sample import sample
    folder=WORK/'belief'
    rows=[json.loads(x) for x in (folder/'h4.jsonl').read_text().splitlines()]
    wanted=[f'h4 {i} {p}' for i,p in sample(rows)]
    assert wanted==(folder/'cases.txt').read_text().splitlines()
    result=load(folder/'report.json')
    assert (result['cases'],result['games'],result['aa'])==(500,400,32)
    assert set(result['arms'])==set('0123456')|{'ru'}
    assert result['bootstrap']==50000
    assert result['matched']['4']['invalid_before']>0 and set(result['matched'])==set('345')
    witness=load(folder/'witness.json')
    assert witness==dict(cases=500,inventory_failure=1,same_index_and_ply=True)
    names=['headroom','headroom-matched','headroom-witness','c6-ol1-shards','joint-records','joint-fit']
    names.extend(p.stem for p in (ROOT/'build/queues').glob('joint-*.json') if p.stem not in names)
    for name in names:
        q=load(ROOT/'build/queues'/(name+'.json'))
        for j in q['jobs']:
            if name=='headroom' and j['id'] in ('4','attribution'):
                continue
            m=load(j['out']+'.run.json')
            assert m['status']=='done' and m['id']==j['id'] and m['lines']==j['lines']
            assert m['env']==j.get('env',{}) and m['cmd'][1:]==j['cmd'][1:]
            assert set(j['inputs'])<=set(m['hashes']),j['id']
    return result['decision']['branch']


def joint_evidence():
    from joint_plans import passed
    folder=WORK/'joint'
    assert load(WORK/'belief/report.json')['decision']['selected']=='0'
    meta=load(folder/'trained.json')
    assert meta['threads']==32 and meta['epochs']==6 and meta['seeds']==[1,2,3]
    assert all(len(h)==6 for h in meta['train_losses'])
    dump=load(folder/'dump.json')
    assert dump['games']==1600 and dump['rows']==meta['rows'] and dump['roots']==meta['roots']
    parity=load(folder/'parity.json')
    assert parity['max_error']<1e-4 and parity['rows']==meta['reference_rows'] and parity['roots']==128
    assert load(folder/'synthetic.json')['cpp_error']<1e-4
    gate=load(folder/'gate.json')
    a,b=gate['changed'],gate['unchanged']
    assert a['decisions']==328 and b['decisions']==172
    assert a['rows']+b['rows']==gate['all']['rows']
    assert gate['gate']==(a['rel']<0 and b['rel']<=.005)
    assert gate['gate']==(folder/'probe.json').is_file()
    if not gate['gate']:
        assert not (WORK/'joint-screen.json').exists()
        return 'offline_stop'
    active=passed(load(folder/'probe.json'))
    assert active==(WORK/'joint-screen.json').is_file()
    if active:
        screen=load(WORK/'joint-screen.json')
        assert (screen['start'],screen['end'],screen['pairs'],screen['games'])==(3250,3449,200,400)
    return 'screen' if active else 'root_stop'


def seal(outputs,events):
    # Seal final stdout too. The queue checks its line count and inputs,
    # but otherwise a changed final statistic could escape verification.
    files=[Path(p) for p in outputs]+[Path(p+'.run.json') for p in outputs]
    files.extend(ROOT/'build/queues'/(name+'.json') for _,name in events)
    digest=sha256()
    for p in sorted(files,key=lambda p:p.resolve().relative_to(ROOT).as_posix()):
        digest.update((p.resolve().relative_to(ROOT).as_posix()+' '+sha(p)+'\n').encode())
    checks=dict(outputs=len(outputs),receipts_and_plans=digest.hexdigest(),
                ledger=sha(WORK/'ledger.jsonl'),budget=sha(WORK/'session_budget.json'),
                leaf=sha(WORK/'gate.json'),diagnosis=sha(WORK/'belief/report.json'),
                joint_gate=sha(WORK/'joint/gate.json'),joint_model=sha('data/derived/hv4/c6-joint.bin'),
                champion=sha('data/derived/hv3/b3-1.bin'),candidate=sha('data/derived/hv4/c6-ol1.bin'))
    assert checks['champion']==load('tests/hv3/final.json')['four_dark']['model_sha256']
    if sys.argv[1:]==['--seal']:
        with SEAL.open('x',encoding='utf-8') as f:
            json.dump(checks,f,indent=2)
            f.write('\n')
    else:
        assert len(sys.argv)==1
        assert load(SEAL)==checks,'evidence changed'


def main():
    complete,partial=inspect()
    events,entries=validate_schedule()
    assert load(WORK/'g1.json')['games']==498 and load(WORK/'joined.json')['games']==5894
    assert load(WORK/'clean-proof.json')['match'] and load(WORK/'pool-proof.json')['match']
    assert load(WORK/'gate.json')['games']==load(WORK/'h5.json')['games']
    assert load(WORK/'speed1.json')['shape']==[3,16,16]
    assert load(WORK/'speed1.json')['leaves']==load(WORK/'speed0.json')['leaves']
    assert load(WORK/'parity.json')['max_logit_error']<2e-5 and load(WORK/'gate.json')['max_logit_error']<2e-5
    branch=panel_evidence()
    joint=joint_evidence()
    seal(complete+partial,events)
    print(json.dumps(dict(complete=len(complete),interrupted=len(partial),queues=len(events),
                          route=branch,joint=joint,ledger_lines=len(entries),ledger_sha256=sha(WORK/'ledger.jsonl'),
                          budget_sha256=sha(WORK/'session_budget.json'),checked=True)))


if __name__=='__main__':
    main()
