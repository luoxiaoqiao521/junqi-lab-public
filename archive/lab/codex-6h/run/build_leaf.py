"""Prepare this checkout's scratch leaf path. The standard build stamp covers the expanded header."""
from pathlib import Path
from shutil import copyfile
import sys

here = Path(__file__).resolve().parent
work = Path('build/scratch_voi')
src = Path('archive/lab/hv4-scratch/leafnet.h').read_text(encoding='utf-8')
src = src.replace('#include <fstream>', '#include <fstream>\n#include <immintrin.h>\n#include <intrin.h>')
src = src.replace('expect_value(bool(in),"leaf model body");', 'expect_value(bool(in),"leaf model body");\n    pack();')
src = src.replace('double logit(const float* x)', 'double scalar_logit(const float* x)')
src = src.replace('  // Mean probability over seeds', (here/'avx_leaf.inc').read_text() + '\n  // Mean probability over seeds')
assert 'pack();' in src and 'scalar_logit' in src and 'struct alignas(64)' in src
(work/'leafnet.h').write_text(src, encoding='utf-8')
builder = (work/'build.py').read_text()
if '/arch:AVX2' not in builder:
    assert builder.count('"/MP5"') == 1
    (work/'build.py').write_text(builder.replace('"/MP5"', '"/MP5", "/arch:AVX2"'))
for name in sys.argv[1:]:
    copyfile(here / name, work / name)
