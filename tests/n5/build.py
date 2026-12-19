"""Compile the N5 arena with HV8's exact compile profile (tests/c1w/build.py: HV5 headers, flags, cap 1496)
plus /DN5_ALT_CAP=<cap> for the N5b alternative-cap player.

usage: python tests/n5/build.py <tag> <alt cap 750|3000>
The generated headers come from tests/c1w/build.py headers() and must hash to the champion's audited ones.
"""
from hashlib import file_digest
from pathlib import Path
import importlib.util
import json
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = Path('D:/junqi-lab/build/n5')
spec = importlib.util.spec_from_file_location('c1w_build', REPO / 'tests/c1w/build.py')
c1w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c1w)


def sha(path):
    with Path(path).open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def main(tag, alt):
    assert alt in (750, 3000)
    obj = OUT / 'obj' / tag
    obj.mkdir(parents=True, exist_ok=False)
    c1w.headers(obj)
    exe = OUT / (tag + '.exe')
    env = {k.upper(): v for k, v in c1w.compiler_env().items()}
    cl = shutil.which('cl.exe', path=env['PATH'])
    source = HERE / 'arena.cpp'
    args = [cl, *c1w.FLAGS, '/DB7_OBSERVE_CATCH', '/arch:AVX2', '/fp:precise', f'/I{obj}', f'/I{REPO / "tests/b7/fie"}',
            '/DB7_SEARCH_CAP=1496', '/O2', '/MT', f'/I{REPO / "core"}', f'/I{REPO / "tests/hv3"}',
            f'/DN5_ALT_CAP={alt}']
    cmd = [*args, '/MP5', source, *c1w.CORE, f'/Fe:{exe}', '/link', '/STACK:16777216']
    with (obj / 'compile.log').open('wb') as log:
        r = subprocess.run(cmd, cwd=obj, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=600,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        sys.stdout.write((obj / 'compile.log').read_text(errors='replace')[-6000:])
        raise SystemExit(r.returncode)
    files = [*c1w.CORE, source, REPO / 'tests/c1w/arena.cpp', Path(__file__), REPO / 'tests/c1w/build.py',
             REPO / 'tools/fast_check.py']
    for d in ['core', 'tests', 'archive/lab/codex-6h/run']:
        files += sorted((REPO / d).rglob('*.h'))
    stamp = dict(inputs={p.relative_to(REPO).as_posix(): sha(p) for p in files}, exe=sha(exe),
                 compiler=sha(cl), toolset=env['VCTOOLSVERSION'], flags=args[1:],
                 base=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip())
    with (OUT / (tag + '.build.json')).open('x') as f:
        json.dump(stamp, f, indent=1)
    print(exe, stamp['exe'])


if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]))
