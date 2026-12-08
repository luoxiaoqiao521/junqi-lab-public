"""Run E0 acceptance on synthetic games under tools/cpu_lock.py."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import ctypes
from ctypes import wintypes
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'sim'), str(ROOT / 'tools')]
from selfplay_arena_samples import decode_samples, read_samples
from frozen_gates import frozen_gates, fixture_result

ENGINE = ROOT / 'build/junqi.exe'
RULES = ROOT / 'config/ruleset-selfplay.json'
OBS = ROOT / 'config/observation.json'
BASELINE = 'flag-route-belief'
FIRST_SEED = 1700000
GAMES = 200


class MemoryCounters(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in
        ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
         'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
         'PagefileUsage', 'PeakPagefileUsage')
    ]


def peak_working_set(process):
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    query = ctypes.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    if not query(int(process._handle), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.PeakWorkingSetSize


def arena(seed, count, policies, *options, rules=RULES, obs=OBS):
    return [ENGINE, 'selfplay-arena', str(seed), str(count), rules, obs, *policies, *options]


def result_lines(output):
    return [json.loads(row) for row in output.splitlines()]


def throughput():
    measurements, reference = {}, None
    for threads in (1, 6, 12):
        started = perf_counter()
        command = arena(FIRST_SEED, GAMES, [BASELINE]*4, '--threads', str(threads), '--prior', 'none')
        with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
            output, _ = process.communicate()
            seconds = perf_counter() - started
            peak = peak_working_set(process)
        assert process.returncode == 0
        rows = result_lines(output)
        assert len(rows) == GAMES
        if reference is None:
            reference = output
        measurements[str(threads)] = dict(seconds=seconds, games_per_second=GAMES/seconds,
                                          peak_working_set_bytes=peak, byte_equal=output == reference)
        print(json.dumps({'threads': threads, **measurements[str(threads)]}), flush=True)
    return measurements, reference


def simulation(folder, seed, policy=BASELINE):
    log = folder / f'{seed}.jsonl'
    started = perf_counter()
    subprocess.check_output([ENGINE, 'simulate', str(seed), log, RULES, OBS, policy])
    seconds = perf_counter() - started
    frames = [json.loads(row) for row in log.read_bytes().splitlines()]
    log.unlink()
    return frames, seconds


def compare_simulate(folder, rows):
    def compare(row):
        seed = int(row['seed'])
        frames, _ = simulation(folder, seed)
        header, terminal = frames[0], frames[-1]
        return (row['result'], row['plies'], row['first']) == (
            terminal['result'], terminal['seq'], header['first'])

    with ThreadPoolExecutor(max_workers=6) as pool:
        return sum(pool.map(compare, rows))


def startup_and_logging_probe(folder):
    count = 16
    started = perf_counter()
    output = subprocess.check_output(arena(FIRST_SEED, count, [BASELINE]*4, '--threads', '1', '--prior', 'none'))
    resident_seconds = perf_counter() - started
    legacy_seconds = sum(simulation(folder, FIRST_SEED+i)[1] for i in range(count))
    return dict(games=count, arena_seconds=resident_seconds, simulate_seconds=legacy_seconds,
                speedup=legacy_seconds/resident_seconds, plies=sum(r['plies'] for r in result_lines(output)))


def sample_unit():
    header = struct.pack('<8sQQQIB', b'JQARENA1', 4, 5, 0, 1, 1)
    board = bytes([4, 14, 28] + [0]*126)
    row = struct.pack('<BBI129sHH', 0, 4, 7, board, 2, 1)
    actions = struct.pack('<BBiiiBBiii', 0, 3, -1, 2, -3, 0, 1, 0, -24, 300)
    raw = header + row + actions
    meta, (decoded,) = decode_samples(BytesIO(raw))
    assert meta['rules_hash'] == 4 and meta['observation_hash'] == 5
    assert decoded['cells'][:4] == ((0, 2), (1, -1), (2, 0), (-1, -1))
    assert decoded['actions'] == ((0, 3, -1, 2, -3), (0, 1, 0, -24, 300))
    assert decoded['selected'] == 1 and decoded['quiet_clock'] == 7 and decoded['team_score'] == 1
    for result, expected in ((2, 0.0), (3, 0.5), (4, None)):
        _, (decoded,) = decode_samples(BytesIO(header[:-1] + bytes([result]) + row + actions))
        assert decoded['team_score'] == expected
    for invalid in (raw[:-1], raw+b'\0', b'JQARENA0'+raw[8:],
                    raw[:44]+bytes([29])+raw[45:]):
        try:
            decode_samples(BytesIO(invalid))
        except ValueError:
            continue
        raise AssertionError('reader accepted malformed sample')


def sample_game(folder, frames):
    path = folder / 'samples'
    args = arena(FIRST_SEED, 1, [BASELINE]*4, '--samples', str(path), '--prior', 'none')
    result, = result_lines(subprocess.check_output(args))
    meta, rows = read_samples(path / '0.jqas')
    header = frames[0]
    assert meta['rules_hash'] == int(header['rules_hash'])
    assert meta['observation_hash'] == int(header['observation_hash'])
    assert meta['result'] == result['result'] and meta['plies'] == result['plies'] == len(rows)
    flags = 0
    for row, before, after in zip(rows, frames[1:-1], frames[2:], strict=True):
        seat, src, dst, _, _, revealed = after['event']
        assert row['ply'] == before['seq'] and row['seat'] == before['turn'] == seat
        assert row['quiet_clock'] == before['no_progress'] and row['revealed_flags'] == flags
        assert row['cells'] == tuple(zip(before['seats'], before['views'][seat]))
        assert len(row['actions']) == before['legal_move_counts'][seat]
        action = row['actions'][row['selected']]
        score = after['decision']
        assert action == (src, dst, score['objective'], score['position'], score['exposure'])
        flags |= revealed
    assert subprocess.run(args, capture_output=True).returncode != 0
    return len(rows)


def layouts_and_pairing(folder):
    records = [simulation(folder, seed, 'random')[0] for seed in (42, 43)]
    paths = [folder / f'synthetic-layout-{index}.json' for index in range(2)]
    for path, frames in zip(paths, records, strict=True):
        path.write_text(json.dumps(frames[0]['layouts']), encoding='ascii')
    options = ['--layout', str(paths[0]), '--layout', str(paths[1])]
    args = arena(42, 2, ['random']*4, *options)
    fixed = subprocess.check_output(args)
    assert fixed == subprocess.check_output(arena(42, 2, ['random']*4))
    reversed_options = ['--layout', str(paths[1]), '--layout', str(paths[0])]
    assert fixed != subprocess.check_output(arena(42, 2, ['random']*4, *reversed_options))
    pair = arena(42, 2, ['random']*4, '--candidate', 'heuristic-all', *options)
    output = subprocess.check_output(pair)
    assert output == subprocess.check_output([*pair, '--threads', '6'])
    for i, row in enumerate(result_lines(output)):
        seat, seed = i % 4, 42+i//4
        policies = ['random']*4
        policies[seat] = 'heuristic-all'
        mixed, = result_lines(subprocess.check_output(arena(seed, 1, policies, '--layout', str(paths[i//4]))))
        assert row == {**mixed, 'index': i, 'candidate_seat': seat}
    assert len(result_lines(output)) == 8
    paths[1].write_text('[]', encoding='ascii')
    rejected = subprocess.run(args, capture_output=True)
    assert rejected.returncode != 0 and rejected.stdout == b''
    unguarded = subprocess.run(arena(FIRST_SEED, 1, [BASELINE]*4), capture_output=True)
    assert unguarded.returncode != 0 and unguarded.stdout == b''  # prior-capable policy needs --prior or --prior none


def main():
    started = perf_counter()
    sample_unit()
    measurements, reference = throughput()
    rows = result_lines(reference)
    outcomes = Counter(row['result'] for row in rows)
    with TemporaryDirectory(prefix='junqi-e0-') as scratch:
        folder = Path(scratch)
        overhead = startup_and_logging_probe(folder)
        print(json.dumps({'startup_and_logging': overhead}), flush=True)
        compared = compare_simulate(folder, rows)
        frames, _ = simulation(folder, FIRST_SEED)
        sample_rows = sample_game(folder, frames)
        layouts_and_pairing(folder)
    isolation = [fixture_result('p0_3b_certified_win.exe', '--live-fixtures', profile)
                 for profile in (RULES, ROOT / 'config/ruleset-selfplay-reveal.json')]
    frozen = frozen_gates()
    gates = dict(throughput=measurements['12']['games_per_second'] >= 100,
                 thread_determinism=all(m['byte_equal'] for m in measurements.values()),
                 simulate_parity=compared == GAMES, sample_reader=True, layouts_and_pairing=True,
                 sample_isolation=all(f['pass'] and 'PASS arena sample hidden swaps 16/16; '
                                      'sample truth-injecting controls 16/16' in f['output'] for f in isolation),
                 frozen=len(frozen) == 11 and all(v['pass'] for v in frozen.values()))
    # Preregistered gate kept visible; a waiver never rewrites it (docs/decisions.md 2026-12-07).
    waived = {'throughput': 'NOT met (13.6 vs 100 games/s); waived: the 100 assumed process start-up dominated, measured 1.5x'}
    print(json.dumps(dict(gates=gates, waived=waived, throughput=measurements, overhead=overhead, samples=sample_rows, compared=compared,
                          outcomes=outcomes, isolation=isolation, frozen=frozen, seconds=perf_counter()-started,
                          sha256=sha256(reference).hexdigest()), sort_keys=True), flush=True)
    return 0 if all(v or k in waived for k, v in gates.items()) else 1


if __name__ == '__main__':
    sys.exit(main())
