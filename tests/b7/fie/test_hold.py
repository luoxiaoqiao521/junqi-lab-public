"""Use synthetic lengths and receipts only. Never open h6 or launch a panel."""
import unittest
from unittest.mock import patch
import numpy as np
import guard
import panels
from late_sample import choose,ply_count,validate_arms


class Held(unittest.TestCase):
    def test_match_held_before_lock(self):
        with patch.object(guard.sys,'argv',['guard','held']),patch.object(guard.Path,'read_bytes',
                return_value=b'{"held_reason":"no crossing"}'),patch.object(guard.subprocess,'Popen') as start:
            with self.assertRaisesRegex(SystemExit,'HELD'):
                guard.main()
            start.assert_not_called()

    def test_no_cross_no_registration(self):
        timed=dict(verdict='TIMING_PASS',value={'signature':'abc'})
        final=dict(verdict='SCREEN_FINAL',value={'signature':'abc'})
        with patch.object(panels,'complete',return_value=timed),patch.object(panels,'history',return_value=[final]):
            for kind in ['anchor','confirm']:
                with self.assertRaisesRegex(AssertionError,'crossed screen'):
                    panels.require_prior(dict(kind=kind,signature='abc'),[],1,0)

    def test_late_window(self):
        rng=np.random.default_rng(4401)
        for n in (2,3,39,40,41,42,68,119,120,201,3000):
            self.assertEqual(ply_count(20+2*n),n)
            for _ in range(30):
                t=choose(n,rng)
                self.assertTrue(n<=2*t<2*n)
                if (n+1)//2<n-20:
                    self.assertLess(t,n-20)
            with self.assertRaises(ValueError):
                ply_count(20+2*n+1)
        for size in (0,20,22):
            with self.assertRaises(ValueError):
                ply_count(size)

    def test_arms(self):
        cases=[f'h6 {i} 77' for i in range(4400,4800)]
        rows=[dict(dir='h6',index=i,ply=77,arm=a,mover=0,result=3) for i in range(4400,4800) for a in range(9)]
        self.assertEqual(validate_arms(cases,rows),3600)
        for broken in (rows[:-1],rows[:-1]+[rows[0]],rows[:-1]+[dict(rows[-1],mover=1)]):
            with self.assertRaises(AssertionError):
                validate_arms(cases,broken)


if __name__=='__main__':
    unittest.main()
