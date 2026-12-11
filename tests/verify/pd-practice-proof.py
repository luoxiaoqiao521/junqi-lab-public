"""Measure the packaged practice default and check the PD evidence under build/pd."""

import json
from math import ceil
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/cw2'))
from check_launcher import check_run, digest

EVIDENCE = ROOT / 'build/pd'
PACKAGE = ROOT / 'dist/junqi-mvp'
CONFIG = Path('config/dp-practice.json')
PROOF = 'v3-native-proof'
EXPECTED = {'default': PROOF, 'explicit_ccw': PROOF, 'v3_only': 'v3-native',
            'explicit_v3': 'v3-native', 'explicit_t1': 'flag-route-belief'}
PUBLIC = {'public_no_prior': 'flag-route', 'public_binary_local_prior': 'flag-route-belief'}


def measured_run(package, direction, *options):
    with (EVIDENCE / f'moves-{direction}.txt').open('w', encoding='ascii') as stream:
        result = check_run(package, direction, *options, expected_policy=PROOF, stdout=stream)
    times = sorted(int(line.split('=', 1)[1]) for line in
                   (EVIDENCE / f'moves-{direction}.txt').read_text(encoding='utf-8').splitlines()
                   if line.startswith('pd_decision_ns='))
    assert len(times) == result['plies'] > 0 and times[0] > 0
    return dict(result, p50_ms=times[ceil(.50 * len(times)) - 1] / 1e6,
                p99_ms=times[ceil(.99 * len(times)) - 1] / 1e6, max_ms=times[-1] / 1e6)


def measure():
    # Instrument a throwaway copy and later require byte-identical logs to the regular launcher.
    sys.path.insert(0, str(ROOT / 'tests/nb'))
    import build as native
    native.WORK = EVIDENCE
    source = (ROOT / 'sim/main.cpp').read_text(encoding='utf-8').replace('#include "', '#include "../../sim/')
    source = native.replace(source, '    Move m;\n    const auto observation',
                            '    const auto started=dark_proof::Clock::now();\n    Move m;\n    const auto observation')
    source = native.replace(source, '    if (!chosen || !is_legal(s,m))',
                            '    const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>('
                            'dark_proof::Clock::now()-started).count();\n'
                            '    if (proof) std::cout << "pd_decision_ns=" << ns << \'\\n\';\n'
                            '    if (!chosen || !is_legal(s,m))')
    path = EVIDENCE / 'timed.cpp'
    path.write_text(source, encoding='utf-8')
    native.build('timed', path)
    with TemporaryDirectory(prefix='measure-', dir=EVIDENCE) as folder:
        package = Path(folder) / 'junqi-mvp'
        shutil.copytree(PACKAGE, package)
        shutil.copyfile(EVIDENCE / 'timed.exe', package / 'junqi.exe')
        measurements = {}
        for name, direction, options in (('default', 'cw', ()), ('explicit_ccw', 'ccw', ('-Direction', 'ccw'))):
            measurements[name] = measured_run(package, direction, *options)
            if measurements[name]['max_ms'] > 3000:
                break
    print(json.dumps(dict(measurements=measurements, config_sha256=digest(PACKAGE / CONFIG),
                          engine_sha256=digest(PACKAGE / 'junqi.exe'))), flush=True)
    return 0 if len(measurements) == 2 and all(row['max_ms'] <= 3000 for row in measurements.values()) else 1


def artifact(name):
    return (EVIDENCE / name).read_text(encoding='utf-8-sig')


def json_rows(log):
    return [json.loads(line) for line in log.splitlines() if line.startswith('{')]


def cases_match(rows, expected):
    return all(rows[key]['policy'] == policy and rows[key]['direction'] == ('ccw' if key == 'explicit_ccw' else 'cw')
               and rows[key]['plies'] > 0 for key, policy in expected.items())


def lint(*args):
    return subprocess.run([sys.executable, '-B', *args], cwd=ROOT, capture_output=True).returncode == 0


def verify():
    full, fast = (artifact(f'check-{name}.log') for name in ('full', 'fast'))
    launcher = next(row['launcher'] for row in json_rows(full) if 'launcher' in row)
    export = json_rows(artifact('export.log'))
    timed = json_rows(artifact('timing.log'))[-1]
    config_hash = digest(ROOT / CONFIG)
    engine_hash = digest(PACKAGE / 'junqi.exe')
    measured = timed['measurements']
    golden = (ROOT / 'tests/golden_seed42.sha256').read_text().strip()
    c1 = digest(ROOT / 'docs/review_inputs/c1-audit-baseline.jsonl')
    logs = ('check-full.log', 'check-fast.log', 'export.log', 'timing.log')
    gates = dict(
        launcher=cases_match(launcher, EXPECTED),
        public_export=export[-1]['passed'] is True and cases_match(export[-2]['launcher'], PUBLIC),
        config=json.loads((ROOT / CONFIG).read_bytes()) == dict(schema='dp-dark-proof-v1', depth=5,
                                                              nodes=250000, timeout_ms=0)
        and config_hash == digest(PACKAGE / CONFIG) == timed['config_sha256'],
        timing=engine_hash == digest(ROOT / 'build/junqi.exe') == timed['engine_sha256'] and
        all(0 < measured[key]['p50_ms'] <= measured[key]['p99_ms'] <= measured[key]['max_ms'] <= 3000
            and measured[key]['log_sha256'] == launcher[key]['log_sha256'] for key in ('default', 'explicit_ccw')),
        golden_and_c1=f'golden_seed42_sha256={golden}' in full and
        f'PASS C1 decision audits byte-identical policies=4 games=240 sha256={c1}' in full,
        full='CHECK PASS elapsed_seconds=' in full,
        fast='CHECK PASS elapsed_seconds=' in fast,
        scope=lint('tools/check_scope.py', '--ticket', 'pd-practice-proof'),
        lint=lint('tools/agent_lint.py', '--receipt', 'docs/REPORTS/pd-practice-proof.md') and
        all(lint('tools/agent_lint.py', '--log', EVIDENCE / name) for name in logs),
    )
    print(json.dumps(dict(gates=gates, launcher=launcher, measurements=measured, config_sha256=config_hash,
                          engine_sha256=engine_hash, golden_sha256=golden, c1_sha256=c1), sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == '__main__':
    try:
        raise SystemExit(measure() if sys.argv[1:] == ['--measure'] else verify())
    except (AssertionError, OSError, ValueError, IndexError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        print(json.dumps(dict(gates={'required_evidence': False}, error=str(error))))
        raise SystemExit(1) from None
