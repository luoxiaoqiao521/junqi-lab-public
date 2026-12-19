"""Record a diagnosed exception through the same append-only dispatcher."""
from dispatch import BASE,append,history,read,update,now
from pathlib import Path
import argparse
from hashlib import sha256


def explain(name,reason,evidence,action,kind):
    prev=history()[-1]
    assert prev['run']==name and prev['event']=='result'
    assert prev['verdict'].endswith('HALT') or prev.get('card',{}).get('drift') or kind=='schedule'
    assert len(reason)>32 and len(action)>15
    file=Path(evidence).resolve()
    assert file.is_relative_to(BASE) or file.is_relative_to(Path('D:/junqi-lab-b7'))
    assert file.is_file()
    row=dict(event='explanation',run=name,category=kind,hypothesis=reason,
             evidence=str(file),evidence_sha256=sha256(file.read_bytes()).hexdigest(),
             expected=prev['expected'],metric=prev['metric'],value=prev['value'],SE=prev['SE'],
             minutes=0.,verdict='EXPLAINED',next=action,internal_best=prev['internal_best'])
    append(row)
    text=(BASE/'STATUS.md').read_text(encoding='utf-8')
    update(text+f'\n\n{now().isoformat()} {kind}. {reason} Next: {action}.')


def confidence(name):
    import json
    prev=history()[-1]
    assert prev['event']=='result' and prev['run']==name and not prev['verdict'].endswith('HALT')
    folder=BASE/'runs'/name
    c=read(folder/'card.json')
    assert c['drift'] and all(what=='confident_errors' for _,what in c['drift'])
    v=c['vs']['b3-1']
    assert v['error_change']['ci'][0]>0 and abs(c['permutation_gain'])<=.002
    evidence=(f"Confidence drift recurs with frozen training: {c['confident_errors']} vs {v['confident_errors']}, "
              f"ECE {c['ece']:.5f} vs {v['ece']:.5f}; paired excess per root {v['error_change']['gain']:.5f}. "
              f"Permutation {c['permutation_gain']:.6f}. Higher posterior concentration can increase errors at .8 even "
              "when mean NLL falls; no attribution of matches and no gate waiver.")
    explain(name,evidence,folder/'card.json',
            'Continue only the fixed curve and reserved calibration. No port or match until both confidence and loss gates pass.',
            'confidence')


if __name__=='__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='confidence':
        confidence(sys.argv[2])
        sys.exit(0)
    parser=argparse.ArgumentParser()
    for k in ['name','reason','evidence','action','kind']:
        parser.add_argument(k)
    explain(**vars(parser.parse_args()))
