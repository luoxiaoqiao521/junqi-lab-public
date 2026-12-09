"""Check the rework cap and audit requirements in agent_lint with synthetic tickets."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from agent_lint import check_rework


def verify():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / 'audit.md').write_text('record', encoding='utf-8')
        cases = [
            ({}, 0),
            ({'design_rounds': 1}, 0),
            ({'design_rounds': 2}, 1),
            ({'design_rounds': 2, 'redesign_audit': 'missing.md'}, 1),
            ({'design_rounds': 2, 'redesign_audit': 'audit.md'}, 0),
            ({'design_rounds': 3, 'redesign_audit': 'audit.md'}, 1),
            ({'design_rounds': 3, 'redesign_audit': 'audit.md', 'user_ruling': 'decisions 2026-12-09'}, 0),
            ({'design_rounds': -1}, 1),
            ({'design_rounds': True}, 1),
            ({'promotion_allowed': True}, 1),
            ({'promotion_allowed': True, 'promotion_audit': 'audit.md'}, 0),
        ]
        for task, expected in cases:
            found = len(check_rework(task, root))
            assert found == expected, (task, found)


if __name__ == '__main__':
    verify()
    print('PASS rework lint')
