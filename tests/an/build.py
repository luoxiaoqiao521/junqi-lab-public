"""Build one analysis helper with the project's MSVC flags into D:/junqi-lab/build/an.
Usage: python tests/an/build.py <source_stem> <new_tag>"""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/an")
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env  # noqa: E402


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def build(name, tag):
    assert all(re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in (name, tag))
    exe = WORK / f"{tag}.exe"
    assert not exe.exists(), "choose a new tag"
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    obj = WORK / "obj" / tag
    obj.mkdir(parents=True, exist_ok=True)
    args = [cl, *FLAGS, "/O2", "/MT", "/MP4", f"/I{ROOT/'core'}", f"/I{ROOT/'tests/hv3'}"]
    source = HERE / (name + ".cpp")
    with (obj / "compile.log").open("wb") as log:
        subprocess.run([*args, source, *CORE, f"/Fe:{exe}", "/link", "/STACK:16777216"], cwd=obj, env=env,
                       check=True, stdout=log, stderr=subprocess.STDOUT, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    stamp = dict(entry=name, exe=digest(exe), source=digest(source),
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(tag, stamp["exe"])


if __name__ == "__main__":
    build(*sys.argv[1:])
