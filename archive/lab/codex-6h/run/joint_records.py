"""First part of D10 Run 2. Generate the fixed training panel with the deployed champion."""
from pathlib import Path
import json

import plans as p


def plan():
    p.PRIOR['joint-records']={'JOINT_REPRODUCED'}
    previous=p.prereqs('joint-records')
    assert p.loads(p.BASE+'belief/witness.json')['same_index_and_ply']
    assert p.loads(p.BASE+'belief/report.json')['decision']['selected']=='0'
    assert not Path(p.BINS+'j0').exists()
    job=p.native('c6_jplay','j0',[p.CHAMP,'j0','9400','11000','32','train-joint'],p.BASE+'joint/j0.jsonl',1600,
                 ['tests/hv3/player.h','tests/hv3/belief.h','tests/hv1/selective.h',p.LAB+'dev_play.cpp'])
    return dict(name='joint-records',c6h_block=2,threads=32,budget_minutes=32,prior_ledger_utc=previous,
                question='Can we collect all 1600 fixed split-0 HV3 games without using evaluation layouts or weighting by oracle flips?',
                power=dict(n=1600,sd=.5,effect=.025,note='Complete training coverage only. Held-out inference is on the fixed h4 panel, not on these games.'),
                decides={'all 1600 valid':'fit a single joint model without reading held-out labels',
                         'any incomplete or invalid':'do not reduce or replace the sample; no training'},jobs=[job])


if __name__=='__main__':
    q=plan()
    with open('build/queues/joint-records.json','x') as f:
        json.dump(q,f,indent=1)
        f.write('\n')
    print(q['name'],q['budget_minutes'],'minutes')
