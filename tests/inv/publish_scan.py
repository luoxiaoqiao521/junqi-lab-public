"""Check the two publishing scan paths with synthetic text and terms."""

from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import publish_check


def scan_both(blobs, terms, rg):
    with patch.dict(os.environ, JUNQI_RG=''), patch.object(shutil, 'which', return_value=None):
        python_only = publish_check.find_terms(blobs, terms)
    if not rg:  # ripgrep is optional; without it only the Python engine (the single match rule) is checked
        return python_only, python_only
    with patch.dict(os.environ, JUNQI_RG=rg):
        filtered = publish_check.find_terms(blobs, terms)
    return python_only, filtered


def bom_regressions(root, rg):
    blobs = root / 'bom'
    blobs.mkdir()
    denylist = root / 'terms.txt'
    name = 'synthetic.txt'
    for term, expected in [('甲', {}), ('甲乙', {name: Counter({'甲乙': 1})})]:
        text = ('\ufeff' + term).encode('utf-8')
        (blobs / name).write_bytes(text)
        denylist.write_bytes(text + b'\n')
        with patch.object(publish_check, 'DENYLIST', denylist):
            terms = publish_check.denylist()
        python_only, filtered = scan_both(blobs, terms, rg)
        assert python_only == filtered == expected, 'BOM term changed publishing matches'


def smallest_text(root, contents, terms, rg):
    case = root / 'isolated'
    case.mkdir()
    file = case / 'synthetic.txt'

    def disagrees(text):
        file.write_bytes(text.encode('utf-8'))
        python_only, filtered = scan_both(case, terms, rg)
        return python_only != filtered

    if not disagrees(contents):
        return contents
    width = len(contents) // 2
    while width:
        for start in range(0, len(contents), width):
            shorter = contents[:start] + contents[start + width:]
            if disagrees(shorter):
                contents = shorter
                break
        else:
            width //= 2
    return contents


def randomized_text(root, rg, cases):
    blobs = root / 'random'
    blobs.mkdir()
    terms = ['TAG_A', '合成', '甲A']
    tokens = ['乙TAG_A甲', 'aTAG_A', 'TAG_A_', '合成', '甲A', '，', '.', '\n', '\r\n', '甲']
    rng = random.Random(4103)
    for start in range(0, cases, 100):
        lines = [''.join(rng.choices(tokens, k=12)) for _ in range(min(cases - start, 100))]
        (blobs / f'{start:05d}.txt').write_bytes('\n'.join(lines).encode('utf-8'))
    python_only, filtered = scan_both(blobs, terms, rg)
    left = json.dumps(python_only, sort_keys=True).encode('utf-8')
    right = json.dumps(filtered, sort_keys=True).encode('utf-8')
    if left != right:
        name = next(name for name in sorted(python_only.keys() | filtered.keys())
                    if python_only.get(name) != filtered.get(name))
        contents = (blobs / name).read_bytes().decode('utf-8')
        raise AssertionError(f'publish mismatch, seed 4103, synthetic text={smallest_text(root, contents, terms, rg)!a}')
    assert python_only, 'seed 4103 generated no publishing matches'
    return sha256(left).hexdigest()


def verify(cases=10_000):
    rg = os.environ.get('JUNQI_RG') or shutil.which('rg')
    if not rg:
        print('NOTE publish engine comparison skipped: ripgrep not installed (optional tool); Python engine still checked')
    with TemporaryDirectory(prefix='junqi-inv-publish-') as folder:
        root = Path(folder)
        bom_regressions(root, rg)
        digest = randomized_text(root, rg, cases)
    print(f'PASS publish BOM cases=2 random texts={cases} sha256={digest}')


if __name__ == '__main__':
    verify()
