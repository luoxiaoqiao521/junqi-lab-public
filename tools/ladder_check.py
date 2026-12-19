"""Ladder rows from 2026-12-19 on must carry 'anchor' (score vs a fixed external opponent, now DeepJunqi gen18118)
beside the gain over the previous champion (decision 2026-12-19, P1). Prints offending rows; exit 1 if any."""
import json
import sys
from pathlib import Path

rows = [json.loads(line) for line in Path(__file__).resolve().parent.parent.joinpath('ops/ladder.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
start = next((i for i, r in enumerate(rows) if r.get('anchor')), len(rows))  # the rule starts at the first anchored row (HV14)
missing = [r['candidate'] for r in rows[start:] if not r.get('anchor')]
lstart = next((i for i, r in enumerate(rows) if r.get('lineage')), len(rows))  # lineage label (D4) from its first use on
no_lineage = [r['candidate'] for r in rows[lstart:] if not r.get('lineage')]
for name in missing:
    print(f'LADDER ROW WITHOUT EXTERNAL ANCHOR: {name}')
for name in no_lineage:
    print(f'LADDER ROW WITHOUT LINEAGE: {name}')
sys.exit(1 if missing or no_lineage else 0)
