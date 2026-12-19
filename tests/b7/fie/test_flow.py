"""Exercise cache, model, scoring and rejection paths without touching a game."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest
import numpy as np
import torch

import cache
import tape
from metrics import score
from nets import model
from train import fit,evaluate


def fixture(folder,n):
    stock=np.array([1,3,2,3,3,3,2,2,2,2,1,1],dtype='i2')
    data=np.zeros(n*3,dtype=tape.ROOT_DTYPE)
    info=data['info']
    info[...,0]=np.arange(100)
    info[...,1]=np.arange(100)
    info[...,2]=4095
    info[...,4]=-1
    info[...,5]=1
    info[...,6]=-1
    info[:,20:35,3]=1
    data['live'][...,:12]=stock/25
    y=np.tile(np.repeat(np.arange(12),stock),(n*3,3)).astype('i1')
    geo=np.zeros((129,263),dtype='i2')
    geo[:,5:]=2
    ev=np.array([[25,-1,2,3,0,0,0,1,2],[50,0,4,6,2,0,0,0,3],
                 [25,75,3,8,1,0,0,0,0]]*n,dtype='i2')
    keys=np.array([[9800+i,t,0,3,i*3] for i in range(n) for t in range(3)],dtype='i4')
    raw=folder/'raw'
    raw.mkdir()
    files=dict(x=data,y=y,events=ev,geo=np.r_[geo.flatten(),stock],keys=keys)
    hashes={}
    for name,arr in files.items():
        p=raw/('sim.'+name)
        arr.tofile(p)
        hashes[name]=cache.digest(p)
    meta=dict(first=9800,end=9800+n,move_bytes=2,prefix=True,games_missing_third=0,
              pieces=len(data)*75,plies=3*n,roots=3*n,hashes=hashes,group='j0')
    (raw/'sim.json').write_text(json.dumps(meta))


class Flow(unittest.TestCase):
    def test_training(self):
        (cache.BASE/'tmp').mkdir(exist_ok=True)
        with TemporaryDirectory(dir=cache.BASE/'tmp') as td:
            folder=Path(td)
            fixture(folder,8)
            with patch.object(cache,'BASE',folder),patch.object(cache,'RAW',folder/'raw'):
                self.fit_and_check()
                # A changed cache must never be silently reused.
                with (cache.directory('sim')/'p.npy').open('ab') as f:
                    f.write(b'bad')
                with self.assertRaises(AssertionError):
                    cache.prepare(['sim'])

    def fit_and_check(self):
        cache.prepare(['sim'])
        cache.prepare(['sim'])
        data=cache.Data(['sim'],'train')
        with self.assertRaises(AssertionError):
            cache.checked_split(['sim'],'cal')
        with self.assertRaises(AssertionError):
            cache.checked_split(['sim','sim'],'train')
        cfg=dict(route='A',d=32,epochs=2,batch=8,lr=.001,project_steps=12)
        norm=data.normalization()
        torch.manual_seed(10)
        net=model(cfg,data.dim)
        history=fit(cfg,net,data,norm,10,None)
        self.assertEqual(len(history),2)
        pred,nll,drift=evaluate(cfg,net,norm,data,None,True)
        self.assertTrue(np.isfinite(nll))
        self.assertLess(drift[-1],.001)
        p=data.parts[0]
        base=p.p[p.live].numpy()
        card=score(p.keys.numpy(),p.live.numpy(),p.moved.numpy(),p.y.numpy(),pred,base,base)
        self.assertAlmostEqual(nll,card['vs']['b3-1']['piece']['nll'],places=5)
        self.assertEqual(card['vs']['b3-1']['last_third']['games'],8)
        broken=pred.copy()
        broken[0]=0
        with self.assertRaises(AssertionError):
            score(p.keys.numpy(),p.live.numpy(),p.moved.numpy(),p.y.numpy(),broken,base,base)


if __name__=='__main__':
    torch.set_num_threads(1)
    unittest.main()
