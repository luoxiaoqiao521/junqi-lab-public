"""Validate the measured V3N gates and fingerprints in build/v3n."""

import json
from pathlib import Path
import subprocess
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v3n'))
from parity import EVIDENCE, ENGINE, FROZEN, ROOT, SOURCE, sha256
from parity_results import summarize


def artifact(name):
    return (EVIDENCE / name).read_text(encoding='utf-8-sig')


def last_json(name):
    rows = [json.loads(line) for line in artifact(name).splitlines() if line.startswith('{')]
    return rows[-1]


def isolation_and_speed():
    results = {profile: last_json(f'isolation-{profile}-final.log') for profile in ('dark', 'reveal')}
    evaluated = all(row['isolation_passed'] == row['games'] == 16 and row['focal_decisions'] > 0
                    for row in results.values())
    timed = all(0 < row['p50_ms'] <= row['p95_ms'] <= row['max_ms'] and row['games_per_second'] > 0
                for row in results.values())
    return results, evaluated, timed


def final_check_logs():
    full = artifact('check-full-final.log')
    fast = artifact('check-fast-final.log')
    golden = (ROOT / 'tests/golden_seed42.sha256').read_text().strip()
    audit = sha256((ROOT / 'docs/review_inputs/c1-audit-baseline.jsonl').read_bytes()).hexdigest()
    frozen_runs = ('golden_seed42_sha256=' + golden in full and
                   'PASS C1 decision audits byte-identical policies=4 games=240 sha256=' + audit in full)
    return 'CHECK PASS elapsed_seconds=' in full, 'CHECK PASS elapsed_seconds=' in fast, frozen_runs


def parity_sources_match():
    base = artifact('parity-runtime-revision.txt').strip()
    paths = ('private/v3_native', 'core', 'observe', 'sim/main.cpp', 'sim/decision.h',
             'sim/private_player.h', 'sim/private_session.h', 'tests/v3n/protocol.cpp')
    return subprocess.run(['git', 'diff', '--quiet', base, '--', *paths], cwd=ROOT).returncode == 0


def main():
    parity = summarize()
    probe = last_json('probe.log')
    isolation, evaluated, timed = isolation_and_speed()
    packed = ROOT / 'dist/junqi-mvp'
    exe_bytes = ENGINE.stat().st_size
    package_bytes = sum(p.stat().st_size for p in packed.rglob('*') if p.is_file())
    export = last_json('export-final.log')
    full, fast, frozen_runs = final_check_logs()
    installed = subprocess.run([packed / 'junqi.exe', 'has-policy', 'v3-native'],
                               capture_output=True).returncode == 0
    same_executable = sha256(ENGINE.read_bytes()).digest() == sha256((packed / 'junqi.exe').read_bytes()).digest()
    static = subprocess.run([sys.executable, '-B', ROOT / 'tools/check_engineering.py', '--private-observation-only'],
                            capture_output=True).returncode == 0
    gates = dict(
        frozen_sha256=sha256(SOURCE.read_bytes()).hexdigest() == FROZEN,
        probe=probe['passed'] and probe['games'] == 8 and probe['max_turn_seconds'] < probe['turn_timeout'],
        parity=parity['passed'] and parity_sources_match(),
        isolation=evaluated and static and (ROOT / 'private/v3_native/entry.cpp').is_file(),
        performance=timed and 0 < exe_bytes <= 5_000_000 and exe_bytes < package_bytes <= 40_000_000,
        export=all(export[key] is True for key in ('passed', 'private_source_absent', 'public_stub',
                                                  'public_build', 'engineering', 'launcher_fallbacks')),
        practice=installed and same_executable and export['launcher_fallbacks'],
        golden_and_c1=frozen_runs,
        fast=fast,
        full=full,
    )
    print(json.dumps(dict(gates=gates, parity=parity, isolation=isolation, exe_bytes=exe_bytes,
                          package_bytes=package_bytes, frozen_reference=FROZEN)))
    return 0 if all(gates.values()) else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, IndexError, KeyError) as error:
        print(json.dumps(dict(gates={'required_evidence': False}, error=str(error))))
        raise SystemExit(1) from None
