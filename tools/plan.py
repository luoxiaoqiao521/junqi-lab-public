"""Run plans: every background/detached launch needs a valid ops/plans/<id>.json (enforced by tools/guard.py).

usage: python tools/plan.py check <id>      validate (exit 1 with reasons); records 'started' on first success
       python tools/plan.py close <id> --observed <effect> [--note TEXT]   close it, append predicted vs observed
       python tools/plan.py status          open plans with elapsed vs predicted wall time (OVERRUN at > 1.5x)

Fields (all required unless noted):
  question, kind (probe | candidate | confirm | service), checkpoint (path), checkpoint_sha256,
  prior (system or paper copied, and how it runs/evaluates this), expected_effect (number, score points over 0.5 or
  'pos/s' etc. matching detectable_effect), expected_source, detectable_effect (at the planned n), n,
  pilot_rate (measured, with unit), wall_hours (predicted), stop_line, seeds [lo, hi] (not for service),
  panel_cadence and stop_rule (service only); probes also positive_control and scoring_baseline (P30); candidates
  change_rate (P32); scale_up plans end_to_end_screen (P78). A non-service plan whose expected effect is below its
  detectable effect is refused, and a started plan's design (n, seeds, effects, stop line) is frozen (P28).
"""
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from safe_file import write_json

ROOT = Path(__file__).resolve().parent.parent
PLANS = ROOT / 'ops/plans'
CAL = ROOT / 'ops/calibration.jsonl'
COMMON = ['question', 'kind', 'checkpoint', 'checkpoint_sha256', 'prior', 'expected_effect', 'expected_source',
          'pilot_rate', 'wall_hours', 'stop_line']


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load(pid):
    return json.loads((PLANS / f'{pid}.json').read_text(encoding='utf-8'))


def problems(pid):
    path = PLANS / f'{pid}.json'
    if not path.is_file():
        return [f'no plan file ops/plans/{pid}.json']
    p = json.loads(path.read_text(encoding='utf-8'))
    if p.get('status') == 'closed':
        return [f'plan {pid} is closed; write a new plan']
    need = COMMON + (['panel_cadence', 'stop_rule'] if p.get('kind') == 'service' else ['detectable_effect', 'n', 'seeds'])
    out = [f'missing field: {k}' for k in need if p.get(k) in (None, '', [])]
    if p.get('kind') not in ('probe', 'candidate', 'confirm', 'service'):
        out.append('kind must be probe | candidate | confirm | service')
    ck = ROOT / p.get('checkpoint', '') if p.get('checkpoint') and not Path(p['checkpoint']).is_absolute() else Path(p.get('checkpoint') or '.')
    if p.get('checkpoint') and not ck.is_file():
        out.append(f'checkpoint not found: {p["checkpoint"]}')
    elif p.get('checkpoint') and p.get('checkpoint_sha256') and sha(ck) != p['checkpoint_sha256']:
        out.append('checkpoint_sha256 does not match the file (wrong or changed net)')
    # P30: a probe needs a positive-control arm with a known effect, and a scoring baseline that does not favour one arm
    if p.get('kind') == 'probe':
        for k in ('positive_control', 'scoring_baseline'):
            if not p.get(k):
                out.append(f'probe needs {k} (P30: known-effect control arm; baseline not tied to either arm)')
    # P32: a decision-changing candidate reports its measured change rate before games
    if p.get('kind') == 'candidate' and p.get('changes_decisions', True) and not p.get('change_rate'):
        out.append('candidate needs change_rate measured before games (P32), or changes_decisions: false')
    # P78: offline evidence must convert in an end-to-end screen before any scale-up
    if p.get('scale_up') and not p.get('end_to_end_screen'):
        out.append('scale_up needs end_to_end_screen: the 300-pair game screen that converted the offline gain (P78)')
    # P28: once started, the design (n, seeds, effects) is frozen; more samples need a new plan on fresh seeds
    frozen = {k: p.get(k) for k in ('n', 'seeds', 'expected_effect', 'detectable_effect', 'stop_line', 'stop_rule')}
    digest = hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if p.get('started') and p.get('design_sha256') and p['design_sha256'] != digest:
        out.append('design changed after start (P28): write a new plan on fresh seeds instead of extending this one')
    out += reference_problems(p)
    if p.get('implements') and p['implements'] != 'selftest':  # a direction without a finish test gets no compute
        r = subprocess.run([sys.executable, str(ROOT / 'tools/approved.py'), 'ready', p['implements']], capture_output=True, text=True)
        if r.returncode:
            out.append(r.stdout.strip())
    if p.get('kind') != 'service' and not p.get('implements'):
        late = subprocess.run([sys.executable, str(ROOT / 'tools/approved.py'), 'overdue'], capture_output=True, text=True)
        if late.returncode:
            out.append(late.stdout.strip() + ' -> build them first, or declare implements: <id> in this plan')
    if p.get('kind') != 'service':
        try:
            if float(p.get('expected_effect', 0)) < float(p.get('detectable_effect', 1e9)):
                out.append('expected effect is below what this design can detect: enlarge n, change design, or drop it')
        except (TypeError, ValueError):
            out.append('expected_effect and detectable_effect must be numbers in the same unit')
        if p.get('seeds'):
            lo, hi = p['seeds']
            deals = json.loads((ROOT / 'ops/deals.json').read_text(encoding='utf-8'))
            for r in deals.get('used', []):
                if r['begin'] <= hi and lo <= r['end']:
                    out.append(f'seeds {lo}-{hi} overlap used range {r["name"]} {r["begin"]}-{r["end"]}')
            for other in PLANS.glob('*.json'):
                q = json.loads(other.read_text(encoding='utf-8'))
                if other.stem != pid and other.stem not in (p.get('paired_with') if isinstance(p.get('paired_with'), list) else [p.get('paired_with')]) and q.get('seeds') and q['seeds'][0] <= hi and lo <= q['seeds'][1]:
                    out.append(f'seeds {lo}-{hi} overlap plan {other.stem} {q["seeds"]}')
    return out


def reference_problems(p):
    """D1-D3: a plan names a reference config; every key the run sets differently, or leaves to a program default,
    must be listed under deviations with a reason; probes may deviate in one key besides the variable under test;
    the reference must have been reproduced here first; the launch file must carry the plan's arguments."""
    if p.get('kind') not in ('service', 'candidate', 'probe'):
        return []
    if p.get('reference') == 'none':
        return [] if p.get('reference_reason') else ['reference none needs reference_reason (nothing proven to copy)']
    if not p.get('reference'):
        return ['missing field: reference (ops/reference/<name>.json, e.g. the config stored in the warm-start checkpoint)']
    ref_path = ROOT / 'ops/reference' / f'{p["reference"]}.json'
    if not ref_path.is_file():
        return [f'reference {p["reference"]} not found in ops/reference/']
    ref = json.loads(ref_path.read_text(encoding='utf-8'))['config']
    args, dev = p.get('args') or {}, p.get('deviations') or {}
    out = []
    for key, value in ref.items():
        if key in dev:
            if not str(dev[key]).strip():
                out.append(f'deviation {key} needs a reason')
            continue
        if key not in args:
            out.append(f'{key} not set (reference {value!r}): set it or list it under deviations with a reason')
        elif args[key] != value:
            out.append(f'{key} = {args[key]!r} differs from reference {value!r} without a listed deviation')
    under_test = set(p.get('variable_under_test') or [])
    if p.get('kind') == 'probe' and len(set(dev) - under_test) > 1:
        out.append(f'probe deviates in {sorted(set(dev) - under_test)}; at most one besides the variable under test')
    if not p.get('is_reproduction'):
        cal = [json.loads(line) for line in CAL.read_text(encoding='utf-8').splitlines() if line.strip()] if CAL.is_file() else []
        if not any(r.get('reproduction') and r.get('reference') == p['reference'] for r in cal):
            out.append(f'no reproduction row for reference {p["reference"]} in ops/calibration.jsonl (D3)')
    # the run's resolved config (dumped from its checkpoint once it starts) must match what the plan declares
    resolved = ROOT / p['resolved_config'] if p.get('resolved_config') else None
    if resolved and resolved.is_file():
        actual = json.loads(resolved.read_text(encoding='utf-8'))
        for key, value in args.items():
            got = actual.get(key)
            same = got == value or (isinstance(got, (int, float)) and isinstance(value, (int, float)) and abs(got - value) < 1e-12)
            if key in actual and not same:
                out.append(f'run resolved {key} = {got!r}, plan declares {value!r}')
    return out


def check(pid):
    found = problems(pid)
    if found:
        print('\n'.join(f'PLAN {pid}: {x}' for x in found))
        return 1
    p = load(pid)
    if not p.get('started'):
        p['started'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        frozen = {k: p.get(k) for k in ('n', 'seeds', 'expected_effect', 'detectable_effect', 'stop_line', 'stop_rule')}
        p['design_sha256'] = hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        write_json(PLANS / f'{pid}.json', p)
    print(f'PLAN {pid}: ok')
    return 0


def status_lines():
    lines = []
    for f in sorted(PLANS.glob('*.json')) if PLANS.exists() else []:
        p = json.loads(f.read_text(encoding='utf-8'))
        if p.get('status') == 'closed' or not p.get('started'):
            continue
        hours = (time.time() - time.mktime(time.strptime(p['started'], '%Y-%m-%dT%H:%M:%SZ')) + time.timezone) / 3600
        if p.get('kind') == 'service':
            # time since the plan was registered, not training time (that is in the run's metrics; see datapanel)
            lines.append(f'{f.stem}: service, plan registered {hours:.1f} h ago, panel {p.get("panel_cadence")}')
            continue
        ratio = hours / max(1e-6, float(p['wall_hours']))
        flag = 'OVERRUN: stop or re-plan' if ratio > 2 else ('OVERRUN' if ratio > 1.5 else 'ok')
        lines.append(f'{f.stem}: {hours:.1f} h of {p["wall_hours"]} h predicted ({flag}); stop line: {p["stop_line"]}')
    return lines


def close(pid, observed, note):
    p = load(pid)
    p.update(status='closed', closed=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), observed_effect=observed, note=note)
    hours = None
    if p.get('started'):
        hours = round((time.time() - time.mktime(time.strptime(p['started'], '%Y-%m-%dT%H:%M:%SZ')) + time.timezone) / 3600, 2)
    write_json(PLANS / f'{pid}.json', p)
    with open(CAL, 'a', encoding='utf-8') as f:
        f.write(json.dumps(dict(plan=pid, kind=p['kind'], predicted_effect=p['expected_effect'], observed_effect=observed,
                                predicted_hours=p['wall_hours'], observed_hours=hours, note=note), ensure_ascii=False) + '\n')
    print(f'PLAN {pid}: closed; calibration row appended')


def selftest():
    """Prove the refusals: a probe without a control arm, and a design changed after start, must be rejected."""
    pid, path = 'zz-selftest', PLANS / 'zz-selftest.json'
    ref = json.loads((ROOT / 'ops/reference/dj-gen18118-train.json').read_text(encoding='utf-8'))['config']
    t = dict(question='q', kind='probe', checkpoint='tools/plan.py', checkpoint_sha256=sha(ROOT / 'tools/plan.py'),
             prior='p', expected_effect=1, expected_source='s', detectable_effect=0.5, n=10, pilot_rate='r', wall_hours=1,
             stop_line='l', seeds=[99990, 99991], implements='selftest', reference='dj-gen18118-train', args=dict(ref))
    try:
        path.write_text(json.dumps(t), encoding='utf-8')
        no_control = bool(problems(pid))
        t.update(positive_control='oracle arm', scoring_baseline='second-best')
        path.write_text(json.dumps(t), encoding='utf-8')
        ok = not problems(pid)
        frozen = {k: t.get(k) for k in ('n', 'seeds', 'expected_effect', 'detectable_effect', 'stop_line', 'stop_rule')}
        t.update(started='2026-01-01T00:00:00Z', design_sha256=hashlib.sha256(json.dumps(frozen, sort_keys=True, ensure_ascii=False).encode()).hexdigest(), n=99)
        path.write_text(json.dumps(t), encoding='utf-8')
        changed = bool(problems(pid))
        path.write_text(json.dumps(dict(t, implements='no-such-direction')), encoding='utf-8')
        no_finish = any('not in ops/approved.json' in x for x in problems(pid))
        t.update(kind='candidate')
        path.write_text(json.dumps(t), encoding='utf-8')
        no_rate = any('change_rate' in x for x in problems(pid))
        t = dict(t, kind='probe', started=None, design_sha256=None, n=10, args=dict(ref, lr=3e-4))
        path.write_text(json.dumps(t), encoding='utf-8')
        undeclared = any('without a listed deviation' in x for x in problems(pid))
        t = dict(t, args={k: v for k, v in ref.items() if k not in ('lr', 'clip')}, deviations={'lr': 'x', 'clip': 'y'})
        path.write_text(json.dumps(t), encoding='utf-8')
        two_devs = any('at most one' in x for x in problems(pid))
        t = dict(t, reference='dj-search-reference', args={}, deviations={})
        path.write_text(json.dumps(t), encoding='utf-8')
        no_repro = any('reproduction row' in x for x in problems(pid))
    finally:
        path.unlink(missing_ok=True)
    res = dict(refuses_missing_control=no_control, accepts_complete=ok, refuses_changed_design=changed,
               refuses_missing_change_rate=no_rate, refuses_undeclared_deviation=undeclared,
               refuses_direction_without_finish_test=no_finish, refuses_two_probe_deviations=two_devs, refuses_unreproduced_reference=no_repro)
    print(res)
    return 0 if all(res.values()) else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if a == ['selftest']:
        sys.exit(selftest())
    if a[:1] == ['check'] and len(a) == 2:
        sys.exit(check(a[1]))
    if a[:1] == ['status']:
        print('\n'.join(status_lines()) or 'no open plans')
        sys.exit(0)
    if a[:1] == ['close'] and len(a) >= 4 and a[2] == '--observed':
        # F2: closing a plan writes what was learned to a findings page
        if '--topic' not in a or '--finding' not in a:
            sys.exit('close needs --topic <training|search|belief|setup|eval|hardware> --finding "<one line: value or failure and why>"')
        topic, finding = a[a.index('--topic') + 1], a[a.index('--finding') + 1]
        page = ROOT / 'docs/findings' / f'{topic}.md'
        if not page.is_file() or not finding.strip():
            sys.exit(f'no findings page docs/findings/{topic}.md, or empty finding')
        text = page.read_text(encoding='utf-8')
        mark = '## Tried and failed, and why\n'
        entry = f'- {a[1]} ({time.strftime("%Y-%m-%d")}): {finding}\n'
        page.write_text(text.replace(mark, mark + entry, 1) if mark in text else text + entry, encoding='utf-8')
        note = a[a.index('--note') + 1] if '--note' in a else ''
        close(a[1], a[3], note)
        sys.exit(0)
    sys.exit(__doc__)
