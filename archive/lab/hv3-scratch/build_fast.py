"""Build one HV2 entry with the project's MSVC flags. Outputs stay in data/derived/hv2 (local only).
Usage: python tests/hv2/build.py <source_stem> <new_tag>"""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "data/derived/hv2"
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env  # noqa: E402


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(name, tag):
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in (name, tag)):
        raise ValueError("invalid build identifier")
    exe = WORK / f"{tag}.exe"
    if exe.exists():
        raise ValueError("choose a new build tag to preserve earlier experiments")
    env = {k.upper(): v for k, v in compiler_env().items()}
    compiler = shutil.which("cl.exe", path=env["PATH"])
    extra = [x for x in __import__("os").environ.get("EXTRA_FLAGS", "").split() if x]
    obj = WORK / ("objects_" + __import__("hashlib").sha256(" ".join(extra).encode()).hexdigest()[:8] if extra else "objects")
    obj.mkdir(parents=True, exist_ok=True)
    args = [compiler, *FLAGS, "/O2", "/MT", "/MP5", *extra, f"/I{ROOT/'core'}"]
    key = sha256(repr((args, env["VCTOOLSVERSION"])).encode())
    for p in [*CORE, *sorted((ROOT/"core").glob("*.h"))]:
        key.update(p.read_bytes())
    cache = obj / "version.txt"
    objects = [obj / (p.stem+".obj") for p in CORE]
    if not cache.is_file() or cache.read_text() != key.hexdigest() or not all(p.is_file() for p in objects):
        subprocess.run([*args, "/c", *CORE], cwd=obj, env=env, check=True, timeout=120)
        cache.write_text(key.hexdigest())
    source = HERE / (name+".cpp")
    subprocess.run([*args, source, *objects, f"/Fe:{exe}", "/link", "/STACK:16777216", *(["/LTCG"] if "/GL" in extra else [])],
                   cwd=obj, env=env, check=True, timeout=240)
    files = [source, *sorted(HERE.glob("*.h")), *sorted((ROOT/"tests/hv1").glob("*.h")), HERE/"build.py"]
    stamp = dict(entry=name, exe=digest(exe), inputs={p.relative_to(ROOT).as_posix(): digest(p) for p in files},
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=2)+"\n")
    print(name, stamp["exe"], flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    build(*sys.argv[1:])
