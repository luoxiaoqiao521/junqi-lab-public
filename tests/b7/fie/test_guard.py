"""Reproduce a detached grandchild losing stdout under Windows, then test the fixed guard."""
from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

BASE=Path('D:/junqi-lab/build/b7')
HERE=Path(__file__).parent


def demo():
    cmd=[sys.executable,'-c','print("one-receipt")']
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    kw={} if sys.argv[2]=='old' else dict(stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr)
    return subprocess.run(cmd,creationflags=flags,**kw).returncode


class ChildStreams(unittest.TestCase):
    def test_forwarding(self):
        got={}
        (BASE/'tmp').mkdir(exist_ok=True)
        with TemporaryDirectory(dir=BASE/'tmp') as t:
            for mode in ('old','new'):
                file=Path(t)/mode
                with file.open('wb') as dest:
                    subprocess.run([sys.executable,'-B',__file__,'demo',mode],check=True,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=dest,stderr=subprocess.PIPE)
                got[mode]=file.read_text().splitlines()
        self.assertEqual(got['new'],['one-receipt'])
        print('stream rows before/after:',len(got['old']),len(got['new']))

if __name__=='__main__':
    if sys.argv[1:2]==['demo']:
        sys.exit(demo())
    unittest.main()
