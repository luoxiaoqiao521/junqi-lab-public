"""Synthetic receipts: a failed or stopped receipt must carry a three-part 复盘 line."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from agent_lint import check_artifact  # noqa: E402

BODY = ('原因 首次应对的分层解释了主效应\n做了什么 改动\n门槛 ① 通过\n产物 build/x.log\n未确认 无\n关键数 1\n待决问题 无\n')
RETRO = '复盘 疏漏：未测局长；不足：凭记忆写依据；改进：依据引原文\n'


def verify():
    cases = [
        ('结论 通过，分支 codex/x\n' + BODY, ''),
        ('结论 未通过，第 0 步停票\n' + BODY, '复盘'),
        ('结论 停止，未通过\n' + BODY + '复盘 疏漏：未测局长\n', '复盘'),
        ('结论 未通过，第 0 步停票\n' + BODY + RETRO, ''),
        ('结论 不确定，区间跨 0\n' + BODY + RETRO, ''),
        ('结论 通过\n' + BODY.replace('原因 首次应对的分层解释了主效应\n', ''), '原因'),
    ]
    for text, expected in cases:
        errors = check_artifact('receipt', text)
        if expected:
            assert any(expected in error for error in errors), (text, errors)
        else:
            assert not errors, (text, errors)
    print(f'PASS failed-receipt retrospective lint cases={len(cases)}')


if __name__ == '__main__':
    verify()
