"""Measure value-head calibration without modifying the frozen acting policy."""
from collections import Counter, defaultdict
from hashlib import sha256
import os
import random
from statistics import mean
import subprocess
from time import perf_counter

from serial_public_policy_generation import FROZEN_PARENT, build_generation
from serial_worker import ROOT, write_receipt


MODELS = ('half', 'training_desk_mean', 'parent', 'sparse', 'phased')


def parse_rows(output):
    train, test, cells = {}, {}, defaultdict(dict)
    updates = None
    for line in output.splitlines():
        tag, *row = line.split()
        if tag == 'VALUE_UPDATES' and updates is None:
            updates = int(row[0])
        elif tag == 'TRAIN':
            family, desk, result, plies, budget, *counts = map(int, row)
            if ((family, desk) in train or result not in (-1, 0, 1, 2) or plies <= 0 or
                    len(counts) != 3 or sum(counts) != budget or not 0 <= budget <= 3 or
                    min(counts) < 0 or (result < 0 and budget)):
                raise ValueError('malformed same-game training budget')
            train[family, desk] = result, plies, budget, counts
        elif tag == 'EVAL':
            family, desk, result, plies = map(int, row)
            if (family, desk) in test or result not in (-1, 0, 1, 2) or plies <= 0:
                raise ValueError('malformed value evaluation game')
            test[family, desk] = result, plies
        elif tag == 'PHASE':
            family, desk, phase, count = map(int, row[:4])
            errors = dict(zip(MODELS, map(float, row[4:]), strict=True))
            if (phase not in range(3) or phase in cells[family, desk] or count <= 0 or
                    any(not 0 <= loss <= 1 for loss in errors.values())):
                raise ValueError('invalid phase error')
            cells[family, desk][phase] = dict(frames=count, mse=errors)
        else:
            raise ValueError(f'unrecognized native evidence {tag}')
    desks = range(2)
    if (set(train) != {(f, d) for f in range(24) for d in desks} or
            set(test) != {(f, d) for f in range(24, 56) for d in desks} or
            set(cells) != {key for key, (result, _) in test.items() if result >= 0} or
            updates != 2*sum(r[2] for r in train.values()) or not updates):
        raise ValueError('layout split, nature of settlement or equal update count failed')
    return train, test, cells, updates


def grouped_mse(cells):
    groups = defaultdict(list)
    for (family, _), phases in cells.items():
        groups[family].append({name: mean(p['mse'][name] for p in phases.values()) for name in MODELS})
    family_mse = [{name: mean(d[name] for d in desks) for name in MODELS} for desks in groups.values()]
    overall = {name: mean(r[name] for r in family_mse) for name in MODELS}
    return family_mse, overall


def paired_interval(deltas):
    rng = random.Random(787003)
    n = len(deltas)
    draws = sorted(mean(rng.choices(deltas, k=n)) for _ in range(6000))
    return [draws[150], draws[5849]]


def audit(folder):
    started = perf_counter()
    cmd = [build_generation(folder), ROOT/'config/ruleset-selfplay.json', FROZEN_PARENT, '--value-calibration']
    run = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=110)
    train, test, cells, updates = parse_rows(run.stdout)
    grouped, overall = grouped_mse(cells)
    comparisons = {name: dict(delta=overall['phased']-overall[name],
                              interval=paired_interval([r['phased']-r[name] for r in grouped]))
                   for name in MODELS if name != 'phased'}
    outputs = [dict(family=f, desk=d, result=result, plies=plies, phases=cells.get((f, d), {}))
               for (f, d), (result, plies) in test.items()]
    phase_counts = {phase: sum(phases.get(phase, {}).get('frames', 0) for phases in cells.values())
                    for phase in range(3)}
    trained_phases = [sum(r[3][phase] for r in train.values()) for phase in range(3)]
    wins = {label: Counter(row[0] for row in rows.values()) for label, rows in (('train',train),('test',test))}
    write_receipt(folder/'evidence.json', dict(mse=overall, paired_phased=comparisons,
                  training_rows=trained_phases, evaluation_frames=phase_counts, outcomes=wins,
                  paired_update_count=updates, evaluation_families=len(grouped), evaluation=outputs,
                  training=[dict(family=f, desk=d, result=r[0], plies=r[1], budget=r[2], phased=r[3])
                            for (f, d), r in train.items()],
                  parent_sha256=sha256(FROZEN_PARENT.read_bytes()).hexdigest(),
                  seconds=round(perf_counter()-started, 3)))
    print('VALUE_MSE '+str(overall))
    print('VALUE_PAIRED '+str(comparisons))
    print('VALUE_COUNTS '+str(dict(outcomes=wins, phases=phase_counts, train_rows=trained_phases, updates=updates)))
    supported = all(c['interval'][1] < 0 for c in comparisons.values())
    refuted = any(comparisons[name]['interval'][0] > 0 for name in ('sparse', 'half'))
    print('JUNQI_RESEARCH '+('supported' if supported else 'refuted' if refuted else 'inconclusive'))
    print('JUNQI_VERDICT accepted')


if __name__ == '__main__':
    target = ROOT/'build/public-value-calibration'/os.environ['JUNQI_SERIAL_KEY']
    target.mkdir(parents=True, exist_ok=True)
    audit(target)
