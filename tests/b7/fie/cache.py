"""Materialise public arrays once per Python feature recipe. Labels stay separate."""
from hashlib import file_digest
from pathlib import Path
import json
import time
import numpy as np
import torch
import tape

BASE=Path('D:/junqi-lab/build/b7')
RAW=BASE/'raw'
DT=tape.ROOT_DTYPE
CHUNK=256


def digest(file):
    with file.open('rb') as f:
        return file_digest(f,'sha256').hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def schema():
    # Version the writer, not the read-only loader. The historical builder
    # fingerprint maps explicitly to the original whole-module cache key.
    from hashlib import sha256
    raw=Path(__file__).read_bytes().replace(b'\r\n',b'\n')
    writer=raw[:raw.index(b'def schema():')]+raw[raw.rindex(b'def directory(part):'):raw.rindex(b'def checked_split(')]
    code=sha256(writer).hexdigest()
    legacy='9271c2cc78f7acbddef390d821b82da5f933fb8a8f6cc30b8a8c5aedce9edd60'
    return digest(Path(tape.__file__))[:16]+'-'+('b1a218ceec632cbb' if code==legacy else code[:16])


def directory(part):
    return BASE/'cache'/schema()/part


def raw_data(part):
    prefix=RAW/part
    meta=read(prefix.with_suffix('.json'))
    assert meta['move_bytes']==2 and meta['prefix'] and meta['games_missing_third']==0
    for suffix,h in meta['hashes'].items():
        assert digest(prefix.with_suffix('.'+suffix))==h,('raw corruption',part,suffix)
    keys=np.fromfile(prefix.with_suffix('.keys'),'<i4').reshape(-1,5)
    assert np.array_equal(np.unique(keys[:,0]),np.arange(meta['first'],meta['end']))
    assert np.all((keys[:,1]>=0)&(keys[:,1]<keys[:,3])) and np.all(np.diff(keys[:,0]*65536+keys[:,1])>0)
    assert np.all((keys[:,2]>=0)&(keys[:,2]<4)) and len(keys)==meta['roots']
    evt=np.fromfile(prefix.with_suffix('.events'),'<i2').reshape(-1,9)
    assert len(evt)==meta['plies'] and keys[-1,3]+keys[-1,4]==len(evt)
    raw=np.memmap(prefix.with_suffix('.x'),mode='r',dtype=DT)
    assert len(raw)==len(keys)
    geo=np.fromfile(prefix.with_suffix('.geo'),'<i2')
    stock=geo[-12:].astype('f')
    geo=geo[:-12].reshape(129,263)
    assert stock.sum()==25 and (stock>0).all()
    return raw,keys,evt,geo[:,:5],geo[:,5:].reshape(129,129,2),stock


def prefix_check(raw,keys,evt,geo,dist,index):
    # Check that Python assembly ignores future tape events and the true length
    # for all viewer roles across the three evaluation thirds.
    phases=keys[:,1]*3//keys[:,3]
    seen=[]
    for viewer in range(4):
        for phase in range(3):
            idx=np.flatnonzero((phases==phase)&(keys[:,2]==viewer)&(keys[:,1]>0))
            if not len(idx):
                continue
            j=int(idx[0])
            key=keys[j:j+1]
            off=int(key[0,4])
            t=int(key[0,1])
            cut=key.copy()
            cut[:,3:]=[t,0]
            earlier=tape.EventIndex(cut,evt[off:off+t])
            full=tape.items(raw[j:j+1],key,index,geo,dist)
            short=tape.items(raw[j:j+1],cut,earlier,geo,dist)
            assert all(a.tobytes()==b.tobytes() for a,b in zip(full,short,strict=True)),'Python future leakage'
            seen.append([viewer,phase])
    if len(np.unique(keys[:,0]))>=400:
        assert len(seen)==12,'missing viewer or phase'
    return seen


def write_public(part):
    folder=directory(part)
    raw,keys,evt,geo,dist,stock=raw_data(part)
    folder.mkdir(exist_ok=False,parents=True)
    index=tape.EventIndex(keys,evt)
    prefix=prefix_check(raw,keys,evt,geo,dist,index)
    sums=0.
    squares=0.
    total=0
    arrays={}
    for start in range(0,len(raw),CHUNK):
        sl=slice(start,start+CHUNK)
        rows=raw[sl]
        z,e,live,support=tape.items(rows,keys[sl],index,geo,dist)
        assert np.isfinite(z).all()
        p=tape.rank_bases(rows['info'],rows['live'],live,support,torch.from_numpy(stock))
        active=rows['info'][:,:75,5].astype(bool)
        for name,data in [('x',z),('edge',e),('p',p),('live',live),('active',active),
                          ('moved',rows['info'][:,:75,3])]:
            if start==0:
                arrays[name]=np.lib.format.open_memmap(folder/(name+'.npy'),dtype=data.dtype,mode='w+',
                                                        shape=(len(raw),*data.shape[1:]))
            arrays[name][sl]=data
        a=torch.from_numpy(z).view(-1,z.shape[2])
        sums=sums+a.sum(0).double()
        squares=squares+a.square().sum(0).double()
        total+=len(a)
    for a in arrays.values():
        a.flush()
    assert int(arrays['live'].sum())==read((RAW/part).with_suffix('.json'))['pieces']
    np.save(folder/'keys.npy',keys)
    np.savez(folder/'stats.npz',sums=sums.numpy(),squares=squares.numpy(),n=total,stock=stock)
    seal=dict(raw=digest((RAW/part).with_suffix('.json')),schema=schema(),roots=len(keys),prefix=prefix,
              files={f.name:digest(f) for f in sorted(folder.glob('*.np*'))})
    with (folder/'ready.json').open('x') as f:
        json.dump(seal,f,indent=1)


def prepare(parts):
    times={}
    for part in parts:
        t=time.perf_counter()
        folder=directory(part)
        if folder.exists():
            seal=read(folder/'ready.json')
            assert seal['raw']==digest((RAW/part).with_suffix('.json')) and seal['schema']==schema()
            for file,sha in seal['files'].items():
                assert digest(folder/file)==sha,'feature cache integrity'
        else:
            write_public(part)
        times[part]=time.perf_counter()-t
    return times


def checked_split(parts,role):
    seen=set()
    limit=14400
    if role=='train' and any(p.startswith('ex') for p in parts):
        from wide import expanded_windows
        expanded_windows(parts)
        limit=19000
    for name in parts:
        m=read((RAW/name).with_suffix('.json'))
        start,end=m['first'],m['end']
        valid={'train':('j0',9800,limit),'cal':('j0',9400,9800),
               'h5':('h5',2400,2800),'h6':('h6',4400,4800)}
        g,a,b=valid[role]
        assert m['group']==g and a<=start<end<=b and not seen.intersection(range(start,end))
        seen.update(range(start,end))
    if role!='train':
        assert len(seen)==400
    else:
        assert seen==set(range(9800,9800+len(seen)))
    return len(seen)


class Part:
    def __init__(self,name,readonly=False):
        folder=directory(name)
        self.name=name
        # On Windows COW mapping reserves commit for the whole file per
        # process. Keep the large, doubled x and edge banks read-only.
        # Only a copied, writable batch can become a torch tensor.
        for field in ['x','edge','p','active','live','moved','keys']:
            mode='r' if readonly and field in ('x','edge') else 'c'
            array=np.load(folder/(field+'.npy'),mmap_mode=mode)
            if mode=='r':
                assert not array.flags.writeable
                setattr(self,field,array)
            else:
                setattr(self,field,torch.from_numpy(array))
        self.n=len(self.x)
        with np.load(folder/'stats.npz') as s:
            self.sums,self.squares,self.total=s['sums'],s['squares'],int(s['n'])
            self.stock=torch.from_numpy(s['stock'])
        # The only reader of the referee stream in the training path.
        labels=(RAW/name).with_suffix('.y')
        assert digest(labels)==read((RAW/name).with_suffix('.json'))['hashes']['y']
        self.y=torch.from_numpy(np.fromfile(labels,dtype='i1').reshape(self.n,75)).long()
        assert (((self.y>=0)&(self.y<12)).all() and (self.p.gather(2,self.y.unsqueeze(-1))>0).all())
        assert self.n==len(self.keys) and self.live.any() and (self.live<=self.active).all()

    def batch(self,ix):
        def select(v):
            if isinstance(v,torch.Tensor):
                return v.index_select(0,ix)
            rows=v[ix.numpy()]
            assert rows.flags.writeable and not np.shares_memory(rows,v)
            return torch.from_numpy(rows)
        return tuple(select(v) for v in (self.x,self.edge,self.p,self.y,self.active,self.live))


class Data:
    def __init__(self,names,role,readonly=False):
        self.games=checked_split(names,role)
        assert not readonly or role=='train'
        self.parts=[Part(name,readonly) for name in names]
        self.n=sum(p.n for p in self.parts)
        self.dim=self.parts[0].x.shape[2]
        self.stock=self.parts[0].stock
        assert all(p.x.shape[2]==self.dim and torch.equal(p.stock,self.stock) for p in self.parts)
        self.role=role

    def normalization(self):
        assert self.role=='train'
        n=sum(p.total for p in self.parts)
        mean=sum(p.sums for p in self.parts)/n
        var=sum(p.squares for p in self.parts)/n-mean**2
        return torch.tensor(mean,dtype=torch.float32),torch.tensor(1/np.sqrt(var.clip(.0025)),dtype=torch.float32)

    def batches(self,size,shuffle):
        # Shards are interleaved, and roots are shuffled independently inside each shard.
        batches=[]
        for p in self.parts:
            ix=torch.randperm(p.n) if shuffle else torch.arange(p.n)
            steps=list(ix.split(size))
            if len(steps)>1 and len(steps[-1])==1:
                steps[-2:]=torch.cat(steps[-2:]).chunk(2)
            batches.extend((p,s) for s in steps)
        order=torch.randperm(len(batches)).tolist() if shuffle else range(len(batches))
        for i in order:
            p,s=batches[i]
            yield p.batch(s)
