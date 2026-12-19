"""C2 offline pipeline on the frozen B7 engine (tests/b7/fie), double-open.

  raw <name>...        dump shards with build/c2/d1.exe (names: tr, cal, dev)
  member <label>       fit one member (seed1, seed2, control) on tr; predict cal and dev
  fit                  run the three members in parallel (subprocesses)
  card                 calibrate on cal (frozen b7 grid, simultaneous bound), vote, score dev vs b3-0
  export               net.bin + parity.bin (192 dev roots) for the native port

Run every stage through tools/cpu_lock.py. Labels are read only by cache.Part (training/scoring).
"""
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIE = REPO / 'tests/b7/fie'
sys.path.insert(0, str(FIE))
BASE = Path('D:/junqi-lab/build/c2')
RAW = BASE / 'raw'
OUT = BASE / 'fit'
B30 = REPO / 'data/derived/hv3/b3-0.bin'
B30_SHA = '5c6699b77251ab8423bbdafd1ef2f923978dde5be3fe4250d647ac893d52d111'
PY = 'D:/junqi-lab/build/venv-train/Scripts/python.exe'

PARTS = {'tr': ('g3', 3900, 5500), 'cal': ('g3', 3500, 3900), 'dev': ('c2d', 13500, 13900)}
ROLE = {'train': 'tr', 'cal': 'cal', 'dev': 'dev'}
CFG = dict(route='A', d=64, epochs=6, batch=128, lr=.0025, project_steps=12)  # b7 a01 / a01n4600
THREADS = 10


def sha(path):
    with Path(path).open('rb') as f:
        return sha256(f.read()).hexdigest()


def patch_cache():
    import cache
    cache.BASE = BASE
    cache.RAW = RAW

    def checked_split(parts, role):
        assert parts == [ROLE[role]], (parts, role)
        m = json.loads((RAW / (parts[0] + '.json')).read_bytes())
        group, a, b = PARTS[parts[0]]
        assert (m['group'], m['first'], m['end']) == (group, a, b)
        return b - a
    cache.checked_split = checked_split
    return cache


def record_hash(group, first, end):
    h = sha256()
    for i in range(first, end):
        h.update(bytes.fromhex(sha(REPO / 'data/derived/hv2' / group / f'g-0-{i}.bin')))
    return h.hexdigest()


def raw(names):
    exe = BASE / 'd1.exe'
    assert sha(B30) == B30_SHA
    assert sha(exe) == json.loads((BASE / 'd1.build.json').read_bytes())['exe']
    RAW.mkdir(exist_ok=True, parents=True)
    for name in names:
        group, first, end = PARTS[name]
        prefix = RAW / name
        source = record_hash(group, first, end)
        t = time.time()
        card = json.loads(subprocess.check_output([exe, B30, prefix, group, str(first), str(end), '32'], cwd=REPO,
                                                  timeout=1800, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
        assert card['prefix'] and card['move_bytes'] == 2 and min(card['thirds']) > 0
        assert card['games'] == end - first and card['games_missing_third'] == 0
        assert card['hv3'] < card['hv1'], 'b3-0 positive control failed'
        card.update(first=first, end=end, group=group, input_hash=source, exe=sha(exe), seconds=time.time() - t,
                    hashes={e: sha(prefix.with_suffix('.' + e)) for e in ['x', 'keys', 'events', 'y', 'geo']})
        with prefix.with_suffix('.json').open('x') as f:
            json.dump(card, f, indent=1)
        print(json.dumps({k: v for k, v in card.items() if k != 'hashes'}), flush=True)


def member(label):
    import numpy as np
    import torch
    cache = patch_cache()
    import train as T
    from nets import model
    torch.set_num_threads(THREADS)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    folder = OUT / label
    folder.mkdir(parents=True, exist_ok=False)
    control = label == 'control'
    gen = torch.Generator().manual_seed(93480121) if control else None
    seed = 1 if control else int(label[4:])
    torch.manual_seed(seed)
    t = time.time()
    tr = cache.Data(['tr'], 'train')
    norm = tr.normalization()
    net = model(CFG, tr.dim)
    history = T.fit(CFG, net, tr, norm, seed, gen)
    net.eval()
    torch.save(dict(state=net.state_dict(), mean=norm[0], scale=norm[1], stock=tr.stock, dim=tr.dim, seed=seed,
                    route=CFG['route'], d=CFG['d'], steps=CFG['project_steps']), folder / 'model.pt')
    result = dict(label=label, seed=seed, history=history, fit_seconds=time.time() - t)
    for part, role in (('cal', 'cal'), ('dev', 'dev')):
        pred, nll, drift = T.evaluate(CFG, net, norm, cache.Data([part], role), gen, True)
        np.save(folder / f'{part}.npy', pred)
        result[part] = dict(nll=nll, drift=drift)
    result['train_nll'] = T.evaluate(CFG, net, norm, tr, gen)
    with (folder / 'metrics.json').open('x') as f:
        json.dump(result, f, indent=1)


def fit():
    cache = patch_cache()
    t = time.time()
    cache.prepare(['tr', 'cal', 'dev'])
    print(json.dumps(dict(stage='features', seconds=time.time() - t)), flush=True)
    env = dict(os.environ, OMP_NUM_THREADS=str(THREADS), MKL_NUM_THREADS=str(THREADS), PYTHONDONTWRITEBYTECODE='1')
    procs = [(label, subprocess.Popen([PY, '-B', __file__, 'member', label], env=env, stdin=subprocess.DEVNULL,
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)))
             for label in ('seed1', 'seed2', 'control')]
    bad = [label for label, p in procs if p.wait()]
    assert not bad, bad
    print(json.dumps(dict(stage='fit', seconds=time.time() - t)), flush=True)


def evaluate(keys, live, moved, y, prob):
    import numpy as np
    from metrics import distribution
    root, token = np.where(live)
    assert prob.shape == (len(root), 12)
    loss, errors, ece = distribution(prob, y[live])
    count = np.bincount(root, minlength=len(keys))
    agg = lambda x: np.bincount(root, weights=x, minlength=len(keys))
    assert not np.any(token // 25 == 1), 'partner rows hidden in double-open'
    take = moved[live] > 0
    late = keys[root, 1] * 3 >= keys[root, 3] * 2
    out = {'piece': (count, agg(loss)), 'decision': ((count > 0).astype(int), agg(loss) / count.clip(min=1))}
    for name, m in (('division+', y[live] >= 9), ('moved', take), ('unmoved', ~take), ('last_third', late)):
        out[name] = (agg(m), agg(m * loss))
    return out, agg(errors), ece


def score(keys, live, moved, y, candidate, base):
    from metrics import paired
    g = keys[:, 0]
    a, err, ece = evaluate(keys, live, moved, y, candidate)
    b, old, old_ece = evaluate(keys, live, moved, y, base)
    vs = dict(confident_errors=int(old.sum()), ece=old_ece)
    for name, (w, loss) in a.items():
        u, z = b[name]
        assert (w == u).all()
        v = paired(g, w, z - loss)
        v.update(baseline=float(z.sum() / w.sum()), nll=float(loss.sum() / w.sum()))
        vs[name] = v
    vs['error_change'] = paired(g, __import__('numpy').ones(len(g)), err - old)
    return dict(confident_errors=int(err.sum()), ece=ece, vs=vs)


def calibrate(cal, pred):
    """calibration.fit with the C2 calibration block (same grid, same simultaneous bound)."""
    import numpy as np
    import torch
    import calibration as C
    a = cal.parts[0]
    lo, hi = PARTS['cal'][1:]
    assert set(a.keys[:, 0].tolist()) == set(range(lo, hi)) and hi - lo == 400
    live = a.live
    y = a.y[live]
    base = a.p[live]
    q = torch.from_numpy(pred)
    assert q.shape == base.shape and torch.equal(q > 0, base > 0)
    weights = (1 / live.sum(1).clamp_min(1)).repeat_interleave(live.sum(1))
    old = C.evaluate_loss(base, y, weights)
    game = np.repeat(a.keys[:, 0].numpy() - lo, live.sum(1).numpy())
    errors = C.mistakes(base, y, game)
    hand = C.restrict(a.x[..., 12:24][live], q)
    results = []
    for t in C.TEMPS:
        x = q.pow(1. / t)
        x = x / x.sum(-1, keepdim=True)
        for keep in C.KEEP:
            z = x * (1 - keep) + hand * keep
            now = C.evaluate_loss(z, y, weights)
            now['upper'] = C.bound(C.mistakes(z, y, game), errors)
            results.append(dict(temp=t, keep=keep, gain=min(old[k] - now[k] for k in ['piece', 'decision']), **now))
    legal = [x for x in results if x['upper'] <= 0]
    assert legal, 'no calibration meets the simultaneous error bound on the calibration block'
    choice = max(legal, key=lambda x: (x['gain'], -x['errors'], -x['keep']))
    return dict(choice=dict(choice, incumbent=True), base=old, grid=results)


def card():
    import numpy as np
    import torch
    cache = patch_cache()
    import calibration as C
    from metrics import distribution
    cal, dev = cache.Data(['cal'], 'cal'), cache.Data(['dev'], 'dev')
    seeds = ['seed1', 'seed2']
    mean = lambda part, labels: np.stack([np.load(OUT / l / f'{part}.npy') for l in labels]).mean(0)
    real = calibrate(cal, mean('cal', seeds))
    null = calibrate(cal, np.load(OUT / 'control' / 'cal.npy'))
    a = dev.parts[0]
    live = a.live
    hand, base = a.x[..., 12:24][live], a.p[live]
    final = C.posterior(torch.from_numpy(mean('dev', seeds)), hand, base, real['choice']).numpy()
    raw = mean('dev', seeds)
    null_dev = C.posterior(torch.from_numpy(np.load(OUT / 'control' / 'dev.npy')), hand, base, null['choice']).numpy()
    keys, y, moved = a.keys.numpy(), a.y.numpy(), a.moved.numpy()
    lv, b = live.numpy(), base.numpy()
    meta = json.loads((RAW / 'dev.json').read_bytes())
    card = dict(main=score(keys, lv, moved, y, final, b), uncalibrated_pair=score(keys, lv, moved, y, raw, b))
    b3 = distribution(b, y[lv])[0].mean()
    assert abs(b3 - meta['hv3']) < 1e-6, (b3, meta['hv3'])
    card['permutation_gain'] = float(b3 - distribution(null_dev, y[lv])[0].mean())
    card['raw_permutation_gain'] = float(b3 - distribution(np.load(OUT / 'control' / 'dev.npy'), y[lv])[0].mean())
    h1 = distribution(a.x.numpy()[..., 12:24][lv], y[lv])[0]
    card['hv1_piece_nll'] = float(h1.mean())
    card['b3_piece_nll'] = float(b3)
    card['calibration'] = real['choice']
    card['null_calibration'] = null['choice']
    card['calibration_base'] = real['base']
    card['members'] = {l: json.loads((OUT / l / 'metrics.json').read_bytes()) for l in seeds + ['control']}
    card['dev'] = dict(games=400, roots=len(keys), pieces=int(lv.sum()))
    card['model_sha'] = {l: sha(OUT / l / 'model.pt') for l in seeds}
    np.save(OUT / 'dev_final.npy', final)
    card['prediction_sha'] = sha(OUT / 'dev_final.npy')
    m = card['main']['vs']
    gain = min(m['piece']['gain'], m['decision']['gain'])
    card['gates'] = dict(
        O1_piece=m['piece']['gain'] >= .035, O1_decision=m['decision']['gain'] >= .035,
        O1_errors=card['main']['confident_errors'] <= 1.02 * m['confident_errors'],
        O1_permutation=max(abs(card['permutation_gain']), abs(card['raw_permutation_gain'])) <= .002,
        O2_screen=m['piece']['gain'] >= .081, expected_points=37 * m['piece']['gain'], min_gain=gain)
    with (OUT / 'card.json').open('x') as f:
        json.dump(card, f, indent=1, allow_nan=False)
    print(json.dumps(dict(gates=card['gates'], piece=m['piece'], decision=m['decision'],
                          errors=[card['main']['confident_errors'], m['confident_errors']],
                          ece=[card['main']['ece'], m['ece']], perm=[card['permutation_gain'], card['raw_permutation_gain']],
                          hv1=card['hv1_piece_nll'], b3=card['b3_piece_nll'], cal=card['calibration'])), flush=True)


def export():
    import numpy as np
    import struct
    import torch
    cache = patch_cache()
    from seal import write_weights, reference_indices
    c = json.loads((OUT / 'card.json').read_bytes())
    assert all(c['gates'][k] for k in ('O1_piece', 'O1_decision', 'O1_errors', 'O1_permutation')), 'O1 not passed'
    states = [torch.load(OUT / l / 'model.pt', map_location='cpu', weights_only=True) for l in ('seed1', 'seed2')]
    assert [sha(OUT / l / 'model.pt') for l in ('seed1', 'seed2')] == [c['model_sha'][l] for l in ('seed1', 'seed2')]
    net = OUT / 'net.bin'
    write_weights(net, c['calibration'], states)
    keys = np.load(cache.directory('dev') / 'keys.npy')
    live = np.load(cache.directory('dev') / 'live.npy')
    q = np.load(OUT / 'dev_final.npy')
    assert sha(OUT / 'dev_final.npy') == c['prediction_sha']
    offset = np.r_[0, live.sum(1).cumsum()]
    assert offset[-1] == len(q)
    roots = reference_indices(keys, live)
    with (OUT / 'parity.bin').open('xb') as out:
        out.write(struct.pack('<i', len(roots)))
        for idx in roots:
            out.write(struct.pack('<4i', *keys[idx, :3], int(live[idx].sum())))
            q[offset[idx]:offset[idx + 1]].astype('<f4').tofile(out)
    print(json.dumps(dict(net=sha(net), parity=sha(OUT / 'parity.bin'), roots=len(roots))), flush=True)


if __name__ == '__main__':
    stage = sys.argv[1]
    if stage == 'raw':
        raw(sys.argv[2:])
    elif stage == 'member':
        member(sys.argv[2])
    elif stage in ('fit', 'card', 'export'):
        globals()[stage]()
    else:
        raise SystemExit(__doc__)
