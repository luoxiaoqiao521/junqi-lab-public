"""Run INV properties after the repository build."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import perf_counter

import brief_lint
import data_panel
import layout_replay
import lock_queue
import publish_scan
import receipt_lint
import rework_lint
import run_queue


ROOT = Path(__file__).resolve().parents[2]


def verify():
    started = perf_counter()
    rules = ROOT / 'config/ruleset-selfplay.json'
    subprocess.run([ROOT / 'build/inv_invariants.exe', rules], cwd=ROOT, check=True)
    subprocess.run([ROOT / 'build/w1_immediate_win.exe', rules, ROOT / 'config/ruleset.json'], cwd=ROOT, check=True)
    subprocess.run([ROOT / 'build/s0_tactical_search.exe', rules], cwd=ROOT, check=True)
    subprocess.run([ROOT / 'build/hb_fusion.exe', rules], cwd=ROOT, check=True)
    subprocess.run([ROOT / 'build/dp_dark_proof.exe', rules], cwd=ROOT, check=True)
    publish_scan.verify()
    rework_lint.verify()
    brief_lint.verify()
    receipt_lint.verify()
    subprocess.run(['python', ROOT / 'tools/issue_stats.py', '--check'], cwd=ROOT, check=True)
    layouts = layout_replay.layout_totals()
    digest = layout_replay.replay(ROOT)
    lock_queue.verify(ROOT)
    run_queue.verify(ROOT)
    data_panel.verify(ROOT)
    elapsed = perf_counter() - started
    assert elapsed <= 60, f'INV execution exceeded 60 seconds: {elapsed:.3f}'
    print(json.dumps({'gates': {'inv': True}, 'layout_pairs': layouts, 'golden_sha256': digest,
                      'rules_sha256': sha256(rules.read_bytes()).hexdigest(),
                      'seconds': round(elapsed, 3)}, sort_keys=True))


if __name__ == '__main__':
    verify()
