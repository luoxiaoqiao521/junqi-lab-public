"""Bind the controller's dated B7 corrections to closed evidence, never to reopened s1 games."""
from dispatch import BASE,append,history,update,create,now
from hashlib import sha256

NOTE='5bbfde038eb3187b8a84dbf84a9183b6483fea961bf3847dd9b118231d1088d8'
RECORD=BASE/'controller-01.json'


def record():
    source=BASE/'CONTROLLER.md'
    text=source.read_bytes()
    assert sha256(text).hexdigest()==NOTE and not RECORD.exists()
    events=history()
    assert events[-1]['event']=='result' and events[-1]['verdict']=='REPLAY_PASS'
    results={r['run']:r for r in events if r['event']=='result'}
    s=results['s1w3']
    v=s['value']
    assert s['verdict']=='SCREEN_FINAL' and v['pairs']==450 and v['z']<1.68 and not v['target']
    g=results['a01gate']['value']['gain']
    rate=(v['score']-.5)/g
    assert .36<rate<.38
    change=results['a01n4600']['value']['gain']-results['a01n2800']['value']['gain']
    assert .007<change<.008
    actions=[
      '1. Retain s1 at 450 pairs, no promotion. Controller logged the observed +15.45 Elo on main 5d32f0b0.',
      f'2. Replace M1 extrapolation by {rate:.4f} point per .01 nat for additional belief gains. One uncertain estimate.',
      '3. New controller candidate on 7500-7949: same frozen vote plus HV2 leaf. Measure full cap, then round(1930/r), recheck isolation, time and gates. Expected +25 Elo from +15.45 and HV2 +17.2 with overlap discount. No s1 extension.',
      f'4. Controller reopens the data cap despite +{change:.6f} <.008. Lock one fixed doubled-data refit, 14400-18999, j0 split 0. Require >=.010 extra h5 gain and all gates. 8700-9149 conflicts with rq3. Never play overlapping deals.',
      '5. B and regularisers remain closed pending failure of combined time or isolation.']
    create(RECORD,dict(evidence=text.decode('utf-8'),sha256=NOTE,actions=actions))
    for i,action in enumerate(actions,1):
        append(dict(event='correction',run='controller01-'+str(i),evidence=RECORD.as_posix(),source_sha256=NOTE,
                    hypothesis=action,metric='s1 score',value=v['score'],SE=v['se'],expected=None,minutes=0,
                    verdict='CONTROLLER_RECEIVED',next=action,internal_best=events[-1]['internal_best']))
    update((BASE/'STATUS.md').read_text(encoding='utf-8')+'\n\n'+now().isoformat()+' Controller note received.\n\n'+'\n\n'.join(actions))


NOTE2='1335be8d4327052d1792b2be306bb674c3518952e32a2920bd46ff9a72880597'
RECORD2=BASE/'controller-02.json'


def second():
    from extend import file
    from sentinel import explain
    import struct
    source=(BASE/'CONTROLLER.md').read_bytes()
    assert sha256(source).hexdigest()==NOTE2
    keys=[i for i in range(17800,18650) if file(i).is_file()]
    assert keys==list(range(17800,17906))
    seals={}
    for i in keys:
        data=file(i).read_bytes()
        header=struct.unpack_from('<5i',data)
        assert len(data)>20 and len(data)%2==0 and header[:4]==(1,1,0,i) and 1<=header[4]<=4
        seals[str(i)]=sha256(data).hexdigest()
    actions=['6. Preempt generation to screen the matched-cost combination on 7500-7949 now. Resume j0 at the first missing index after this independent screen.',
             '7. Replace the overlapping third panel plan with controller-checked split 1 deals 10000-10449, conditional on .010 incremental h5 gain and all original gates.']
    create(RECORD2,dict(evidence=source.decode('utf-8'),sha256=NOTE2,actions=actions,kept=seals))
    explain('j17800','Controller reprioritised s2. Stopped only the registered generator PID tree. Preserved 106 contiguous valid headers and lengths. No overwrite.',RECORD2,actions[0],'schedule')
    prev=history()[-1]
    for i,a in enumerate(actions,6):
        append(dict(event='correction',run='controller02-'+str(i),evidence=RECORD2.as_posix(),source_sha256=NOTE2,
                    hypothesis=a,metric='preserved train files',value=len(seals),SE=None,expected=None,minutes=0.,
                    verdict='CONTROLLER_RECEIVED',next=a,internal_best=prev['internal_best']))
    update("# B7 · correction 2 received\n\n"+'\n\n'.join(actions)+
           "\n\nK1 147s. K2 zero re-dumps. K3 no misses. [Internal best](runs/a01trio/card.json). "
           "Expected blocker: screening first leaves less than the 17 min needed for the fixed refit before 19:35:34 UTC. No deadline extension assumed.")


if __name__=='__main__':
    import sys
    second() if sys.argv[1:]==['second'] else record()
