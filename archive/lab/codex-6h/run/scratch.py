"""Recreate the scratch source inputs from the checkout, including the per-player hook missing from the snapshot."""
from pathlib import Path
import sys

src = Path('archive/lab/hv4-scratch')
work = Path('build/scratch_voi')
check = sys.argv[1:] == ['--verify']
if not check:
    assert not work.exists(), 'use a new checkout to avoid overwriting local scratch work'
    work.mkdir(parents=True)
    for name in ['build/c6h','build/queues','data/derived/hv4']:
        Path(name).mkdir(parents=True,exist_ok=True)


def emit(name, text):
    dest = work / name
    if check:
        assert dest.read_text(encoding='utf-8') == text, name
    else:
        dest.write_text(text,encoding='utf-8',newline='\n')


for name in ['features.h','frozen_parts.h','record.h','value.h','build.py']:
    s = (Path('tests/hv2')/name).read_text(encoding='utf-8').replace('"../hv1/', '"../../tests/hv1/')
    if name=='build.py' and check:
        s = s.replace('"/MP5"', '"/MP5", "/arch:AVX2"')
    emit(name,s)
for name in ['net2.h','netdata.h','netdata2.h','netorder.h','convert_test.cpp']:
    emit(name,(src/name).read_text(encoding='utf-8'))
s = (src/'search.h').read_text(encoding='utf-8')
if check and 'prof().seen.insert(hsh)' not in (work/'search.h').read_text(encoding='utf-8'):
    s = s[:s.index('      ++prof().n_law;')]+s[s.index('      auto law=',s.index('      ++prof().n_law;')):]
emit('search.h',s)
trainer = (src/'ol_fast.py').read_text(encoding='utf-8')
emit('ol_fast.py',trainer.replace('torch.set_num_threads(16)','torch.set_num_threads(32)'))
if not check:
    emit('leafnet.h',(src/'leafnet.h').read_text(encoding='utf-8'))
s = (src/'player.h').read_text(encoding='utf-8')
s = s.replace('  // `truth` is for', '''  // OL1: per-instance leaf value (leafnet.h LeafNetHook), built per decision from the root mover's view.
  const std::function<std::unique_ptr<LeafHook>(const Position&,const History&,const Activity&,int)>* leaf_factory=nullptr;
  // `truth` is for''')
s = s.replace('    if (ik) {', '''    std::unique_ptr<LeafHook> leaf_hook;
    if (leaf_factory) { leaf_hook=(*leaf_factory)(root,h,seat.trace,h.view.viewer); search.leaf=leaf_hook.get(); }
    if (ik) {''')
emit('player.h',s)
s = Path('tests/hv3/belief.h').read_text(encoding='utf-8')
s = s.replace('namespace hv3','namespace hv2').replace('using namespace hv2;\n','')
s = s.replace('../hv2/frozen_parts.h','frozen_parts.h').replace('tests/hv3/fit.py','probe_export.py')
s = s.replace('referee-side dumper (dump.cpp).','referee-side dumper.')
s = s.replace('      std::vector<int> peers;', '''#pragma warning(suppress:4996)
      static const char* only=std::getenv("HV3_SEATS");  // ablation: "enemy" or "partner"
      if (only && (std::string(only)=="enemy") != (team_of(s)!=team_of(v.viewer))) continue;
      std::vector<int> peers;''')
emit('belief3.h',s)
print('Scratch sources', 'verified' if check else 'prepared')
