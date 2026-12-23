"""The only way to change the four-dark champion: checks the evidence, then writes the ladder row and the archive.

usage: python tools/promote.py --name HV15 --weights <path> --vs HV14 --confirm "<glob of eval_vs logs>"
         --iso <iso_swap log> --anchor "<score vs DJ gen18118 greedy>" --lever "<lever>" --license clean|DJ-derived
         --prior "<system or paper | difference | change>" --lineage "<e.g. DJ18118 + ft(DJ move_train)>" [--note TEXT] [--dry-run [--history]]
--history (dry run only, never writes) skips the layout rule so the gate can be re-tested on pre-2026-12-22 evidence.
Refuses unless: the fresh-seed confirmation passes a sequential test (GSPRT on pair scores, H0 = 0 Elo vs
H1 = +20 Elo, alpha = beta = 0.05, normal approximation; register P37), capped at 900 games, where the cap counts
as a pass only at >= 0.53; the isolation evidence passes (red line 4): either the given log ends with 0 differences
and a positive control that differs every time, or ops/isolation_cache.json holds a pass for the same inference-code
and input-config hash (tests/p3b/eval_vs.py, bench0b.py, iso_swap.py + history length + capture counts); and an
external-anchor score is given; and every confirmation game was dealt from the held-out human layouts (user ruling
EVAL-human-layouts). Weights are hashed into the record.
"""
import argparse
import glob
import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path

from safe_file import write_json

ROOT = Path(__file__).resolve().parent.parent


def confirm_score(pattern):
    games, seeds = [], set()
    for path in sorted(glob.glob(pattern)):
        for line in open(path, encoding='utf-8', errors='replace'):
            if line.startswith('{"pair"'):
                games.append(json.loads(line)['score'])
        seeds.add(Path(path).name)
    pairs = [(games[i] + games[i + 1]) / 2 for i in range(0, len(games) - 1, 2)]
    if len(pairs) < 2:
        return None
    return dict(games=len(games), score=statistics.mean(pairs), se=statistics.stdev(pairs) / math.sqrt(len(pairs)),
                files=len(seeds), llr=round(gsprt(pairs), 3))


HUMAN_EVAL = ROOT / 'data/derived/layouts-dj/human-eval.json'


def layout_error(pattern):
    """'' only if every confirmation game was dealt from the held-out human layouts: eval_dj.py --layouts writes the
    pool's hash on each game row. Rows without the field are random-layout games from before 2026-12-22."""
    want = hashlib.sha256(HUMAN_EVAL.read_bytes()).hexdigest()[:12]
    seen = {json.loads(line).get('layouts', 'random') for path in glob.glob(pattern)
            for line in open(path, encoding='utf-8', errors='replace') if line.startswith('{"pair"')}
    return '' if seen == {want} else (f'confirmation must be played on the held-out human layouts ({HUMAN_EVAL.name}, '
                                      f'{want}); found {sorted(seen) or "no games"}')


def selftest_layouts():
    """Held-out human rows pass; random, unlabelled, mixed and empty logs are refused."""
    import tempfile
    want = hashlib.sha256(HUMAN_EVAL.read_bytes()).hexdigest()[:12]
    good, rand, old = [dict(pair=0, score=1.0, **x) for x in ({'layouts': want}, {'layouts': 'random'}, {})]
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / 'x.log'
        for rows, ok in (([good, good], True), ([rand], False), ([old], False), ([good, rand], False), ([], False)):
            log.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
            if (layout_error(str(log)) == '') != ok:
                sys.exit(f'layout selftest failed on {rows}')


ISO_CODE = ['tests/p3b/eval_vs.py', 'tests/p3b/bench0b.py', 'tests/p3b/iso_swap.py']


def gsprt(pairs, elo0=0.0, elo1=20.0):
    """Log-likelihood ratio of H1 vs H0 for the mean pair score (normal approximation)."""
    s0 = 1 / (1 + 10 ** (-elo0 / 400))
    s1 = 1 / (1 + 10 ** (-elo1 / 400))
    n = len(pairs)
    m = statistics.mean(pairs)
    var = max(statistics.pvariance(pairs), 1e-6)
    return n * (s1 - s0) * (2 * m - s0 - s1) / (2 * var)


def iso_key(weights):
    import torch
    cfg = torch.load(weights, map_location='cpu', weights_only=False).get('config', {})
    h = hashlib.sha256()
    for f in ISO_CODE:
        h.update((ROOT / f).read_bytes())
    h.update(json.dumps({k: cfg.get(k) for k in ('history_length', 'use_capture_counts')}, sort_keys=True).encode())
    return h.hexdigest()


def iso_result(path):
    last = None
    for line in open(path, encoding='utf-8', errors='replace'):
        if line.startswith('{') and '"stage": "iso_swap"' in line:
            last = json.loads(line)
    return last


def main():
    ap = argparse.ArgumentParser()
    for k in ('name', 'weights', 'vs', 'confirm', 'iso', 'anchor', 'lever', 'license', 'prior', 'lineage'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--note', default='')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--history', action='store_true')
    a = ap.parse_args()
    if a.history and not a.dry_run:
        ap.error('--history needs --dry-run')
    errors = []
    c = confirm_score(a.confirm)
    accept = math.log((1 - 0.05) / 0.05)
    if not a.history and layout_error(a.confirm):
        errors.append(layout_error(a.confirm))
    if not c:
        errors.append('no confirmation games found')
    elif c['llr'] < accept and not (c['games'] >= 900 and c['score'] >= 0.53):
        errors.append(f'sequential test not passed: LLR {c["llr"]} < {accept:.2f} after {c["games"]} games '
                      f'(score {c["score"]:.4f}); keep playing fresh seeds up to 900 games')
    cache_path = ROOT / 'ops/isolation_cache.json'
    cache = json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.is_file() else {}
    key = iso_key(a.weights) if Path(a.weights).is_file() else None
    iso = cache.get(key) if a.iso == 'cache' else (iso_result(a.iso) if Path(a.iso).is_file() else None)
    if not iso:
        errors.append('no isolation evidence: run tests/p3b/iso_swap.py (no cached pass for this code/config hash)')
    elif iso['differences'] != 0 or not iso.get('control') or iso.get('control_differences') != iso.get('control'):
        errors.append(f'isolation failed or lacks a positive control: {iso}')
    elif key and a.iso != 'cache':
        cache[key] = iso
        write_json(cache_path, cache)
    if a.license not in ('clean', 'DJ-derived'):
        errors.append('license must be clean or DJ-derived')
    if not Path(a.weights).is_file():
        errors.append('weights not found')
    if errors:
        sys.exit('PROMOTION REFUSED:\n' + '\n'.join(errors))
    sha = hashlib.sha256(Path(a.weights).read_bytes()).hexdigest()
    elo = round(400 * math.log10(c['score'] / (1 - c['score'])), 1)
    row = dict(date=time.strftime('%Y-%m-%d'), candidate=a.name, vs=a.vs, gain=elo, unit='Elo', promoted=True, lever=a.lever,
               mode='four-dark', layout_protocol='held-out human layouts, DJ referee (v3)', rule_hash='v3', anchor=a.anchor,
               lineage=a.lineage, prior=a.prior, note=f'confirm {c["games"]} games {c["score"]:.4f}+-{c["se"]:.4f}; isolation {iso["differences"]}/'
               f'{iso["compared"]}, control {iso["control_differences"]}/{iso["control"]}; {a.note}')
    final = dict(schema=f'{a.name}-1', name=a.name, promoted=row['date'], replaces=a.vs, license_tag=a.license,
                 player=dict(weights=a.weights, weights_sha256=sha), evidence=dict(confirm=a.confirm, confirm_result=c,
                 isolation=iso, external_anchor=a.anchor), prior=a.prior, note=a.note)
    if a.dry_run:
        print(json.dumps(row, ensure_ascii=False, indent=1))
        return
    out = ROOT / 'archive/lab' / a.name.lower()
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'final.json', final)
    with open(ROOT / 'ops/ladder.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    print(f'{a.name} promoted: {c["score"]:.4f} over {c["games"]} games (+{elo} Elo); archive {out / "final.json"}')


if __name__ == '__main__':
    main()
