"""Build the B5-0 arena with the exact HV5 (mixadj) compile profile into D:/junqi-lab/build/b5.
The three build-local headers are copied from build/b7/obj/mixadj after checking their audited hashes.
Usage: python tests/b5/build.py <new_tag>"""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = Path("D:/junqi-lab/build/b5")
MIX = Path("D:/junqi-lab/build/b7/obj/mixadj")
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env  # noqa: E402


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def build(tag):
    assert re.fullmatch(r"[a-z0-9_-]+", tag)
    exe = WORK / f"{tag}.exe"
    assert not exe.exists(), "choose a new tag"
    obj = WORK / "obj" / tag
    obj.mkdir(parents=True, exist_ok=False)
    audited = json.loads((MIX / "audited.json").read_text())
    for name, stamp in audited.items():
        assert digest(MIX / name) == stamp["generated"]
        shutil.copyfile(MIX / name, obj / name)
    mix = json.loads(Path("D:/junqi-lab/build/b7/mixadj.build.json").read_text())
    for rel, h in mix["inputs"].items():  # same sources as frozen HV5 (line endings normalised)
        raw = (ROOT / rel).read_bytes()
        assert h in (sha256(raw).hexdigest(), sha256(raw.replace(b"\r\n", b"\n")).hexdigest()), rel
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    fie = ROOT / "tests/b7/fie"
    args = [cl, *FLAGS, "/DB7_OBSERVE_CATCH", "/arch:AVX2", "/fp:precise", f"/I{obj}", f"/I{fie}",
            "/DB7_SEARCH_CAP=1496", "/O2", "/MT", f"/I{ROOT/'core'}", f"/I{ROOT/'tests/hv3'}"]
    source = HERE / "arena.cpp"
    with (obj / "compile.log").open("wb") as log:
        subprocess.run([*args, "/MP4", source, *CORE, f"/Fe:{exe}", "/link", "/STACK:16777216"], cwd=obj, env=env,
                       check=True, stdout=log, stderr=subprocess.STDOUT, timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    stamp = dict(entry="tests/b5/arena.cpp", exe=digest(exe), source=digest(source), flags=args[1:],
                 hv5_inputs_match="mixadj.build.json", headers=audited,
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (WORK / f"{tag}.build.json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(tag, stamp["exe"])


if __name__ == "__main__":
    build(*sys.argv[1:])
