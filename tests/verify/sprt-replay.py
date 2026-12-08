"""Gate for tools/sprt.py: same verdicts as fixed-size panels on all past paired comparisons, fewer blocks,
and a false-gain rate under 5% on sign-flipped (null) block differences. Last line is JSON; exit code is the gate."""
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import sprt

R = ROOT / 'docs/review_inputs'
PANELS = {'T0': ('t0-calibration.jsonl', [('A', 'B'), ('A', 'C'), ('B', 'C')]),
          'T1': ('t1-live-panel.jsonl', [('certified', 'belief')]),
          'T2a': ('t2a-iteration.jsonl', [('belief', 'learned')]),
          'P0-3c': ('p0-3c-certified-paired.jsonl', [('A', 'B'), ('A', 'C'), ('B', 'C')])}


def main():
    agree = total = used = available = 0
    null_sets = []
    for name, (file, pairs) in PANELS.items():
        rows = [json.loads(line) for line in open(R / file, encoding='utf-8')]
        for profile in ('dark', 'reveal'):
            for control, candidate in pairs:
                diffs, _ = sprt.paired_blocks(rows, control, candidate, profile)
                verdict, blocks = sprt.sequential(diffs)
                fixed = sprt.fixed(diffs)[0]
                agree += (verdict == fixed) or (verdict in ('no-gain', 'undecided') and fixed != 'gain')
                total += 1
                used += blocks
                available += len(diffs)
                if name != 'P0-3c':
                    mean = sum(diffs) / len(diffs)
                    null_sets.append([d - mean for d in diffs])
    rng, trials, false_gain = Random(20261207), 0, 0
    for diffs in null_sets:
        for _ in range(500):
            sample = [d * rng.choice((-1, 1)) for d in diffs]
            rng.shuffle(sample)
            false_gain += sprt.sequential(sample)[0] == 'gain'
            trials += 1
    gates = dict(verdicts_agree=agree == total, fewer_blocks=used < available,
                 false_gain_below_5pct=false_gain / trials < 0.05)
    print(json.dumps(dict(gates=gates, comparisons=total, agree=agree, blocks_used=used,
                          blocks_available=available, null_trials=trials,
                          false_gain_rate=round(false_gain / trials, 4))))
    return 0 if all(gates.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
