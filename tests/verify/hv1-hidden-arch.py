"""Verify HV1 after the behaviour-preserving refactor that followed fc7c9cd.

The registered match ran on the sources sealed in fc7c9cd (series hv1e). Its evidence is
pinned by the committed evidence.json digest; `validate.py verify hv1e` on a checkout of
fc7c9cd re-derives it from the sealed ledgers. The refactored sources were rebuilt and
rerun as series REPLICA: every independent check and the two registered replay pairs per
mode must match the sealed ledgers on every field except wall-clock timings.
Run from the repository root. The last line is a JSON summary."""
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'data/derived/hv1'
SEALED, REPLICA = 'hv1e', sys.argv[1] if len(sys.argv) > 1 else 'rf1b'
EVIDENCE = '39d7b914152b5275ac4c9046b3cb500213c4be4a95782d9b8d98865400b04be6'
TIMING = {'a_ms', 'b_ms', 'amortized_ms', 'peak_ms', 'prefix_ms', 'us', 'over500'}
LEDGERS = ['priors', 'verify', 'ctrl0', 'ctrl1'] + [f'{m}_{k}' for m in '01' for k in (
    'check', 'late', 'time', 'serial', 'decision', 'aa', 'redo')]


def body(label):
    rows = [json.loads(x) for x in (WORK / f'{label}.jsonl').read_text(encoding='utf-8').splitlines()]
    return [r for r in rows[1:] if 'complete' not in r]


def drift(x, y):
    """Paths of differing values, ignoring wall-clock fields."""
    if isinstance(x, dict) and isinstance(y, dict):
        return {f'{k}{p}' for k in set(x) | set(y) if k not in TIMING for p in drift(x.get(k), y.get(k))}
    if isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
        return set().union(*(drift(u, v) for u, v in zip(x, y)))
    return set() if x == y else {''}


def same(label):
    try:
        x, y = body(f'{SEALED}_{label}'), body(f'{REPLICA}_{label}')
    except FileNotFoundError:
        return False
    return bool(x) and len(x) == len(y) and not set().union(*(drift(u, v) for u, v in zip(x, y)))


stats = subprocess.run([sys.executable, '-B', 'tests/hv1/test_stats.py'], cwd=ROOT).returncode
digest = sha256((ROOT / 'tests/hv1/evidence.json').read_bytes()).hexdigest()
mismatched = [label for label in LEDGERS if not same(label)]
gates = {'test_stats': stats == 0, 'evidence_digest': digest == EVIDENCE,
         'replica_identical': not mismatched}
print(json.dumps({'ticket': 'hv1-hidden-arch', 'sealed': SEALED, 'replica': REPLICA,
                  'ledgers': len(LEDGERS), 'mismatched': mismatched, 'gates': gates}))
sys.exit(0 if all(gates.values()) else 1)
