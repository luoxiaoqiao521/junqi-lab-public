"""Build a throwaway public snapshot and exercise all three launcher defaults."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from parity import EVIDENCE, ROOT


def run(args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def main():
    with TemporaryDirectory(prefix='pub-', dir=EVIDENCE) as scratch:
        repo = Path(scratch) / 'snapshot'
        run([sys.executable, '-B', 'tools/publish_export.py', '--out', repo])
        tracked = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', 'HEAD'], cwd=repo,
                                          text=True).splitlines()
        if (repo / 'private').exists() or any(p.casefold().startswith('private/') for p in tracked):
            raise ValueError('private source in public snapshot')
        run(['pwsh', '-NoProfile', '-File', 'tools/build.ps1'], cwd=repo)
        engine = repo / 'build/junqi.exe'
        if subprocess.run([engine, 'has-policy', 'v3-native'], cwd=repo).returncode != 1:
            raise ValueError('unexpected private player capability in public build')
        run(['pwsh', '-NoProfile', '-File', 'tools/package.ps1'], cwd=repo)
        run([sys.executable, '-B', 'tools/check_engineering.py'], cwd=repo)
        run([sys.executable, '-B', 'tests/cw2/check_launcher.py', ROOT / 'dist/junqi-mvp',
             '--public-package', repo / 'dist/junqi-mvp'])
    print(json.dumps(dict(passed=True, private_source_absent=True, public_stub=True,
                          public_build=True, engineering=True, launcher_fallbacks=True)), flush=True)


if __name__ == '__main__':
    main()
