"""Provision verified, read-only local asset copies in another Git worktree."""

from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
from shutil import copyfileobj
import stat
import subprocess
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'ops/worktree-assets.json'
MAX_COPY_BYTES = 100_000_000


def git_path(root, option):
    raw = subprocess.check_output(['git', '-C', str(root), 'rev-parse',
                                   '--path-format=absolute', option])
    return Path(os.fsdecode(raw.rstrip(b'\r\n'))).resolve()


def file_hash(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def asset_path(root, relative):
    path = root
    for part in relative.split('/'):
        path /= part
        if path.is_symlink() or path.is_junction():
            raise ValueError(f'Asset path contains a link: {relative}')
    return path


def validate_copy(source, destination, relative, expected):
    if (not destination.is_file() or destination.stat().st_nlink != 1
            or destination.samefile(source) or file_hash(destination) != expected):
        raise ValueError(f'Existing destination conflicts with asset: {relative}')


def publish_copy(source, destination, expected):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with source.open('rb') as stream, NamedTemporaryFile(
            dir=destination.parent, prefix='.asset-', delete=False
        ) as staged:
            temporary = Path(staged.name)
            copyfileobj(stream, staged)
        if file_hash(temporary) != expected:
            raise ValueError(f'Source bytes changed while copying {source.name}')
        temporary.chmod(stat.S_IREAD)
        if os.name == 'nt':
            temporary.rename(destination)  # Windows refuses to replace an existing destination.
        else:
            os.link(temporary, destination)
    finally:
        if temporary is not None and temporary.exists():
            if os.name == 'nt':
                temporary.chmod(stat.S_IWRITE)
            temporary.unlink()


def provision(source_root, target_root, manifest):
    pending = []
    for relative, expected in manifest.items():
        if not re.fullmatch(r'(?:build/private|data/derived/c3-human-layout-prior)/[a-zA-Z0-9_.-]+',
                            relative) or relative.rsplit('/', 1)[-1] in ('.', '..'):
            raise ValueError(f'Invalid asset path: {relative}')
        source = asset_path(source_root, relative)
        destination = asset_path(target_root, relative)
        if not source.is_file() or source.stat().st_size > MAX_COPY_BYTES:
            raise ValueError(f'Asset missing or exceeds the copy limit: {relative}')
        if file_hash(source) != expected:
            raise ValueError(f'Frozen source hash mismatch: {relative}')
        if destination.exists():
            validate_copy(source, destination, relative, expected)
        pending.append((relative, source, destination, expected))
    for relative, source, destination, expected in pending:
        if not destination.exists():
            try:
                publish_copy(source, destination, expected)
            except FileExistsError:
                pass
        validate_copy(source, destination, relative, expected)
        destination.chmod(stat.S_IREAD)
    for relative, source, destination, expected in pending:
        if file_hash(source) != expected or file_hash(destination) != expected:
            raise ValueError(f'Asset hash mismatch after provisioning: {relative}')
    return {'files': len(pending), 'bytes': sum(path.stat().st_size for _, _, path, _ in pending),
            'sha256': manifest}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('worktree', type=Path)
    target = parser.parse_args().worktree.resolve()
    try:
        if (target == ROOT or git_path(target, '--show-toplevel') != target
                or git_path(target, '--git-common-dir') != git_path(ROOT, '--git-common-dir')):
            raise ValueError('Target must be another worktree root of this repository')
        manifest = json.loads(MANIFEST.read_bytes())
        subprocess.run(['git', '-C', str(target), 'check-ignore', '-q', 'build/private/grandmaster_v3.py'],
                       check=True)
        subprocess.run(['git', '-C', str(target), 'check-ignore', '-q',
                        'data/derived/c3-human-layout-prior/book.bin'], check=True)
        print(json.dumps(provision(ROOT, target, manifest)))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'ASSET ERROR: {error}\n')


if __name__ == '__main__':
    main()
