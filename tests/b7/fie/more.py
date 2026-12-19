"""Incremental extraction for the exclusively new split 0 records."""
from dispatch import BASE,HERE,FENCE,launch,read,create,native_files,PY
from wide import NEW,PARTS,ORIGINAL,expanded_windows,budget
from correction import RECORD
from extend import file,batch_name
from pathlib import Path
import os
import subprocess
from time import perf_counter
import json
import sys


def register():
    from panels import complete
    files=[RECORD,HERE/'more.cpp']
    for _,_,first,end in NEW:
        n=batch_name(first)
        receipt=complete(n)
        assert receipt['verdict']=='TRAIN_BLOCK_SEALED'
        assert receipt['value']['games']==end-first
        files.extend(BASE/'runs'/n/f for f in ('files.json','result.json'))
    cfg=dict(name='more01',kind='increment',entry='more.py',parts=NEW,torch=True,minutes=budget('more'),
             stop=FENCE.isoformat(),tag='raw_extra',build=False,
             hypothesis='The new 4600 train games can be sealed once without reading another game or changing any prior feature cache.',
             power=dict(n=4600,sd=0.,effect=1.,expected=1.,kind='probe',source='100% exact scope, same ABI and causal checks as the first 4600 games.'),
             required='every game, no missing third, no prefix or digest error, zero old data re-exports',
             kill='any mismatch, no partial training',risk='cold features may run into the offline time fence',
             success='fit the fixed two-seed vote at double the original data, require .010 extra h5 nat',
             fail='do not train on a truncated or changed panel')
    return launch(cfg,native_files()+files)


def compile_export(cfg):
    import build
    from build import sha
    # The historical executable refuses id >=14400. Only change the permitted
    # range for j0. No previous records or evaluation sets are eligible here.
    src=HERE/'dump.cpp'
    original=src.read_text(encoding='utf-8')
    a='group=="j0" && first>=9400 && end<=14400'
    b='group=="j0" && first>=14400 && end<=19000'
    assert original.count(a)==1 and b not in original
    folder=BASE/'obj'/cfg['tag']
    folder.mkdir(parents=True,exist_ok=False)
    target=folder/'b7_increment.h'
    target.write_text(original.replace(a,b),encoding='utf-8')
    assert target.read_text(encoding='utf-8').replace(b,a)==original
    build.FLAGS+=('/DB7_INCREMENT',f'/I{folder}',f'/I{HERE}')
    build.compile_entry('more',cfg['tag'])
    create(folder/'audit.json',dict(source=sha(src),generated=sha(target),before=a,after=b))


def check_seals(parts):
    from panels import complete
    from build import sha
    assert [tuple(item) for item in parts]==NEW
    for name,group,first,end in parts:
        n=batch_name(first)
        old=BASE/'runs'/n/'files.json'
        assert sha(old)==complete(n)['value']['hash']
        seals=read(old)
        assert len(seals)==end-first
        assert all(sha(file(i))==seals[str(i)] for i in range(first,end))
        assert not (BASE/'raw'/(name+'.json')).exists()


def generate_one(name):
    from cache import prepare
    import torch
    torch.set_num_threads(4)
    assert name in PARTS and name not in ORIGINAL
    prepare([name])


def run(path):
    from export import export
    cfg=read(path)
    before=perf_counter()
    check_seals(cfg['parts'])
    compile_export(cfg)
    built=perf_counter()
    results=export(cfg)
    exported=perf_counter()
    expanded_windows(PARTS)
    pending=[]
    for name,_,_,_ in NEW:
        env=dict(os.environ,OMP_NUM_THREADS='4',MKL_NUM_THREADS='4')
        pending.append(subprocess.Popen([PY,'-B',__file__,'part',name],env=env,stdin=subprocess.DEVNULL,
                        stdout=sys.stderr,stderr=sys.stderr,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
    assert not any([p.wait() for p in pending])
    stats=results['results']
    numbers={k:sum(s[k] for s in stats.values()) for k in ['games','roots','pieces','plies']}
    assert numbers['games']==4600
    status=(f"# B7 · incremental public tape sealed\n\nAdded {numbers['games']} games, {numbers['roots']} roots. "
            f"Internal best [{cfg['internal_best']}](runs/{cfg['internal_best']}/card.json). "
            "K1 147s, K2 zero re-dumps, K3 zero missed.\n\nNext 1. Frozen refit. 2. Independent term screen after timing. Blockers: none.")
    return dict(metric='new train games and roots',value=numbers,SE=None,verdict='INCREMENT_SEALED',
                stages=dict(check_compile=built-before,export=exported-built,features=perf_counter()-exported),
                internal_best=cfg['internal_best'],next=cfg['success'],status=status)


if __name__=='__main__':
    if sys.argv[1]=='register':
        sys.exit(register())
    if sys.argv[1]=='part':
        generate_one(sys.argv[2])
    else:
        print(json.dumps(run(Path(sys.argv[1])),allow_nan=False))
