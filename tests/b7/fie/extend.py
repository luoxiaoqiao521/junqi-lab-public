"""Controller 01, item 4. Generate exactly one new immutable train-only split-0 block."""
from datetime import timedelta
from time import perf_counter
import sys
import json
import struct
import subprocess
from dispatch import BASE,MAIN,FENCE,history,read,launch,now,create
from native import native_inputs,ensure_champion,HV3
from correction import RECORD,NOTE,RECORD2,NOTE2
from hashlib import sha256

GEN=MAIN/'data/derived/hv2/c6_jplay.exe'
DIRECTORY=GEN.parent/'j0'
BATCHES=[(i,min(i+850,19000)) for i in range(14400,19000,850)]
FINGERPRINT='ea9ac5d2d0a94e1d35e92e46c89f56340b0719d3f315d443bbef64324e615e98'


def file(index):
    return DIRECTORY/f'g-1-{index}.bin'


def batch_name(first):
    return 'j17800r' if first==17800 else 'j'+str(first)


def prefix(lo):
    if lo!=17800:
        return {}
    note=read(RECORD2)
    assert sha256(note['evidence'].encode()).hexdigest()==note['sha256']==NOTE2
    assert sorted(map(int,note['kept']))==list(range(17800,17906))
    for k,expected in note['kept'].items():
        assert sha256(file(int(k)).read_bytes()).hexdigest()==expected
    return note['kept']


def check_window(lo,hi):
    assert (lo,hi) in BATCHES and 2<=hi-lo<=850
    kept=prefix(lo)
    assert not any(file(i).exists() for i in range(lo+len(kept),hi)),'train deal already exists'
    assert file(lo-1).is_file() and sha256(GEN.read_bytes()).hexdigest()==FINGERPRINT
    assert read(RECORD)['sha256']==NOTE
    ensure_champion()
    return kept


def register(first):
    lo,hi=next(b for b in BATCHES if b[0]==first)
    kept=check_window(lo,hi)
    resume=lo+len(kept)
    assert now()+timedelta(seconds=(hi-resume)*.7+25)<FENCE
    if kept:
        assert any(r['run'].startswith('s2w') and r.get('verdict') in
                   ('SCREEN_FINAL','SCREEN_FUTILE','SCREEN_CROSSED','TIME_HALT') for r in history())
    if lo>14400:
        prev=[r for r in history() if r['event']=='result' and r['run']==batch_name(lo-850)]
        assert len(prev)==1 and prev[0]['verdict']=='TRAIN_BLOCK_SEALED'
    cfg=dict(name=batch_name(lo),entry='extend.py',kind='data',minutes=15,stop=FENCE.isoformat(),first=lo,end=hi,resume=resume,
             hypothesis=f'Can frozen HV3 fill split 0 j0 [{resume},{hi}) without rewriting the {len(kept)} preserved games, 100% complete?',
             power=dict(n=hi-resume,sd=0,effect=1.,expected=1.,kind='probe',
                        source='Four complete prior B0 blocks of 850 took 539-557 s each with the same binary. Deterministic coverage, no score test.'),
             required='one valid dry game before batch, every requested file, contiguous, 20+2*n bytes, split 0. Later refit requires .010 extra h5 nat, all gates.',
             risk='a stale generator may target the wrong split, or data returns may saturate below the .010 gain required for another candidate',
             kill='any missing row or ABI change, no overwrite, respect freeze',
             success='finish the fixed data bank and check the remaining window before any refit',
             fail='stop data growth and preserve intact files, prioritise combined player')
    return launch(cfg,native_inputs()+[GEN,RECORD,RECORD2])


def run(path):
    cfg=read(path)
    first,end=cfg['first'],cfg['end']
    seals=check_window(first,end)
    resume=first+len(seals)
    assert resume==cfg['resume']
    stages={}
    for name,a,b in [('dry',resume,resume+1),('block',resume+1,end)]:
        t=perf_counter()
        raw=subprocess.check_output([GEN,HV3,'j0',str(a),str(b),'32','train-joint'],cwd=MAIN,
                                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        rows=[json.loads(line) for line in raw.splitlines()]
        assert len(rows)==b-a
        for i,r in enumerate(rows,a):
            data=file(i).read_bytes()
            assert r['index']==i and r['result'] in range(1,5) and r['plies']>0
            assert len(data)==20+2*r['plies'] and struct.unpack_from('<5i',data)==(1,1,0,i,r['result'])
            seals[str(i)]=sha256(data).hexdigest()
        (path.parent/(name+'.jsonl')).write_bytes(raw)
        stages[name]=perf_counter()-t
    create(path.parent/'files.json',seals)
    assert len(seals)==end-first
    status=(f"# B7 · training block [{first}, {end}) sealed, including one-game dry check\n\n"
            f"Internal best [{cfg['internal_best']}](runs/{cfg['internal_best']}/card.json). Frozen [a01vote](runs/a01gate/card.json), "
            "s1 fixed 450 pairs .52222, did not cross. K1 147s, K2 no re-dumps, K3 zero missed checks.\n\n"
            "Next 1. Check remaining offline window. 2. Only a qualified refit can use 10000-10449. "
            "Blocker: a full incremental export and refit require about 17 minutes before the offline cutoff.")
    return dict(metric='validated split 0 games',value=dict(games=end-first,first=first,end=end,
                dry=1,preserved=resume-first,new=end-resume,hash=sha256((path.parent/'files.json').read_bytes()).hexdigest()),SE=None,
                verdict='TRAIN_BLOCK_SEALED',next=cfg['success'],internal_best=cfg['internal_best'],stages=stages,status=status)


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(register(int(sys.argv[2])))
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
