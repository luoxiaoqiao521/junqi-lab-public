"""Verify the CW default entry points and the byte-stable CCW ladder regressions."""
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/cw2'))
from check_launcher import check_practice, check_run, digest

ENGINE = ROOT / 'build/junqi.exe'
PACKAGE = ROOT / 'dist/junqi-mvp'
RULES = ['config/ruleset.json', 'config/ruleset-selfplay.json']
CW_RULES = [path.replace('.json', '-cw-v2.json') for path in RULES]
CW_FINGERPRINTS = ['9303530919967508622', '16911164571526809060']


def run(args):
    return subprocess.run(args, cwd=ROOT, check=True, stdout=subprocess.PIPE, timeout=180).stdout


def check_ladder(level):
    data = run([ENGINE, 'ladder', '--level', str(level), '--generate', '100', '--seed', '42'])
    rows = [json.loads(line) for line in data.splitlines()]
    assert len(rows) == 100
    rules, fingerprint = CW_RULES[level - 1], CW_FINGERPRINTS[level - 1]
    assert all(row['seq'] == index and row['passed'] and row['rules'] == rules
               and row['rules_hash'] == fingerprint for index, row in enumerate(rows)), (level, rules)
    return dict(count=len(rows), direction='cw', rules_hash=fingerprint,
                profile_sha256=digest(ROOT / rules), log_sha256=sha256(data).hexdigest())


def check_arena(direction, *options):
    result = json.loads(run([sys.executable, '-B', ROOT / 'tools/arena_runner.py', '42', *options]))
    assert result['rules']['turn.order'] == direction
    actors = result['opening_actors']
    seat_step = 3 if direction == 'cw' else 1
    assert len(actors) == 4 and actors == [(actors[0] + seat_step * i) % 4 for i in range(4)], actors
    assert result['result']['kind'] in {'natural', 'truncated'}, result['result']
    assert result['match_end_acknowledged_by_exit'] == [0, 1, 2, 3]
    return dict(direction=direction, opening_actors=actors, plies=result['plies'])


def regression_hashes(lad, w1b):
    coverage = json.loads((ROOT / lad['artifacts'] / 'coverage.json').read_bytes())
    assert all(lad['gates'].values()) and all(w1b['gates'].values())
    return {
        'lad': {policy: arm['log_sha256'] for policy, arm in coverage['arms'].items()},
        **{level: {policy: arm['log_sha256'] for policy, arm in w1b[level].items()}
           for level in ('level1', 'level2')},
        'w1b_minimizer': digest(ROOT / w1b['artifacts'] / 'counterexample/reduced.json'),
    }


def minimizer_hashes(explicit):
    result = {}
    for level, (rule, seed) in enumerate(zip(RULES, ('20261208', '20261209'), strict=True), 1):
        with TemporaryDirectory(prefix='cw2-minimize-') as scratch:
            work = Path(scratch)
            (work / 'config').mkdir()
            for path in (rule, 'config/observation.json'):
                copyfile(ROOT / path, work / path)
            args = [ENGINE, 'ladder', '--level', str(level), '--generate', '40', '--policy', 'random', '--seed', seed]
            if explicit:
                args.extend(('--rules', rule))
            failure = subprocess.run(args, cwd=work, capture_output=True, timeout=30)
            assert failure.returncode == 1 and failure.stdout, failure.stderr
            result[f'level{level}'] = {'stdout': sha256(failure.stdout).hexdigest(),
                                       'counterexample': digest(work / 'ladder-counterexample.json')}
    return result


def check_regressions():
    reports = [json.loads(run([sys.executable, '-B', ROOT / script]).splitlines()[-1])
               for script in ('tests/lad/verify.py', 'tests/w1b/verify.py')]
    current = regression_hashes(*reports)
    current['minimizers'] = minimizer_hashes(explicit=True)
    baseline = json.loads((ROOT / 'tests/cw2/baseline.json').read_bytes())
    assert current == baseline['raw_sha256'], current
    return dict(baseline=baseline['commit'], panel_rows=120_000, raw_sha256=current)


def check_package():
    extra = [*CW_RULES, 'config/ruleset-cw.json', 'config/ruleset-selfplay-cw.json',
             'config/ruleset-selfplay-reveal-cw.json', 'config/observation-reveal.json', 'config/dp-practice.json']
    expected = set(extra + RULES + ['config/observation.json', 'Start-MVP.cmd', 'start-mvp.ps1',
                                  'README.md', 'junqi.exe', 'web/index.html', 'web/style.css',
                                  'web/review.js', 'web/app.js', 'web/demo.js'])
    files = {path.relative_to(PACKAGE).as_posix(): path for path in PACKAGE.rglob('*') if path.is_file()}
    assert expected == files.keys(), expected ^ files.keys()
    hashes = {name: digest(files[name]) for name in extra + RULES}
    assert all(value == digest(ROOT / name) for name, value in hashes.items())
    assert digest(files['junqi.exe']) == digest(ENGINE)
    assert digest(files['start-mvp.ps1']) == digest(ROOT / 'start-mvp.ps1')
    size = sum(path.stat().st_size for path in files.values())
    assert size <= 100_000_000
    return dict(files=len(files), bytes=size, profile_sha256=hashes)


def main():
    package = check_package()
    launch = check_practice(PACKAGE)
    launch['ordinary'] = check_run(PACKAGE, 'cw', '-Policy', 'random', practice=False)
    launch['archive_qq'] = check_run(PACKAGE, 'cw', '-ArchiveQQ', practice=False)
    ladder = {level: check_ladder(level) for level in (1, 2)}
    arena = {'default': check_arena('cw'), 'explicit_ccw': check_arena('ccw', '--rules', RULES[1])}
    regressions = check_regressions()
    print(json.dumps(dict(gates=dict(launcher=True, ladder=True, arena=True, regression_bytes=True,
                                     package=True), launcher=launch, ladder=ladder, arena=arena,
                          regression=regressions, package=package, engine_sha256=digest(ENGINE)), sort_keys=True))


if __name__ == '__main__':
    main()
