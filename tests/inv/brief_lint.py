"""Synthetic cases for brief format 2 in tools/ticket_lint.py (quoted premises, 待测, 设计选择)."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import ticket_lint as lint  # noqa: E402

TICKET = 'brief-fixture'
SECTIONS = '\n## 待测\n- 局长：第 0 步测量\n## 设计选择\n- 每族一局\n'


def git(root, *args):
    subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)


def repository(root):
    (root / 'core').mkdir()
    (root / 'sim').mkdir()
    (root / 'core/types.h').write_text('inline int team_of(int seat) { return seat & 1; }\n', encoding='utf-8')
    (root / 'sim/a.h').write_text('int alpha = 1;\nint beta = 2;\n', encoding='utf-8')
    (root / 'build/x').mkdir(parents=True)
    for name in ('callers.txt', 'path.txt'):
        (root / 'build/x' / name).write_text('printed\n', encoding='utf-8')
    git(root, 'init', '-q')
    git(root, 'add', '-A')
    git(root, '-c', 'user.name=fixture', '-c', 'user.email=fixture@localhost', 'commit', '-qm', 'base')
    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, check=True, capture_output=True,
                          text=True).stdout.strip()


def run(root, base, evidence, rest, brief_format=2):
    task = dict(id=TICKET, baseline=base, brief='docs/brief.md', behavior=False)
    if brief_format:
        task['brief_format'] = brief_format
    (root / 'ops/tasks').mkdir(parents=True, exist_ok=True)
    (root / 'docs').mkdir(exist_ok=True)
    (root / f'ops/tasks/{TICKET}.json').write_text(json.dumps(task), encoding='utf-8')
    (root / 'docs/brief.md').write_text(f'# Fixture\n\n## 依据\n{evidence}\n{rest}', encoding='utf-8')
    return lint.lint(root, TICKET)


def preflight_cases(root, old):
    evidence = '- 原生打印 build/x/path.txt'
    unknown = 'data/derived/layout-lib/unknown.txt'
    seq = 'SEQUENTIAL: elo0=0 elo1=+20 alpha=0.05 beta=0.05 unit=deal cap=100'
    scale = 'SCALE: deals=400 games_per_deal=2 games=800'
    skip = 'SKIP_FORMAL: min_pilot=100 margin=2.5'
    strength = ('## 诊断\n- 机制：出击，见 build/x/path.txt\n## 小规模试验\n- δ 单位为百分点，明确后预测并停票\n'
                + skip + '\n## 验收\n- 棋力门 55%')
    (root / 'ops/worktree-assets.json').write_bytes((ROOT / 'ops/worktree-assets.json').read_bytes())
    git(root, 'add', 'ops/worktree-assets.json')
    git(root, '-c', 'user.name=fixture', '-c', 'user.email=fixture@localhost', 'commit', '-qm', 'PF1')
    base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    assert not run(root, old, evidence, SECTIONS + unknown)
    assert run(root, old, evidence, SECTIONS + scale + '\n' + unknown, None)
    cases = [
        (seq + ' deadline=50', 'deadline', 'n_min=53'),
        (seq.replace('cap=100', 'cap=52'), 'cap', 'n_min=53'),
        (seq + ' deadline=0', 'deadline', 'n_min=53'),
        (seq + ' deadline=53\n' + scale + '\n' + strength, '', 'n_min=53'),
        (seq.replace('unit=deal', 'unit=game'), '', 'n_min=53'),
        (seq.replace('unit=deal', 'unit=ply'), 'SEQUENTIAL', ''),
        (seq.replace('0.05', 'nan'), 'SEQUENTIAL', ''),
        (seq.replace('+20', '-20'), 'SEQUENTIAL', ''),
        (scale.replace('deal=2', 'deal=4'), 'SCALE', ''),
        (scale + '\ndeals=400，实际 799 局', 'SCALE', ''),
        (scale + '\n800 games for deals=400', '', ''),
        (scale + '\ndeals=400 (801 games)', 'SCALE', ''),
        (scale + '\n共deals=401，实际 800 局', 'SCALE', ''),
        (scale + '\n预计 801 局', 'SCALE', ''),
        (scale.replace('400', '0'), 'SCALE', ''),
        (unknown, 'asset', ''),
        ('data/derived/未登记.bin', 'asset', ''),
        ('build/private/unknown.bin', 'asset', ''),
        (unknown + ' CONTROLLER_PROVISIONED', '', ''),
        ('CONTROLLER_PROVISIONED\n' + unknown, 'asset', ''),
        ('data/derived/layout-lib/layouts.txt', '', ''),
        (skip, '验收', ''),
        (strength.replace(' margin=2.5', ''), 'SKIP_FORMAL', ''),
        (strength.replace('2.5', '0'), 'SKIP_FORMAL', ''),
        (strength.replace('100', '1.5'), 'SKIP_FORMAL', ''),
        (strength.replace('2.5', 'inf'), 'SKIP_FORMAL', ''),
        (strength.replace('2.5', '2 margin=3'), 'SKIP_FORMAL', ''),
    ]
    for line, expected, output in cases:
        with redirect_stdout(StringIO()) as stream:
            errors = run(root, base, evidence, SECTIONS + line)
        assert (any(expected in e for e in errors) if expected else not errors), (line, errors)
        assert output in stream.getvalue(), (line, stream.getvalue())
    print(f'PASS preflight cases={len(cases) + 2} I039 n_min=53')
    return len(cases) + 2


def verify():
    with TemporaryDirectory(prefix='junqi-brief-') as temporary:
        root = Path(temporary)
        base = repository(root)
        cases = [
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS, 2, ''),
            ('- 初值：`sim/a.h:1`', SECTIONS, 2, 'without a verbatim quote'),
            ('- 初值「int alpha = 9;」：`sim/a.h:1`', SECTIONS, 2, 'quote not found'),
            ('- 两值相同「int alpha」：`sim/a.h:1`', SECTIONS, 2, 'equivalence claim'),
            ('- 两值相同「int alpha」「int beta」：`sim/a.h:1`、`sim/a.h:2`', SECTIONS, 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', '\n## 设计选择\n- 每族一局\n', 2, 'section: 待测'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '- 对家的后续\n', 2, 'seat roles'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`\n- 对家同队「return seat & 1;」：`core/types.h:1`',
             SECTIONS + '- 对家的后续\n', 2, ''),
            ('- 初值：`sim/a.h:1`', '', None, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '- 默认入口切到新档\n', 2, 'caller search'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`\n- 原生打印 调用方搜索 `build/x/callers.txt`',
             SECTIONS + '- 默认入口切到新档\n', 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '- 缺省行为逐字节不变\n', 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`\n- 原生打印 回执 `docs/REPORTS/gone.md`', SECTIONS, 2, 'artifact not found'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '## 验收\n- 主门：区间下界大于 0\n', 2, '小规模试验'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`',
             SECTIONS + '## 诊断\n- 机制：侵入者刚到即威胁；例 `build/x/path.txt`\n## 小规模试验\n- 单位：每局队分百分点；δ=4，区间不跨 0 即明确；预测正式区间宽度后停票\n## 验收\n- 主门：区间下界大于 0\n', 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`',
             SECTIONS + '## 小规模试验\n- 单位：每局队分百分点；δ=4，区间不跨 0 即明确；预测正式区间宽度后停票\n## 验收\n- 主门：区间下界大于 0\n', 2, '诊断'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`',
             SECTIONS + '## 小规模试验\n- δ=25%，区间不跨 0 即明确；预测后停票\n', 2, '单位'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`',
             SECTIONS + '## 小规模试验\n- 单位：百分点；δ=4，区间不跨 0 即明确\n', 2, '停票'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '- 沿用现成的配对工具\n', 2, 'entry settings'),
            ('- 预算参数「int beta = 2;」：`sim/a.h:2`', SECTIONS + '- 沿用现成的配对工具\n', 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '- 新增可选策略 x\n', 2, 'call path'),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`\n- 原生打印 调用链 `build/x/path.txt`',
             SECTIONS + '- 新增可选策略 x\n', 2, ''),
            ('- 初值「int alpha = 1;」：`sim/a.h:1`', SECTIONS + '## 验收\n- P99 不超过 40 毫秒\n', 2, 'latency gate'),
            ('- 基线 P99 实测「int beta = 2;」：`sim/a.h:2`', SECTIONS + '## 验收\n- P99 不超过 40 毫秒\n', 2, ''),
        ]
        for evidence, rest, brief_format, expected in cases:
            errors = run(root, base, evidence, rest, brief_format)
            if expected:
                assert any(expected in error for error in errors), (evidence, errors)
            else:
                assert not errors, (evidence, errors)
        count = preflight_cases(root, base)
    print(f'PASS brief format 2 lint cases={len(cases) + count}')
    return len(cases) + count


if __name__ == '__main__':
    verify()
