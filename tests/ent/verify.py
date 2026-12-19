"""Run forward state, closure and constraint gates against a synthetic Git repo."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import close_ticket
import context_caps
import forward_state
import ticket_lint


def put(root, path, value):
    dst = root / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(value if isinstance(value, str) else json.dumps(value), encoding='utf-8')


def commit(root, message):
    context_caps.git(root, 'add', '.')
    context_caps.git(root, '-c', 'user.name=ENT Fixture', '-c', 'user.email=ent@example.invalid',
                     'commit', '-qm', message)


def seed(root):
    context_caps.git(root, 'init', '-qb', 'main')
    put(root, 'AGENTS.md', 'Fixture rules\n')
    put(root, 'docs/TICKET_OPEN.md', '# Open\n\n## 依据\n- AGENTS.md:1\n')
    put(root, 'docs/TICKET_CLOSED.md', '# Closed\n')
    put(root, 'docs/REPORTS/closed.md', 'Fixture receipt\n')
    put(root, 'docs/REPORTS/closed.status.json', {})
    put(root, 'ops/tasks/open.json', dict(id='open', baseline='main', brief='docs/TICKET_OPEN.md',
                                        allowed=['sim/fixture.h']))
    put(root, 'ops/tasks/closed.json', dict(id='closed', brief='docs/TICKET_CLOSED.md',
                                          allowed=['docs/TICKET_OPEN.md']))
    put(root, 'tools/fixture.py', "TICKET = 'closed'\nload_task(ROOT, TICKET)\n"
        "STEM = Path('docs') / 'REPORTS' / TICKET\nreport = ROOT / f'{STEM}.status.json'\n")
    put(root, 'ops/forward.json', dict(milestone='fixture', next=['next'], authorizations=['local']))
    put(root, forward_state.PRACTICES, PRACTICE_OK)
    put(root, 'ops/constraints.json', dict(constraints=[dict(id='C01', paths=['sim/'], rule='Fixture',
        why='Fixture reason', reopen='Fixture condition', anchor='AGENTS.md:1')]))
    commit(root, 'fixture inputs')
    commit_marker(root)


PRACTICE_OK = ('# fixture\n- P01 [现行] rule | 因：why | 源：AGENTS.md:1\n'
               '- P02 [试行] rule | 因：why | 源：AGENTS.md | 复审：after 3 uses\n'
               '- D01 [关闭] lever | 因：measured | 源：AGENTS.md | 重开：new evidence\n')


def verify_practices(root):
    assert forward_state.practices(root) == {'现行': 1, '试行': 1, '关闭': 1}
    assert '现行 1 · 试行 1 · 淘汰 0' in (root / forward_state.CONTINUE).read_text(encoding='utf-8')
    bad = {'- P03 [试行] rule | 因：why | 源：AGENTS.md\n': '复审：',
           '- P03 [淘汰] rule | 因：why | 源：AGENTS.md\n': '换：',
           '- P03 [现行] rule | 源：AGENTS.md\n': '因：',
           '- P01 [现行] rule | 因：why | 源：AGENTS.md\n': 'duplicate',
           '- D02 [现行] lever | 因：x | 源：AGENTS.md\n': 'bad status',
           '- P03 [现行] rule | 因：why | 源：docs/missing.md:4\n': 'not found',
           '- P03 [现行] r | 因：w | 源：AGENTS.md\n' * 151: 'exceeds'}
    for extra, message in bad.items():
        put(root, forward_state.PRACTICES, PRACTICE_OK + extra)
        try:
            forward_state.practices(root)
        except ValueError as exc:
            assert message in str(exc), (message, str(exc))
        else:
            raise AssertionError(f'invalid register passed: {message}')


def commit_marker(root):
    context_caps.git(root, '-c', 'user.name=ENT Fixture', '-c', 'user.email=ent@example.invalid',
                     'commit', '-qm', 'Accept closed complexity', '--allow-empty')


def forward_cli(root, option):
    with patch.object(forward_state, 'ROOT', root), patch.object(sys, 'argv', ['forward_state.py', option]):
        forward_state.main()


def verify_forward(root):
    with redirect_stderr(io.StringIO()):
        try:
            forward_cli(root, '--check')
        except SystemExit as exc:
            assert exc.code == 1
        else:
            raise AssertionError('missing generated files passed --check')
    forward_cli(root, '--write')
    forward_cli(root, '--check')
    assert '<!-- junqi-next: open -->' in (root / forward_state.CONTINUE).read_text(encoding='utf-8')
    assert context_caps.read_json(root / forward_state.PROGRESS)['current'] == 'open'
    commit(root, 'generated forward state')
    forward_cli(root, '--check')


def verify_archive(root):
    task, receipt = 'ops/tasks/closed.json', 'docs/REPORTS/closed.status.json'
    refs = context_caps.references(root)
    closed = context_caps.closed_tickets(root)
    assert {task, receipt.casefold()} <= refs.keys()
    assert close_ticket.archive(root, 'closed', closed, refs)
    assert (root / task).is_file() and (root / receipt).is_file()
    assert (root / 'docs/TICKET_CLOSED.md').is_file()
    assert (root / 'docs/TICKET_OPEN.md').is_file()
    assert (root / 'archive/reports/closed.md').is_file()
    assert not close_ticket.archive(root, 'closed', closed, refs)
    assert not context_caps.cap_errors(root)
    (root / 'tools/fixture.py').unlink()
    assert context_caps.cap_errors(root) == [f'archive closed ticket {task}']
    assert close_ticket.archive(root, 'closed', closed, context_caps.references(root))
    assert not (root / task).exists() and not (root / receipt).exists()
    rows = [json.loads(line) for line in (root / close_ticket.LEDGER).read_text().splitlines()]
    assert len(rows) == 2 and len(rows[0]['commit']) == 40
    protected = {task, receipt, 'docs/TICKET_CLOSED.md'}
    assert set(rows[0]['exemptions']) == protected and set(rows[1]['moves']) == protected
    context_caps.git(root, 'branch', 'codex/open')
    assert close_ticket.archive(root, 'open', closed, context_caps.references(root), retire=True)
    assert context_caps.git(root, 'rev-parse', 'codex/open')


def verify_constraints(root):
    assert ticket_lint.lint(root, 'open') == ['missing constraint reference: C01']
    brief = root / 'docs/TICKET_OPEN.md'
    put(root, 'docs/TICKET_OPEN.md', brief.read_text(encoding='utf-8') + '\nConstraint C01 applies.\n')
    assert not ticket_lint.lint(root, 'open')
    put(root, 'docs/TICKET_OPEN.md', '\n'.join(['brief'] * 86))
    put(root, 'AGENTS.md', 'rule\n' * 31)
    put(root, forward_state.CONTINUE, 'next\n' * 61)
    assert set(context_caps.cap_errors(root)) == {'AGENTS.md exceeds 30 lines',
        'ops/CONTINUE.md exceeds 60 lines', 'docs/TICKET_OPEN.md exceeds 85 lines'}
    policy = root / 'ops/constraints.json'
    payload = context_caps.read_json(policy)
    payload['constraints'][0]['anchor'] = 'archive/missing.md:1'
    put(root, 'ops/constraints.json', payload)
    try:
        context_caps.cap_errors(root)
    except ValueError as exc:
        assert 'invalid constraint anchor' in str(exc)
    else:
        raise AssertionError('missing anchor passed')


def main():
    gates = {}
    for name, test in [('forward', verify_forward), ('archive', verify_archive),
                       ('constraints', verify_constraints), ('practices', verify_practices)]:
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            root = Path(directory).resolve()
            seed(root)
            if name != 'forward':
                forward_cli(root, '--write')
            test(root)
        gates[name] = True
    print(json.dumps(dict(gates=gates)))


if __name__ == '__main__':
    main()
