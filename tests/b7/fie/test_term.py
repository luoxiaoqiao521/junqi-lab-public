"""Meter a frozen term and separate its approval from the failed s1."""
import unittest
from unittest.mock import patch
import panels
import term
import extend


class Controls(unittest.TestCase):
    def test_identity(self):
        s=term.signature(term.VOTE,1930)
        self.assertNotEqual(s,term.VOTE)
        self.assertNotEqual(s,term.signature(term.VOTE,1200))
        self.assertNotEqual(s,term.signature('different',1930))
        for ratio in (0,-1,float('nan'),float('inf'),20):
            with self.assertRaises(AssertionError):
                term.adjusted(ratio)
        self.assertEqual(term.adjusted(1.61),1199)

    def test_prerequisites(self):
        v=dict(signature=term.signature(term.VOTE,1930),inclusive_ratio=1.61)
        prior=dict(verdict='RATIO_MEASURED',value=v)
        cfg=dict(term='matched',belief=term.VOTE,cap=1199,signature=term.signature(term.VOTE,1199))
        with patch.object(term,'inputs',return_value=[]),patch.object(panels,'complete',return_value=prior):
            term.validate(cfg)
            for wrong in [dict(cap=1200),dict(belief='other'),dict(term='refit')]:
                with self.assertRaises(AssertionError):
                    term.validate({**cfg,**wrong})
            prior['verdict']='TIMING_BLOCKED'
            with self.assertRaises(AssertionError):
                term.validate(cfg)

    def test_controls(self):
        cfg=dict(term='matched',belief=term.VOTE,cap=1200,signature=term.signature(term.VOTE,1200))
        valid=dict(zero_parity=64,term_changed=10,cap=1200,opponent_cap=1930,fallbacks=0)
        data=dict(**cfg,control=valid,model='a',reference='b')
        with patch.object(term,'validate'),patch.object(panels,'complete',return_value=dict(value=data)):
            term.check_controls(data,cfg)
            for key,wrong in [('cap',1199),('opponent_cap',1200),('term_changed',0),('zero_parity',63),('fallbacks',1)]:
                with self.assertRaises(AssertionError):
                    term.check_controls(dict(data,control={**valid,key:wrong}),cfg)

    def test_new_deals(self):
        full=[]
        for a,b in extend.BATCHES:
            self.assertLessEqual(b-a,850)
            full.extend([a,*range(a+1,b)])
        self.assertEqual(full,list(range(14400,19000)))
        self.assertEqual(panels.protocol('screen',2,2)[2:4],(7800,150))
        selected=set()
        for i,start in enumerate([10000,10150,10300]):
            row=panels.protocol('screen',3,i)
            self.assertEqual(row[1:4],(1,start,150))
            selected.update(range(start,start+150))
        self.assertEqual(len(selected),450)
        self.assertFalse(selected.intersection(range(9000,9240)))
        self.assertFalse(selected.intersection(range(9400,9800)))
        self.assertEqual(panels.protocol('timing',3,0)[2],16896)
        with patch.object(term,'inputs',return_value=[]),patch.object(term,'validate'):
            cfg=dict(kind='screen',opponent='hv3',selection='a01vote')
            src=dict(term='matched',cap=1200,belief=term.VOTE,selection='a01vote')
            panels.decision(cfg,.05978)
            term.schedule(cfg,src,[],2)
            self.assertAlmostEqual(cfg['power']['expected'],.0359159,places=5)
            self.assertGreater(cfg['power']['expected'],cfg['power']['effect'])
            with self.assertRaises(AssertionError):
                term.schedule(cfg,src,[],1)

    def test_closed_combination(self):
        first=dict(event='result',run='s2w3',verdict='SCREEN_CROSSED',value={'signature':'combo'})
        timed=dict(verdict='TIMING_PASS',value={'signature':'combo'})
        receipts={'s2w3':first,'time2':timed,'mixadj':dict(value={'signature':'combo'})}
        events=[first]
        with patch.object(panels,'history',return_value=events),patch.object(panels,'complete',side_effect=receipts.get):
            self.assertEqual(panels.closed_combination(),'s2w3')
            for r in receipts.values():
                with patch.dict(r['value'],signature='another'),self.assertRaises(AssertionError):
                    panels.closed_combination()
            with patch.dict(first,verdict='CONTINUE'),self.assertRaises(AssertionError):
                panels.closed_combination()
            events.append(dict(first,run='s2w2'))
            with self.assertRaises(AssertionError):
                panels.closed_combination()

    def test_extension_guard(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dispatch import BASE
        with TemporaryDirectory(dir=BASE/'tmp') as temp:
            stamp=term.extended_arena(Path(temp))
            text=(Path(temp)/'b7_refit_term.h').read_text(encoding='utf-8')
            self.assertNotEqual(stamp['original'],stamp['generated'])
            self.assertIn('first==10300',text)
            self.assertNotIn('first==9000',text)
            self.assertNotIn('first==16864',text)

    def test_preempted_partial_batch(self):
        from hashlib import sha256
        from unittest.mock import Mock
        text='test correction'
        sha=sha256(text.encode()).hexdigest()
        file=Mock()
        file.read_bytes.return_value=b'test game'
        h=sha256(file.read_bytes()).hexdigest()
        note=dict(evidence=text,sha256=sha,kept={str(i):h for i in range(17800,17906)})
        with patch.object(extend,'NOTE2',sha),patch.object(extend,'read',return_value=note), \
                patch.object(extend,'file',return_value=file):
            self.assertEqual(len(extend.prefix(17800)),106)
            self.assertEqual(extend.batch_name(17800),'j17800r')
            self.assertEqual(extend.prefix(18650),{})
            file.read_bytes.return_value=b'changed'
            with self.assertRaises(AssertionError):
                extend.prefix(17800)
            note['kept'].pop('17855')
            with self.assertRaises(AssertionError):
                extend.prefix(17800)

    def test_sealed_games(self):
        import verify
        from pathlib import Path
        folder=Path('synthetic')
        seals={'1':'old','2':'new'}
        info=dict(first=1,end=3,games=2,dry=1,hash='manifest',preserved=1,new=1)
        hashes={folder/'files.json':'manifest',1:'old',2:'new'}
        seen=set()
        with patch.object(extend,'BATCHES',[(1,3)]),patch.object(extend,'file',side_effect=lambda i:i), \
                patch.object(extend,'prefix',return_value={'1':'old'}),patch.object(verify,'read',return_value=seals), \
                patch.object(verify,'digest',side_effect=lambda file:hashes[file]):
            verify.check_train(folder,info,seen)
            self.assertEqual(seen,{1,2})
            with self.assertRaises(AssertionError):
                verify.check_train(folder,info,seen)
            for key in hashes:
                with patch.dict(hashes,{key:'changed'}),self.assertRaises(AssertionError):
                    verify.check_train(folder,info,set())
            with self.assertRaises(AssertionError):
                verify.check_train(folder,dict(info,preserved=0,new=2),set())


if __name__=='__main__':
    unittest.main()
