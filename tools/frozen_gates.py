"""Run frozen executable fixtures and compare fresh outputs with repository baselines."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from integration import AUDIT_BASELINE, AUDIT_POLICIES, decision_audit, field_differences


ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / 'config/ruleset-selfplay.json'
EVIDENCE_BASELINE = ROOT / 'docs/review_inputs/c2-audit-evidence.jsonl'
CERTIFIED_BASELINE = ROOT / 'docs/review_inputs/p0-3b-audit-certified.jsonl'
PLY_BASELINE = {'flag-route': 17877, 'flag-route-evidence': 17644}
AUDIT_SHA = {
    'C1': 'f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910',
    'C2': '5d5ed1fc74f7541e2655c69eb05896e828ef205f411f318b48ee9cf731fde6a6',
    'P0-3b': 'a14d1b9a2d5154e21c842bb5b24d9c42c6c858e7b61ed7cc15a5bb9375f34281',
}


def digest(data):
    return sha256(data).hexdigest()


def observed_golden():
    with TemporaryDirectory(prefix='junqi-golden-') as folder:
        log = Path(folder) / 'seed42.jsonl'
        subprocess.check_output([
            ROOT / 'build/junqi.exe', 'simulate', '42', log, ROOT / 'config/ruleset.json',
            ROOT / 'config/observation.json',
        ])
        return digest(log.read_bytes())


def audit_result(policy, expected):
    try:
        actual = decision_audit(policy)
        result = {'pass': actual == expected, 'sha256': digest(actual),
                  'expected_sha256': digest(expected)}
        if not result['pass']:
            result['difference'] = field_differences(expected, actual)
        row = json.loads(actual)
        result.update(games=row['games'], plies=row['plies'])
        if policy in PLY_BASELINE:
            result['pass'] &= row['plies'] == PLY_BASELINE[policy]
        return result
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        return {'pass': False, 'error': str(error)}


def fixture_result(executable, *args):
    command = [ROOT / 'build' / executable, *args]
    try:
        process = subprocess.run(command, capture_output=True, check=False)
        return {'pass': process.returncode == 0, 'exit': process.returncode,
                'output': (process.stdout + process.stderr).decode('utf-8', errors='replace').strip()}
    except OSError as error:
        return {'pass': False, 'error': str(error)}


def frozen_gates(*, c1_baseline=AUDIT_BASELINE):
    """Return one result per check, including independent C1 policy verdicts."""
    results = {}
    c1 = c1_baseline.read_bytes()
    rows = c1.splitlines(keepends=True)
    results['C1-baseline'] = {'pass': len(rows) == len(AUDIT_POLICIES)
                              and digest(c1) == AUDIT_SHA['C1'], 'sha256': digest(c1)}
    for index, policy in enumerate(AUDIT_POLICIES):
        results[f'C1-{policy}'] = audit_result(policy, rows[index] if index < len(rows) else b'')
    for label, policy, path in [
        ('C2', 'flag-route-evidence', EVIDENCE_BASELINE),
        ('P0-3b', 'flag-route-certified', CERTIFIED_BASELINE),
    ]:
        baseline = path.read_bytes()
        result = audit_result(policy, baseline)
        result['pass'] &= digest(baseline) == AUDIT_SHA[label]
        results[f'{label}-audit'] = result
    for rules in [RULES, ROOT / 'config/ruleset-selfplay-reveal.json']:
        results[f'C2-fixtures-{rules.stem}'] = fixture_result('c2_evidence_tests.exe', rules)
    results['P0-3b-fixtures'] = fixture_result('p0_3b_certified_win.exe', '--fixtures', RULES)
    try:
        expected = (ROOT / 'tests/golden_seed42.sha256').read_text(encoding='ascii').strip()
        actual = observed_golden()
        results['golden-seed42'] = {'pass': actual == expected, 'sha256': actual,
                                    'expected_sha256': expected}
    except (OSError, subprocess.CalledProcessError) as error:
        results['golden-seed42'] = {'pass': False, 'error': str(error)}
    return results
