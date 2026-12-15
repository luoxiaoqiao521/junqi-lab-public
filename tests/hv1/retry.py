"""Post hoc development control only. Never modify the registered arena."""
import json
import shutil
import subprocess
from build import CORE, FLAGS, HERE, ROOT, WORK, compiler_env, digest
from freeze import ensure, read, signature

ARGS = "play 1 long_dark 110 weight3 0 belief 110 1 608 24"
TAG = "hv1retry"


def source():
    # Restrict this executable to the single failed diagnostic, both legs.
    code = (HERE/"arena.cpp").read_text(encoding="utf-8")
    old = 'std::string(error.what())!="no supported move"'
    guard = 'int run(int argc,char** argv) {'
    ensure(code.count(old) == code.count(guard) == 1, "unexpected arena")
    retry = '(p.variant=="belief" && std::string(error.what())=="unsupported route before horizon")'
    lock = '  expect_value(argc==12'
    for i, arg in enumerate(ARGS.split(), 1):
        lock += f' && std::string(argv[{i}])=="{arg}"'
    lock += ',"only the development control is authorized");'
    return code.replace(old, f'({old} && !{retry})').replace(guard, guard+'\n'+lock)


def build():
    base = read(WORK/"hv1e_arena.build.json")
    ensure(signature(base) == read(HERE/"final.json")["inputs"], "registered source changed")
    src, exe, record = (WORK/(TAG+s) for s in (".cpp", ".exe", ".build.json"))
    ensure(not any(p.exists() for p in (src, exe, record)), "keep previous diagnostic")
    src.write_text(source(), encoding="utf-8")
    env = {k.upper(): v for k, v in compiler_env().items()}
    ensure(env["VCTOOLSVERSION"] == base["version"], "compiler changed")
    compiler = shutil.which("cl.exe", path=env["PATH"])
    obj = WORK/"objects"
    objects = [obj/(p.stem+".obj") for p in CORE]
    args = [compiler, *FLAGS, "/O2", "/MT", f"/I{ROOT/'core'}", f"/I{HERE}", src, *objects,
            f"/Fe:{exe}", "/link", "/STACK:16777216"]
    subprocess.run(args, cwd=obj, env=env, check=True, timeout=70)
    extra = (HERE/"retry.py", src, *objects)
    base["inputs"].update({p.relative_to(ROOT).as_posix(): digest(p) for p in extra})
    base.update(exe=digest(exe), diagnostic_only=ARGS, parent=digest(WORK/"hv1e_arena.exe"))
    record.write_text(json.dumps(base, indent=2)+"\n", encoding="ascii")
    print("development recovery only", base["exe"])


if __name__ == "__main__":
    build()
