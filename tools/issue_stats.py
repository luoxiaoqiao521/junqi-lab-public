"""Summarise the append-only issue ledger ops/issues.jsonl (one row per failure, stop or slip).

usage: python tools/issue_stats.py [--check]
Fields: id, date, ticket, stage, category, cause, owner, resolution, mechanised, status.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'ops/issues.jsonl'
FIELDS = ('id', 'date', 'ticket', 'stage', 'category', 'cause', 'owner', 'resolution', 'mechanised', 'status')
CATEGORIES = {'premise', 'scope', 'unmeasured', 'feasibility', 'power', 'design', 'product', 'environment',
              'procedure', 'verification'}
STATUS = {'resolved', 'mitigated', 'open'}


def rows():
    out = []
    for number, line in enumerate(LEDGER.read_text(encoding='utf-8').splitlines(), 1):
        row = json.loads(line)
        if tuple(row) != FIELDS or row['category'] not in CATEGORIES or row['status'] not in STATUS:
            raise ValueError(f'ops/issues.jsonl:{number}: bad fields, category or status')
        out.append(row)
    if len({r['id'] for r in out}) != len(out):
        raise ValueError('duplicate issue id')
    return out


def table(title, counter, total):
    print(f'\n{title}')
    for key, count in counter.most_common():
        print(f'  {key:<14} {count:>3}  {100 * count / total:5.1f}%')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='validate only')
    args = parser.parse_args()
    data = rows()
    if args.check:
        print(f'PASS issue ledger rows={len(data)}')
        return
    total = len(data)
    print(f'issues={total}')
    table('by category', Counter(r['category'] for r in data), total)
    table('by owner', Counter(r['owner'] for r in data), total)
    table('by status', Counter(r['status'] for r in data), total)
    mechanised = [r for r in data if r['mechanised']]
    print(f'\nmechanised checks: {len(mechanised)} rows -> {sorted({r["mechanised"] for r in mechanised})}')
    repeat = Counter(r['category'] for r in data if r['owner'] == 'controller')
    print('controller-owned by category: ' + ', '.join(f'{k} {v}' for k, v in repeat.most_common()))


if __name__ == '__main__':
    main()
