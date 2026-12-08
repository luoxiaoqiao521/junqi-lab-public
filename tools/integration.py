from pathlib import Path
import json, subprocess, tempfile, time, hashlib
from decimal import Decimal
import sys

root=Path(__file__).resolve().parents[1]
exe=root/'build/junqi.exe'
AUDIT_POLICIES = ('random', 'heuristic-all', 'heuristic-2-all', 'flag-route')
AUDIT_BASELINE = root / 'docs/review_inputs/c1-audit-baseline.jsonl'


def decision_audit(policy):
    return subprocess.check_output([
        root / 'build/decision_tie_audit.exe', root / 'config/ruleset-selfplay.json',
        policy, '60',
    ])


def field_differences(expected, actual):
    try:
        before = json.loads(expected, parse_float=Decimal)
        after = json.loads(actual, parse_float=Decimal)
    except (ValueError, UnicodeError) as error:
        return f'JSON parse error: {error}'
    if not isinstance(before, dict) or not isinstance(after, dict):
        return 'expected one JSON object'
    fields = []
    for name in sorted(before.keys() | after.keys()):
        if name not in before:
            fields.append(f'{name}: unexpected {after[name]}')
        elif name not in after:
            fields.append(f'{name}: missing (expected {before[name]})')
        elif type(before[name]) is not type(after[name]) or before[name] != after[name]:
            fields.append(f'{name}: expected {before[name]}, got {after[name]}')
    return '; '.join(fields) or 'JSON values match; serialized bytes differ'


def compare_audits(baseline, outputs):
    expected = baseline.splitlines(keepends=True)
    actual = b''.join(outputs[policy] for policy in AUDIT_POLICIES)
    if len(expected) != len(AUDIT_POLICIES):
        raise AssertionError(f'decision audit baseline: expected 4 rows, got {len(expected)}')
    differences = []
    for policy, row in zip(AUDIT_POLICIES, expected):
        measured = outputs[policy]
        if row != measured:
            differences.append(f'{policy}: {field_differences(row, measured)}')
    if differences or actual != baseline:
        raise AssertionError('decision audit mismatch:\n' + '\n'.join(differences))
    return hashlib.sha256(actual).hexdigest()


def check_decision_audits():
    start = time.perf_counter()
    outputs = {policy: decision_audit(policy) for policy in AUDIT_POLICIES}
    digest = compare_audits(AUDIT_BASELINE.read_bytes(), outputs)
    print(f'PASS C1 decision audits byte-identical policies=4 games=240 sha256={digest} '
          f'seconds={time.perf_counter() - start:.3f}')


def run(args,ok=True):
 p=subprocess.run([str(exe),*map(str,args)],capture_output=True,text=True)
 if (p.returncode==0)!=ok: raise AssertionError(p.stdout+p.stderr)
 return p.stdout
def review_taxonomy_check(folder,source):
 prior=folder/'synthetic-prior.json';review=folder/'taxonomy-review.jsonl';invalid=folder/'taxonomy-invalid.jsonl'
 prior.write_text(json.dumps(dict(counts=[[0]*12 for _ in range(25)],alpha=8,shrinkage=32)),encoding='utf8')
 original=source.read_bytes()
 assert b'"review_taxonomy"' not in original
 run(['review',source,review,prior])
 rows=[json.loads(line) for line in review.read_bytes().splitlines()]
 assert rows[0]['review_taxonomy_prior_hash'] and 'review_taxonomy' not in rows[1]
 for index,frame in enumerate(rows[2:]):
  item=frame['review_taxonomy']
  assert item['based_on_seq']==index and item['actor']==frame['event'][0]
  assert len(item['m_known'])==len(item['m_used'])==129
 assert original==source.read_bytes()
 run(['replay',review,prior]);run(['replay',review],False)
 item=rows[2]['review_taxonomy'];item['planning_error']=not item['planning_error']
 invalid.write_text(''.join(json.dumps(row)+'\n' for row in rows),encoding='utf8')
 run(['replay',invalid,prior],False)
 print('PASS isolated review taxonomy export, matching prior and tamper rejection')


def check_replay(d, params):
    a=d/'a.jsonl';b=d/'b.jsonl'
    run(['simulate',42,a,*params]);run(['simulate',42,b,*params])
    assert a.read_bytes()==b.read_bytes()
    print(run(['replay',a]).strip())
    rows=[json.loads(l) for l in a.read_text(encoding='utf-8').splitlines()]
    original=a.read_text(encoding='utf-8')
    bad=d/'bad.jsonl'
    variants=[]
    variants.append(original[:-2]);variants.append('\n'.join(original.splitlines()[:-1])+'\n')
    for mutate in [lambda x:x[2].update(seq=999),lambda x:x[2]['event'].__setitem__(1,255),lambda x:x[0].update(rules_hash='0'),lambda x:x[0].update(topology='wrong'),lambda x:x[2]['views'][1].__setitem__(0,11),lambda x:x[2].update(hash='wrong'),lambda x:x[0].update(observation_hash='0')]:
     changed=json.loads(json.dumps(rows));mutate(changed);variants.append('\n'.join(json.dumps(x,ensure_ascii=False) for x in changed)+'\n')
    for text in variants:
     bad.write_text(text,encoding='utf-8');run(['replay',bad],False)
    run(['simulate',42,a,*params],False)
    run(['replay',a,'extra'],False)
    huge=d/'huge.jsonl'
    with huge.open('wb') as f: f.seek(64000000);f.write(b'x')
    run(['replay',huge],False)
    return a


def check_policy_replay(d, params):
    bad=d/'bad.jsonl'
    h=d/'heuristic.jsonl';h2=d/'heuristic2.jsonl'
    run(['simulate',42,h,*params,'heuristic-ns'])
    run(['simulate',42,h2,*params,'heuristic-ns'])
    assert h.read_bytes()==h2.read_bytes()
    run(['replay',h])
    altered=[json.loads(x) for x in h.read_text().splitlines()]
    assert altered[1]['views'][0].count(-1) > 0
    altered[2]['decision']['total']+=1
    bad.write_text('\n'.join(json.dumps(x) for x in altered)+'\n')
    run(['replay',bad],False)
    print('PASS heuristic deterministic/legal replay and tampered explanation rejection')
    for version in (2,3):
     for entry,seats in (('simulate-full','all'),('simulate','ns')):
      name=f'heuristic-{version}'
      policy=f'{name}-{seats}'
      path=d/f'{policy}.jsonl'
      run([entry,42,path,*params,policy])
      records=[json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
      assert records[0]['policy']==policy and any(row['decision']['policy']==name for row in records[2:])
      run(['replay',path])
      records[0]['policy']=f'heuristic-{seats}'
      bad.write_text(''.join(json.dumps(row)+'\n' for row in records),encoding='utf8')
      run(['replay',bad],False)
    print('PASS versioned heuristics in full and dark simulation and replay, including wrong-version rejection')
    rules=json.loads((root/'config/ruleset-selfplay.json').read_bytes())
    obs=json.loads(params[1].read_bytes())
    rules['experimental']['marshal_death.reveal_flag']=True
    obs['marshal_reveals_flag']=True
    profile=d/'practice.json'; view=d/'practice-view.json'
    profile.write_text(json.dumps(rules),encoding='utf-8');view.write_text(json.dumps(obs),encoding='utf-8')
    p=d/'flag-route.jsonl';q=d/'flag-route-repeat.jsonl';review=d/'flag-route-review.jsonl'
    run(['simulate',44,p,profile,view,'flag-route']);run(['simulate',44,q,profile,view,'flag-route'])
    assert p.read_bytes()==q.read_bytes()
    run(['review',p,review]);run(['replay',review]);run(['replay',p])
    review_taxonomy_check(d,p)
    practice=[json.loads(x) for x in p.read_text(encoding='utf-8').splitlines()]
    assert all(x['decision']['policy']=='flag-route-1' for x in practice[2:])
    assert any(x['event'][5] for x in practice[2:]), 'Practice game must cover public flag reveal'
    practice[2]['decision']['objective']+=1;practice[2]['decision']['total']+=1
    bad.write_text('\n'.join(json.dumps(x) for x in practice)+'\n',encoding='utf-8');run(['replay',bad],False)
    print('PASS flag route with marshal reveal, deterministic replay, review export and tampered score rejection')
    print('PASS deterministic JSONL, overwrite rejection, 9 corruption/incomplete/version cases')


def check_integration():
    start=time.perf_counter()
    params=[root/'config/ruleset.json',root/'config/observation.json']
    with tempfile.TemporaryDirectory(prefix='junqi-test-') as folder:
        d=Path(folder)
        a=check_replay(d, params)
        check_policy_replay(d, params)
        actual=hashlib.sha256(a.read_bytes()).hexdigest()
        expected=(root/'tests/golden_seed42.sha256').read_text().strip()
        assert actual==expected, 'Golden log changed; investigate before updating baseline'
        print('golden_seed42_sha256='+actual)
    check_decision_audits()
    print('integration_seconds=%.3f'%(time.perf_counter()-start))


if __name__ == '__main__':
    if sys.argv[1:] == ['--audit-only']:
        check_decision_audits()
    elif len(sys.argv) == 1:
        check_integration()
    else:
        sys.exit('usage: integration.py [--audit-only]')
