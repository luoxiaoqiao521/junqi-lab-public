"""Fixed reproductions within the closed 450 pairs. No new ratings or scores."""
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from datetime import timedelta
from dispatch import BASE,MAIN,T0,launch,read,create,history,HERE
from native import RUNS,HV3,ensure_champion,native_inputs,compile_player

IDS=(7000,7004,7006,7174)


def register():
    original=next(r for r in history() if r['run']=='s1w3' and r['event']=='result')
    assert original['verdict']=='SCREEN_FINAL' and original['value']['truncated']==1
    cfg=dict(name='repeat01',kind='repeat',minutes=6,stop=(T0+timedelta(minutes=330)).isoformat(),
             entry='replay.py',hypothesis='Check the terminal reason on the already observed truncation plus one split, one loss and one win pair, with no new efficacy sample.',
             power=dict(n=8,sd=0.,effect=1.,expected=1.,source='Fixed-node isolation and 256/256 frozen move replay. Require exact identity, no statistical test.',kind='probe'),
             required='8/8 identical outcomes, plies, per-side moves and nodes; audit the exact end reason',
             kill='any divergence blocks trusting the comparison; never add the repeated games to its denominator',
             risk='a mere result code cannot distinguish exhaustion from a cap',
             success='document the terminal cause and preserve the 450 fixed pairs',
             fail='flag reproducibility failure; no new sample',signature=original['value']['signature'])
    files=[RUNS/n/'games.jsonl' for n in ['s1w1','s1w2','s1w3']]
    files+=[RUNS/'port01/net.bin',RUNS/'port01/result.json',HERE/'replay.cpp',HERE/'arena_checks.h',
            HERE/'native_model.h',HERE/'native_features.h']
    return launch(cfg,sorted(set(files+native_inputs())))


def run(path):
    from build import sha
    cfg=read(path)
    ensure_champion()
    previous=read(RUNS/'port01/result.json')['value']
    assert cfg['signature']==previous['signature'] and sha(RUNS/'port01/net.bin')==previous['model']
    expected={}
    for name in ['s1w1','s1w2','s1w3']:
        file=RUNS/name/'games.jsonl'
        assert sha(file)==read(RUNS/name/'summary.json')['value']['games_sha256']
        for line in file.read_bytes().splitlines():
            rec=json.loads(line)
            if rec['pair'] in IDS:
                expected[rec['pair'],rec['swap']]=rec
    begin=perf_counter()
    exe=compile_player(cfg['name'],'replay')
    launched=perf_counter()
    raw=subprocess.check_output([exe,HV3,RUNS/'port01/net.bin'],cwd=MAIN,timeout=240)
    results=[json.loads(line) for line in raw.splitlines()]
    assert len(results)==len(expected)==8
    end=[]
    for r in results:
        ref=expected.pop((r['pair'],r['swap']))
        assert (r['plies'],r['result'])==(ref['plies'],ref['result'])
        assert r['nodes']==[ref[k][2] for k in ('a','b')] and r['moves']==[ref[k][0] for k in ('a','b')]
        if r['result']==4:
            end.append(r['end'])
    assert not expected and len(end)==1
    create(path.parent/'reproduced.json',results)
    status=(BASE/'STATUS.md').read_text(encoding='utf-8').split('<!-- previous -->')[-1]
    status+=f"\n\nEight already counted games exactly reproduced, including nodes. Truncation: {end[0]}. No additional samples."
    return dict(metric='exact replays, excluded from sample',value=dict(matched=8,truncation=end[0]),SE=None,
                verdict='REPLAY_PASS',stages=dict(build=launched-begin,replay=perf_counter()-launched),
                next=cfg['success'],internal_best=cfg['internal_best'],status=status)


if __name__=='__main__':
    if sys.argv[1:] == ['register']:
        sys.exit(register())
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
