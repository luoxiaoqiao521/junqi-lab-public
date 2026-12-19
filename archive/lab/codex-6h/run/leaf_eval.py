"""Independent replay of a serialized OL1 model. Only non-root search leaves define the gate."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import numpy as np

N = 129 * 24 + 17
COLS = N + 8


def model(path):
    with open(path, 'rb') as f:
        assert struct.unpack('<4i', f.read(16)) == (3, N, 16, 16)
        params = [np.fromfile(f, dtype='<f4', count=np.prod(shape)).reshape(shape)
                  for shape in [(3,N,16), (3,16), (3,16,16), (3,16), (3,16), (3,)]]
        a, b = np.fromfile(f, dtype='<f8', count=6).reshape(2, 3)
        assert not f.read(1) and (a > 0).all()
    return params, a, b


def forward(params, x):
    w1, b1, w2, b2, w3, b3 = params
    probs = []
    for i in range(3):
        u = np.maximum(x @ w1[i] + b1[i], 0)
        v = np.maximum(u @ w2[i] + b2[i], 0)
        z = v.astype(float) @ w3[i] + b3[i]
        probs.append(1 / (1 + np.exp(-z)))
    return np.array(probs)


def loss(p, y):
    p = np.clip(p, 1e-6, 1-1e-6)
    return -(y*np.log(p) + (1-y)*np.log1p(-p))


def gate(D, params, a, b):
    leaf = D[:,7] == 0
    p = forward(params, D[:,8:])
    phase = np.select([D[:,2]<60,D[:,2]<160], [0,1], 2)
    hand = 1/(1+np.exp(-(a[phase]*D[:,5]/100+b[phase])))
    h = loss(hand, D[:,6])
    e = loss(p.mean(0), D[:,6])
    assert np.isfinite(h+e).all() and set(np.unique(D[:,7])) == {0., 1.}
    ids, inv = np.unique(D[leaf,0], return_inverse=True)
    assert min(ids)>=2400 and max(ids)<2800
    d, base = np.bincount(inv, (e-h)[leaf]), np.bincount(inv, h[leaf])
    n = np.bincount(inv)
    delta = d.sum()/n.sum()
    rel = d.sum()/base.sum()
    rng = np.random.default_rng(93480121)
    boot = rng.integers(len(ids),size=(50000,len(ids)),dtype=np.int32)
    rels = d[boot].sum(1)/base[boot].sum(1)
    ci = np.quantile(rels,[.025,.975])
    sd = float(((d-delta*n)/n.mean()).std(ddof=1))
    need = int(np.ceil((2*sd/(.015*h[leaf].mean()))**2))
    return dict(games=len(ids), leaves=int(leaf.sum()), roots=int((~leaf).sum()),
                hand=float(h[leaf].mean()), ensemble=float(e[leaf].mean()), rel=float(rel),
                delta=float(delta), sd=sd, se=float(sd/np.sqrt(len(ids))), se_rel=float(rels.std(ddof=1)),
                ci_rel=ci.tolist(), need_for_1p5=need, powered_at_1p5=bool(need<=len(ids)),
                seeds_rel=[float(loss(q[leaf],D[leaf,6]).sum()/base.sum()-1) for q in p],
                root_rel=float(e[~leaf].sum()/h[~leaf].sum()-1),
                by_phase=[dict(n=int((leaf&(phase==k)).sum()),
                               rel=float(e[leaf&(phase==k)].sum()/h[leaf&(phase==k)].sum()-1)) for k in range(3)],
                gate=bool(rel<=-.015 and ci[1]<0))


def main():
    kind, path, pos = sys.argv[1:]
    params,a,b = model(path)
    rows = np.fromfile(pos,dtype='<f4',count=1024*COLS).reshape(1024,COLS)
    mean = np.clip(forward(params, rows[:,8:]).mean(0),1e-6,1-1e-6)
    cpp = subprocess.check_output(['data/derived/hv2/c6_ol_check.exe', path, pos, '1024'], text=True,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).splitlines()
    assert len(cpp)==1025 and json.loads(cpp[-1])['rows']==1024
    err = np.max(np.abs(np.array(cpp[:-1],float)-np.log(mean/(1-mean))))
    assert err < 2e-5, f'C++ and numpy mismatch: {err}'
    out = dict(parity_rows=1024, max_logit_error=float(err), scalar_avx_bound=1e-8)
    if kind=='gate':
        D = np.memmap(pos, mode='r', dtype='<f4').reshape(-1,COLS)
        out.update(gate(D,params,a,b))
    else:
        assert kind=='parity'
    print(json.dumps(out,allow_nan=False))


if __name__=='__main__':
    main()
