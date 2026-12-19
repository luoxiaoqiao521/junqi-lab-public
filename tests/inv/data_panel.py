"""tools/datapanel.py: next batch starts after the highest bank index, batch queues pass runq's checks, ledger appends."""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory


def verify_instance(datapanel, d):
    """Only one panel: a live claim blocks a second panel; a dead claim is taken over."""
    import subprocess as sp
    datapanel.INSTANCE = d / 'panel.pid'
    assert datapanel.claim_instance(), 'first panel must get the claim'
    other = sp.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    try:
        datapanel.INSTANCE.write_text(str(other.pid))
        assert not datapanel.claim_instance(), 'a second panel must not start while the first is alive'
    finally:
        other.kill()
        other.wait()
    assert datapanel.claim_instance(), 'a claim left by a dead panel must be taken over'


def verify(root):
    sys.path.insert(0, str(root / 'tools'))
    import datapanel
    import runq
    with TemporaryDirectory(prefix='inv-panel-') as directory:
        d = Path(directory)
        datapanel.BANK, datapanel.LEDGER = d / 'bank', d / 'ledger.jsonl'
        datapanel.BANK.mkdir()
        lo, hi = datapanel.GEN['deals']
        assert datapanel.bank() == (0, lo), 'empty bank must start at the registered deal range'
        for i in (lo, lo + 3, lo + 1, hi + 5):  # an index outside the registered range is ignored
            (datapanel.BANK / f'g-{i}.bin').write_bytes(b'x')
        assert datapanel.bank() == (3, lo + 4), 'next batch must start after the highest existing index'
        saved = datapanel.ROOT
        datapanel.ROOT = d
        (d / 'build/queues').mkdir(parents=True)
        try:
            q = runq.load(datapanel.batch_queue(lo + 4, 50))
        finally:
            datapanel.ROOT = saved
        job = q['jobs'][0]
        g = datapanel.GEN
        assert datapanel.BANK_CAP <= hi - lo + 1, 'bank cap beyond the registered deal range'
        assert job['lines'] == 51 and job['cmd'][2:5] == [str(g['threads']), '--', g['exe']], job['cmd']
        assert job['cmd'][5] == 'league' and job['cmd'][-5:] == [str(lo + 4), '50', g['dir'], str(g['seed']), g['league_config']]
        assert not datapanel.champion_problems(), 'registered generator must match the current champion (latest version only)'
        verify_instance(datapanel, d)
        datapanel.log('start', target=10)
        assert json.loads(datapanel.LEDGER.read_text(encoding='utf-8'))['event'] == 'start'
    c = datapanel.bank_curve([dict(event='batch_end', time='2026-12-16T10:00:00+00:00', games=1000, bank_after=2600, minutes=12.5)])
    assert c['measured_rate'] == 4800 and c['points'] == [('2026-12-16T10:00:00+00:00', 2600)], c
    # Against the real repository: the panel must still parse the live backlog, scoreboard and queue formats.
    s = datapanel.status(20000)
    assert s['now'].startswith('**') and s['best'] != '-', 'panel cannot read the live backlog or scoreboard'
    kinds = [k for _, k in datapanel.problems()]
    assert datapanel.plan_timeline(), 'panel cannot read the backlog table (预算（分） column) for the timeline'
    datapanel.queue_eta()
    live = s  # render the window text headless from the same live status, including dead-job and warning rows
    live['running'] += [dict(queue='q', job='dead', warning='process gone'), dict(queue='q', job='w', lines=9, expected=1,
                                                                                  minutes=1.0, warning='over count')]
    assert '在跑：' in datapanel.summary_text(live, False)
    import subprocess
    for mode in ('--check',):  # the headless command-line path (--status shares status() checked above)
        r = subprocess.run([sys.executable, str(root / 'tools/datapanel.py'), mode], capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
        assert 'Traceback' not in r.stderr, f'datapanel {mode} crashed: {r.stderr[-300:]}'

    # The window runs under pythonw: a pythonw child has no console, so its git/cpu_lock children each flashed a
    # visible console (314 windows in two refreshes, 2026-12-16). Python children must use the console interpreter.
    src = (root / 'tools/datapanel.py').read_text(encoding='utf-8')
    assert '[sys.executable' not in src, 'start Python children with PY, not sys.executable'
    saved = sys.executable
    try:
        sys.executable = str(Path(saved).with_name('pythonw.exe'))
        spec = __import__('importlib.util').util.spec_from_file_location('panel_w', root / 'tools/datapanel.py')
        w = __import__('importlib.util').util.module_from_spec(spec)
        spec.loader.exec_module(w)
    finally:
        sys.executable = saved
    assert Path(w.PY).name.lower() == 'python.exe' and Path(w.PY).is_file(), f'PY under pythonw must be console python: {w.PY}'

    assert all(k in (None, 'stale_lock', 'file_done') for k in kinds)
    print('datapanel bank index, batch queue, ledger and live-format parsing checked')


if __name__ == '__main__':
    verify(Path(__file__).resolve().parents[2])
