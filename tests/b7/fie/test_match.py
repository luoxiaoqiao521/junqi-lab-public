"""Fixed cases for registration, anti-cherry-picking, clocks, pairing and bounds."""
import unittest
from match_stats import outcome,performance,timing,validate,score_units
from panels import protocol,decision


def games():
    a=[]
    for i,u in enumerate([0,0,0,1,1,1,1,2,1,2,2,2]):
        j=i%2
        result=3 if u==1 else (j+1 if u==2 else 2-j)
        a.append(dict(pair=7000+i//2,swap=j,opponent='hv3',split=1,result=result,units=u,
                      a=[5,52.,100],b=[4,40.,84],trace_ms=1.,fallbacks=0,plies=9,first_out_a=-1))
    return a


class Cases(unittest.TestCase):
    def test_disjoint_and_power(self):
        used=set()
        for kind,count,looks in [('timing',2,1),('screen',2,3),('anchor',1,1),('confirm',1,1)]:
            for side in range(1,count+1):
                for i in range(looks):
                    name,split,start,pairs,minutes=protocol(kind,side,i)
                    ids={(split,k) for k in range(start,start+pairs)}
                    self.assertFalse(ids & used)
                    used.update(ids)
                    cfg=dict(kind=kind,selection='choice',opponent='hv3')
                    decision(cfg,.059783)
                    p=cfg['power']
                    self.assertGreaterEqual(p['n'],(2*p['sd']/p['effect'])**2)
                    self.assertLess(minutes,60)
                    self.assertTrue(name)
        with self.assertRaises(AssertionError):
            decision(dict(kind='screen'),.035)
        with self.assertRaises(AssertionError):
            protocol('screen',1,3)

    def test_paired(self):
        rows=games()
        validate(rows,1,7000,6,'hv3')
        p=performance(rows)
        self.assertEqual(p['pair_units'],[1,1,1,2,1])
        self.assertAlmostEqual(p['score'],13/24)
        self.assertEqual(p['wdl'],[4,5,3])
        self.assertEqual(p['truncated'],0)
        for swap in (0,1):
            self.assertEqual(score_units(4,swap),1)
        rows[3]['result']=4
        self.assertAlmostEqual(performance(rows)['pessimistic'],.5)

    def test_integrity(self):
        for key,value in [('swap',1),('pair',7001),('opponent','hv1'),('units',2),('fallbacks',1),('plies',8)]:
            rows=games()
            rows[0][key]=value
            with self.assertRaises(AssertionError):
                validate(rows,1,7000,6,'hv3')

    def test_time(self):
        v=timing(games())
        self.assertAlmostEqual(v['ratio'],1.04)
        self.assertAlmostEqual(v['inclusive_ratio'],1.06)
        self.assertEqual(v['a_nodes'],20)
        self.assertEqual(v['b_nodes'],21)
        self.assertEqual(outcome('timing',v),'TIMING_PASS')
        self.assertEqual(outcome('timing',dict(v,inclusive_ratio=1.20001)),'TIMING_BLOCKED')

    def test_looks(self):
        for n,z,low in [(150,2.91,.50),(300,2.06,.515),(450,1.68,None)]:
            v=dict(pairs=n,z=z,score=.55)
            self.assertEqual(outcome('screen',v),'SCREEN_CROSSED')
            self.assertEqual(outcome('screen',dict(v,z=z-.001)),'CONTINUE' if low else 'SCREEN_FINAL')
            if low:
                self.assertEqual(outcome('screen',dict(pairs=n,z=0,score=low)),'CONTINUE')
                self.assertEqual(outcome('screen',dict(pairs=n,z=0,score=low-.00001)),'SCREEN_FUTILE')
        self.assertEqual(outcome('confirm',dict(pairs=450,z=1.8,score=.529)),'CONFIRM_BELOW')
        self.assertEqual(outcome('confirm',dict(pairs=450,z=2.,score=.53)),'CONFIRM_PASS')
        self.assertEqual(outcome('anchor',dict(pairs=150,se=.025,score=.50)),'ANCHOR_PASS')
        self.assertEqual(outcome('anchor',dict(pairs=150,se=.025,score=.498)),'HV3_SPECIFIC')


if __name__=='__main__':
    unittest.main()
