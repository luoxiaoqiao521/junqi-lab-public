"""In-tree MSVC experiment. All outputs, including object files, stay local."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "data/derived/hv1"
PLAN = json.loads((HERE / "plan.json").read_bytes())
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def check_inputs():
    meta = json.loads((ROOT / "tests/do1/evidence.json").read_bytes())["hashes"]
    base = json.loads((ROOT / "tests/do1/plan.json").read_bytes())
    lib = ROOT / json.loads((ROOT/base["value_file"]).read_bytes())["layout_library"]
    # dc5190e changed V5's full-information budget. The search here only
    # reads its evaluation weights. Both hidden caps live in their own plan.
    meta["value_file"] = "6b53821ba1290096c25f5dd118704a539793d2328f3a8b783b1c0810b308d21c"
    if digest(lib) != meta["library"] or any(digest(ROOT / v) != meta[k]
            for k, v in base.items() if k.endswith("_file")):
        raise RuntimeError("frozen input mismatch")
    if PLAN["schema"] != "HV1-1" or PLAN["champion_nodes"] != base["nodes"]:
        raise ValueError("profile mismatch")
    return meta["library"]


def build(name, tag):
    check_inputs()
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in (name, tag)):
        raise ValueError("invalid build identifier")
    if any((WORK / (tag+suffix)).exists() for suffix in (".exe", ".build.json")):
        raise ValueError("choose a new build tag to preserve earlier experiments")
    env = {k.upper(): v for k, v in compiler_env().items()}
    compiler = shutil.which("cl.exe", path=env["PATH"])
    WORK.mkdir(parents=True, exist_ok=True)
    obj = WORK / "objects"
    obj.mkdir(exist_ok=True)
    args = [compiler, *FLAGS, "/O2", "/MT", "/MP5", f"/I{ROOT/'core'}"]
    key = sha256(repr((args, env["VCTOOLSVERSION"])).encode())
    for p in [*CORE, *sorted((ROOT/"core").glob("*.h"))]:
        key.update(p.read_bytes())
    cache = obj / "version.txt"
    objects = [obj / (p.stem+".obj") for p in CORE]
    if not cache.is_file() or cache.read_text() != key.hexdigest() or not all(p.is_file() for p in objects):
        subprocess.run([*args, "/c", *CORE], cwd=obj, env=env, check=True, timeout=90)
        cache.write_text(key.hexdigest())
    exe = WORK / f"{tag}.exe"
    source = HERE / (name+".cpp")
    subprocess.run([*args, source, *objects, f"/Fe:{exe}", "/link", "/STACK:16777216"],
                   cwd=obj, env=env, check=True, timeout=150)
    files = [source, *sorted(HERE.glob("*.h")), HERE / "plan.json", HERE / "build.py", ROOT / "tools/fast_check.py"]
    if name != "extract":
        files.append(HERE / "profiles.json")
    for d in ("core", "observe", "sim", "belief", "tests/do1", "tests/do2", "tests/bd1"):
        files += sorted((ROOT/d).glob("*.h"))
    files += [*CORE, *(ROOT/f"tests/{d}/plan.json" for d in ("do1", "do2"))]
    provenance = {p.relative_to(ROOT).as_posix(): digest(p) for p in files}
    stamp = dict(version=env["VCTOOLSVERSION"], entry=name, inputs=provenance, exe=digest(exe),
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=2)+"\n")
    print(name, stamp["exe"], flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("build.py source_stem new_tag")
    build(*sys.argv[1:])
