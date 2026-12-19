"""Small deterministic checks. Synthetic inputs only."""
import unittest
import numpy as np
import torch

from tape import EventIndex, relation, items, ROOT_DTYPE, view_arrays, rank_bases
from nets import Relation, project, random_inputs, model
from metrics import score, paired
from train import forward
from iteration import decision


class Safety(unittest.TestCase):
    def test_public_tape(self):
        # Viewer 0, slot 0 of seat 1. At t=2 the public contact at t=2 is unavailable.
        events=np.array([[25,-1,2,3,0,0,0,1,2],[50,0,4,6,2,0,0,0,3],
                         [25,75,3,8,1,0,0,0,0]],dtype=np.int16)
        keys=np.array([[41,2,0,3,0]],dtype=np.int32)
        a=EventIndex(keys,events).get(keys)
        b=EventIndex(keys,events[:2]).get(keys)
        for x,y in zip(a,b):
            np.testing.assert_array_equal(x,y)
        self.assertEqual(a[0][0,0,0,0],25)
        self.assertEqual(a[1][0,0].sum(),1)
        self.assertEqual(a[1][0,25].sum(),1)
        self.assertEqual(a[1][0,50].sum(),0)
        self.assertEqual(a[1][0,74].sum(),0)

    def test_same_piece_history(self):
        ev=np.array([[25,-1,i,i+1,0,0,0,1,2] for i in range(10)]+[[25,-1,1,4,0,0,0,1,2]],dtype=np.int16)
        keys=np.array([[11,9,0,10,0],[12,1,0,1,10]],dtype=np.int32)
        x,m,t=EventIndex(keys,ev).get(keys)
        self.assertEqual(m[0,0].sum(),8)
        self.assertEqual(m[1,0].sum(),1)
        self.assertEqual(x[0,0,0,2],8)
        self.assertEqual(t[0,0,0],8)
        self.assertEqual(t[1,0,0],0)
        self.assertEqual(ROOT_DTYPE.itemsize,97600)

    def test_inventory(self):
        stock=torch.tensor([1,3,2,3,3,3,2,2,2,2,1,1],dtype=torch.float32)
        p=stock.expand(4,75,-1).clone()/25
        p[:,0,0]=0
        out=project(p,torch.randn_like(p)*.2,stock,20)
        self.assertTrue(torch.allclose(out.sum(-1),torch.ones_like(out[...,0]),atol=2e-6))
        self.assertLess(float((out.view(-1,3,25,12).sum(2)-stock).abs().max()),1e-5)
        self.assertEqual(int(torch.count_nonzero(out[:,0,0])),0)

    def test_end_to_end_observation(self):
        stock=torch.tensor([1,3,2,3,3,3,2,2,2,2,1,1],dtype=torch.float32)
        rows=np.zeros(8,dtype=ROOT_DTYPE)
        keys=np.array([[i,1,0,2,i*2] for i in range(8)],dtype=np.int32)
        ev=np.array([[25,-1,10,12,0,0,0,1,2],[26,54,33,7,1,0,0,0,3]]*8,dtype=np.int16)
        info=rows['info']
        info[...,0]=np.arange(100)
        info[...,1]=np.arange(100)
        info[...,2]=4095
        info[...,4]=-1
        info[...,5]=1
        info[...,6]=-1
        rows['live'][...,:12]=(stock/25).numpy()
        geo=np.zeros((129,5),dtype=np.int16)
        dist=np.ones((129,129,2),dtype=np.int16)
        z,e,live,support=items(rows,keys,EventIndex(keys,ev),geo,dist)
        ev[1::2,:]=0
        z2,e2,_,_=items(rows,keys,EventIndex(keys,ev),geo,dist)
        np.testing.assert_array_equal(z,z2)
        np.testing.assert_array_equal(e,e2)
        p=rank_bases(info,rows['live'],live,support,stock)
        x,edges,base,alive=map(torch.from_numpy,(z,e,p,live))
        y=torch.arange(12).repeat_interleave(stock.long()).repeat(8,3)
        net=Relation(z.shape[2],32)
        norm=(torch.zeros(z.shape[2]),torch.ones(z.shape[2]))
        batch=x,edges,base,y,alive,alive
        a,c=forward(net,batch,norm,{'project_steps':12},stock)
        (-c.log().mean()).backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True)
        self.assertTrue(torch.isfinite(a).all())
        self.assertTrue((c>0).all())

    def test_gate_and_drift(self):
        r={'piece':dict(gain=.04,se=.003),'decision':dict(gain=.039,se=.005),'confident_errors':100}
        card=dict(vs={'b3-1':r,'internal_best':r},estimated_ms=8.,confident_errors=102,permutation_gain=.0001)
        cfg=dict(internal_best='b3-1',name='ex',success='advance',fail='stop')
        self.assertEqual(decision(cfg,card)[:2],('H5_READY','ex'))
        self.assertEqual(decision(cfg,dict(card,raw_permutation_gain=.003))[0],'PERMUTATION_HALT')
        card['permutation_gain']=-.00201
        self.assertEqual(decision(cfg,card)[:2],('PERMUTATION_HALT','b3-1'))
        card.update(permutation_gain=0,confident_errors=103)
        self.assertEqual(decision(cfg,card)[0],'PROBE_POSITIVE')
        self.assertEqual(decision(dict(cfg,kind='calibration'),card)[0],'H5_BLOCKED')

    def test_shuffle_nonbase(self):
        x=torch.arange(8*75).view(8,75,1)
        e=(x-x.transpose(1,2))
        z,a=random_inputs(x,e,torch.Generator().manual_seed(222))
        self.assertTrue(torch.equal(a,z-z.transpose(1,2)))
        self.assertTrue(torch.equal(torch.sort(z.flatten()).values,x.flatten()))
        self.assertTrue((z!=x).all())

    def test_cluster(self):
        game=np.array([12,12,13,14])
        got=paired(game,np.array([1,1,2,1]),np.array([.25,.25,-1,.5]))
        self.assertAlmostEqual(got['gain'],0.)
        self.assertGreater(got['se'],0.)
        self.assertEqual(got['games'],3)
        zero=paired(game,np.ones(4),np.zeros(4))
        self.assertEqual(zero['ci'],[0.,0.])

    def test_dead_labels_never_score(self):
        keys=np.array([[i,2,0,3,0] for i in range(8)])
        live=np.ones((8,75),bool)
        live[:,0]=False
        moved=np.broadcast_to(np.arange(75)%2,(8,75))
        y=np.broadcast_to(np.arange(75)%12,(8,75)).copy()
        p=np.ones((int(live.sum()),12))/12
        a=score(keys,live,moved,y,p,p,p)
        y[:,0]=11
        b=score(keys,live,moved,y,p,p,p)
        self.assertEqual(a,b)
        self.assertEqual(b['vs']['b3-1']['piece']['gain'],0.)

    def test_model_and_gradient(self):
        torch.manual_seed(314)
        net=Relation(52,48)
        z=net(torch.randn(8,75,52),torch.zeros(8,75,75))
        self.assertEqual(tuple(z.shape),(8,75,12))
        z.square().mean().backward()
        self.assertTrue(all(torch.isfinite(p.grad).all() for p in net.parameters()))
        self.assertLess(sum(p.numel() for p in net.parameters()),600001)

    def test_event_bilinear(self):
        torch.manual_seed(2205)
        net=model(dict(route='B',d=64),566).eval()
        x=torch.randn(4,75,566)
        e=torch.zeros(4,75,75)
        a=net(x,e)
        self.assertEqual(tuple(a.shape),(4,75,12))
        b=x.clone()
        b[:,:,-200:]=x[:,:,-200:].reshape(4,75,8,25).flip(2).flatten(-2)
        self.assertFalse(torch.allclose(net(b,e),a))
        edge=e.clone()
        edge[:,0,12]=5
        self.assertFalse(torch.allclose(net(x,edge)[:,0],a[:,0]))
        a.square().mean().backward()
        self.assertTrue(all(p.grad.isfinite().all() for p in net.parameters()))

    def test_contact_is_an_added_message(self):
        torch.manual_seed(111)
        first=Relation(52,32).eval()
        torch.manual_seed(111)
        second=model(dict(route='A2',d=32),52).eval()
        x=torch.randn(3,75,52)
        edge=torch.full((3,75,75),float(np.log(9)))
        self.assertTrue(torch.equal(first(x,edge),second(x,edge)))
        edge[:,0,31]=float(np.log(75))
        a=first(x,edge)
        b=second(x,edge)
        self.assertFalse(torch.equal(a[:,0],b[:,0]))
        self.assertTrue(torch.equal(a[:,1:],b[:,1:]))
        b.square().mean().backward()
        self.assertTrue(second.encounter.weight.grad.isfinite().all())

    def test_regularizer_off_at_inference(self):
        first=Relation(52,32)
        second=model(dict(route='A3',d=32),52)
        second.load_state_dict(first.state_dict())
        x=torch.randn(3,75,52)
        edge=torch.randn(3,75,75)
        self.assertTrue(torch.equal(first.eval()(x,edge),second.eval()(x,edge)))
        torch.manual_seed(8)
        a=first.train()(x,edge)
        torch.manual_seed(8)
        b=second.train()(x,edge)
        self.assertFalse(torch.equal(a,b))

if __name__=='__main__':
    torch.set_num_threads(1)
    unittest.main()
