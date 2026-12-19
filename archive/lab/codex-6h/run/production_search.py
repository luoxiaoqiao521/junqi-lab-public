"""Remove the unused cache-hit instrumentation from scratch only. No control flow consumes its counters."""
from pathlib import Path

work = Path('build/scratch_voi')
s = Path('archive/lab/hv4-scratch/search.h').read_text(encoding='utf-8')
a = s.index('      ++prof().n_law;')
b = s.index('      auto law=',a)
block = s[a:b]
assert 'prof().seen.insert(hsh)' in block and 'return' not in block and 'continue' not in block
assert s.count('prof().seen')==1 and s.count('n_law_repeat')==2
s = s[:a]+s[b:]
(work/'search.h').write_text(s,encoding='utf-8')
