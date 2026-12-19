"""C2: build double-open entries from the frozen B7 engine without editing it.

Each build writes audited, build-local copies of the B7/HV3 headers into
build/c2/obj/<tag>/. Every change is a single literal replacement; reverting
it must give the original file byte for byte (same scheme as b7 native.py).
Usage: python tests/c2/build.py <stem> <tag>
"""
from hashlib import file_digest
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BASE = Path('D:/junqi-lab/build/c2')
sys.path.insert(0, str(REPO / 'tools'))
from fast_check import compiler_env, FLAGS, CORE  # noqa: E402

FIE = REPO / 'tests/b7/fie'
RUN = REPO / 'archive/lab/codex-6h/run'
HV3 = REPO / 'tests/hv3'

# (source, generated name, [(old, new), ...])
PATCHES = [
    (HV3 / 'belief.h', 'belief.h', [('catch (const std::exception&) {', 'catch (const std::exception&) { ++::b7::fallbacks;')]),
    (HV3 / 'player.h', 'player.h', []),
    (FIE / 'raw.h', 'b7_raw_checked.h', [
        ('#include "../../hv3/player.h"', '#include "player.h"'),
        ('#include "../../../archive/lab/codex-6h/run/joint_features.h"', '#include "joint_features.h"')]),
    # Double-open: the champion prior and HV3 apply follow fp.dark (four-dark behaviour unchanged).
    (RUN / 'joint_features.h', 'joint_features.h', [
        ('expect_value(seat.dark && v.turn==v.viewer,"joint personal view");',
         'expect_value(seat.dark==fp.dark && v.turn==v.viewer,"joint personal view");'),
        ('const auto prior=do2::predict(h,fp.prior);',
         'const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);'),
        ('champion.apply(root,h,seat.trace,prior,true);', 'champion.apply(root,h,seat.trace,prior,fp.dark);')]),
    (RUN / 'joint_model.h', 'joint_model.h', []),
    (FIE / 'native_features.h', 'native_features.h', [
        ('#include "../../../archive/lab/codex-6h/run/joint_model.h"', '#include "joint_model.h"'),
        ('explicit View(const Observation& v) : Seat(v,true),own(own_start(v)) {}',
         'explicit View(const Observation& v,bool dark=true) : Seat(v,dark),own(own_start(v)) {}')]),
    (FIE / 'native_model.h', 'native_model.h', []),
]


def sha(path):
    with Path(path).open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def headers(out):
    stamps = {}
    for src, name, edits in PATCHES:
        text = src.read_bytes().decode('utf-8')
        for old, new in edits:
            assert text.count(old) == 1 and new not in text, (name, old)
            text = text.replace(old, new)
        target = out / name
        target.write_bytes(text.encode('utf-8'))
        back = target.read_bytes().decode('utf-8')
        for old, new in reversed(edits):
            back = back.replace(new, old)
        assert back.encode('utf-8') == src.read_bytes(), name
        stamps[name] = dict(original=src.relative_to(REPO).as_posix(), original_sha=sha(src),
                            generated_sha=sha(target), edits=len(edits))
    return stamps


def compile_entry(stem, tag, defines=()):
    assert re.fullmatch('[a-z0-9_]+', stem) and re.fullmatch('[a-z0-9_-]+', tag)
    obj = BASE / 'obj' / tag
    exe = BASE / (tag + '.exe')
    if exe.exists():
        raise FileExistsError(tag)
    obj.mkdir(parents=True, exist_ok=False)
    stamps = headers(obj)
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which('cl.exe', path=env['PATH'])
    assert cl
    source = HERE / (stem + '.cpp')
    args = [cl, *FLAGS, '/O2', '/MT', '/DB7_OBSERVE_CATCH', '/arch:AVX2', '/fp:precise',
            *[f'/D{d}' for d in defines], f'/I{obj}', f'/I{REPO/"core"}']
    cmd = [*args, '/MP5', source, *CORE, f'/Fe:{exe}', '/link', '/STACK:16777216']
    with (obj / 'compile.log').open('wb') as log:
        subprocess.run(cmd, cwd=obj, env=env, check=True, stdout=log, stderr=subprocess.STDOUT, timeout=300)
    files = [*CORE, source, Path(__file__), REPO / 'tools/fast_check.py', *sorted(HERE.glob('*.h'))]
    for d in ['core', 'tests/hv1', 'tests/hv2', 'tests/hv3', 'tests/do1', 'tests/do2', 'tests/b7/fie',
              'archive/lab/codex-6h/run']:
        files += sorted((REPO / d).glob('*.h'))
    stamp = dict(inputs={p.relative_to(REPO).as_posix(): sha(p) for p in sorted(set(files))}, exe=sha(exe),
                 generated=stamps, compiler=sha(cl), toolset=env['VCTOOLSVERSION'], flags=args[1:],
                 base=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip())
    with (BASE / (tag + '.build.json')).open('x') as f:
        json.dump(stamp, f, indent=1)
    print(tag, stamp['exe'], flush=True)
    return exe


if __name__ == '__main__':
    compile_entry(sys.argv[1], sys.argv[2], tuple(sys.argv[3:]))
