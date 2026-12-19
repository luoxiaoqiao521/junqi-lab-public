"""Controller 01, item 3. Bind a passed belief to the frozen four-dark HV2 value."""
from hashlib import sha256
import json
import math
from dispatch import BASE,HERE,MAIN,ROOT,read,history
from correction import RECORD,NOTE

RUNS=BASE/'runs'
FINAL=ROOT/'tests/hv2/final.json'
MODEL=MAIN/'data/derived/hv2/v1-1-gbdt.model'
HASH='dcaed02a223b7b028836128448260f0c501c595b3984972b52330236489bf8e0'
VOTE='409b6eb026cf65713d6056d064ae1a965f008cca3bb54c6bd8227fc9529b40d2'


def inputs():
    from build import sha
    note=read(RECORD)
    assert note['sha256']==sha256(note['evidence'].encode()).hexdigest()==NOTE
    assert any(r['event']=='correction' and r['run']=='controller01-3' and r['source_sha256']==NOTE for r in history())
    metadata=read(FINAL)
    frozen=metadata['four_dark']
    assert frozen['model']=='v1-1-gbdt' and frozen['model_sha256']==sha(MODEL)==HASH
    assert (frozen['k_centi'],frozen['lambda_cal'],frozen['model_fnv'])==(3022,60.443,'4661974933284045632')
    files=[MODEL,FINAL,RECORD,HERE/'term.cpp']
    for source in ['value','search','features','frozen_parts']:
        path=FINAL.parent/(source+'.h')
        expected=metadata['sources'][str(path.relative_to(ROOT))]
        normalized=sha256(path.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
        assert expected in (normalized,sha(path)),source
        files.append(path)
    return files


def signature(belief,cap):
    assert isinstance(cap,int) and 100<=cap<5000
    return sha256(json.dumps([belief,HASH,3022,cap,'long_dark']).encode()).hexdigest()


def adjusted(ratio):
    assert math.isfinite(ratio) and ratio>0
    cap=round(1930/ratio)
    assert 100<=cap<5000
    return cap


def bind(conf,files,belief,stage):
    from panels import complete
    assert stage in ('full','matched','refit')
    assert (stage=='refit')==(belief!=VOTE)
    if stage=='refit':
        assert conf['selection']=='wide01' and complete_gain('wide01')>=.01
        assert complete('time2')['verdict']=='TIMING_PASS'
        files.extend([HERE/'refit_arena.cpp',RUNS/'wide01/result.json',RUNS/'time2/summary.json'])
    assert complete('s1w3')['verdict']=='SCREEN_FINAL'
    files.extend(inputs())
    cap=1930
    if stage!='full':
        prior=complete('time2raw')
        assert prior['verdict']=='RATIO_MEASURED'
        v=prior['value']
        assert v['signature']==signature(VOTE,1930) and v['fallbacks']==0 and v['games']==64
        cap=adjusted(v['inclusive_ratio'])
        files.extend(RUNS/'time2raw'/s for s in ['summary.json','games.jsonl'])
    conf.update(term=stage,cap=cap,signature=signature(belief,cap),belief=belief,
                hypothesis=f'Frozen a01vote recipe and the HV2 four-dark leaf, cap {cap}. Does this specific player stay isolated, preserve root parity and activate both changes?',
                risk='The opponent may inherit the reduced cap or the leaf may not affect the actual search. Check both independently.',
                success='measure 64 games at full cap to determine the only adjusted cap' if stage=='full'
                        else 'time the fixed adjusted cap on another 64 unused games')
    conf['required']+=' Also 64/64 term-off choices identical, positive term-only changes, opponent cap 1930.'
    conf['power'].update(expected=.23046875,source='Measured s1 root changes 59/256 on 64 games, SD .201 for cluster means. Leaf activation is additional.')
    conf['power']['sd']=.201
    conf['power']['effect']=.051


def validate(cfg):
    inputs()
    assert cfg['signature']==signature(cfg['belief'],cfg['cap'])
    if cfg['term']=='full':
        assert cfg['cap']==1930 and cfg['belief']==VOTE
    else:
        from panels import complete
        source=complete('time2raw')
        assert source['verdict']=='RATIO_MEASURED'
        assert source['value']['signature']==signature(VOTE,1930)
        assert cfg['cap']==adjusted(source['value']['inclusive_ratio'])
        assert cfg['term'] in ('matched','refit') and (cfg['term']=='refit')==(cfg['belief']!=VOTE)


def check_controls(data,cfg):
    validate(cfg)
    t=data['control']
    assert t['zero_parity']==64 and 0<t['term_changed']<=64 and t['fallbacks']==0
    assert t['cap']==cfg['cap'] and t['opponent_cap']==1930
    assert data['belief']==cfg['belief'] and data['signature']==cfg['signature']
    if cfg['belief']==VOTE:
        from panels import complete
        prior=complete('port01')['value']
        assert data['model']==prior['model'] and data['reference']==prior['reference']


def schedule(cfg,src,files,num):
    assert (num==2 and src['term'] in ('full','matched')) or (num==3 and src['term']=='refit')
    cfg.update({k:src[k] for k in ['term','belief','cap']})
    cfg.update(selection=f"{src['selection']} + HV2 cap {src['cap']}",
               risk='The leaf payoff may overlap the belief gain. Reducing the cap may weaken tactics.')
    files.extend(inputs())
    validate(cfg)
    if src['term']=='full':
        assert cfg['kind']=='timing'
        cfg.update(name='time2raw',hypothesis='Measure isolated full-cap cost ratio r for HV2 and vote vs HV3. Freeze cap round(1930/r), no score used.',
                   power=dict(n=32,sd=.18,effect=.07,expected=.50,kind='probe',
                              source='S2 leaf previously measured 1.61x. Provisional excess .5, SD .18. Only a timing calibration.'),
                   required='64 games at full cap, no fallback, 32 valid pairs, no efficacy read',
                   kill='stop for any invalid game, lock or identity drift',
                   success='derive cap exactly once, repeat micro-gates then fresh 64-game timing',
                   fail='do not open any new comparison')
    elif cfg['kind']=='timing':
        cfg.update(start=16864 if num==2 else 16896,
                   hypothesis=f"Does the single fixed reduction to cap {src['cap']} fit the 1.20 ratio vs unchanged HV3?",
                   power=dict(n=32,sd=.18,effect=.07,expected=.14,kind='probe',
                              source='At cap=round(1930/r) linear cost predicts 1.00. Allow 6% non-scaling overhead. S2 passed the same method.'))
    else:
        gain=1/(1+10**(-25/400))-.5
        origin='Controller 01. a01vote +15.45 Elo vs HV3, HV2 term +17.2 vs HV1 (152 pairs). Discount non-additivity and cap cost to +25 Elo.'
        if num==3:
            delta=complete_gain(src['selection'])
            gain+=.37*delta
            origin+=f' Incremental h5 gain {delta:.6f} times observed s1 conversion .37.'
        if cfg['kind']=='anchor':
            gain+=.049
            origin+=' HV3 +.049 vs HV1, additive hypothesis only.'
        cfg['power'].update(expected=gain,source=origin)
        assert gain>=cfg['power']['effect']
        cfg['hypothesis']=f"Does {cfg['selection']} pass {cfg['kind']} against {cfg['opponent']} at measured equal time?"
        cfg['required']+=' Include extra trace ms and require ratio <=1.20, no change to opponent cap.'


def complete_gain(name):
    def gain(s):
        return read(RUNS/s/'card.json')['vs']['b3-1']['piece']['gain']
    delta=gain(name)-gain('a01vote')
    assert delta>=.01
    return delta


def extended_arena(folder):
    from build import sha
    src=HERE/'term.cpp'
    target=folder/'b7_refit_term.h'
    text=src.read_text(encoding='utf-8')
    edits=[
        ('pairs==32 && (first==16864 || first==16896)',
         '(pairs==32 && first==16896) || (pairs==150 && (first==10000 || first==10150 || first==10300))'),
        ('std::stoi(argv[5])>=16864','std::stoi(argv[5])>=10000')]
    for old,new in edits:
        assert text.count(old)==1 and new not in text
        text=text.replace(old,new)
    with target.open('x',encoding='utf-8') as out:
        out.write(text)
    restored=target.read_text(encoding='utf-8')
    for old,new in reversed(edits):
        restored=restored.replace(new,old)
    assert restored==src.read_text(encoding='utf-8')
    return dict(original=sha(src),generated=sha(target),edits=edits)
