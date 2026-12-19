"""Small synthetic tests for the data-only extension. No real training or h6 data."""
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import unittest
import json
import torch
import numpy as np
from dispatch import BASE
import cache
import wide
import refit
import frozen
import calibrate_run
from types import SimpleNamespace


class Refit(unittest.TestCase):
    def test_deadline_budget(self):
        from datetime import timedelta
        for stage,cutoff,limit in [('more',1015,6),('refit',795,40)]:
            with patch.object(wide,'now',return_value=wide.FENCE-timedelta(seconds=cutoff-1)):
                with self.assertRaises(RuntimeError):
                    wide.budget(stage)
            with patch.object(wide,'now',return_value=wide.FENCE-timedelta(seconds=cutoff)):
                self.assertTrue(0<wide.budget(stage)<=limit)

    def test_scope(self):
        starts={name:dict(group=group,first=lo,end=hi,prefix=True,move_bytes=2,games_missing_third=0)
                for name,group,lo,hi in wide.NEW}
        with patch.object(wide,'read',side_effect=lambda p:starts[p.stem]):
            wide.expanded_windows(wide.PARTS)
            for names in (wide.PARTS[:4],wide.PARTS+['cal'],wide.PARTS[::-1]):
                with self.assertRaises(ValueError):
                    wide.expanded_windows(names)
            one=next(iter(starts.values()))
            for key,bad in [('group','h5'),('first',9799),('end',19001),('prefix',False),
                            ('move_bytes',4),('games_missing_third',1)]:
                with patch.dict(one,{key:bad}),self.assertRaises(AssertionError):
                    wide.expanded_windows(wide.PARTS)

    def test_extended_train(self):
        parts=[None]*len(wide.ORIGINAL)
        for name,_,lo,hi in wide.NEW:
            parts.append(SimpleNamespace(keys=torch.arange(lo,hi).view(-1,1),name=name))
        loaded=SimpleNamespace(games=9200,parts=parts)
        with patch.object(wide,'expanded_windows'),patch.object(cache,'Data',return_value=loaded) as init:
            data=wide.training(dict(parts=wide.PARTS,games=9200))
            init.assert_called_once_with(wide.PARTS,'train',readonly=True)
            self.assertEqual(data.games,9200)
            loaded.parts[-1].keys[0,0]=9400
            with self.assertRaises(AssertionError):
                wide.training(dict(parts=wide.PARTS,games=9200))

    def test_readonly_training_batches(self):
        from test_flow import fixture
        with TemporaryDirectory(dir=BASE/'tmp') as tmp:
            folder=Path(tmp)
            fixture(folder,8)
            with patch.object(cache,'BASE',folder),patch.object(cache,'RAW',folder/'raw'):
                cache.prepare(['sim'])
                old=cache.Data(['sim'],'train')
                new=cache.Data(['sim'],'train',readonly=True)
                self.assertTrue(all(torch.equal(x,y) for x,y in zip(old.normalization(),new.normalization())))
                for a,b in zip(old.batches(8,False),new.batches(8,False),strict=True):
                    for x,y in zip(a,b,strict=True):
                        self.assertTrue(torch.equal(x,y))
                        y.zero_()
                self.assertFalse(new.parts[0].x.flags.writeable)
                self.assertFalse(new.parts[0].edge.flags.writeable)
                self.assertTrue(np.array_equal(old.parts[0].x.numpy(),new.parts[0].x))
                cache.prepare(['sim'])
                with self.assertRaises(AssertionError):
                    cache.Data(['sim'],'h5',readonly=True)
                del old,new

    def test_member_folders(self):
        names=[['wide01/m1','seed1'],['wide01/m2','seed2']]
        files=set(frozen.model_files(names))
        root=frozen.RUNS/'wide01'
        self.assertIn(root/'card.json',files)
        self.assertNotIn(root/'m1/card.json',files)
        for i in (1,2):
            for s in (f'seed{i}','control'):
                self.assertIn(root/f'm{i}'/s/'model.pt',files)
        cfg=dict(members=names,seeds=[1,2])
        calls=[]
        def fake(config,c):
            current=c['seeds'][0]
            self.assertEqual(json.loads(config.read_bytes()),c)
            calls.append((config.parent.name,current))
            model=dict(seed=current,history=[{}]*6,threads=16,ensemble_gap_only=True)
            return {f'seed{current}':model,'control':model}
        with TemporaryDirectory(dir=BASE/'tmp') as tmp,patch('iteration.children',side_effect=fake):
            self.assertEqual(set(refit.fit_pair(cfg,Path(tmp),{})),{'1','2'})
            self.assertEqual(calls,[('m1',1),('m2',2)])

    def test_pair_vote_is_frozen(self):
        cfg=dict(members=[['wide01/m1','seed1'],['wide01/m2','seed2']],simultaneous=True,incumbent=True)
        exemplar=dict(choice=dict(temp=1.14,keep=.015))
        with TemporaryDirectory(dir=BASE/'tmp') as tmp,patch.object(calibrate_run,'RUNS',Path(tmp)), \
                patch.object(cache,'Data'),patch.object(cache,'prepare'),patch.object(frozen,'predict'), \
                patch('calibration.fit',return_value=exemplar) as fit:
            folder=Path(tmp)/'wide01'
            folder.mkdir()
            with self.assertRaises(AssertionError):
                refit.calibrate(dict(cfg,incumbent=False),folder,None,None)
            choice,null=refit.calibrate(cfg,folder,None,None)
            self.assertEqual(fit.call_count,2)
            self.assertEqual(choice,dict(temp=1.14,keep=.015,incumbent=True))
            self.assertEqual(choice,null)
            self.assertNotIn('incumbent',json.loads((folder/'grid/calibration.json').read_bytes())['real']['choice'])

    def test_incremental_gate(self):
        cfg=dict(original=.05872539257899911,fail='stop')
        for delta,expect in ((.00999,'BELOW_INCREMENT'),(.01001,'H5_READY')):
            card=dict(vs_a01vote=dict(gain=delta,se=.0007))
            receipt=dict(verdict='H5_READY',value=dict(gain=cfg['original']+delta),internal_best='old',next='freeze')
            with patch('iteration.receipt',return_value=receipt):
                value=refit.report(cfg,card,20.,{})
                self.assertEqual(value['verdict'],expect)
            self.assertEqual(value['next'],'stop' if delta<.010 else 'freeze')

    def test_paired_gain(self):
        mask=torch.tensor([[1,1],[1,0],[1,0]],dtype=torch.bool)
        a=SimpleNamespace(live=mask,y=torch.zeros(3,2,dtype=torch.long),n=3,keys=torch.tensor([[0],[1],[2]]))
        first=np.tile([.5,.5],(4,1))
        last=np.tile([.6,.4],(4,1))
        with patch('cache.Data',return_value=SimpleNamespace(parts=[a])),patch('iteration.prediction',return_value=first), \
                patch('numpy.load',return_value=last):
            value=refit.compare_to_original(Path('test'),dict(panel='dev'))
            self.assertAlmostEqual(value['gain'],np.log(1.2))
            self.assertEqual((value['games'],value['n']),(3,4))


if __name__=='__main__':
    unittest.main()
