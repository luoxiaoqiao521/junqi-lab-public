"""Create the next fixed queue only after the previous verdict is in the ledger."""
import hashlib
import json
import os
from pathlib import Path
import sys

BASE = 'build/c6h/'
LAB = 'archive/lab/codex-6h/run/'
BINS = 'data/derived/hv2/'
CHAMP = 'data/derived/hv3/b3-1.bin'
MODEL = 'data/derived/hv4/c6-ol1.bin'
COMMON = [CHAMP, 'data/derived/hv1/weight3.model', BINS+'v1-1-gbdt.model', 'data/derived/layout-lib/layouts.txt',
          'tests/hv1/plan.json','tests/hv1/final.json','tests/hv1/profiles.json','tests/hv3/final.json',
          'tests/do1/plan.json','tests/do2/plan.json','config/ruleset-selfplay.json','config/observation.json']
ENV = dict(HV3_MODEL=CHAMP,HV3_KEEP='0')
PRIOR = {'leaf-roots':{'OFFLINE_PASS'},'leaf-screen':{'LEAF_ROOTS_PASS'},'leaf-confirm':{'LEAF_CONFIRM'},
         'headroom':{'SPEED_FAIL','OFFLINE_FAIL','LEAF_ROOTS_FAIL','LEAF_NEGATIVE','LEAF_INCONCLUSIVE',
                     'LEAF_CONFIRM_DONE','OL1_CAPPED'}}


def loads(path):
    return json.loads(Path(path).read_bytes())


def prereqs(name):
    ledger = [json.loads(row) for row in Path(BASE+'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
    last = next(r for r in reversed(ledger) if r.get('kind')!='audit')
    assert last['verdict'] in PRIOR[name], (last['verdict'],name)
    assert all(Path(f).is_file() for f in COMMON)
    frozen = loads('tests/hv3/final.json')['four_dark']
    assert hashlib.sha256(Path(CHAMP).read_bytes()).hexdigest()==frozen['model_sha256']
    assert frozen['hv1_share']==0
    assert not any(k.startswith(('HV3_','VOI_','OPT_','INFO_','TIE_','THREAT_','ANTI_')) or
                   k in {'TRUTH_SUB','FOLLOW','FOLLOW_TRUTH','RUNNERUP','AA','NO_REFINE','BELIEF_TAU','RISK',
                         'NODE_SCALE','FOCUS_K','READER_PUB','BLUFF_EPS','CONCEAL_K'} for k in os.environ)
    return last['time']


def native(tag, ident, args, out, lines, inputs, after=(), env=None):
    exe = BINS+tag+'.exe'
    stamp = BINS+tag+'.build.json'
    assert hashlib.sha256(Path(exe).read_bytes()).hexdigest()==loads(stamp)['exe']
    return dict(id=ident,cmd=[exe,*args],out=out,lines=lines,threads=32,
                inputs=[stamp,*COMMON,*inputs],after=list(after),env=env or {})


def script(py, ident, name, args, out, lines, inputs, after):
    tool = LAB+name+'.py'
    return dict(id=ident,cmd=[py,'-B',tool,*args],out=out,lines=lines,threads=32,after=list(after),
                inputs=[tool,*inputs],env={'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})


def leaf(key):
    assert loads(BASE+'gate.json')['gate']
    if key=='leaf-roots':
        probe = native('ol_live','probe',['probe',CHAMP,MODEL,'0','0','32'],BASE+'leaf-roots.json',1,
                       [MODEL,BASE+'gate.json',*[BINS+f'h5/g-1-{i}.bin' for i in range(2400,2464)]])
        return dict(question='Does the candidate preserve observation isolation and actually change >=5% of roots in a majority of deals?',
                    budget_minutes=5, power=dict(n=64,sd=.30,effect=.08,note='64 game clusters, four roots per deal. P32 is a fixed activation count.'),
                    decides={'isolated, rate >= .05, coverage > 1/2, time ratio <=2':'fixed 300-pair HV3 screen',
                             'otherwise':'preserve failed gate and switch to belief diagnosis'}, jobs=[probe])
    roots=loads(BASE+'leaf-roots.json')
    assert roots['isolation']==roots['repeat']==48 and roots['contacts']>0 and roots['champion_agreements']==256
    assert roots['visible_changed']>0 and roots['visible_control']==32
    assert roots['rate']>=.05 and roots['games_changed']>32 and roots['ms_a']<=2*roots['ms_b']
    if key=='leaf-confirm':
        assert loads(BASE+'leaf-screen.json')['verdict']=='confirm'
        begin,n,minutes=2800,450,50
    else:
        begin,n,minutes=1600,300,48
    return screen(key, 'ol_live', MODEL, begin, n, minutes, [BASE+'leaf-roots.json'])


def screen(key, tag, model, begin, n, minutes, inputs):
    out=BASE+key+'.jsonl'
    game=native(tag,'matches',['play',CHAMP,model,str(begin),str(n),'32'],out,2*n,[model,*inputs])
    score=script('python','score','pair_score',[out,str(begin),str(n)],BASE+key+'.json',1,[out],['matches'])
    decisions={'negative':'close D14 and switch','no_confirmation':'report and switch',
               'confirm':'450 independent pairs','incomplete':'no claim; switch'}
    if key!='leaf-screen':
        decisions={'any complete panel':'record paired evidence, no promotion or sample extension',
                   'incomplete':'no claim; close'}
    return dict(question=f'Fixed {n}-deal paired score against frozen four-dark HV3, identical work budget?',
                budget_minutes=minutes, power=dict(n=n,sd=.40,effect={200:.06,300:.05,450:.04}[n],
                note='Pair is the unit; report actual SD, precision at .03 and .05 and both clocks.'),
                decides=decisions,jobs=[game,score])


def beliefs(py):
    out=BASE+'belief/'
    assert not Path(BINS+'h4').exists(), 'h4 must be fresh'
    games=out+'h4.jsonl'
    cases=out+'cases.txt'
    jobs=[native('sd1','h4',[CHAMP,'h4','2000','2400','32'],games,400,
                 ['tests/hv3/player.h','tests/hv3/belief.h','tests/hv1/selective.h']),
          script('python','cases','sample',[games],cases,500,[games],['h4'])]
    all_records=[BINS+f'h4/g-1-{i}.bin' for i in range(2000,2400)]
    arms=['aa','ru','1','2','0','5','6','3','4']
    for k in arms:
        flags = {'AA':'1'} if k=='aa' else {'RUNNERUP':'1'} if k=='ru' else {
            'TRUTH_SUB':'1','FOLLOW':'4','FOLLOW_TRUTH':'1','VOI_MASK':k,'VOI_ALPHA':'1','VOI_WRONG':'0'}
        jobs.append(native('ct5_clean',k,['1',cases,'32'],out+k+'.jsonl',32 if k=='aa' else 500,
                           [games,cases,*all_records], [jobs[-1]['id']], dict(ENV,**flags)))
    jobs.append(script(py,'attribution','diagnose',[out],out+'report.json',1,
                       [games,cases,*[out+k+'.jsonl' for k in arms],out+'6.jsonl.err'],arms))
    return dict(question='What is the unconditional value of five own-seat truth moves by class over the same runner-up baseline?',
                budget_minutes=50,power=dict(n=400,effect=.06,sd=.60,
                    note='500 decisions, 400 game clusters. Planning resolution .06; .02/.04 are exploratory routing thresholds. Report observed SD and required n.'),
                decides={'top below .02':'attribution only; stop','top >= .04 and gap >= 1 paired SE':'one prototype for leader',
                         'otherwise any > .03':'cheapest eligible class in preregistered order','otherwise':'attribution only; stop',
                         'A/A, integrity, censoring or time failure':'no interpretation or prototype'},jobs=jobs)


def main():
    key = sys.argv[1]
    last=prereqs(key)
    if key=='headroom':
        py=Path(sys.argv[2]).resolve()
        assert py.is_file()
        plan=beliefs(py.as_posix())
    else:
        plan=leaf(key)
    q=dict(name=key, c6h_block=2 if key=='headroom' else 1,threads=32,prior_ledger_utc=last,**plan)
    with open(f'build/queues/{key}.json','x',encoding='utf-8') as f:
        json.dump(q,f,indent=1)
        f.write('\n')
    print(key,len(plan['jobs']),'jobs,',plan['budget_minutes'],'minutes maximum')


if __name__=='__main__':
    main()
