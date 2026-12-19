"""Time the elimination of redundant member-only train rescoring, without retuning."""
import json
from pathlib import Path
import sys
from time import perf_counter
from dispatch import BASE,FENCE,history,read,launch,create
from pace import identical
RUNS=BASE/'runs'


def register():
    last=[r for r in history() if r['event']=='result' and r.get('stages',{}).get('fit_and_eval',0)>180][-2:]
    assert [a['run'] for a in last]==['pace01','a01trio']
    before=[r['stages']['fit_and_eval'] for r in last]
    old=RUNS/'a01trio'
    cfg=read(old/'config.json')
    assert cfg['train_member'] and cfg['seeds']==[3] and cfg['skip_fill']
    files=[old/'card.json',old/'config.json',old/'calibration.json']
    files.extend(old/s/f for s in ['seed3','control'] for f in ['model.pt','prediction.npy','metrics.json'])
    files.extend(BASE/'raw'/(s+'.json') for s in cfg['parts']+['h5'])
    cfg.update(name='pace02',entry='pace_group.py',kind='engine',minutes=9,stop=FENCE.isoformat(),
               group_gap_only=True,before=before,
               hypothesis='Remove duplicate member-only train rescoring, retaining the final ensemble train/dev gap and every per-epoch loss.',
               power=dict(kind='probe',n=1,sd=2.5,effect=6.,expected=13.55,source='A01trio member-only train rescoring 13.55 and 14.76 s; last two full stages differ by 0.38 s. Deterministic fixed replay.'),
               required='both sets of h5 bytes and model tensors identical, all epoch losses unchanged, save at least 6 seconds vs both stages',
               risk='time saved on final train-only passes may be erased by round-to-round load variation',
               kill='one replay; revert if either timing or exact equality is missed',
               success='use the shorter stage for future group fits',fail='remove this optimization')
    return launch(cfg,files)


def run(path):
    from iteration import children
    cfg=read(path)
    folder=path.parent
    start=perf_counter()
    results=children(path,cfg)
    secs=perf_counter()-start
    old=RUNS/'a01trio'
    same=True
    for key,data in results.items():
        earlier=read(old/key/'metrics.json')
        same &= identical(old/key,folder/key)
        same &= data['ensemble_gap_only'] and data['nll']==earlier['nll']
        for a,b in zip(earlier['history'],data['history'],strict=True):
            same &= all(a[k]==b[k] for k in a if k!='seconds')
    saved=min(cfg['before'])-secs
    verdict='KEEP_GROUP' if same and saved>=6 else 'REVERT_GROUP'
    action=cfg['success'] if verdict=='KEEP_GROUP' else cfg['fail']
    winner=cfg['internal_best']
    card=read(old/'card.json')
    assert card['train_nll']>0 and card['train_dev_gap'] is not None
    create(folder/'replay.json',dict(exact=same,seconds=secs,matched_card='a01trio' if same else None))
    status=(f"# B7 · {verdict} · {secs:.2f}s, saved {saved:.2f}s. Exact replay {same}.\n\n"
            f"H5 internal_best [{winner}](runs/{winner}/card.json). Selected [a01vote](runs/a01gate/card.json). "
            f"K1 {cfg['standard_seconds']:.2f}s, K2 no new dump, K3 0 missed, no C++ export yet.\n\n"
            f"Next 1. {action}. 2. Native parity and isolation before playing. Blockers: native checks outstanding.")
    return dict(metric='ensemble fit and evaluation seconds, exact replay',SE=None,card=card if same else None,
                value=dict(seconds=secs,before=cfg['before'],saved=saved,matched=same,card_source='a01trio' if same else None),
                verdict=verdict,next=action,internal_best=winner,stages=dict(fit_and_eval=secs),status=status)


if __name__=='__main__':
    if sys.argv[1:]==['register']:
        sys.exit(register())
    print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
