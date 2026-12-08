"""Complexity ratchet: metrics may only fall, except by a ticket's declared allowance.

check:  python tools/complexity.py [--ticket ID]   (run by tools/check.ps1)
merge:  python tools/complexity.py --accept ID      (controller; lowers, or raises by the ticket's allowance)
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'ops/complexity.json'
PRODUCT = ('core', 'observe', 'belief', 'strategy', 'sim')
TICKET_PRODUCT_BUDGET = 800  # net new product lines per ticket, tests excluded (the rule lives here, not in prose)
SHORTCUT = re.compile(r'(?:#|//)\s*shortcut:(.*)')


def lines(folder, suffixes):
    files = [f for f in (ROOT / folder).rglob('*') if f.is_file() and f.suffix in suffixes]
    return files, sum(len(f.read_text(encoding='utf-8-sig', errors='ignore').splitlines()) for f in files)


def metrics():
    product = sum(lines(d, {'.h', '.cpp'})[1] for d in PRODUCT)
    tool_files, tool_lines = lines('tools', {'.py', '.ps1'})
    decision = (ROOT / 'sim/decision.h').read_text(encoding='utf-8')
    struct = decision[decision.index('struct SimulationPolicy'):decision.index('};', decision.index('struct SimulationPolicy'))]
    untriggered = 0
    for d in PRODUCT + ('tools', 'tests'):
        for f in (ROOT / d).rglob('*'):
            if f.is_file() and f.suffix in {'.h', '.cpp', '.py', '.ps1'}:
                for m in SHORTCUT.finditer(f.read_text(encoding='utf-8-sig', errors='ignore')):
                    untriggered += ',' not in m.group(1)  # convention: "shortcut: <limit>, <when to upgrade>"
    return {
        'product_lines': product,
        'tools_files': len(tool_files),
        'tools_lines': tool_lines,
        'policy_names': len(re.findall(r'policy\s*==\s*"', decision)),
        'policy_flags': len(re.findall(r'^\s*bool\s+\w+\s*=', struct, re.M)),
        'shortcut_without_trigger': untriggered,
    }


def ticket(ticket_id):
    return json.loads((ROOT / f'ops/tasks/{ticket_id}.json').read_text(encoding='utf-8'))


def net_product_lines(base):
    out = subprocess.run(['git', 'diff', '--numstat', base, '--', *PRODUCT], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    return sum(int(a) - int(d) for a, d, _ in (row.split('\t', 2) for row in out.splitlines()) if a != '-')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ticket')
    parser.add_argument('--accept')
    args = parser.parse_args()
    now, base = metrics(), json.loads(BASELINE.read_text(encoding='utf-8'))
    task = ticket(args.ticket or args.accept) if (args.ticket or args.accept) else {}
    allowance = task.get('complexity_allowance', {})
    over = {k: (v, base['metrics'][k] + allowance.get(k, 0)) for k, v in now.items()
            if v > base['metrics'][k] + allowance.get(k, 0)}
    if args.accept:
        if over:
            raise SystemExit(f'cannot accept {args.accept}: over allowance {over}')
        base['metrics'] = now
        base['history'].append({'ticket': args.accept, 'metrics': now})
        BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
        print(f'ACCEPTED complexity baseline for {args.accept}: {now}')
        return
    errors = [f'{k}={v} exceeds ratchet {limit}' for k, (v, limit) in over.items()]
    if args.ticket:
        net = net_product_lines(task['baseline'])
        if net > TICKET_PRODUCT_BUDGET:
            errors.append(f'net product lines +{net} exceed ticket budget {TICKET_PRODUCT_BUDGET}')
    if errors:
        raise SystemExit('COMPLEXITY ERROR: ' + '; '.join(errors) +
                         ' (declare "complexity_allowance" in the ticket with a reason, or cut code)')
    print('PASS complexity ratchet ' + ' '.join(f'{k}={v}/{base["metrics"][k]}' for k, v in now.items()))


if __name__ == '__main__':
    sys.exit(main())
