"""Exercise the state CLI against real, disposable Git history."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import state


class StateGate(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix='junqi-state-gate-')))
        self.task = self.root / 'ops/tasks/fixture.json'
        self.snapshot = self.root / state.SNAPSHOT_PATH
        self.git('init', '-q', '-b', 'main')
        self.task.parent.mkdir(parents=True)
        (self.root / 'docs').mkdir()
        (self.root / 'ops/progress.json').write_text(
            '{"current":"prior","status":"verified","receipt":"prior.md"}', encoding='utf-8')
        (self.root / 'docs/BACKLOG.md').write_text(
            '## 1. P0 Queue\n\n### P0-3 First\n', encoding='utf-8')
        self.commit('base', 'ops/progress.json', 'docs/BACKLOG.md')
        baseline = self.git('rev-parse', 'HEAD')
        self.write_task(baseline)
        self.commit('open scope', self.task.relative_to(self.root))
        self.enterContext(patch.multiple(state, ROOT=self.root, SNAPSHOT=self.snapshot,
                                         C_SERIES_BASE=baseline))
        self.enterContext(patch.object(state, 'frozen_checks', return_value={
            'golden_seed42_sha256': state.frozen('golden', 'golden'),
            'c1_audit_sha256': state.frozen('c1', 'c1'),
            'c2_no_prior_audit_sha256': state.frozen('c2', 'c2'),
            'c5_four_dark_plies': state.frozen(state.PLY_BASELINE, state.PLY_BASELINE),
        }))
        self.assert_cli('--write', 0, 'WROTE')

    def git(self, *args):
        return subprocess.check_output([
            'git', '-c', 'user.name=State Test', '-c', 'user.email=state-test@example.invalid',
            '-c', 'commit.gpgSign=false', '-c', 'core.autocrlf=false', *args,
        ], cwd=self.root, stderr=subprocess.PIPE, text=True, encoding='utf-8').strip()

    def commit(self, message, *paths):
        self.git('add', '--', *paths)
        self.git('commit', '-qm', message)

    def write_task(self, baseline):
        self.task.write_text(json.dumps({'id': 'fixture', 'baseline': baseline}), encoding='utf-8')

    def assert_cli(self, mode, expected_exit, message):
        stdout, stderr = StringIO(), StringIO()
        with patch.object(sys, 'argv', ['state.py', mode]), redirect_stdout(stdout), redirect_stderr(stderr):
            if expected_exit:
                with self.assertRaises(SystemExit) as raised:
                    state.main()
                self.assertEqual(raised.exception.code, expected_exit)
                self.assertIn(message, stderr.getvalue())
            else:
                state.main()
                self.assertIn(message, stdout.getvalue())

    def test_snapshot_at_current_main_passes(self):
        self.assert_cli('--check', 0, 'PASS')

    def test_main_snapshot_commits_pass(self):
        content = self.snapshot.read_bytes()
        self.commit('commit generated state on main', state.SNAPSHOT_PATH)
        self.assert_cli('--check', 0, 'PASS')
        self.snapshot.write_bytes(content + b'\n')
        self.commit('change only state', state.SNAPSHOT_PATH)
        self.snapshot.write_bytes(content)
        self.commit('restore canonical state', state.SNAPSHOT_PATH)
        self.assert_cli('--check', 0, 'PASS')

    def test_unrelated_commit_fails(self):
        saved = json.loads(self.snapshot.read_bytes())
        saved['main_sha'] = self.git('commit-tree', 'HEAD^{tree}', '-m', 'unrelated')
        self.snapshot.write_text(state.encode_snapshot(saved), encoding='utf-8')
        self.assert_cli('--check', 1, 'ops/state.json is stale')

    def test_annotated_tag_sha_is_not_a_commit(self):
        saved = json.loads(self.snapshot.read_bytes())
        self.git('tag', '-am', 'tag pointing to the recorded commit', 'old-main')
        self.commit('commit generated state', state.SNAPSHOT_PATH)
        saved['main_sha'] = self.git('rev-parse', 'refs/tags/old-main')
        self.snapshot.write_text(state.encode_snapshot(saved), encoding='utf-8')
        self.assert_cli('--check', 1, 'ops/state.json is stale')

    def test_changed_frozen_value_fails_after_snapshot_commit(self):
        self.commit('commit generated state', state.SNAPSHOT_PATH)
        saved = json.loads(self.snapshot.read_bytes())
        saved['frozen']['c5_four_dark_plies']['actual']['flag-route'] += 1
        self.snapshot.write_text(state.encode_snapshot(saved), encoding='utf-8')
        self.assert_cli('--check', 1, 'ops/state.json is stale')

    def test_changed_task_baseline_fails(self):
        self.commit('commit generated state', state.SNAPSHOT_PATH)
        self.write_task(self.git('rev-parse', 'HEAD'))
        self.assert_cli('--check', 1, 'ops/state.json is stale')

    def test_panel_manifest_changes_fail_check_and_write(self):
        actual_root = Path(__file__).resolve().parents[1]
        paths = {key: (self.root / path, (actual_root / path).read_bytes())
                 for key, (path, _) in state.PANEL_SEEDS.items()}
        for temporary, content in paths.values():
            temporary.write_bytes(content)
        with patch.object(state, 'frozen_checks', side_effect=state.panel_seed_checks):
            self.assert_cli('--write', 0, 'WROTE')
            self.assert_cli('--check', 0, 'PASS')
            for key, (temporary, content) in paths.items():
                with self.subTest(key=key):
                    first = json.loads(content)[0]
                    temporary.write_bytes(content.replace(str(first).encode('ascii'),
                                                          str(first - 1).encode('ascii'), 1))
                    self.assert_cli('--check', 1, key)
                    self.assert_cli('--write', 1, key)
                    temporary.write_bytes(content)
            self.assert_cli('--check', 0, 'PASS')

    def test_mixed_commit_fails(self):
        other = 'docs/side.md'
        path = self.root / other
        path.write_text('unrelated change\n', encoding='utf-8')
        self.commit('commit state and another file together', state.SNAPSHOT_PATH, other)
        self.assert_cli('--check', 1, 'ops/state.json is stale')
        path.unlink()
        self.commit('remove the other file again', other)
        self.assert_cli('--check', 1, 'ops/state.json is stale')

    def test_side_history_with_other_file_fails(self):
        self.commit('commit generated state', state.SNAPSHOT_PATH)
        self.git('switch', '-c', 'side')
        other = 'docs/side.md'
        (self.root / other).write_text('merged side history\n', encoding='utf-8')
        self.commit('side change', other)
        self.git('switch', 'main')
        self.git('merge', '--no-ff', '-s', 'ours', '-qm', 'merge without taking changes', 'side')
        self.assert_cli('--check', 1, 'ops/state.json is stale')


if __name__ == '__main__':
    unittest.main()
