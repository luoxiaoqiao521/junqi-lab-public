"""Execute a preregistered paired block on the locked native path. One row per game."""
from pathlib import Path
from time import perf_counter
import json
import sys
import os
import subprocess
from dispatch import BASE,MAIN,create,read,history
from native import HV3,RUNS,ensure_champion
from match_stats import validate,timing,performance,outcome,LOOKS


def verified_source(cfg):
    from build import sha
    ensure_champion()
    exe=BASE/(cfg['port']+'.exe')
    net=RUNS/cfg['port']/'net.bin'
    manifest=read(exe.with_suffix('.build.json'))
    assert sha(exe)==manifest['exe']==cfg['binary'] and sha(net)==cfg['model']
    lock=MAIN/'.git/cpu.lock/owner.json'
    identity=read(lock)
    assert identity['pid']>0 and any(Path(s).name=='b7-'+cfg['name']+'.json' for s in identity['command'])
    assert 'B7_LOCK_START' in os.environ
    prereg=history()[-1]
    assert prereg['event']=='preregister' and prereg['run']==cfg['name']
    assert sha(MAIN/'build/queues'/('b7-'+cfg['name']+'.json'))==prereg['queue_sha256']
    if 'term' in cfg:
        import term
        from panels import approved,complete
        term.validate(cfg)
        data,src,_,_=approved(cfg['port'])
        assert all(data[key]==cfg[key] for key in ['signature','binary','model','belief'])
        assert src['term']==cfg['term'] and src['cap']==cfg['cap']
        assert '/DB7_SEARCH_CAP='+str(cfg['cap']) in manifest['flags']
        if cfg['kind']!='timing':
            prior=complete('time2' if cfg['term']=='matched' else 'time3')
            assert prior['verdict']=='TIMING_PASS' and prior['value']['signature']==cfg['signature']
    if cfg['kind'] in ('confirm','anchor'):
        assert any(r['verdict']=='SCREEN_CROSSED' and r['value']['signature']==cfg['signature']
                   for r in history() if r['event']=='result')
    return exe,net,lock,identity


def rows_before(cfg):
    from build import sha
    previous=[]
    for i,source in enumerate(cfg['earlier']):
        folder=RUNS/source
        report=read(folder/'summary.json')
        value=report['value']
        assert report['verdict']=='CONTINUE' and value['signature']==cfg['signature']
        path=folder/'games.jsonl'
        assert sha(path)==value['games_sha256']
        rows=[json.loads(s) for s in path.read_bytes().splitlines()]
        from panels import protocol
        panel_id=3 if cfg.get('term')=='refit' else (2 if cfg['first']==7500 else 1)
        assert source==protocol('screen',panel_id,i)[0]
        validate(rows,1,protocol('screen',panel_id,i)[2],150,'hv3')
        previous+=rows
    return previous


def describe(cfg,stats,verdict):
    name=cfg['name']
    best=cfg['internal_best']
    event=cfg['kind']
    next_step=cfg['success'] if verdict in ('RATIO_MEASURED','TIMING_PASS','SCREEN_CROSSED','CONFIRM_PASS','ANCHOR_PASS') else cfg['fail']
    if verdict=='CONTINUE':
        next_step='Next preregistered 150 pairs of the same fixed 450-pair design'
    match=(f"Paired score {stats['score']:.5f} ± {stats['se']:.5f}, z {stats['z']:.4f}, "
           f"Elo {stats['elo']:+.2f}, n={stats['pairs']}.") if event!='timing' else 'No timing-deal score used.'
    status=(f"# B7 · {name} · {verdict}\n\n"
            f"internal_best on h5 [{best}](runs/{best}/card.json). [Frozen selection](runs/{cfg['gate']}/card.json). "
            f"[This block](runs/{name}/summary.json). {match}\n\n"
            f"Moves {stats['a_ms']:.3f} / {stats['b_ms']:.3f} ms, inclusive ratio {stats['inclusive_ratio']:.4f}; "
            f"nodes {stats['a_nodes']:.1f} / {stats['b_nodes']:.1f}.\n\n"
            f"K1 {cfg['standard_seconds']:.1f}s. K2 no new dump. K3 parity, isolation, no fallback and timing "
            f"{'passed' if stats['inclusive_ratio']<=1.20 else 'review timing'}; [micro-gates](runs/{cfg['port']}/result.json).\n\n"
            f"Next 1. {next_step}. 2. {cfg['then']}. Blockers: {cfg['fail'] if verdict in ('TIMING_BLOCKED','SCREEN_FUTILE','SCREEN_FINAL') else 'none'}.")
    return status,next_step


def run(path):
    from hashlib import sha256
    cfg=read(path)
    exe,net,lock,identity=verified_source(cfg)
    previous=rows_before(cfg)
    args=[exe,'play',HV3,net,str(cfg['split']),str(cfg['start']),str(cfg['pairs']),cfg['opponent']]
    begin=perf_counter()
    raw=subprocess.check_output(args,cwd=MAIN,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    seconds=perf_counter()-begin
    assert read(lock)==identity
    rows=[json.loads(s) for s in raw.splitlines()]
    validate(rows,cfg['split'],cfg['start'],cfg['pairs'],cfg['opponent'])
    all_rows=previous+rows
    stats=timing(all_rows)
    stats.update(games_sha256=sha256(raw).hexdigest(),signature=cfg['signature'],lock_pid=identity['pid'],
                 locked=True,game_seconds=seconds,games_per_second=len(rows)/seconds,
                 work=dict(profile='long_dark',cap=1930,width=2,depth=8,roots=18,nodes=65536),
                 block_start=cfg['start'],block_games=len(rows),games=len(all_rows),split=cfg['split'],opponent=cfg['opponent'])
    if cfg['kind']!='timing':
        stats.update(performance(all_rows))
        if cfg['kind']=='screen':
            stats.update(z_required=LOOKS[stats['pairs']][0],futility=LOOKS[stats['pairs']][1])
        if cfg['kind']=='anchor':
            stats['anchor_min']=.549-2*stats['se']
    verdict=outcome(cfg['kind'],stats)
    if 'term' in cfg:
        stats['work'].update(cap=cfg['cap'],opponent_cap=1930,term_k_centi=3022)
        if cfg['term']=='full':
            assert cfg['kind']=='timing' and stats['fallbacks']==0
            verdict='RATIO_MEASURED'
        elif cfg['kind']!='timing' and stats['inclusive_ratio']>1.20:
            verdict='TIME_HALT'
    status,next_step=describe(cfg,stats,verdict)
    result=dict(metric=cfg['metric'],value=stats,SE=stats.get('se',stats['inclusive_se']),stages=dict(games=seconds),
                verdict=verdict,next=next_step,status=status,internal_best=cfg['internal_best'])
    create(path.parent/'summary.json',result)
    sys.stdout.buffer.write(raw)


if __name__=='__main__':
    run(Path(sys.argv[1]))
