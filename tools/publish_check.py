"""Pre-push privacy guard (AGENTS.md red lines 3, 4, 8; docs/PUBLISHING.md).

Scans every blob reachable from the refs being pushed (history, not just HEAD), because a push uploads history.
Fails on forbidden paths and on terms from the local, never-committed denylist data/private/publish_denylist.txt.
ASCII terms match as whole words only (a name inside a longer identifier is not a name); other terms (Chinese)
match as substrings. Prints paths and counts only, never the matched terms.

usage: python tools/publish_check.py [--repo PATH] [REF ...]   (default: this repo, all branches and tags)
       python tools/publish_check.py --allow-private-source [REF ...]   (local self-check only)
       python tools/publish_check.py --refresh-denylist [ARCHIVE_ROOT]  (your own nicknames/accounts go in by hand)
"""
import collections, hashlib, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DENYLIST = ROOT / 'data/private/publish_denylist.txt'
ALLOWLIST = ROOT / 'data/private/publish_allowlist.txt'  # terms you confirmed are not personal
ARCHIVES = ('QIPAN', 'junq', 'Layout library')
CODE_DIRS = ('core', 'observe', 'belief', 'strategy', 'sim', 'web', 'tools', 'tests')
FORBIDDEN_PATHS = re.compile(
    r'^(data|build|dist|third_party|QIPAN|junq|Layout library|新建文件夹|四国军棋电子书教程|四暗系统教程)/'
    r'|\.(jgs|jqr|jqg|jqh|db|sqlite)$'
    r'|(^|/)(\.env|claude-login\.ps1|settings\.local\.json)$', re.I)
PRIVATE_SOURCE = re.compile(r'^private(?:/|$)', re.I)
WORD = re.compile(r'[A-Za-z0-9_]')
CLEAN = ROOT / 'build/publish-clean.txt'  # line 1: key of the denylist and of this file; then IDs of blobs scanned without a hit


def clean_blobs(terms):
    """(key, IDs already found clean). A changed denylist or matcher changes the key, and everything is scanned again."""
    key = hashlib.sha256('\0'.join(terms).encode() + Path(__file__).read_bytes()).hexdigest()
    lines = CLEAN.read_text(encoding='ascii').split() if CLEAN.is_file() else []
    return key, set(lines[1:]) if lines[:1] == [key] else set()


def remember_clean(key, ids):
    CLEAN.parent.mkdir(parents=True, exist_ok=True)
    part = CLEAN.with_name(f'{CLEAN.name}.{os.getpid()}')
    part.write_text('\n'.join([key, *sorted(ids)]) + '\n', encoding='ascii')
    os.replace(part, CLEAN)  # an interrupted run leaves the old file, never half a one


def denylist():
    if not DENYLIST.is_file():
        return []
    return [t.strip() for t in DENYLIST.read_text(encoding='utf-8-sig').splitlines() if len(t.strip()) >= 2]


def refresh_denylist(archive_root):
    stems = {f.stem.strip() for root in ARCHIVES if (archive_root / root).is_dir()
             for f in (archive_root / root).rglob('*') if f.is_file()}
    stems = {s for s in stems if len(s) >= 4 and not s.isdigit()}
    # A stem that is a whole word in our own source code is a programming word, not a personal identifier.
    code = ' '.join(f.read_text(encoding='utf-8', errors='ignore') for d in CODE_DIRS
                    for f in (ROOT / d).rglob('*') if f.is_file() and f.suffix in {'.h', '.cpp', '.py', '.js', '.ps1'})
    words = set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', code))
    allow = set(ALLOWLIST.read_text(encoding='utf-8-sig').splitlines()) if ALLOWLIST.is_file() else set()
    dropped = {s for s in stems if s in words or s in allow}
    old = set(denylist()) - dropped
    DENYLIST.parent.mkdir(parents=True, exist_ok=True)
    DENYLIST.write_text('\n'.join(sorted(old | (stems - dropped))) + '\n', encoding='utf-8')
    print(f'denylist terms: {len(old | (stems - dropped))} ({len(dropped)} generic code words or allowlisted dropped)')


def _python_scan(folder, terms, paths):
    # The single definition of a match: ASCII terms need ASCII word boundaries (so a name written directly
    # against Chinese text still counts); other terms match as substrings.
    index = collections.defaultdict(list)
    for t in terms:
        index[t[:2]].append(t)
    found = {}
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_bytes().decode('utf-8', 'replace')
        hits = collections.Counter()
        for i in range(len(text) - 1):
            for t in index.get(text[i:i+2], ()):
                end = i + len(t)
                if text.startswith(t, i) and (not t.isascii() or (
                        (i == 0 or not WORD.match(text[i-1])) and (end == len(text) or not WORD.match(text[end])))):
                    hits[t] += 1
        if hits:
            found[path.relative_to(folder).as_posix()] = hits
    return found


def find_terms(folder, terms):
    """Return {relative path: Counter(term -> occurrences)} for every file under folder."""
    rg = os.environ.get('JUNQI_RG') or shutil.which('rg')
    paths = [p for p in Path(folder).rglob('*') if p.is_file()]
    if rg and terms:  # ripgrep only narrows candidate files (substring prefilter); the match rule stays in Python
        with tempfile.TemporaryDirectory(prefix='terms-') as scratch:
            listing = Path(scratch) / 'terms'
            listing.write_text('\n'.join(terms), encoding='utf-8')
            out = subprocess.run([rg, '-F', '-l', '--no-ignore', '--hidden', '-a', '-f', str(listing), '.'],
                                 cwd=folder, capture_output=True)
            if out.returncode not in (0, 1):  # 1 = no match; anything else means files were not read, which is not "clean"
                raise SystemExit('PUBLISH CHECK FAILED: ripgrep could not scan: ' + out.stderr.decode('utf-8', 'replace')[:300])
            paths = [Path(folder) / line for line in out.stdout.decode('utf-8', 'surrogateescape').splitlines()]
    return _python_scan(folder, terms, paths)


def main():
    args = sys.argv[1:]
    if args[:1] == ['--refresh-denylist']:  # optional second arg: checkout that holds the archives
        return refresh_denylist(Path(args[1]) if len(args) > 1 else ROOT)
    allow_private = args[:1] == ['--allow-private-source']
    if allow_private:
        args = args[1:]
        if '--repo' in args:
            raise SystemExit('--allow-private-source is for the local source checkout only')
    repo = ROOT
    if args[:1] == ['--repo']:
        repo, args = Path(args[1]), args[2:]
    refs = args or ['--branches', '--tags']

    def git(*command, data=None):
        return subprocess.run(['git', *command], cwd=repo, input=data, capture_output=True, check=True).stdout

    objects = {}
    for line in git('rev-list', '--objects', *refs).decode('utf-8', 'surrogateescape').splitlines():
        oid, _, path = line.partition(' ')
        if path:
            objects.setdefault(oid, path)
    bad_paths = {p for p in objects.values() if FORBIDDEN_PATHS.search(p)}
    if not allow_private:
        # Git's blob listing can omit a second path that shares an object ID.
        changes = git('log', '--full-history', '-m', '--format=', '--name-only', '-z', *refs,
                      '--', ':(icase)private').decode('utf-8', 'surrogateescape')
        bad_paths.update(p for p in changes.split('\0') if PRIVATE_SOURCE.search(p))
    terms, hits = denylist(), {}
    if terms:
        with tempfile.TemporaryDirectory(prefix='publish-') as folder:
            key, clean = clean_blobs(terms)
            ids = [oid for oid in objects if oid not in clean]
            for start in range(0, len(ids), 500):
                batch = ids[start:start+500]
                raw = git('cat-file', '--batch', data=('\n'.join(batch)+'\n').encode())
                pos = 0
                for oid in batch:
                    header_end = raw.index(b'\n', pos)
                    kind, size = raw[pos:header_end].split()[1:3]
                    if kind == b'blob':
                        (Path(folder) / oid).write_bytes(raw[header_end+1:header_end+1+int(size)])
                    pos = header_end + 1 + int(size) + 1
            found = find_terms(folder, terms) if ids else {}
            for oid, counts in found.items():
                hits[objects[oid]] = hits.get(objects[oid], 0) + sum(counts.values())
            remember_clean(key, clean | set(ids) - found.keys())
    emails = sorted({e for e in git('log', '--format=%ae%n%ce', *refs).decode().split() if e})
    print(f'scanned blobs={len(objects)} denylist_terms={len(terms)}'
          + ('' if terms else ' (WARNING: no local denylist; only path rules checked)'))
    for p in sorted(bad_paths):
        print('FORBIDDEN PATH', p)
    for p, n in sorted(hits.items()):
        print(f'DENYLIST HIT {p} matches={n}')
    print('commit emails (become public on push):', ', '.join(emails))
    if bad_paths or hits:
        raise SystemExit('PUBLISH CHECK FAILED: remove from history before pushing (see docs/PUBLISHING.md)')
    print('PUBLISH CHECK PASS')


if __name__ == '__main__':
    main()
