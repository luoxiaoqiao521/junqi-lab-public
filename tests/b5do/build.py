"""Build the B5-DO arena from the archived HV6 sources with the m1a.exe compile profile.

The 18 build/scratch_voi files of archive/lab/hv6/src are restored (names un-flattened) into <worktree>/build/hv6src
after checking each against data/derived/hv2/m1a.build.json; tests/hv1 headers are checked against the same stamp.
Placing hv6src two levels under the worktree keeps their "../../tests/hv1/..." includes pointing at tests/hv1.
Usage: python tests/b5do/build.py <new_tag>     (exe and stamp in D:/junqi-lab/build/b5do)"""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/b5do")
SRC = ROOT / "build/hv6src"
ARCHIVE = ROOT / "archive/lab/hv6/src"
M1A = Path("D:/junqi-lab/data/derived/hv2/m1a.build.json")
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env  # noqa: E402


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def matches(raw, h):
    return h in (sha256(raw).hexdigest(), sha256(raw.replace(b"\r\n", b"\n")).hexdigest())


def restore():
    stamp = json.loads(M1A.read_text())
    assert stamp["exe"] == "f1d32dab073ce4683dff3cca6bff799ab14ad37e45de9c9801d2d24cf3d9812f"
    SRC.mkdir(parents=True, exist_ok=True)
    used = {}
    for rel, h in stamp["inputs"].items():
        if rel.startswith("build/scratch_voi/"):
            name = rel.split("/")[-1]
            if not name.endswith(".h"):
                continue  # arena.cpp / build.py are m1a's entry and builder, not player code
            raw = (ARCHIVE / rel.replace("/", "__")).read_bytes()
            assert matches(raw, h), rel
            target = SRC / name
            if not target.exists() or target.read_bytes() != raw:
                target.write_bytes(raw)
            used[f"build/hv6src/{name}"] = h
        else:
            assert rel.startswith("tests/hv1/"), rel
            assert matches((ROOT / rel).read_bytes(), h), rel
            used[rel] = h
    extra = sorted(p.name for p in SRC.iterdir())
    assert extra == sorted(k.split("/")[-1] for k in used if k.startswith("build/hv6src/")), extra
    return used


def build(tag):
    assert re.fullmatch(r"[a-z0-9_-]+", tag)
    exe = WORK / f"{tag}.exe"
    assert not exe.exists(), "choose a new tag"
    WORK.mkdir(parents=True, exist_ok=True)
    obj = WORK / "obj" / tag
    obj.mkdir(parents=True, exist_ok=False)
    used = restore()
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    args = [cl, *FLAGS, "/O2", "/MT", f"/I{ROOT/'core'}", f"/I{ROOT/'build'}"]
    source = HERE / "arena.cpp"
    with (obj / "compile.log").open("wb") as log:
        subprocess.run([*args, "/MP5", source, *CORE, f"/Fe:{exe}", "/link", "/STACK:16777216"], cwd=obj, env=env,
                       check=True, stdout=log, stderr=subprocess.STDOUT, timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    stamp = dict(entry="tests/b5do/arena.cpp", exe=digest(exe), source=digest(source), builder=digest(__file__),
                 flags=[str(a) for a in args[1:]], hv6_inputs=used, toolset=env.get("VCTOOLSVERSION"),
                 core={p.name: digest(p) for p in CORE},
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(tag, stamp["exe"])


if __name__ == "__main__":
    build(*sys.argv[1:])
