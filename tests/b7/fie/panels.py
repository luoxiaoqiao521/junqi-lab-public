"""Preregister a single timed, screened, confirmed or anchored game block."""
from datetime import timedelta
from math import sqrt
from pathlib import Path
import sys
from dispatch import BASE,T0,history,read,launch,now,prereg
from native import PORT_END,RUNS,native_inputs
from match_stats import SD

STOP=T0+timedelta(minutes=330)


def complete(name):
    from build import sha
    entries=[r for r in history() if r['event']=='result' and r['run']==name]
    assert len(entries)==1
    row=entries[0]
    folder=RUNS/name
    file=folder/('games.jsonl' if (folder/'games.jsonl').is_file() else 'result.json')
    assert row['sha256']==sha(file)
    assert read(Path(str(file)+'.run.json'))['status']=='done'
    return row


def approved(port):
    receipt=complete(port)
    assert receipt['verdict']=='ACTIVATION_PASS'
    data=receipt['value']
    folder=RUNS/port
    cfg=read(folder/'config.json')
    gate=complete(cfg['gate'])
    assert gate['verdict']=='H6_PASS' and all(gate['value']['checks'].values())
    assert data.get('belief',data['signature'])==gate['card']['frozen']
    if 'term' in cfg:
        import term
        term.check_controls(data,cfg)
    p,a=data['parity'],data['activation']
    assert p['max_probability_error']<1e-4 and p['parity_roots']>=100 and p['fallbacks']==0
    assert a['rate']>=.05 and a['isolation']==a['repeat']==48 and a['visible_changed']>0 and a['fallbacks']==0
    assert a['baseline_agreements']==256
    files=native_inputs()+[folder/'net.bin',folder/'result.json',RUNS/cfg['gate']/'result.json',
                           BASE/(port+'.exe'),BASE/(port+'.build.json'),BASE/'obj'/port/'audited.json']
    return data,cfg,gate,files


def protocol(kind,num,look):
    assert num in (1,2,3) and (look in range(3) if kind=='screen' else look==0)
    if kind=='timing':
        return f'time{num}',1,(16800,16832,16896)[num-1],32,8
    if kind=='screen':
        start=10000+150*look if num==3 else 7000+500*(num-1)+150*look
        return f's{num}w{look+1}',1,start,150,15
    if kind=='confirm':
        return f'confirm{num}',2,5000,450,38
    assert kind=='anchor'
    return f'anchor{num}',1,8500,150,16


def decision(cfg,gain):
    kind=cfg['kind']
    if kind=='timing':
        cfg.update(hypothesis='Does the fixed native winner fit the 1.20x time budget over 64 fresh games, including extra trace bookkeeping?',
                   power=dict(n=32,sd=.12,effect=.06,expected=.18,kind='probe',
                              source='Expected margin under 1.20 from the 256-root precheck ratio 1.021. Planning paired relative SD .12.'),
                   required='inclusive time ratio <=1.20 on 64 games, same settings, fallback 0',metric='inclusive milliseconds per move ratio',
                   kill='stop for search or fallback drift or ratio above 1.20',success='open the powered split 1 screen',
                   fail='block the screen and report timing',then='use the three frozen group-sequential boundaries')
        return
    n=150 if kind=='anchor' else 450
    expected=.85*gain
    assert expected>=2*SD/sqrt(450)
    source=f'H6 gain {gain:.6f} times M1 midpoint .85. Screen uses a maximum of 450 pairs with fixed OBF looks. c6h pair SD .32071.'
    if kind=='anchor':
        expected+=.049
        source+=' HV3 measured .549 vs HV1; additive anchor hypothesis only.'
    cfg.update(hypothesis=f"Does {cfg['selection']} clear its {kind} boundary vs {cfg['opponent']} at identical search settings?",
               power=dict(n=n,sd=SD,effect=.06 if kind=='anchor' else 2*SD/sqrt(n)+.00001,
                          expected=expected,source=source,kind=kind),metric='paired game score against '+cfg['opponent'],
               required='target .53; aim .58. Report strength at equal settings and measured time.',
               kill='fixed 450 cap, stop on efficacy or futility at a registered look, no extra sample',
               success='prepare the independent split 2 confirmation and HV1 anchor',
               fail='end this screen; no added deals and no promotion',
               then='append the actual paired estimate and Elo on the research ladder')
    if kind=='screen':
        cfg['required']+=' Paired z boundaries 2.91 / 2.06 / 1.68, futility .50 / .515.'
    elif kind=='confirm':
        cfg.update(required='fixed 450, score >=.53 and one-sided z >=1.644854',kill='fixed 450 then stop',
                   success='check HV1 anchor, user decides promotion',fail='retain negative independent result and check the separate anchor')
    else:
        cfg.update(required='at least .549 minus twice its own paired SE',kill='fixed 150 then stop',
                   success='report preserved anchor results',fail='report as HV3-specific')


def closed_combination():
    ended=[r for r in history() if r['event']=='result' and r['run'] in ('s2w1','s2w2','s2w3')
           and r['verdict'] in ('SCREEN_FUTILE','SCREEN_FINAL','SCREEN_CROSSED')]
    assert len(ended)==1
    row=complete(ended[0]['run'])
    assert row==ended[0]
    timed=complete('time2')
    assert timed['verdict']=='TIMING_PASS'
    assert row['value']['signature']==timed['value']['signature']==complete('mixadj')['value']['signature']
    return row['run']


def require_prior(cfg,files,num,look):
    if cfg['kind']=='timing':
        return
    timed=complete(f'time{num}')
    assert timed['verdict']=='TIMING_PASS' and timed['value']['signature']==cfg['signature']
    files.extend([RUNS/f'time{num}'/f for f in ['summary.json','games.jsonl']])
    if cfg['kind']=='screen':
        if num==2 and cfg.get('term')=='matched':
            import term
            term.validate(cfg)
            assert complete('s1w3')['verdict']=='SCREEN_FINAL'
        elif num==2:
            assert any(r.get('verdict')=='SCREEN_CROSSED' and r['run'].startswith('s1w') for r in history())
        elif num==3:
            import term
            assert cfg['term']=='refit'
            term.validate(cfg)
            assert term.complete_gain('wide01')>=.010
            files.append(RUNS/closed_combination()/'summary.json')
        for i in range(look):
            name=f's{num}w{i+1}'
            prev=complete(name)
            assert prev['verdict']=='CONTINUE' and prev['value']['signature']==cfg['signature']
            cfg['earlier'].append(name)
            files.extend([RUNS/name/'summary.json',RUNS/name/'games.jsonl'])
        return
    winners=[r for r in history() if r.get('verdict')=='SCREEN_CROSSED' and r['value']['signature']==cfg['signature']]
    assert len(winners)==1,'requires an actual crossed screen'
    assert complete(winners[0]['run'])==winners[0]
    files.append(RUNS/winners[0]['run']/'summary.json')


def panel(kind,port,num=1,look=0,*,prepare_only=False):
    data,src,gate,files=approved(port)
    assert (num==3)==(src.get('term')=='refit')
    name,split,start,pairs,minutes=protocol(kind,num,look)
    stop=PORT_END if kind=='timing' else STOP
    assert now()+timedelta(minutes=minutes)<stop,'insufficient block time'
    cfg=dict(name=name,entry='games.py',torch=True,kind=kind,minutes=minutes,stop=stop.isoformat(),
             split=split,start=start,pairs=pairs,port=port,gate=src['gate'],selection=src['selection'],
             opponent='hv1' if kind=='anchor' else 'hv3',first=protocol('screen',num,0)[2],earlier=[],
             signature=data['signature'],model=data['model'],binary=data['binary'],standard_seconds=src['standard_seconds'],
             risk='the offline signal may be redundant with search or incur extra root time; M1 transfer is a single extrapolation')
    v=gate['value']
    decision(cfg,min(v['gain'],v['decision']))
    if 'term' in src:
        import term
        term.schedule(cfg,src,files,num)
    for f in RUNS.glob('*/config.json'):
        other=read(f)
        if 'pairs' in other and other['split']==split:
            s=cfg['start']
            assert s+pairs<=other['start'] or other['start']+other['pairs']<=s,'reused deals'
    if prepare_only:
        assert kind=='confirm'
        closed=[r for r in history() if r['event']=='result' and r['run'].startswith(f's{num}w')
                and r['verdict'] in ('SCREEN_FUTILE','SCREEN_FINAL','SCREEN_CROSSED','TIME_HALT')]
        assert len(closed)==1
        for source,verdict in [(f'time{num}','TIMING_PASS'),(closed[0]['run'],closed[0]['verdict'])]:
            receipt=complete(source)
            assert receipt['verdict']==verdict and receipt['value']['signature']==cfg['signature']
            files.extend(RUNS/source/f for f in ['summary.json','games.jsonl'])
        cfg.update(name=name+'-ready',held_reason='Template only. Last screen result: '+verdict+'. No launch registration.')
        return prereg(cfg,sorted(set(files)),prepare_only=True)[0]
    require_prior(cfg,files,num,look)
    return launch(cfg,sorted(set(files)))


if __name__=='__main__':
    kind,port,*rest=sys.argv[1:]
    if kind=='prepare-confirm':
        print(panel('confirm',port,*map(int,rest),prepare_only=True))
        sys.exit(0)
    sys.exit(panel(kind,port,*map(int,rest)))
