"""Boundary cases for projection, calibration, selection and saturation."""
import unittest
import torch
import numpy as np
import calibration
from types import SimpleNamespace
from frozen import infer
from nets import Relation
from curve import fit_limit,SETS,TAIL
from probe import A
from gate import gates
from train import average_weights
from pathlib import Path
from unittest.mock import patch
import calibrate_run
import ensemble


class DecisionRules(unittest.TestCase):
    def test_same_seed_fixed_epoch_average(self):
        net=torch.nn.Linear(1,1)
        avg=None
        for n,v in enumerate([4.,10.,7.],start=1):
            with torch.no_grad():
                net.weight.fill_(v)
                net.bias.fill_(v+3)
            avg=average_weights(avg,net,n)
        self.assertAlmostEqual(float(avg['weight'].item()),7.)
        self.assertAlmostEqual(float(avg['bias'].item()),10.)
        with self.assertRaises(AssertionError):
            average_weights(None,net,2)

    def test_pair_registration(self):
        basis=dict(parts=SETS[4600],seeds=[1],route='A',epochs=6,d=64,batch=128,lr=.0025,threads=16,
                   project_steps=12,permutation_gain=.0008,estimated_ms=3.,standard_seconds=147,feature_ms=1.)
        with patch.object(ensemble,'read',return_value=basis),patch.object(ensemble,'launch') as go, \
                patch.object(ensemble,'history',return_value=[dict(internal_best='fixed')]):
            ensemble.bundle('pair',['a01n4600'],2)
            cfg,inputs=go.call_args.args
            self.assertEqual(cfg['members'],[['a01n4600','seed1'],['pair','seed2']])
            self.assertEqual(cfg['seeds'],[2])
            self.assertTrue(cfg['simultaneous'])
            self.assertTrue(all('pair' not in p.parts for p in inputs))
            with self.assertRaises(AssertionError):
                ensemble.bundle('pair',['a01n4600'],1)
            basis['members']=[['a01n4600','seed1'],['a01pair','seed2']]
            ensemble.bundle('trio',['a01n4600'],3)
            trio,inputs=go.call_args.args
            self.assertEqual(trio['members'],basis['members']+[['trio','seed3']])
            self.assertTrue(any(p.name=='model.pt' and p.parent.name=='seed2' for p in inputs))

    def test_saved_checkpoint_paths(self):
        members=[['alpha','seed1'],['alpha','seed2']]
        with patch.object(calibrate_run,'RUNS',Path('trial')),patch('numpy.load',return_value=np.ones((3,12))) as load:
            self.assertTrue(np.all(calibrate_run.saved_prediction(members)==1))
            load.assert_called_with(Path('trial/alpha/seed2/prediction.npy'))
            calibrate_run.saved_prediction(members,True)
            load.assert_called_with(Path('trial/alpha/control/prediction.npy'))

    def test_final_gate_is_conjunctive(self):
        ref={'decision':{'gain':.035},'piece':{'gain':.036},'confident_errors':1315}
        card=dict(vs={'b3-1':ref},confident_errors=1341,estimated_ms=20.,permutation_gain=.002)
        self.assertTrue(all(gates(card).values()))
        for key,bad in [('confident_errors',1342),('estimated_ms',20.01),('permutation_gain',-.00201)]:
            self.assertFalse(all(gates({**card,key:bad}).values()))
        ref['decision']['gain']=.034999
        self.assertFalse(all(gates(card).values()))

    def test_temperature(self):
        p=torch.tensor([[1.,0.,0.],[.8,.2,0.]])
        q=torch.tensor([[.5,0.,.5],[.4,.4,.2]])
        self.assertTrue(torch.equal(calibration.adjust(p,q,1.,0.),p))
        out=calibration.adjust(p,q,1.12,.12)
        self.assertTrue(torch.equal(out>0,p>0))
        self.assertTrue(torch.allclose(out.sum(1),torch.ones(2)))
        self.assertLess(out[1,0],p[1,0])
        class Dev:
            role='h5'
        with self.assertRaises(AssertionError):
            calibration.fit(Dev(),p)

    def test_fixed_incumbent_vote(self):
        p=torch.tensor([[1.,0.,0.],[.85,.15,0.]])
        b=torch.tensor([[1.,0.,0.],[.31,.69,0.]])
        chosen=dict(temp=1.14,keep=.03)
        q=calibration.adjust(p,b,chosen['temp'],chosen['keep'])
        self.assertTrue(torch.equal(q,calibration.posterior(p,b,b,chosen)))
        mixed=calibration.posterior(p,b,b,dict(chosen,incumbent=True))
        self.assertTrue(torch.allclose(mixed,(2*q+b)/3))
        self.assertTrue(torch.equal(mixed>0,b>0))
        self.assertTrue(torch.allclose(mixed.sum(1),torch.ones(2)))
        with self.assertRaises(AssertionError):
            calibration.posterior(p,b,torch.ones_like(b),dict(chosen,incumbent=True))

    def test_joint_upper_bound(self):
        b=np.full(400,4.)
        q=np.full(400,3.)
        self.assertLess(calibration.bound(q,b),0.)
        q[:]=3.75
        q[0]=46.
        q[1:]-=.11
        self.assertLess(q.sum(),.95*b.sum())
        self.assertGreater(calibration.bound(q,b),0.)
        self.assertEqual(calibration.bound(np.zeros(400),np.zeros(400)),0)

    def test_curve(self):
        exact=[(n,.045-.02*(n/1200)**(-.7)) for n in [1200,1600,2800,4600]]
        self.assertAlmostEqual(fit_limit(exact)['limit'],.045,places=8)
        self.assertTrue(fit_limit([(1200,.023),(1600,.022),(2800,.02)])['boundary'])
        with self.assertRaises(AssertionError):
            fit_limit([(1,.01),(1,.02),(3,.03)])

    def test_ranges(self):
        cuts={'tr12':(9800,11000),'tr04':(11000,11400),**{k:(a,b) for k,g,a,b in TAIL}}
        for n,names in SETS.items():
            ids=[i for name in names for i in range(*cuts[name])]
            self.assertEqual(ids,list(range(9800,9800+n)))
        self.assertEqual(A['games'],1600)
        self.assertEqual(A['seeds'],[1])

    def test_fixed_calibration(self):
        torch.manual_seed(42)
        keys=torch.zeros(400,5,dtype=torch.long)
        keys[:,0]=torch.arange(9400,9800)
        p=torch.rand(400,2,12)
        p/=p.sum(-1,keepdim=True)
        x=torch.cat([p,p],-1)
        part=SimpleNamespace(x=x,p=p,keys=keys,y=torch.randint(12,(400,2)),live=torch.ones(400,2,dtype=torch.bool))
        data=SimpleNamespace(role='cal',games=400,parts=[part])
        a=calibration.fit(data,p.reshape(-1,12).numpy())
        self.assertEqual(len(a['grid']),len(calibration.KEEP)*len(calibration.TEMPS))
        self.assertEqual(a['choice']['errors'],0)
        c=calibration.fit(data,p.reshape(-1,12).numpy(),True)
        self.assertTrue(c['simultaneous'])
        self.assertEqual(c['choice']['upper'],0)
        keys[0,0]=9800
        with self.assertRaises(AssertionError):
            calibration.fit(data,p.reshape(-1,12).numpy())

    def test_frozen_player_boundary(self):
        torch.manual_seed(19)
        d=52
        state=dict(mean=torch.zeros(d),scale=torch.ones(d),steps=12,
                   stock=torch.tensor([1,3,2,3,3,3,2,2,2,2,1,1],dtype=torch.float32))
        network=Relation(d,32).eval()
        x=torch.randn(5,75,d)
        e=torch.zeros(5,75,75)
        p=state['stock'].expand(5,75,12)/25
        first=infer(x,e,p,[(network,state)])
        second=infer(x,e,p,[(network,state)])
        self.assertTrue(torch.equal(first,second))


if __name__=='__main__':
    torch.set_num_threads(1)
    unittest.main()
