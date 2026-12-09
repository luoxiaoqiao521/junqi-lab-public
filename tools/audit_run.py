"""Run a read-only heterogeneous audit on a scrubbed packet (TASK_AMENDMENTS: audit and rework cap).

python tools/audit_run.py PACKET_DIR [--model ID]
PACKET_DIR is a committed git repo outside the project holding AUDIT_BRIEF.md and the inputs.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PROMPT = ('Read AUDIT_BRIEF.md in the current directory and carry out the audit or consultation it describes. '
          'You have full tool permissions; you may build and run code to test claims. Work only on files in this '
          'directory, put anything you create under work/, and do not read other locations on this machine. '
          'Print the full answer as your final response.')


def run(command, cwd, **kw):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding='utf-8', **kw)


def choose(config, override):
    listed = run(['agy', 'models'], ROOT, check=True).stdout
    available = [line.split('\t')[0] for line in listed.splitlines() if '\t' in line]
    eligible = [m for m in available if not m.startswith(tuple(config['exclude_prefixes']))]
    for model in sorted(set(eligible) - set(config['preference'])):
        print(f'UNRANKED model available: {model} (rank it in config/audit_models.json)', file=sys.stderr)
    if override:
        if override not in eligible:
            raise SystemExit(f'model not available or excluded: {override}')
        return override
    model = next((m for m in config['preference'] if m in eligible), None)
    if model is None:
        raise SystemExit('no preferred audit model available')
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('--model')
    args = parser.parse_args()
    packet = args.packet.resolve()
    if packet.is_relative_to(ROOT) or not (packet / 'AUDIT_BRIEF.md').is_file():
        raise SystemExit('packet must be outside the project and contain AUDIT_BRIEF.md')
    if any(not line[3:].startswith('work/') for line in run(['git', 'status', '--porcelain'], packet,
                                                              check=True).stdout.splitlines()):
        raise SystemExit('packet must be a clean, committed git repo (work/ excepted)')
    run([sys.executable, str(ROOT / 'tools/publish_check.py'), '--repo', str(packet)], ROOT, check=True)
    model = choose(json.loads((ROOT / 'config/audit_models.json').read_text(encoding='utf-8')), args.model)
    digest = sha256(subprocess.run(['git', 'archive', 'HEAD'], cwd=packet, capture_output=True,
                                   check=True).stdout).hexdigest()
    # Full permissions by user decision (decisions 2026-12-09); the packet stays the auditor's only input.
    result = run(['agy', '--model', model, '--dangerously-skip-permissions', '--print-timeout', '1500s',
                  '-p', PROMPT], packet)
    changed = [line for line in run(['git', 'status', '--porcelain', '--untracked-files=all'], packet,
                                    check=True).stdout.splitlines() if not line[3:].startswith('work/')]
    if changed:
        print('WARNING auditor changed packet files outside work/: ' + ', '.join(changed), file=sys.stderr)
    header = dict(model=model, packet_sha256=digest, exit=result.returncode)
    if not result.stdout.strip():
        raise SystemExit(f'auditor printed nothing (exit {result.returncode}); stderr tail: {result.stderr[-400:]}')
    out = packet.parent / f'{packet.name}.{model}.md'
    out.write_text(json.dumps(header) + '\n\n' + result.stdout, encoding='utf-8')
    print(json.dumps(dict(header, output=str(out))))


if __name__ == '__main__':
    main()
