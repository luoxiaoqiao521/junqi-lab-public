"""Run FAST timing and historical-failure checks under the shared CPU lock."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / 'build/fast-check-evidence'
TASK = ROOT / 'ops/tasks/fast-check.json'
BASELINE_SECONDS = 328.936665


@contextmanager
def change(path, edit, allow=False):
    path = ROOT / path
    data = path.read_bytes() if path.exists() else None
    task = TASK.read_bytes()
    if allow:
        scope = json.loads(task)
        scope['allowed'].append(path.relative_to(ROOT).as_posix())
        TASK.write_text(json.dumps(scope), encoding='utf8')
    try:
        path.write_bytes(edit(data))
        yield
    finally:
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)
        if allow:
            TASK.write_bytes(task)


def replace(old, new):
    def edit(data):
        if data.count(old) != 1:
            raise ValueError('Expected exactly one historical mutation site')
        return data.replace(old, new)
    return edit


def run(name, fast=True, ticket=True, failure=None, affected=None):
    command = ['pwsh', '-NoProfile', '-File', 'tools/check.ps1']
    if fast:
        command.append('-Fast')
    if ticket:
        command += ['-Ticket', 'fast-check']
    env = {key: value for key, value in os.environ.items() if key.upper() != 'JUNQI_TICKET'}
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    (EVIDENCE / (name + '.log')).write_bytes(result.stdout)
    text = result.stdout.decode('utf8', errors='replace')
    if failure:
        assert result.returncode != 0 and failure in text, (name, result.returncode, failure)
        print(f'FAILURE CAUGHT {name}', flush=True)
        return
    assert result.returncode == 0, (name, result.returncode)
    if affected is not None:
        stages = re.search(r'^FAST affected stages: (.*)$', text, re.M)
        assert stages is not None and set(stages[1].strip().split(', ')) == set(affected), name
    seconds = float(re.search(r'^CHECK PASS elapsed_seconds=([\d.]+)', text, re.M)[1])
    speed = BASELINE_SECONDS / seconds
    print(f'TIMING {name} seconds={seconds:.3f} speed={speed:.3f}x', flush=True)
    return speed


def benchmark():
    def comment(raw):
        content = raw.rstrip(b'\r\n')
        return content + b' // FAST benchmark' + raw[len(content):]

    run('prime-warm')
    gates = [run('warm-full', fast=False) >= 3]
    cases = (
        ('web', 'web/app.js', {'web'}, 20),
        ('tests', 'tests/c2_evidence_tests.cpp', {'c2_evidence_tests'}, 20),
        ('shared-header', 'sim/decision.h', {'core_smoke', 'mvp_core', 'c2_evidence_tests',
         'c5b_review_fixtures', 'p0_3_conversion', 'p0_3b_certified_win', 'policy', 'hypothesis', 'integration',
         'web'}, 5),
    )
    for name, path, stages, minimum in cases:
        with change(path, comment, allow=True):
            gates.append(run(name, affected=stages) >= minimum)
        run('restore-' + name)
    assert all(gates), 'A preregistered speed threshold failed'


def historical():
    # Cleanup C0 first check had no ticket.
    run('history-c0-ticket', ticket=False, failure='AGENT LINT ERROR: ValueError')
    # B1-1 final scope check found new untracked material. Use a synthetic filename.
    with change('fast_scope_probe.txt', lambda raw: b'scope probe\n'):
        run('history-b1-scope', failure='Out of task scope: fast_scope_probe.txt')
    # E0 inherited an extra tool outside the admitted complexity budget.
    with change('tools/fast_complexity_probe.py', lambda raw: b'# complexity probe\n'):
        run('history-e0-complexity', failure='COMPLEXITY ERROR')
    # 82b4268 made this replay header standalone.
    header = 'tests/k1_posterior_replay.h'
    sys.path.insert(0, str(ROOT / 'tools'))
    from agent_lint import cpp_spans

    with change(header, replace(b'#include "../core/state.h"', b'')):
        try:
            cpp_spans(ROOT / header)
        except ValueError as error:
            assert str(error) == 'clang-tidy could not parse changed C++ source', error
        else:
            raise AssertionError('Historical K1 header compiled without the direct include')
        run('history-k1-include', failure='AGENT LINT ERROR: ValueError')
    # The public policy/value prototype emitted invalid output after a finite-input overflow.
    guard = b'if (!std::isfinite(context[i])) throw std::runtime_error("non-finite public policy projection");'
    with change('strategy/public_policy_value.h', replace(guard, b'')):
        run('history-policy-overflow', failure='must fail without emitting partial JSON')
        run('history-policy-overflow-repeat', failure='must fail without emitting partial JSON')
    # The historical C1 negative control changed one policy's game count by one.
    with change('tests/decision_tie_audit.cpp', replace(b'<< t.games',
                b'<< (t.games + (policy == "heuristic-2-all"))')):
        run('history-c1-count', failure='decision audit mismatch')


if __name__ == '__main__':
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    {'benchmark': benchmark, 'historical': historical}[sys.argv[1]]()
