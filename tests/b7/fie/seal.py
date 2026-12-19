"""Only an already-passing frozen player can cross the native model boundary."""
from hashlib import sha256
import json
import struct

from dispatch import BASE,read,history
from gate import gates

RUNS=BASE/'runs'
LAYERS=('first','norm','qkv','context','ff.0','ff.1','ff.4','head')
MAGIC=0x37494642


def fingerprint(digests,chosen):
    payload=[digests,chosen['temp'],chosen['keep']]
    if chosen.get('incumbent'):
        payload.append('one_equal_b3_vote')
    return sha256(json.dumps(payload).encode()).hexdigest()


def approved(gate):
    from cache import digest
    records=[r for r in history() if r['event']=='result' and r['run']==gate]
    assert len(records)==1 and records[0]['verdict']=='H6_PASS'
    folder=RUNS/gate
    cfg=read(folder/'config.json')
    card=read(folder/'card.json')
    assert card==records[0]['card'] and all(gates(card).values())
    selection=RUNS/cfg['selection']
    spec=read(selection/'calibration.json')
    assert spec['parts']==cfg['members']
    chosen=spec['real']['choice']
    assert card['selection']==chosen==read(selection/'card.json')['selection']
    files=[RUNS/n/s/'model.pt' for n,s in cfg['members']]
    hashes=[digest(f) for f in files]
    assert hashes==cfg['model_sha'] and fingerprint(hashes,chosen)==cfg['frozen']==card['frozen']
    return cfg,chosen,files


def write_weights(file,chosen,states):
    import torch
    with file.open('xb') as out:
        ref=states[0]
        vote=int(chosen.get('incumbent',False))
        assert not vote or len(states)==2
        out.write(struct.pack('<9i2f',MAGIC,1,len(states),566,64,12,8,12,vote,chosen['temp'],chosen['keep']))
        for key in ('stock','mean','scale'):
            assert all(torch.equal(s[key],ref[key]) for s in states)
            ref[key].numpy().astype('<f4').tofile(out)
        for s in states:
            assert (s['route'],s['dim'],s['d'],s['steps'])==('A',566,64,12)
            state=s['state']
            assert set(state)=={f'{k}.{v}' for k in LAYERS for v in ('weight','bias')}
            for layer in LAYERS:
                for suffix in ('weight','bias'):
                    a=state[f'{layer}.{suffix}']
                    assert a.isfinite().all()
                    a.t().contiguous().numpy().astype('<f4').tofile(out)


def reference_indices(keys,live):
    import numpy as np
    phase=keys[:,1]*3//keys[:,3]
    owners=keys[:,2]
    used=set()
    roots=[]
    for step in range(16):
        for viewer in range(4):
            for third in range(3):
                allowed=np.flatnonzero((owners==viewer)&(phase==third)&live.any(1))
                idx=next(i for i in allowed if keys[i,0] not in used)
                used.add(keys[idx,0])
                roots.append(int(idx))
    assert len(used)==192
    return sorted(roots)


def parity_reference(folder,selection):
    import numpy as np
    from cache import digest,prepare,directory
    from iteration import prediction
    prepare(['h5'])
    keys=np.load(directory('h5')/'keys.npy')
    live=np.load(directory('h5')/'live.npy')
    q=prediction(selection,digest(BASE/'raw/h5.json'))
    offset=np.r_[0,live.sum(1).cumsum()]
    roots=reference_indices(keys,live)
    assert offset[-1]==len(q)
    with (folder/'parity.bin').open('xb') as out:
        out.write(struct.pack('<i',len(roots)))
        for idx in roots:
            out.write(struct.pack('<4i',*keys[idx,:3],int(live[idx].sum())))
            q[offset[idx]:offset[idx+1]].astype('<f4').tofile(out)


def pack(folder,gate):
    import torch
    from cache import digest
    cfg,chosen,files=approved(gate)
    states=[torch.load(f,map_location='cpu',weights_only=True) for f in files]
    net=folder/'net.bin'
    write_weights(net,chosen,states)
    parity_reference(folder,cfg['selection'])
    return dict(signature=cfg['frozen'],selection=cfg['selection'],model=digest(net),
                reference=digest(folder/'parity.bin'),members=len(states),incumbent=bool(chosen.get('incumbent')))
