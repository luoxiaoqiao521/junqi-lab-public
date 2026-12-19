"""Compile the local B7 experiment with the repository's pinned MSVC profile."""
from hashlib import file_digest
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
BASE=Path('D:/junqi-lab/build/b7')
sys.path.insert(0,str(REPO/'tools'))
from fast_check import compiler_env, FLAGS, CORE


def sha(path):
    with Path(path).open('rb') as f:
        return file_digest(f,'sha256').hexdigest()


def compile_entry(stem,tag,syntax=False):
    assert re.fullmatch('[a-z0-9_]+',stem) and re.fullmatch('[a-z0-9_-]+',tag)
    obj=BASE/'obj'/tag
    obj.mkdir(parents=True,exist_ok=True)
    exe=BASE/(tag+'.exe')
    if exe.exists() and not syntax:
        raise FileExistsError(tag)
    env={k.upper():v for k,v in compiler_env().items()}
    cl=shutil.which('cl.exe',path=env['PATH'])
    assert cl
    source=HERE/(stem+'.cpp')
    args=[cl,*FLAGS,'/O2','/MT',f'/I{REPO/"core"}',f'/I{REPO/"tests/hv3"}']
    if syntax:
        subprocess.run([*args,'/Zs',source],cwd=obj,env=env,check=True,timeout=90)
        return
    cmd=[*args,'/MP5',source,*CORE,f'/Fe:{exe}','/link','/STACK:16777216']
    with (obj/'compile.log').open('wb') as log:
        subprocess.run(cmd,cwd=obj,env=env,check=True,stdout=log,stderr=subprocess.STDOUT,timeout=180)
    files=[*CORE,source,Path(__file__),REPO/'tools/fast_check.py']
    for d in ['core','observe','belief','strategy','sim','tests','archive/lab/codex-6h/run']:
        files+=sorted((REPO/d).rglob('*.h'))
    stamp=dict(inputs={p.relative_to(REPO).as_posix():sha(p) for p in files},exe=sha(exe),
               compiler=sha(cl),toolset=env['VCTOOLSVERSION'],flags=args[1:],
               base=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip())
    with (BASE/(tag+'.build.json')).open('x') as f:
        json.dump(stamp,f,indent=1)
    return exe


if __name__=='__main__':
    compile_entry(sys.argv[1],sys.argv[2],sys.argv[3:]==['--syntax'])
