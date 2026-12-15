"""Local native build with the frozen v3 anchor. The standard target also builds without private assets."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / {"rv2-hour1":"build/forge","rv2-hour2":"build/forge-second","rv2-hour5":"build/forge-fifth",
               "rv2-hour3":"build/forge-third","rv2-cycle5":"build/forge-cycle5"}.get(os.environ.get("FG_RUN"),"build/forge-fourth")
EXE = WORK / "forge.exe"
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env


def build():
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    if not native or not driver:
        raise RuntimeError("Missing local v3 or MSVC")
    WORK.mkdir(parents=True, exist_ok=True)
    stamp = WORK / "inputs.txt"
    sources = [*CORE, *native]
    deps = [p for folder in ("core", "observe", "belief", "sim", "strategy", "private/v3_native")
            for p in sorted((ROOT / folder).rglob("*.h"))]
    sha = hashlib.sha256(repr((FLAGS, driver, env.get("VCTOOLSVERSION"))).encode())
    for path in sources + deps:
        sha.update(path.read_bytes())
    objects = [WORK / (p.stem + ".obj") for p in sources]
    args = [driver, *FLAGS, "/O2", "/MT", "/DJQ_V3M_NATIVE", "/MP8"]
    if not stamp.exists() or stamp.read_text() != sha.hexdigest() or not all(p.exists() for p in objects):
        subprocess.run([*args, "/c", *sources], cwd=WORK, env=env, check=True, timeout=300)
        stamp.write_text(sha.hexdigest())
    subprocess.run([*args, ROOT / "tests/forge/forge.cpp", *objects, f"/Fe:{EXE}"],
                   cwd=WORK, env=env, check=True, timeout=180)


if __name__ == "__main__":
    os.chdir(ROOT)
    build()
