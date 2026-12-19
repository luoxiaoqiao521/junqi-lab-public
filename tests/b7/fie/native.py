"""Build a gated B7 binary under the shared lock, then check actual live roots."""
from datetime import timedelta
from pathlib import Path
import sys
import json
import os
import subprocess
from dispatch import BASE,MAIN,ROOT,HERE,T0,read,history,launch,create,native_files

RUNS=BASE/'runs'
HV3=MAIN/'data/derived/hv3/b3-1.bin'
HV1=MAIN/'data/derived/hv1'
PORT_END=T0+timedelta(minutes=270)


def ensure_champion():
    from build import sha
    assert not any(k.startswith(('HV3_','OPT_','VOI_','TRUTH_','NODE_SCALE')) for k in os.environ)
    plan=read(MAIN/'tests/hv3/final.json')['four_dark']
    assert sha(HV3)==plan['model_sha256']=='584ea1cecbc42664d2b7f8b62391bf62aaed998a9c5d6e14002c72d8730771d9'
    assert plan['hv1_share']==0
    hv1=read(MAIN/'tests/hv1/final.json')
    assert sha(HV1/'weight3.model')==hv1['four_dark']['models']['weight3']
    assert sha(MAIN/'tests/hv1/profiles.json')==hv1['profiles']
    assert hv1['four_dark']['profile']=='long_dark'


def headers(out):
    # The build-local player is the tracked one with one injected thread-local
    # counter in the existing catch. The estimator and fallback stay unchanged.
    from build import sha
    files=[ROOT/'tests/hv3'/n for n in ('belief.h','player.h')]+[HERE/'raw.h']
    targets=['belief.h','player.h','b7_raw_checked.h']
    start='catch (const std::exception&) {'
    change=start+' ++::b7::fallbacks;'
    pointers=[(start,change),('',''),('#include "../../hv3/player.h"','#include "player.h"')]
    stamps={}
    for file,dest,(a,b) in zip(files,targets,pointers,strict=True):
        s=file.read_text(encoding='utf-8')
        if a:
            assert s.count(a)==1 and b not in s
            s=s.replace(a,b)
        target=out/dest
        with target.open('x',encoding='utf-8',newline='\n') as f:
            f.write(s)
        restored=target.read_text(encoding='utf-8')
        if a:
            restored=restored.replace(b,a)
        assert restored==file.read_text(encoding='utf-8')
        stamps[dest]=dict(original=sha(file),generated=sha(target))
    return stamps


def compile_player(name,source='arena',cap=None):
    import build
    folder=BASE/'obj'/name
    folder.mkdir(exist_ok=False,parents=True)
    stamps=headers(folder)
    build.FLAGS+=('/DB7_OBSERVE_CATCH','/arch:AVX2','/fp:precise',f'/I{folder}',f'/I{HERE}')
    assert source in ('arena','replay','term','refit_arena')
    if source=='refit_arena':
        from term import extended_arena
        stamps['b7_refit_term.h']=extended_arena(folder)
        build.FLAGS+=('/DB7_REFIT_PANELS',)
    if source in ('term','refit_arena'):
        assert type(cap) is int and 100<=cap<5000
        build.FLAGS+=(f'/DB7_SEARCH_CAP={cap}',)
    else:
        assert cap is None
    exe=build.compile_entry(source,name)
    create(folder/'audited.json',stamps)
    return exe


def native_inputs():
    return native_files()+[HV1/'weight3.model',HV1/'opening.counts']


def register(name,gate,stage=None):
    from seal import approved
    cfg,chosen,files=approved(gate)
    old=RUNS/cfg['selection']
    files.extend([old/f for f in ['card.json','calibration.json','prediction.npy']])
    files.extend([RUNS/gate/'config.json',RUNS/gate/'card.json',BASE/'raw/h5.json'])
    files.extend([HERE/s for s in ['native_features.h','native_model.h','arena_checks.h','arena.cpp']])
    files+=list((ROOT/'tests/hv3').glob('*.h'))+[ROOT/'archive/lab/codex-6h/run/joint_model.h']
    conf=dict(name=name,kind='native',entry='native.py',gate=gate,selection=cfg['selection'],minutes=12,
              stop=PORT_END.isoformat(),torch=True,standard_seconds=cfg['standard_seconds'],
              hypothesis='Does the frozen h6 winner reproduce the exact live posterior, stay isolated and change enough actual HV3 decisions?',
              required='max error <1e-4 at 192 roots; 48 swaps and repeats, positive control, 256 champion matches, >=5% changed, 0 fallbacks',
              power=dict(n=64,sd=.1872,effect=.05,kind='probe',expected=.1758,
                         source='c6h changed 45/256 decisions in the same design. Cluster SE .0234 at 64 games, SD .1872.'),
              kill='any parity, isolation, support, fallback, coverage, activation or search setting failure',
              risk='a duplicated belief implementation may be stale or an indexing difference may change the move',
              success='time 64 fresh games at equal frozen settings with the lock alone',
              fail='do not start any game; diagnose the specific failed micro-check')
    if stage is not None:
        import term
        term.bind(conf,files,cfg['frozen'],stage)
    assert not any(r['event']=='result' and r['verdict']=='ACTIVATION_PASS' and
                   r['value']['signature']==conf.get('signature',cfg['frozen']) for r in history())
    return launch(conf,sorted(set(files+native_inputs())))


def run(path):
    from seal import pack
    from build import sha
    from export import inputs
    from train import elapsed
    import torch
    torch.set_num_threads(1)
    cfg=read(path)
    folder=path.parent
    timings={}
    tick=elapsed(timings)
    ensure_champion()
    assert inputs('h5',2400,2800)==read(BASE/'raw/h5.json')['input_hash']
    entry=pack(folder,cfg['gate'])
    tick('pack')
    if 'term' in cfg:
        import term
        term.validate(cfg)
        assert entry['signature']==cfg['belief']
        entry.update(belief=cfg['belief'],signature=cfg['signature'])
        source='refit_arena' if cfg['term']=='refit' else 'term'
        exe=compile_player(cfg['name'],source,cfg['cap'])
    else:
        exe=compile_player(cfg['name'])
    entry['binary']=sha(exe)
    tick('compile')
    def one(stage,*args):
        raw=subprocess.check_output([exe,stage,HV3,folder/'net.bin',*args],cwd=MAIN,timeout=300)
        result=json.loads(raw)
        create(folder/(stage+'.json'),result)
        tick(stage)
        return result
    p=one('parity',folder/'parity.bin')
    entry['parity']=p
    ready=p['max_probability_error']<1e-4 and p['parity_roots']==192 and not p['fallbacks']
    if ready:
        if 'term' in cfg:
            entry['control']=one('control')
            term.check_controls(entry,cfg)
        a=one('activation')
        entry['activation']=a
        ready=a['rate']>=.05 and a['baseline_agreements']==256 and a['visible_changed']>0 and not a['fallbacks']
    checks='ACTIVATION_PASS' if ready else 'NATIVE_HALT'
    step=cfg['success'] if ready else cfg['fail']
    winner=cfg['internal_best']
    detail=str(entry.get('activation','blocked before activation'))
    status=(f"# B7 · {cfg['selection']} · {checks}\n\n"
            f"Internal best on h5 [{winner}](runs/{winner}/card.json). [Chosen h6 card](runs/{cfg['gate']}/card.json).\n\n"
            f"K1 {cfg['standard_seconds']:.2f}s. K2 tape reused. K3 parity {p}. Checks {detail}.\n\n"
            f"Next 1. {step}. 2. Screen only after the 64-game timing gate. Blockers: timing outstanding.")
    return dict(metric='live C++ probability and choice checks',value=entry,SE=entry.get('activation',{}).get('se'),
                stages=timings,verdict=checks,next=step,internal_best=winner,status=status)


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(register(*sys.argv[2:]))
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
