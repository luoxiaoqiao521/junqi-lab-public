"""Compile the N7' harness (tests/n7/arena.cpp, which includes tests/fw1/arena.cpp) with HV8's exact compile profile.
Copy of tests/fw1/build.py; only the source and the output directory differ.

usage: python tests/n7/build.py <tag>  (outputs D:/junqi-lab/build/n7/<tag>.exe and <tag>.build.json)
The three generated headers must hash to the champion's audited ones (build/b7/obj/mixadj/audited.json).
"""
from hashlib import file_digest
from pathlib import Path
import json
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = Path('D:/junqi-lab/build/n7')
sys.path.insert(0, str(REPO / 'tools'))
from fast_check import compiler_env, FLAGS, CORE  # noqa: E402

CHAMPION = {  # build/b7/obj/mixadj/audited.json "generated"
    'belief.h': 'a52d0f2d75139b8884729ef332b1ca90f1da9e2106e5e0c3268c6767fc9de49d',
    'player.h': '26cf9d0dcc8a4ff9647342c10e5ecb72adb01c5d244125f0ec44d3216a802f14',
    'b7_raw_checked.h': 'cc24364cf6f965196195717b5c381f116f74ac68dc4ccb202feb8a923602e182',
}


def sha(path):
    with Path(path).open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def headers(out):
    # Same transformation as tests/b7/fie/native.py headers().
    files = [REPO / 'tests/hv3/belief.h', REPO / 'tests/hv3/player.h', REPO / 'tests/b7/fie/raw.h']
    targets = ['belief.h', 'player.h', 'b7_raw_checked.h']
    start = 'catch (const std::exception&) {'
    pointers = [(start, start + ' ++::b7::fallbacks;'), ('', ''),
                ('#include "../../hv3/player.h"', '#include "player.h"')]
    for file, dest, (a, b) in zip(files, targets, pointers, strict=True):
        s = file.read_text(encoding='utf-8')
        if a:
            assert s.count(a) == 1 and b not in s
            s = s.replace(a, b)
        with (out / dest).open('x', encoding='utf-8', newline='\n') as f:
            f.write(s)
        assert sha(out / dest) == CHAMPION[dest], dest


def main(tag):
    obj = OUT / 'obj' / tag
    obj.mkdir(parents=True, exist_ok=False)  # parents: build/n7 is created on first use
    headers(obj)
    exe = OUT / (tag + '.exe')
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which('cl.exe', path=env['PATH'])
    source = HERE / 'arena.cpp'
    args = [cl, *FLAGS, '/DB7_OBSERVE_CATCH', '/arch:AVX2', '/fp:precise', f'/I{obj}', f'/I{REPO / "tests/b7/fie"}',
            '/DB7_SEARCH_CAP=1496', '/O2', '/MT', f'/I{REPO / "core"}', f'/I{REPO / "tests/hv3"}']
    cmd = [*args, '/MP5', source, *CORE, f'/Fe:{exe}', '/link', '/STACK:16777216']
    with (obj / 'compile.log').open('wb') as log:
        r = subprocess.run(cmd, cwd=obj, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=300,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        sys.stdout.write((obj / 'compile.log').read_text(errors='replace')[-6000:])
        raise SystemExit(r.returncode)
    files = [*CORE, source, Path(__file__), REPO / 'tools/fast_check.py']
    for d in ['core', 'tests', 'archive/lab/codex-6h/run']:
        files += sorted((REPO / d).rglob('*.h'))
    stamp = dict(inputs={p.relative_to(REPO).as_posix(): sha(p) for p in files}, exe=sha(exe),
                 compiler=sha(cl), toolset=env['VCTOOLSVERSION'], flags=args[1:],
                 base=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip())
    with (OUT / (tag + '.build.json')).open('x') as f:
        json.dump(stamp, f, indent=1)
    print(exe, stamp['exe'])


if __name__ == '__main__':
    main(sys.argv[1])
