"""Read-only, local self-play inputs. Run from this checkout. No human records."""
import json
from pathlib import Path
import sys

ROOT = Path.cwd()
SOURCE = Path(sys.argv[1]).resolve()
assert ROOT.resolve() != SOURCE and (ROOT / 'build/c6h/session_budget.json').is_file()
sys.path.insert(0, str(ROOT / 'tools'))
from worktree_assets import provision, file_hash

stage = sys.argv[2]
assets = json.loads(Path('ops/worktree-assets.json').read_bytes())
files = {}
if stage == 'speed':
    lib = 'data/derived/layout-lib/layouts.txt'
    files[lib] = assets[lib]
    for name in ['hv1/weight3.model', 'hv1/opening.counts', 'hv2/v1-1-gbdt.model', 'hv3/b3-1.bin']:
        path = 'data/derived/' + name
        files[path] = file_hash(SOURCE / path)
    ranges = [('g1', 2000, 2032)]
elif stage == 'train':
    ranges = [('g1', 2000, 2500), ('g3', 3500, 9400)]
else:
    raise SystemExit('unknown stage')
for name, lo, hi in ranges:
    for i in range(lo, hi):
        rel = f'data/derived/hv2/{name}/g-1-{i}.bin'
        files[rel] = file_hash(SOURCE / rel)
prefixes = sorted({path.rsplit('/', 1)[0] for path in files})
report = provision(SOURCE, ROOT, dict(files, allowed_prefixes=prefixes))
dest = Path('build/c6h') / (stage + '-inputs.json')
dest.write_text(json.dumps(report, sort_keys=True) + '\n', encoding='utf-8')
print(stage, report['files'], 'verified inputs, manifest', file_hash(dest))
