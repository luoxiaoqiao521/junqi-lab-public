"""Export a clean, pseudonymised snapshot of tracked HEAD to a separate publish repo (docs/PUBLISHING.md).

The working repo's history is never rewritten or pushed. Each export is one snapshot commit in the publish repo
under a placeholder author; no remote is added and nothing is pushed. Archive names become stable placeholders
(NAME-001 ...); the mapping stays in data/private/ of the working repo and never enters the export.
Prints counts only, never terms.

usage: python tools/publish_export.py [--out D:/junqi-lab-publish] [--archives D:/junqi-lab]
"""
import argparse, io, json, re, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

import publish_check as pc

MAPPING = pc.ROOT / 'data/private/placeholder_map.json'
AUTHOR = ['-c', 'user.name=junqi-lab', '-c', 'user.email=noreply@example.invalid']
BOOK_EXCLUSIONS = {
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
}
BOOK_CODE_EXCEPTIONS = {
    'tests/book_piece_priors.cpp',
    'tests/deadline_book_cover.h',
    'tests/deadline_book_slot.h',
}
BOOK_PATH = re.compile(r'tutorial|book[-_]', re.I)


def replace_terms(folder, mapping):
    found = pc.find_terms(folder, pc.denylist())
    terms = sorted({t for counts in found.values() for t in counts}, key=len, reverse=True)
    if not terms:
        return 0, 0
    ascii_part = '|'.join(re.escape(t) for t in terms if t.isascii())
    other_part = '|'.join(re.escape(t) for t in terms if not t.isascii())
    pattern = re.compile('|'.join(p for p in (ascii_part and rf'(?<![A-Za-z0-9_])(?:{ascii_part})(?![A-Za-z0-9_])',
                                                   other_part) if p))
    for term in sorted(t for t in terms if t not in mapping):  # deterministic numbering, independent of scan order
        mapping[term] = f'NAME-{len(mapping) + 1:03d}'
    occurrences = 0
    for rel in found:
        path = Path(folder) / rel
        text = path.read_bytes().decode('utf-8', 'surrogateescape')
        new, count = pattern.subn(lambda m: mapping[m.group(0)], text)
        path.write_bytes(new.encode('utf-8', 'surrogateescape'))
        occurrences += count
    return occurrences, len(found)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('D:/junqi-lab-publish'))
    parser.add_argument('--archives', type=Path, default=pc.ROOT)
    args = parser.parse_args()
    pc.refresh_denylist(args.archives)
    head = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=pc.ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()
    tar = subprocess.run(['git', 'archive', '--format=tar', 'HEAD'], cwd=pc.ROOT, capture_output=True, check=True).stdout
    mapping = json.loads(MAPPING.read_text(encoding='utf-8')) if MAPPING.is_file() else {}
    with tempfile.TemporaryDirectory(prefix='export-') as folder:
        with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
            public = [m for m in archive.getmembers() if not pc.PRIVATE_SOURCE.search(m.name)]
            bad = [m.name for m in public if pc.FORBIDDEN_PATHS.search(m.name)]
            if bad:
                raise SystemExit(f'EXPORT ERROR: {len(bad)} forbidden paths in tracked HEAD')
            members = [m for m in public if m.name not in BOOK_EXCLUSIONS]
            unexpected = [m.name for m in members if BOOK_PATH.search(m.name)
                          and m.name not in BOOK_CODE_EXCEPTIONS]
            if unexpected:
                raise SystemExit(f'EXPORT ERROR: {len(unexpected)} unclassified book or tutorial paths')
            archive.extractall(folder, members=members, filter='data')
        occurrences, files = replace_terms(folder, mapping)
        if pc.find_terms(folder, pc.denylist()):
            raise SystemExit('EXPORT ERROR: archive-name terms remain after replacement')
        MAPPING.parent.mkdir(parents=True, exist_ok=True)
        MAPPING.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding='utf-8')
        out = args.out
        if not (out / '.git').is_dir():
            subprocess.run(['git', 'init', '-q', '-b', 'main', str(out)], check=True)
        if subprocess.run(['git', 'remote'], cwd=out, capture_output=True, text=True).stdout.strip():
            raise SystemExit('EXPORT ERROR: publish repo has a remote; pushing is a separate, explicit user decision')
        for old in out.iterdir():
            if old.name != '.git':
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        shutil.copytree(folder, out, dirs_exist_ok=True)
    subprocess.run(['git', 'add', '-A'], cwd=out, check=True)
    committed = subprocess.run(['git', *AUTHOR, 'commit', '-q', '-m', f'Snapshot of source {head}'], cwd=out).returncode == 0
    print(f'export: {occurrences} occurrences in {files} files -> {len(mapping)} placeholders; '
          f'{"new snapshot committed" if committed else "no changes"} in {out}')
    sys.exit(subprocess.run([sys.executable, str(Path(__file__).with_name('publish_check.py')),
                             '--repo', str(out)]).returncode)


if __name__ == '__main__':
    main()
