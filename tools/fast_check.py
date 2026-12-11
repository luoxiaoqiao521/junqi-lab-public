"""Build with MSVC and record the inputs of each successfully checked stage."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from hashlib import sha256
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
CACHE = BUILD / 'fast-check'
VCVARS = Path(r'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat')
FLAGS = ('/nologo', '/std:c++17', '/EHsc', '/W4', '/WX', '/utf-8')
OBJECT = (*FLAGS, '/O2', '/MT', f'/I{ROOT / "core"}', '/c')
PROBE = (*FLAGS, '/Zs')
CORE = tuple(ROOT / 'core' / f'{name}.cpp' for name in ('board', 'rules', 'state', 'layout'))
HYPOTHESIS = {name: ROOT / 'tests' / f'{name}.cpp' for name in ('hypothesis_archive', 'deadline_opening')}
NATIVE_DIRS = ('core', 'observe', 'belief', 'strategy', 'sim')


def compiler_env():
    output = subprocess.check_output(f'cmd.exe /d /s /c "call "{VCVARS}" >nul && set"')
    return dict(line.split('=', 1) for line in output.decode('mbcs').splitlines()
                if '=' in line and not line.startswith('='))


def target_sources():
    targets = {}
    for item in sorted((ROOT / 'tools/build_targets').glob('*.target')):
        source = item.read_text(encoding='utf-8-sig').strip()
        if (not re.fullmatch(r'[a-z0-9_]+', item.stem)
                or not re.fullmatch(r'(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_-]+\.cpp', source)
                or not (ROOT / source).is_file()):
            raise ValueError(f'Invalid build target: {item.name}')
        targets[item.stem] = ROOT / source
    if not targets:
        raise ValueError('No build target definitions')
    return targets


def read_json(path):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError):
        return {}


@lru_cache(maxsize=None)
def file_hash(path):
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def key(*parts):
    return sha256(repr(parts).encode('utf8')).hexdigest()


def compiler_key(env, driver):
    settings = ('INCLUDE', 'LIB', 'LIBPATH', 'VCTOOLSVERSION', 'WINDOWSSDKVERSION',
                'CL', '_CL_', 'LINK', '_LINK_')
    variables = tuple(env.get(name, '') for name in settings)
    includes = [Path(p) for p in env.get('INCLUDE', '').split(';') if p]
    includes.extend(ROOT / d for d in (*NATIVE_DIRS, 'tests', 'experiments'))
    # A newly added include can shadow a previously resolved file.
    names = sorted(os.path.join(base, f) for path in includes for base, _, files in os.walk(path)
                   for f in files)
    toolchain = [driver, *(driver.with_name(f) for f in ('c1xx.dll', 'c2.dll', 'link.exe'))]
    return key(variables, names, tuple(file_hash(p) for p in toolchain))


def header_sources():
    for folder in NATIVE_DIRS:
        for header in sorted((ROOT / folder).rglob('*.h')):
            probe = CACHE / f'probe_{header.stem}_{key(header.as_posix())[:12]}.cpp'
            contents = f'#include "{header.as_posix()}"\n'
            if not probe.is_file() or probe.read_text(encoding='utf8') != contents:
                probe.write_text(contents, encoding='utf8')
            yield probe


def unit_key(source, deps, settings):
    return key(settings, source.as_posix(), file_hash(source),
               tuple((p, file_hash(Path(p))) for p in deps))


def compile_sources(run, flags, sources, version, previous, current):
    start = perf_counter()
    settings = key(flags, version)
    objects = {p: CACHE / 'obj' / key(p.as_posix())[:20] / (p.stem + '.obj') if flags == OBJECT
               else None for p in sources}
    pending = []
    for source, obj in objects.items():
        identity = source.as_posix()
        last = previous.get(identity, {})
        if (last.get('key') == unit_key(source, last.get('deps', ()), settings)
                and (obj is None or (obj.is_file() and last.get('artifact') == file_hash(obj)))):
            current[identity] = last
        else:
            pending.append(source)
    count = len(pending)
    # MSVC names objects by the source basename. Put any collisions in another batch.
    while pending:
        batch = {}
        for source in pending:
            batch.setdefault(source.stem.casefold(), source)
        with TemporaryDirectory(dir=CACHE) as scratch:
            directory = Path(scratch)
            run(['/MP', *flags, '/sourceDependencies', scratch + os.sep, *batch.values()], directory)
            for source in batch.values():
                obj = objects[source]
                deps = read_json(directory / (source.name + '.json'))['Data']['Includes']
                last = dict(deps=deps, key=unit_key(source, deps, settings))
                if obj is not None:
                    generated = directory / obj.name
                    last['artifact'] = file_hash(generated)
                    obj.parent.mkdir(parents=True, exist_ok=True)
                    generated.replace(obj)
                current[source.as_posix()] = last
        pending = [p for p in pending if p not in batch.values()]
    print(f'Build batch compiled={count}/{len(objects)} seconds={perf_counter() - start:.3f}', flush=True)
    return objects


def stage_inputs(targets):
    config = sorted((ROOT / 'config').glob('*.json'))
    shared = [ROOT / 'tools/check.ps1', ROOT / 'tools/build.ps1', Path(__file__)]
    web = sorted(p for p in (ROOT / 'web').glob('*') if p.is_file())
    stages = {
        name: ([name], config) for name in ('core_smoke', 'mvp_core', 'c2_evidence_tests',
                                           'c5b_review_fixtures', 'p0_3_conversion', 'p0_3b_certified_win')
    }
    stages.update(
        policy=(['junqi', 'core_smoke'], config),
        hypothesis=(HYPOTHESIS, config + sorted((ROOT / 'tools').glob('*.py'))),
        integration=(['junqi', 'decision_tie_audit'], config + [ROOT / p for p in (
            'tools/integration.py', 'tests/golden_seed42.sha256', 'docs/review_inputs/c1-audit-baseline.jsonl')]),
        web=(['junqi'], config + web + [ROOT / 'tests/web_logic.cjs']),
        guard=([], [ROOT / 'tests/check_guard.py', ROOT / 'tools/check_engineering.py']),
        serial=([], [ROOT / 'tests/serial_worker_test.py', *sorted((ROOT / 'tools').glob('*.py'))]),
        inv=(['inv_invariants', 'w1_immediate_win', 's0_tactical_search'],
             config + sorted((ROOT / 'tests/inv').glob('*.py')) + [ROOT / 'tools/publish_check.py', ROOT / 'tools/cpu_lock.py']),
    )
    return {name: key(tuple(targets[t]['key'] for t in deps),
                      tuple((p.as_posix(), file_hash(p)) for p in (*shared, *files)))
            for name, (deps, files) in stages.items()}


def build(plan):
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = Path(shutil.which('cl.exe', path=env['PATH']) or '')
    if not driver.is_file():
        raise ValueError('MSVC cl.exe is unavailable')
    version = compiler_key(env, driver)
    manifest = CACHE / 'build.json'
    previous = read_json(manifest)
    units = {}

    def run(args, directory):
        subprocess.run([driver, *args], cwd=directory, env=env, check=True)

    targets = target_sources()
    if plan:
        if targets.keys() & HYPOTHESIS.keys():
            raise ValueError('Build target conflicts with a check fixture')
        targets.update(HYPOTHESIS)
    private = ROOT / 'private/v3_native'
    player_sources = tuple(sorted(private.glob('*.cpp'))) if private.is_dir() else (ROOT / 'sim/private_player_stub.cpp',)
    objects = compile_sources(run, OBJECT, (*CORE, *targets.values(), *player_sources),
                              version, previous.get('units', {}), units)
    def link(item):
        name, source = item
        core = (CORE[0], CORE[3], CORE[1], CORE[2]) if name in HYPOTHESIS else CORE
        sources = (*core, source, *(player_sources if name in ('junqi', 'v3n_protocol', 'v3n_isolation') else ()))
        output = (CACHE if name in HYPOTHESIS else BUILD) / f'{name}.exe'
        args = ['/nologo', f'/Fe:{output}', *(objects[p] for p in sources)]
        stamp = key(version, args, tuple(units[p.as_posix()]['key'] for p in sources))
        last = previous.get('links', {}).get(name, {})
        if not output.is_file() or last.get('key') != stamp or last.get('artifact') != file_hash(output):
            run(args, BUILD)
            last = dict(key=stamp, artifact=sha256(output.read_bytes()).hexdigest())
        return name, last

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=5) as pool:
        probes = pool.submit(compile_sources, run, PROBE, list(header_sources()), version,
                             previous.get('units', {}), units)
        links = dict(pool.map(link, targets.items()))
        print(f'Build links seconds={perf_counter() - started:.3f}', flush=True)
        probes.result()
    temporary = manifest.with_suffix('.tmp')
    temporary.write_text(json.dumps(dict(units=units, links=links)), encoding='utf8')
    temporary.replace(manifest)
    if plan:
        stages = stage_inputs(links)
        passed = read_json(CACHE / 'passed.json').get('inputs', {})
        selected = [name for name, stamp in stages.items() if passed.get(name) != stamp]
        plan.write_text(json.dumps(dict(inputs=stages, run=selected)), encoding='utf8')


def hypothesis():
    import measure_deadline_opening as teacher
    import verify_hypothesis_archive as archive

    # Reuse the preflight's original verification with binaries from the shared build.
    archive.build = lambda directory: CACHE / 'hypothesis_archive.exe'
    teacher.build = lambda directory: shutil.copyfile(
        CACHE / 'deadline_opening.exe', Path(directory) / 'deadline_opening.exe')
    sys.argv[1:] = ['--preflight']
    archive.main()


if __name__ == '__main__':
    if sys.argv[1:] == ['hypothesis']:
        hypothesis()
    else:
        import argparse
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('command', choices=['build'])
        parser.add_argument('--plan', type=Path)
        options = parser.parse_args()
        CACHE.mkdir(parents=True, exist_ok=True)
        with (CACHE / 'build.lock').open('a+b') as lock:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            build(options.plan)
