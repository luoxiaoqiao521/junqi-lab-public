"""One unified diagnosis after propagating the three partial class masks."""
from pathlib import Path
import json
import sys

import diagnose


def matched(folder):
    paths={k:folder/f'closed-{k}.jsonl' for k in '345'}
    stats={}
    for key,path in paths.items():
        rows=diagnose.read(path)
        assert len(rows)==500
        assert all(r['calls']==1+r['follow'] and 0<=r['invalid_before']<=r['pruned']<=r['calls'] for r in rows)
        counts={s:sum(r[s] for r in rows) for s in ['calls','pruned','invalid_before']}
        if key!='4':
            old=diagnose.read(folder/(key+'.jsonl'))
            differences=0
            for x,y in zip(rows,old,strict=True):
                assert (x['index'],x['ply'],x['mover'])==(y['index'],y['ply'],y['mover'])
                different=any(x[k]!=value for k,value in y.items())
                assert not different or x['pruned'], 'unaffected continuation changed'
                differences+=different
            counts['old_rows_different']=differences
        stats[key]=counts
    assert stats['4']['invalid_before']>0, 'original failure not reproduced on a repaired root'
    assert (folder/'4.jsonl.err').read_text().strip()=='inconsistent simulated inventory'
    for k in ['aa','ru','0','1','2','3','5','closed-3','closed-4','closed-5']:
        assert not (folder/(k+'.jsonl.err')).read_bytes()
    err=(folder/'6.jsonl.err').read_text().splitlines()
    assert all(x=='VOI restore seat' for x in err)
    result=diagnose.report(*diagnose.panel(folder,paths))
    return dict(result,matched=stats,mask6_seat_restores=len(err))


if __name__=='__main__':
    print(json.dumps(matched(Path(sys.argv[1])),allow_nan=False))
