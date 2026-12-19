"""C0 late-half sampling preparation only. Does not read game files on import."""
from pathlib import Path
import struct
import numpy as np

HEADER=struct.Struct('<5i')
MOVE=struct.Struct('<BB')  # native sizeof(Move)==2 is enforced in raw.h


def ply_count(size):
    n,tail=divmod(size-HEADER.size,MOVE.size)
    if tail or n<2:
        raise ValueError('invalid size or no second-half decision')
    return n


def choose(n,rng):
    # Retain short games too. Keep the old 20-ply margin where possible.
    lo=(n+1)//2
    hi=max(lo+1,n-20)
    if not 0<lo<hi<=n:
        raise ValueError('invalid second-half interval')
    return int(rng.integers(lo,hi))


def produce(source,out):
    rng=np.random.default_rng(4401)
    cases=[]
    for index in range(4400,4800):
        file=Path(source)/f'g-1-{index}.bin'
        with file.open('rb') as f:
            schema,dark,split,observed,result=HEADER.unpack(f.read(HEADER.size))
        assert (schema,dark,split,observed)==(1,1,1,index) and 1<=result<=4
        n=ply_count(file.stat().st_size)
        t=choose(n,rng)
        assert n<=2*t<2*n
        cases.append(f'h6 {index} {t}')
    assert len(cases)==400
    with Path(out).open('x',encoding='ascii',newline='\n') as f:
        f.write('\n'.join(cases)+'\n')
    return len(cases)

def validate_arms(cases,rows):
    # c0_tools.report silently omits incomplete panels. Reject before scoring.
    wanted={}
    for line in cases:
        group,index,ply=line.split()
        assert group=='h6' and int(index) not in wanted
        wanted[int(index)]=int(ply)
    assert set(wanted)==set(range(4400,4800))
    observed=set()
    movers={}
    for row in rows:
        i,arm=row['index'],row['arm']
        assert row['dir']=='h6' and wanted[i]==row['ply'] and arm in range(9)
        assert (i,arm) not in observed and 1<=row['result']<=4
        assert row['mover'] in range(4) and movers.setdefault(i,row['mover'])==row['mover']
        observed.add((i,arm))
    assert len(observed)==9*len(wanted)
    return len(observed)
