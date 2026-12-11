"""Link the evaluator against objects produced by the standard native build."""
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "build/ev"
ENGINE = WORK / "ev.exe"


def build():
    sys.path.insert(0, str(ROOT / "tools"))
    from fast_check import CORE, FLAGS, compiler_env, key

    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    objects = [ROOT / "build/fast-check/obj" / key(src.as_posix())[:20] / (src.stem + ".obj")
               for src in (*CORE, *native)]
    if not driver or not native or not all(obj.is_file() for obj in objects):
        raise RuntimeError("Run the standard build.ps1 with native v3 assets before building EV")
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run([driver, *FLAGS, "/O2", "/MT", "/DJQ_V3M_NATIVE", HERE / "match.cpp",
                    HERE / "proof.cpp", *objects, f"/Fe:{ENGINE}"],
                   cwd=WORK, env=env, check=True, timeout=180)


if __name__ == "__main__":
    build()
