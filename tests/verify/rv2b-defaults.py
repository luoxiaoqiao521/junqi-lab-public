"""Exercise the packaged live defaults and byte-compare the historical entry points."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from frozen_gates import AUDIT_SHA, observed_golden
from integration import AUDIT_BASELINE, AUDIT_POLICIES, compare_audits, decision_audit

PACKAGE = ROOT / 'dist/junqi-mvp'
PROFILES = ('ruleset-cw-v2.json', 'ruleset-selfplay-cw-v2.json')
FOUR = ('9303530919967508622', '16911164571526809060')
SINGLE = ('16911167870061693693', '15040495200562725919')
REVEAL = 'marshal_death.reveal_flag'


def launch(*options):
    with TemporaryDirectory() as scratch:
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                        '-File', PACKAGE / 'start-mvp.ps1', '-Seed', '42', '-NoOpen', '-RunDirectory', scratch,
                        *options], cwd=PACKAGE, stdout=subprocess.DEVNULL, check=True, timeout=180)
        log, = Path(scratch).glob('*/game.jsonl')
        assert log.with_name('index.html').is_file() and log.with_name('demo.js').stat().st_size
        return log.read_bytes()


def live(mode, practice):
    data = launch('-Mode', mode, *([] if practice else ['-Policy', 'random']))
    header = json.loads(data.split(b'\n', 1)[0])
    profile = json.loads((ROOT / 'config' / PROFILES[practice]).read_bytes())
    observation = json.loads((ROOT / 'config/observation-reveal.json').read_bytes())
    if practice:
        profile['id'] = 'flag-practice-1'
        profile['evidence'][REVEAL] = 'user_defined_offline_practice'
        observation['id'] = 'four-dark-flag-practice-1'
    if mode == 'single-dark':
        profile.update(id='single-dark-derived-1', players=2, teams=[[0], [2]])
    if mode in ('four-dual', 'four-full'):
        observation.update(ally_visibility='all', enemy_identity_visible=mode == 'four-full', id=mode + '-derived-1')
    assert header['rules'] == profile and header['observation'] == observation, mode
    assert (header.get('match') == 'single-dark') == (mode == 'single-dark')
    expected = SINGLE if mode == 'single-dark' else FOUR
    assert header['rules_hash'] == expected[practice], mode
    return dict(rules_hash=header['rules_hash'], observation_hash=header['observation_hash'],
                policy=header.get('policy', 'random'), log_sha256=sha256(data).hexdigest())


def synthetic_archive(game):
    # Encode two native seed-42 moves and a stop. No human records or external files.
    header, initial, one, two = map(json.loads, game.splitlines()[:4])
    raw = bytearray(442)
    raw[:10] = b'QQGame JQS'
    raw[26] = 3
    for seat in range(4):
        block = 60 + 88 * ((seat + 3) % 4)
        raw[block - 28] = seat
        for i, rank in enumerate(initial['truth'][30 * seat:30 * (seat + 1)]):
            if rank >= 0:
                raw[block + 5 * (i // 5) + 4 - i % 5] = rank + 2 if rank < 3 else 16 - rank
    for start, frame in [(412, one), (422, two)]:
        _, src, dst, outcome, eliminated, revealed = frame['event']
        assert not (eliminated or revealed)
        raw[start:start + 2] = bytes([95, outcome])
        for offset, node in [(2, src), (4, dst)]:
            x, y, _ = header['nodes'][node]
            raw[start + offset:start + offset + 2] = bytes([x, 16 - y])
    raw[432:437] = bytes([245, 5, 0, 1, 255])
    return raw


def historical(golden):
    # Byte fingerprints from cba2220, Windows PowerShell as used by Start-MVP.cmd.
    ordinary = launch('-Direction', 'ccw', '-Policy', 'random')
    with TemporaryDirectory() as folder:
        tape = Path(folder) / 'synthetic.bin'
        tape.write_bytes(synthetic_archive(ordinary))
        games = dict(ccw=ordinary, ccw_practice=launch('-Direction', 'ccw', '-Policy', 'flag-route'),
                     archive_file=launch('-ArchiveFile', tape), archive_qq=launch('-ArchiveQQ'),
                     archive_reveal=launch('-ArchiveFlagReveal'))
    hashes = {key: sha256(data).hexdigest() for key, data in games.items()}
    assert hashes == dict(ccw=golden,
                          ccw_practice='1b572911817d0023f29e9c9d71c49478963fd7284bf06b29a8f33b68c1fe6276',
                          archive_file='852f5a1157217eaaf04836f1faadad07cdb78402ecabed93fd73455576742660',
                          archive_qq='7e11163aa5e6c451b3fbfdec575a120df12084a5bbcb21f3bf6d86e40c63258a',
                          archive_reveal='574e945f8d02d1d47597df5b84bc017e3d5db2cb02ec162c9b693995b8a9f9c9'), hashes
    return hashes


def check_package():
    hashes = {}
    for name in (*PROFILES, 'observation-reveal.json'):
        data = (PACKAGE / 'config' / name).read_bytes()
        assert data == (ROOT / 'config' / name).read_bytes()
        hashes[name] = sha256(data).hexdigest()
    for level, name in enumerate(PROFILES, 1):
        data = subprocess.check_output([PACKAGE / 'junqi.exe', 'ladder', '--level', str(level), '--generate',
                                        '100', '--seed', '42'], cwd=PACKAGE, timeout=60)
        rows = list(map(json.loads, data.splitlines()))
        assert len(rows) == 100 and all(r['passed'] and r['rules'] == 'config/' + name and
                                        r['rules_hash'] == FOUR[level - 1] for r in rows)
        hashes[f'ladder_{level}'] = sha256(data).hexdigest()
    return hashes


def main():
    base = 'cba2220'
    callers = subprocess.check_output(['git', 'grep', '-l', '-E', r'ruleset(-selfplay)?-cw\.json', base,
                                       '--', 'sim', 'tools', 'tests', 'config', 'web'], cwd=ROOT, text=True)
    frozen = {line.split(':', 1)[1] for line in callers.splitlines()} - {
        'sim/ladder.h', 'tools/package.ps1', 'tools/check_engineering.py'}
    subprocess.run(['git', 'diff', '--quiet', base, '--', *sorted(frozen), 'config', 'tests/golden_seed42.sha256',
                    'docs/review_inputs/c1-audit-baseline.jsonl', 'tests/verify/fx-v3-full-proof.py'],
                   cwd=ROOT, check=True)
    package = check_package()
    modes = ('four-dark', 'four-dual', 'four-full', 'single-dark')
    practice = {mode: live(mode, True) for mode in modes}
    normal = {mode: live(mode, False) for mode in modes}
    golden = observed_golden()
    assert golden == (ROOT / 'tests/golden_seed42.sha256').read_text().strip()
    controls = historical(golden)
    audit = compare_audits(AUDIT_BASELINE.read_bytes(), {p: decision_audit(p) for p in AUDIT_POLICIES})
    assert audit == AUDIT_SHA['C1']
    print(json.dumps(dict(gates=dict(historical_inputs=True, package=True, ladder=True, practice=True, normal=True,
                                     ccw_and_archive=True, golden=True, c1=True), frozen_callers=len(frozen),
                          package_sha256=package, practice=practice, normal=normal, controls_sha256=controls,
                          golden_sha256=golden, c1_sha256=audit), sort_keys=True))


if __name__ == '__main__':
    main()
