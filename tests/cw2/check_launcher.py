"""Check practice policies and direction in replays from the PowerShell launcher."""
from hashlib import file_digest
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


def digest(path):
    with path.open('rb') as source:
        return file_digest(source, 'sha256').hexdigest()


def check_run(package, direction, *options, practice=True, expected_policy=None, hide_proof=False,
              stdout=subprocess.DEVNULL):
    with TemporaryDirectory(prefix='junqi-cw2-') as scratch:
        launcher = package / 'start-mvp.ps1'
        args = [launcher, '-Seed', '42', '-NoOpen', '-RunDirectory', scratch, *options]
        if hide_proof:
            shim = Path(scratch) / 'v3-only.ps1'
            shim.write_text('''param($Launcher,$Runs)
$engine=Join-Path (Split-Path -Parent $Launcher) 'junqi.exe'
$application=Get-Command $engine -CommandType Application
New-Item -Path Function: -Name $engine -Value {
    if($args.Length -eq 2 -and $args[0] -eq 'has-policy' -and $args[1] -eq 'v3-native-proof'){
        $global:LASTEXITCODE=1
        return
    }
    & $application @args
} | Out-Null
& $Launcher -Seed 42 -NoOpen -RunDirectory $Runs
''', encoding='ascii')
            args = [shim, launcher, scratch]
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                        '-File', *args], cwd=package, check=True, stdout=stdout, timeout=180)
        log, = Path(scratch).glob('*/game.jsonl')
        with log.open(encoding='utf-8') as source:
            header = json.loads(next(source))
            frames = list(map(json.loads, source))
            actors = [frame['turn'] for frame in frames[:4]]
            plies = len(frames) - 1
        rules = header['rules']
        assert rules['experimental']['turn.order'] == direction, 'launcher used the wrong direction'
        seat_step = 3 if direction == 'cw' else 1
        assert actors == [(actors[0] + seat_step * i) % 4 for i in range(4)], actors
        if practice:
            assert header['policy'] == (expected_policy or default_policy(package))
            assert bool(header.get('opening_prior_hash')) == (header['policy'] == 'flag-route-belief')
            if header['policy'] in PRIVATE:
                assert all('decision' not in frame for frame in frames)
            assert rules['id'] == 'flag-practice-1'
            suffix = '-cw-v2' if direction == 'cw' else ''
            profile = json.loads((package / f'config/ruleset-selfplay{suffix}.json').read_bytes())
            assert rules['evidence_status'] == profile['evidence_status']
            assert rules['experimental'] == {**profile['experimental'], 'marshal_death.reveal_flag': True}
            assert rules['evidence']['marshal_death.reveal_flag'] == 'user_defined_offline_practice'
            saved = json.loads(log.with_name('ruleset.json').read_bytes())
            assert saved == rules, 'saved launcher rules differ from the replay header'
        assert log.with_name('index.html').is_file() and log.with_name('demo.js').stat().st_size
        return dict(direction=direction, opening_actors=actors, plies=plies, policy=header.get('policy', 'random'),
                    rules_hash=header['rules_hash'], log_sha256=digest(log))


PRIOR = Path('data/derived/c3-human-layout-prior/marginal.json')
PRIVATE = ('v3-native-proof', 'v3-native')


def prior_path(package):
    root = package.parent.parent if package.name == 'junqi-mvp' and package.parent.name == 'dist' else package
    return root / PRIOR


def has_policy(package, policy):
    found = subprocess.run([package / 'junqi.exe', 'has-policy', policy],
                           cwd=package, capture_output=True, timeout=5).returncode
    assert found in (0, 1)
    return found == 0


def default_policy(package):
    for policy in PRIVATE:
        if has_policy(package, policy):
            return policy
    return 'flag-route-belief' if prior_path(package).is_file() else 'flag-route'


def check_practice(package, public_package=None):
    expected = default_policy(package)
    results = {'default': check_run(package, 'cw', expected_policy=expected),
               'explicit_ccw': check_run(package, 'ccw', '-Direction', 'ccw', expected_policy=expected)}
    if expected == 'v3-native-proof':
        results['v3_only'] = check_run(package, 'cw', expected_policy='v3-native', hide_proof=True)
    if has_policy(package, 'v3-native'):
        results['explicit_v3'] = check_run(package, 'cw', '-Policy', 'v3-native', expected_policy='v3-native')
    if prior_path(package).is_file():
        results['explicit_t1'] = check_run(package, 'cw', '-Policy', 'flag-route-belief',
                                          expected_policy='flag-route-belief')
    if public_package is not None:
        assert all(has_policy(package, policy) for policy in PRIVATE), 'missing private capability'
        assert not any(has_policy(public_package, policy) for policy in PRIVATE), 'public build has a private capability'
        results['public_no_prior'] = check_run(public_package, 'cw', expected_policy='flag-route')
        with TemporaryDirectory(prefix='junqi-v3n-fallback-') as folder:
            scratch = Path(folder)
            local = scratch / 'dist/junqi-mvp'
            shutil.copytree(public_package, local)
            prior_path(local).parent.mkdir(parents=True)
            shutil.copyfile(prior_path(package), prior_path(local))
            results['public_binary_local_prior'] = check_run(local, 'cw', expected_policy='flag-route-belief')
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('--public-package', type=Path)
    options = parser.parse_args()
    public = options.public_package.resolve() if options.public_package else None
    print(json.dumps({'launcher': check_practice(options.package.resolve(), public)}, sort_keys=True))
