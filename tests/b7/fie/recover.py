"""A raw exporter exited 0 but the Windows grandchild lost its stdout handle.
Preserve that manifest. Validate already finished streams in an independent job.
"""
from pathlib import Path
import json
import sys
import time

from dispatch import BASE,MAIN,FENCE,HERE,read,launch,native_files

ORIGINAL=BASE/'runs/raw01'
RAW=BASE/'raw'


def prove_one(name,group,first,end):
    import numpy as np
    import cache
    import tape
    from export import inputs
    from metrics import paired,distribution
    m=read(RAW/(name+'.json'))
    assert (m['first'],m['end'],m['group'])==(first,end,group)
    assert m['input_hash']==inputs(group,first,end) and m['exe']==cache.digest(BASE/'raw01.exe')
    r,k,events,geo,dist,_=cache.raw_data(name)
    index=tape.EventIndex(k,events)
    assert len(cache.prefix_check(r,k,events,geo,dist,index))==12
    y=np.fromfile(RAW/(name+'.y'),'i1').reshape(-1,75)
    n=len(r)
    phase=k[:,1]*3//k[:,3]
    assert np.bincount(phase).tolist()==m['thirds']
    assert len(np.unique(k[:,0]*3+phase))==3*(end-first)
    losses=np.zeros((2,n))
    count=np.zeros(n,dtype=np.int64)
    errors=0
    for i in range(0,n,256):
        take=slice(i,i+256)
        x=r[take]['live']
        info=r[take]['info'][:,:75]
        live=(info[...,0]>=0)&(info[...,4]<0)
        assert np.all(((1<<y[take].astype(np.int32))&info[...,2]>0)|(info[...,5]==0))
        rows=np.nonzero(live)[0]
        count[take]=live.sum(1)
        for side in range(2):
            a=x[...,12*side:12*side+12][live]
            loss,err,_=distribution(a,y[take][live])
            losses[side,take]=np.bincount(rows,weights=loss,minlength=len(x))
            if side==0:
                errors+=int(err.sum())
    assert count.sum()==m['pieces'] and errors==m['confident_errors']
    assert np.allclose(losses.sum(1)/count.sum(),[m['hv3'],m['hv1']],atol=1e-9,rtol=0)
    assert abs(np.mean(losses[0,count>0]/count[count>0])-m['decision'])<1e-9
    return paired(k[:,0],count,losses[1]-losses[0])


def prove():
    import cache
    before=time.perf_counter()
    old=read(ORIGINAL/'result.json.run.json')
    assert (old['status'],old['lines'],old['rc'])==('failed',0,0)
    assert all(cache.digest(Path(p))==h for p,h in old['hashes'].items())
    assert cache.digest(BASE/'raw01.exe')==read(BASE/'raw01.build.json')['exe']
    parts=read(ORIGINAL/'config.json')['parts']
    checks={p[0]:prove_one(*p) for p in parts}
    assert checks['h5']['gain']>0 and checks['h5']['ci'][0]>0
    h5=read(RAW/'h5.json')
    value={k:h5[k] for k in ['games','roots','pieces','hv3','hv1','decision','thirds','confident_errors']}
    value['hv3_gain']=checks['h5']['gain']
    return dict(metric='h5 b3-1 vs HV1 and all four independently rehashed exports',
                value=value,SE=checks['h5']['se'],stages={'verify':time.perf_counter()-before},
                coverage=checks,verdict='RAW_VERIFIED',next='Launch A01 probe at fixed size, no new export')


def plan():
    cfg=dict(name='rawproof',kind='verify',entry='recover.py',torch=True,minutes=10,stop=FENCE.isoformat(),
             hypothesis='All per-shard raw01 outputs are intact despite stdout loss. Their native HV3 gain should reproduce independently.',
             power=dict(n=400,sd=.06,effect=.018,expected=.051,kind='probe',source='HV3 NOTES .051 nat measured against HV1; deterministic recheck'),
             required='All hashes, labels, counts and all phase prefixes agree. Positive control CI above zero.',
             kill='One mismatch invalidates the raw inputs, stop before fitting.',
             success='Train A01 on fixed tr12 and tr04 with h5 selection only',fail='explain data failure, never trim any panel',
             risk='A 0 return code with missing stdout could conceal unfinished files')
    return launch(cfg,native_files()+[ORIGINAL/'result.json.run.json',ORIGINAL/'config.json',
                  BASE/'raw01.exe',BASE/'raw01.build.json',*sorted(RAW.glob('*.json'))])


if __name__=='__main__':
    if sys.argv[1:]==['register']:
        sys.exit(plan())
    print(json.dumps(prove(),allow_nan=False))
