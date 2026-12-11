"""Check one ticket brief against its declared baseline."""
import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

from task_scope import ROOT, load_task
from context_caps import constraints


HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
ITEM = re.compile(r'^\s*(?:[-+*]|\d+[.)])\s+')
ANCHOR = re.compile(r'(?<![\w/:.\\-])([\w./-]+):([1-9][0-9]*)(?:-([1-9][0-9]*))?\b(?!-\d)')
ARTIFACT = re.compile(r'(?<![\w./:])(?:[\w.-]+/)+[\w.-]+\b')
QUOTE = re.compile(r'「([^」]+)」')
ROLE = re.compile(r'下家|对家|上家')
SAME = re.compile(r'等价|相同|一致')
# Second recurrence of a scope missing an entry's callers (CW, CW2): require a printed caller search.
STRENGTH = re.compile(r'主门|棋力门|整局配对')
# Second recurrence of reusing a player or tool without its entry settings (RT harness, V3N): require them quoted.
REUSE_PLAYER = re.compile(r'移植|(?:沿用|复用)[^。\n]{0,8}(?:棋手|工具|入口)')
LATENCY_GATE = re.compile(r'P99[^。\n]{0,12}(?:不超过|≤|<=)\s*\d')
LATENCY_WORD = re.compile(r'P99|P50|毫秒')
NEW_POLICY = re.compile(r'新增可选策略|新策略名|新增策略名')
ENTRY_SETTING = re.compile(r'协议|预算|budget|version|参数|use_clock')
DEFAULT_CHANGE = re.compile(r'(?:默认|缺省)入口|(?:默认|缺省)(?:值|档)?(?:改为|切到|切换|改成)')
# Brief format 2 (2026-12-11): five of seven step-0 stops came from premises written from memory.
FORMAT2_SECTIONS = ('待测', '设计选择')


def sections(text):
    lines = re.sub(r'<!--.*?-->', lambda m: '\n' * m[0].count('\n'), text, flags=re.S).splitlines()
    headings = [(line, len(m[1]), re.split(r'[（(/／]', m[2], maxsplit=1)[0].strip())
                for line, value in enumerate(lines) if (m := HEADING.fullmatch(value))]
    result = {}
    for offset, (index, level, title) in enumerate(headings):
        end = next((i for i, depth, _ in headings[offset + 1:] if depth <= level), len(lines))
        result[title] = list(enumerate(lines[index + 1:end], start=index + 2))
    return result


def relative(path):
    parts = PurePosixPath(path)
    return not parts.is_absolute() and '..' not in parts.parts and parts.as_posix() == path


def valid_anchor(root, baseline, path, first, last):
    if not relative(path):
        return False
    blob = subprocess.run(['git', 'cat-file', 'blob', f'{baseline}:{path}'],
                          cwd=root, capture_output=True)
    return (blob.returncode == 0 and
            int(first) <= int(last or first) <= len(blob.stdout.splitlines()))


def squash(text):
    return re.sub(r'\s+', '', text)


def anchored_text(root, baseline, anchors):
    texts = []
    for path, first, last in anchors:
        blob = subprocess.run(['git', 'cat-file', 'blob', f'{baseline}:{path}'], cwd=root, capture_output=True)
        if blob.returncode == 0:
            lines = blob.stdout.decode('utf-8', 'replace').splitlines()
            texts.append(squash('\n'.join(lines[int(first) - 1:int(last or first)])))
    return texts


def format2_errors(root, baseline, text, content, evidence):
    """Verified facts quote their anchors; assumptions and choices live in their own sections."""
    errors = []
    for number, line in evidence:
        if '原生打印' in line and any(relative(m[0]) for m in ARTIFACT.finditer(line)):
            # Second recurrence of a cited artifact at a stale path (EV: receipt moved to archive/ by the merge).
            missing = [m[0] for m in ARTIFACT.finditer(line) if relative(m[0]) and not (root / m[0]).exists() and
                       subprocess.run(['git', 'cat-file', '-e', f'{baseline}:{m[0]}'], cwd=root, capture_output=True).returncode]
            if missing:
                errors.append(f'{number}: printed artifact not found: {missing[0]}')
            continue
        anchors = [match.groups() for match in ANCHOR.finditer(line)]
        quotes = QUOTE.findall(line)
        if not quotes:
            errors.append(f'{number}: premise without a verbatim quote 「…」 from its anchor')
        else:
            texts = anchored_text(root, baseline, anchors)
            missing = [quote for quote in quotes if not any(squash(quote) in body for body in texts)]
            if missing:
                errors.append(f'{number}: quote not found at its anchors: {missing[0]}')
        if SAME.search(line) and len(anchors) < 2:
            errors.append(f'{number}: equivalence claim needs both sides anchored and quoted')
    for title in FORMAT2_SECTIONS:
        if not any(line.strip() and not HEADING.fullmatch(line) for _, line in content.get(title, [])):
            errors.append(f'missing or empty section: {title}')
    # Diagnose before spending a round (user, 2026-12-11; SA, BC, IB launched without a checked mechanism).
    if STRENGTH.search(text):
        diagnosis = ''.join(line for _, line in content.get('诊断', []))
        if '机制' not in diagnosis or not ARTIFACT.search(diagnosis):
            errors.append('strength ticket needs a 诊断 section: the 机制, replayable example positions and a quick-check artifact')
    # Strength gates must first prove, at small scale, that they can give a decisive answer (user, 2026-12-11).
    if STRENGTH.search(text):
        pilot = ''.join(line for _, line in content.get('小规模试验', []))
        if 'δ' not in pilot or '明确' not in pilot:
            errors.append('strength gate needs a 小规模试验 section stating δ and what counts as a 明确 answer')
    # Second recurrence of a gate on an undefined quantity (RT phase 1, SA weight scale).
    pilot = ''.join(line for _, line in content.get('小规模试验', []))
    if pilot and '单位' not in pilot and '尺度' not in pilot:
        errors.append('小规模试验 must state the 单位 or 尺度 of δ (what quantity the gate compares)')
    # Second recurrence of a formal run launched on an underpowered pilot (FX layouts, SA term support).
    if pilot and not ('停票' in pilot and '预测' in pilot):
        errors.append('小规模试验 must 预测 the formal interval width and 停票 for review before the formal run')
    if REUSE_PLAYER.search(text) and not any(QUOTE.search(line) and ENTRY_SETTING.search(line)
                                             for _, line in evidence):
        errors.append('reused player/tool needs its entry settings (协议/预算/参数) quoted in 依据')
    # Second recurrence of a scope missing the wiring path (CW/CW2 callers, DP policy dispatch).
    if NEW_POLICY.search(text) and not any('原生打印' in line and '调用链' in line for _, line in evidence):
        errors.append('new policy needs a printed call path from the CLI to the seat session (原生打印 … 调用链) in 依据')
    # Third recurrence of gates on unmeasured quantities (SL length, EG coverage, FP latency).
    gates = ''.join(line for title in ('验收', '小规模试验') for _, line in content.get(title, []))
    if LATENCY_GATE.search(gates) and not any(LATENCY_WORD.search(line) for _, line in evidence):
        errors.append('absolute latency gate needs a measured baseline (P50/P99 or 毫秒) quoted in 依据')
    if DEFAULT_CHANGE.search(text) and not any('原生打印' in line and '调用方' in line for _, line in evidence):
        errors.append('default change needs a printed repo-wide caller search (原生打印 … 调用方) in 依据')
    if ROLE.search(text) and not any('core/types.h' in line and QUOTE.search(line) for _, line in evidence):
        errors.append('seat roles used without a quoted team definition (core/types.h) in 依据')
    return errors


def constraint_errors(root, task, text):
    if not (root / 'ops/constraints.json').is_file():
        return []
    errors = []
    allowed = [PurePosixPath(path) for path in task.get('allowed', [])]
    for key, paths in constraints(root).items():
        if any(path.is_relative_to(prefix) or prefix.is_relative_to(path)
               for path in allowed for prefix in map(PurePosixPath, paths)):
            if not re.search(rf'(?<![\w-]){re.escape(key)}(?![\w-])', text):
                errors.append(f'missing constraint reference: {key}')
    return errors


def lint(root, ticket):
    task = load_task(root, ticket)
    brief = (root / task['brief']).resolve()
    if not brief.is_relative_to(root) or brief.is_relative_to(root / 'data'):
        raise ValueError('Brief must be a worktree file outside data/')
    baseline = subprocess.check_output(
        ['git', 'rev-parse', '--verify', '--end-of-options', task['baseline'] + '^{commit}'],
        cwd=root, text=True).strip()
    text = brief.read_text(encoding='utf-8-sig')
    content = sections(text)
    evidence = [(n, line) for n, line in content.get('依据', []) if ITEM.match(line)]
    errors = [] if evidence else ['missing evidence list in 依据']
    for number, line in evidence:
        if '原生打印' in line and any(relative(m[0]) for m in ARTIFACT.finditer(line)):
            continue
        anchors = [match.groups() for match in ANCHOR.finditer(line)]
        if not anchors or not all(valid_anchor(root, baseline, *anchor) for anchor in anchors):
            errors.append(f'{number}: missing or invalid baseline anchor: {line.strip()}')
    if task.get('behavior') is True:
        for title in ('结构变化', '门的盲区'):
            if not any(line.strip() and not HEADING.fullmatch(line)
                       for _, line in content.get(title, [])):
                errors.append(f'missing or empty section: {title}')
    if task.get('brief_format') == 2:
        errors += format2_errors(root, baseline, text, content, evidence)
    return errors + constraint_errors(root, task, text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ticket', required=True)
    parser.add_argument('--at-dispatch', action='store_true',
                        help='also require baseline..HEAD to stay in scope (catches a stale baseline before dispatch)')
    args = parser.parse_args()
    try:
        errors = lint(ROOT, args.ticket)
        if args.at_dispatch:
            if load_task(ROOT, args.ticket).get('brief_format') != 2:
                errors.append('a dispatch requires "brief_format": 2 (quoted facts, 待测, 设计选择)')
            scope = subprocess.run([sys.executable, str(ROOT / 'tools/check_scope.py'), '--ticket', args.ticket,
                                    '--head', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
            errors += [] if scope.returncode == 0 else [f'baseline..HEAD: {(scope.stdout + scope.stderr).strip()}']
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        errors = [str(exc)]
    if errors:
        parser.exit(1, '\n'.join(f'TICKET LINT ERROR: {error}' for error in errors) + '\n')
    print(f'PASS ticket lint {args.ticket}')


if __name__ == '__main__':
    main()
