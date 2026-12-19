"""Build the N9 arena from the archived HV6 sources with the m1a.exe / B5-DO compile profile.
Reuses tests/b5do/build.py restore() (hash-checked build/hv6src). Usage: python tests/n9/build.py <new_tag>
Outputs D:/junqi-lab/build/n9/<tag>.exe and <tag>.build.json."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/n9")
_spec = importlib.util.spec_from_file_location("b5do_build", ROOT / "tests/b5do/build.py")
b5 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(b5)


def build(tag):
    assert re.fullmatch(r"[a-z0-9_-]+", tag)
    exe = WORK / f"{tag}.exe"
    assert not exe.exists(), "choose a new tag"
    obj = WORK / "obj" / tag
    obj.mkdir(parents=True, exist_ok=False)
    used = b5.restore()
    env = {k.upper(): v for k, v in b5.compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    args = [cl, *b5.FLAGS, "/O2", "/MT", f"/I{ROOT/'core'}", f"/I{ROOT/'build'}"]
    source = HERE / "arena.cpp"
    with (obj / "compile.log").open("wb") as log:
        r = subprocess.run([*args, "/MP5", source, *b5.CORE, f"/Fe:{exe}", "/link", "/STACK:16777216"], cwd=obj,
                           env=env, stdout=log, stderr=subprocess.STDOUT, timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        sys.stdout.write((obj / "compile.log").read_text(errors="replace")[-6000:])
        raise SystemExit(r.returncode)
    stamp = dict(entry="tests/n9/arena.cpp", exe=b5.digest(exe), source=b5.digest(source), builder=b5.digest(__file__),
                 flags=[str(a) for a in args[1:]], hv6_inputs=used, toolset=env.get("VCTOOLSVERSION"),
                 core={p.name: b5.digest(p) for p in b5.CORE},
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(tag, stamp["exe"])


if __name__ == "__main__":
    build(sys.argv[1])
