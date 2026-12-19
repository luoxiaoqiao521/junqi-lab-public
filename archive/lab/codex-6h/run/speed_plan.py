"""Freeze dummy weights and the timing plan before measuring any outcomes."""
import json
import random
import struct
import sys
from array import array
from pathlib import Path

tag, width = sys.argv[1], int(sys.argv[2])
assert (tag, width) in [('speed0', 32), ('speed1', 16)]
seeds, nin, h2 = 3, 129 * 24 + 17, 16
dummy = f'build/c6h/dummy-{width}.bin'
rng = random.Random(1907)
with open(dummy, 'xb') as f:
    f.write(struct.pack('<4i', seeds, nin, width, h2))
    for size, fan_in in [(nin*width, nin), (width, nin), (width*h2, width), (h2, width), (h2, h2), (1, h2)]:
        s = fan_in ** -0.5
        array('f', (rng.uniform(-s, s) for _ in range(seeds*size))).tofile(f)
    f.write(struct.pack('<6d', 1, 1, 1, 0, 0, 0))
inputs = json.loads(Path('build/c6h/speed-inputs.json').read_bytes())['sha256']
job = dict(id=tag, cmd=[f'data/derived/hv2/{tag}.exe', dummy], out=f'build/c6h/{tag}.json',
           lines=1, threads=32, env={'HV3_MODEL':'data/derived/hv3/b3-1.bin', 'HV3_KEEP':'0'},
           inputs=[dummy, f'data/derived/hv2/{tag}.build.json', *inputs])
q = dict(name=tag, c6h_block=1, question=f'Does 3x{width}x16 including LeafEnc, inference and unit mapping fit 29 us at 32-way load?',
         decides={'us <= 29':'freeze this shape for OL1', 'us > 29': 'one 20-min AVX2 attempt' if tag=='speed0' else 'GATE_SPEED_FAIL, switch to stratified diagnosis',
                  'invalid':'repair measurement only within step 0 cap, else stop OL1'},
         budget_minutes=2, threads=32, power=dict(effect=10,sd=25,n=32), jobs=[job])
Path(f'build/queues/{tag}.json').write_text(json.dumps(q, indent=2)+'\n')
