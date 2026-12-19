"""Run under runq. One immutable public tape, viewer rows, and referee stream per shard."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time
from hashlib import sha256

from build import compile_entry,sha,BASE,REPO
MAIN=BASE.parents[1]
MODEL=MAIN/'data/derived/hv3/b3-1.bin'


def inputs(group,first,end):
    h=sha256()
    for i in range(first,end):
        file=MAIN/'data/derived/hv2'/group/f'g-1-{i}.bin'
        h.update(bytes.fromhex(sha(file)))
    return h.hexdigest()


def export(conf):
    start=float(os.environ['B7_LOCK_START'])
    assert sha(MODEL)=='584ea1cecbc42664d2b7f8b62391bf62aaed998a9c5d6e14002c72d8730771d9'
    assert not any(k.startswith(('HV3_','OPT_','VOI_','TRUTH_','NODE_SCALE')) for k in os.environ)
    exe=BASE/(conf['tag']+'.exe')
    if conf['build']:
        compile_entry('dump',conf['tag'])
    assert sha(exe)==json.loads(exe.with_suffix('.build.json').read_bytes())['exe']
    stages={'build':time.time()-start}
    results={}
    for name,group,first,end in conf['parts']:
        before=time.time()
        assert group!='h6' or conf['kind']=='gate'
        prefix=BASE/'raw'/name
        prefix.parent.mkdir(exist_ok=True)
        source=inputs(group,first,end)
        result=subprocess.check_output([exe,MODEL,prefix,group,str(first),str(end),'32'],cwd=MAIN,timeout=900)
        card=json.loads(result)
        assert card['prefix'] and card['move_bytes']==2 and min(card['thirds'])>0
        assert card['games']==end-first and source==inputs(group,first,end)
        assert card['games_missing_third']==0,'missing third of a game'
        if group=='h5':
            assert card['hv3']<card['hv1'],'frozen positive control failed'
        card.update(first=first,end=end,group=group,input_hash=source,exe=sha(exe),
                    hashes={ext:sha(prefix.with_suffix('.'+ext)) for ext in ['x','keys','events','y','geo']})
        with prefix.with_suffix('.json').open('x') as f:
            json.dump(card,f,indent=1)
        stages[name]=time.time()-before
        results[name]=card
    return dict(results=results,stages=stages)

if __name__=='__main__':
    cfg=json.loads(Path(sys.argv[1]).read_bytes())
    result=export(cfg)
    print(json.dumps(dict(**result,metric='causal coverage and native baseline',SE=None,
                          value={k:v['hv3'] for k,v in result['results'].items()},
                          verdict='RAW_VERIFIED',next=cfg['success'])))
