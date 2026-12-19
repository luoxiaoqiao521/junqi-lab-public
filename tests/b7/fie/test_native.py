"""The native export accepts only fixed state shapes and a compatible selected panel."""
import struct
import tempfile
import unittest
from pathlib import Path
import numpy as np
import torch
from nets import Relation
from seal import LAYERS,MAGIC,fingerprint,reference_indices,write_weights,BASE


class Native(unittest.TestCase):
    def test_fingerprints_include_incumbent(self):
        a=dict(temp=1.14,keep=.015)
        self.assertNotEqual(fingerprint(['1','2'],a),fingerprint(['1','2'],dict(a,incumbent=True)))
        self.assertNotEqual(fingerprint(['1','2'],a),fingerprint(['2','1'],a))

    def test_representative_references(self):
        keys=np.array([[i,k,i%4,3,0] for i in range(400) for k in range(3)])
        live=np.ones((len(keys),75),bool)
        idx=reference_indices(keys,live)
        self.assertEqual(len(idx),192)
        self.assertEqual(len(set(keys[idx,0])),192)
        self.assertTrue((np.bincount(keys[idx,2]*3+keys[idx,1])==16).all())

    def test_binary_layout(self):
        torch.manual_seed(7)
        net=Relation(566,64)
        state=dict(route='A',dim=566,d=64,steps=12,stock=torch.ones(12),
                   mean=torch.zeros(566),scale=torch.ones(566),state=net.state_dict())
        chosen=dict(temp=1.14,keep=.015,incumbent=True)
        (BASE/'tmp').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BASE/'tmp') as td:
            file=Path(td)/'model.bin'
            write_weights(file,chosen,[state,state])
            with file.open('rb') as f:
                self.assertEqual(struct.unpack('<9i',f.read(36)),(MAGIC,1,2,566,64,12,8,12,1))
                self.assertAlmostEqual(struct.unpack('<2f',f.read(8))[0],1.14)
                f.seek((12+2*566)*4,1)
                for _ in range(2):
                    for layer in LAYERS:
                        for kind in ('weight','bias'):
                            a=state['state'][layer+'.'+kind].numpy().T.ravel()
                            self.assertTrue(np.array_equal(np.fromfile(f,'<f4',count=len(a)),a))
                self.assertFalse(f.read(1))
            with self.assertRaises(FileExistsError):
                write_weights(file,chosen,[state,state])
            with self.assertRaises(AssertionError):
                write_weights(file.with_suffix('.bad'),chosen,[state])


if __name__=='__main__':
    unittest.main()
