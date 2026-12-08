from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def assert_layout_total(first, second, reported_count):
    expected = len(set(first) | set(second))
    assert reported_count == expected, f'{reported_count} layouts reported, {expected} distinct'


def layout_totals():
    sequences = [()]
    for length in range(1, 4):
        sequences.extend(product(range(3), repeat=length))
    checked = 0
    for first, second in product(sequences, repeat=2):
        # Independent oracle uses membership over the complete small domain.
        expected = sum(key in first or key in second for key in range(3))
        assert_layout_total(first, second, expected)
        try:
            assert_layout_total(first, second, expected + 1)
        except AssertionError:
            checked += 1
        else:
            raise AssertionError('layout assertion accepted an inflated count')
    return checked


def replay(root):
    with TemporaryDirectory(prefix='junqi-inv-replay-') as folder:
        logs = [Path(folder) / f'seed42-{i}.jsonl' for i in range(2)]
        for log in logs:
            subprocess.run([root / 'build/junqi.exe', 'simulate', '42', log,
                            root / 'config/ruleset.json', root / 'config/observation.json', 'random'],
                           stdout=subprocess.DEVNULL, check=True)
        a, b = [log.read_bytes() for log in logs]
        assert a == b, 'random seed 42 replay was not deterministic'
        actual = sha256(a).hexdigest()
        golden = (root / 'tests/golden_seed42.sha256').read_text(encoding='ascii').strip()
        assert actual == golden, f'W1-era random replay differs from frozen seed 42: {actual}'
        return actual
