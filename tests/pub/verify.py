"""Verify book exclusions against a committed export made from a synthetic source."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
EXCLUSIONS = (
    'docs/REPORTS/book-identity-priors.md',
    'docs/REPORTS/book-to-junqi-training.md',
    'docs/REPORTS/tutorial-rules-and-tests.md',
    'docs/REPORTS/tutorial-techniques.md',
    'docs/REPORTS/tutorial-techniques.status.json',
    'ops/BOOK_TACTICS_QUEUE.md',
    'ops/tasks/ts-tutorial-techniques.json',
    'tools/tutorial_extract.py',
    'tools/tutorial_ocr.ps1',
    'tools/tutorial_raster.py',
)
RETAINED = (
    'README.md',
    'tests/book_piece_priors.cpp',
    'tests/deadline_book_cover.h',
    'tests/deadline_book_slot.h',
)


class ExportTest(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.scratch / 'source'
        self.out = self.scratch / 'out'
        self.git(self.scratch, 'init', '-q', str(self.source))
        tools = self.source / 'tools'
        tools.mkdir()
        for name in ('publish_export.py', 'publish_check.py'):
            shutil.copy2(ROOT / 'tools' / name, tools / name)

    def git(self, repo, *args):
        return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True, text=True).stdout

    def commit_files(self, paths):
        for name in paths:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('synthetic fixture', encoding='utf-8')
        self.git(self.source, 'add', '--', *paths)
        self.git(self.source, '-c', 'user.name=junqi-lab', '-c', 'user.email=noreply@example.invalid',
                 'commit', '-qm', 'Fixture')

    def export(self):
        return subprocess.run([sys.executable, str(self.source / 'tools/publish_export.py'), '--out', str(self.out)],
                              cwd=self.source, capture_output=True, text=True)

    def test_book_files_are_omitted_from_snapshot(self):
        self.commit_files(EXCLUSIONS + RETAINED)
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PUBLISH CHECK PASS', result.stdout)
        self.assertEqual(self.git(self.out, 'ls-tree', '-r', '--name-only', 'HEAD').splitlines(), sorted(RETAINED))

    def test_unknown_book_paths_stop_before_creating_snapshot(self):
        self.commit_files(('docs/Tutorial/fixture.md', 'docs/new-book-notes.md', 'tests/BOOK_EXTRA.cpp'))
        result = self.export()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('4 unclassified book or tutorial paths', result.stderr)
        self.assertFalse(self.out.exists())

    def test_private_source_is_rejected_by_guard_and_absent_from_export(self):
        private = 'private/v3_native/player.cpp'
        self.commit_files(('README.md', private))
        guard = [sys.executable, str(self.source / 'tools/publish_check.py')]
        strict = subprocess.run(guard, cwd=self.source, capture_output=True, text=True)
        self.assertNotEqual(strict.returncode, 0)
        self.assertIn(f'FORBIDDEN PATH {private}', strict.stdout)
        local = subprocess.run([*guard, '--allow-private-source'], cwd=self.source, capture_output=True, text=True)
        self.assertEqual(local.returncode, 0, local.stderr)
        explicit = subprocess.run([*guard, '--allow-private-source', '--repo', str(self.source)],
                                  cwd=self.source, capture_output=True, text=True)
        self.assertNotEqual(explicit.returncode, 0)
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('PUBLISH CHECK PASS', result.stdout)
        self.assertFalse((self.out / 'private').exists())
        self.assertEqual(self.git(self.out, 'ls-tree', '-r', '--name-only', 'HEAD').splitlines(), ['README.md'])


if __name__ == '__main__':
    unittest.main()
