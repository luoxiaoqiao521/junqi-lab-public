"""Build one C1 entry with the champion's exact compile profile; outputs to D:/junqi-lab/build/c1 (local only).
Usage: python tests/c1/build.py <profile: hv2|b7|hv6> <source.cpp> <new_tag>
  hv2: tests/hv2 profile (FLAGS /O2 /MT /I core)                       -> original HV2 extractor
  b7 : HV5 profile of build/b7/mixadj (B7_OBSERVE_CATCH, AVX2, fp:precise, cap 1496, generated headers)
  hv6: HV6 profile of data/derived/hv2/m1a (FLAGS /O2 /MT /I core), sources = archive/lab/hv6/src snapshot copy
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = Path("D:/junqi-lab/build/c1")
INC_B7 = OUT / "obj" / "inc_b7"  # same depth as build/b7/obj/mixadj: relative includes resolve alike
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, CORE, compiler_env  # noqa: E402

GENERATED = {"b7_raw_checked.h": "cc24364cf6f965196195717b5c381f116f74ac68dc4ccb202feb8a923602e182",
             "belief.h": "a52d0f2d75139b8884729ef332b1ca90f1da9e2106e5e0c3268c6767fc9de49d",
             "player.h": "26cf9d0dcc8a4ff9647342c10e5ecb72adb01c5d244125f0ec44d3216a802f14"}


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def build(profile, source, tag):
    assert re.fullmatch(r"[a-z0-9_-]+", tag) and profile in ("hv2", "b7", "hv6")
    source = (ROOT / source).resolve()
    exe = OUT / f"{tag}.exe"
    if exe.exists():
        raise SystemExit("choose a new build tag")
    env = {k.upper(): v for k, v in compiler_env().items()}
    cl = shutil.which("cl.exe", path=env["PATH"])
    obj = OUT / "obj" / tag
    obj.mkdir(parents=True, exist_ok=True)
    if profile == "b7":
        for name, h in GENERATED.items():
            assert digest(INC_B7 / name) == h, name
        args = [cl, *FLAGS, "/DB7_OBSERVE_CATCH", "/arch:AVX2", "/fp:precise", f"/I{INC_B7}",
                f"/I{ROOT/'tests/b7/fie'}", "/DB7_SEARCH_CAP=1496", "/O2", "/MT", f"/I{ROOT/'core'}",
                f"/I{ROOT/'tests/hv3'}"]
    else:
        args = [cl, *FLAGS, "/O2", "/MT", f"/I{ROOT/'core'}"]
    cmd = [*args, "/MP5", str(source), *map(str, CORE), f"/Fe:{exe}", "/link", "/STACK:16777216"]
    with (obj / "compile.log").open("wb") as log:
        r = subprocess.run(cmd, cwd=obj, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=600)
    if r.returncode:
        print((obj / "compile.log").read_text(errors="replace")[-4000:])
        raise SystemExit("compile failed")
    files = [source, HERE / "build.py"]
    for d in ("core", "tests/hv1", "tests/hv2", "tests/hv3", "tests/b7/fie", "tests/c1", "tests/c1/hv6",
              "tests/do1", "tests/do2", "archive/lab/codex-6h/run"):
        files += sorted((ROOT / d).glob("*.h"))
    if profile == "b7":
        files += sorted(INC_B7.glob("*.h"))
    stamp = dict(profile=profile, entry=source.relative_to(ROOT).as_posix(), exe=digest(exe), flags=args[1:],
                 toolset=env["VCTOOLSVERSION"],
                 inputs={(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p).as_posix(): digest(p) for p in files},
                 base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    (OUT / f"{tag}.build.json").write_text(json.dumps(stamp, indent=1) + "\n")
    print(tag, stamp["exe"], flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    build(*sys.argv[1:])
