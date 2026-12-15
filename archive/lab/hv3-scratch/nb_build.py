"""Build the standalone net benchmark with the project's MSVC flags (optionally extra flags)."""
import os, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import FLAGS, compiler_env
env = {k.upper(): v for k, v in compiler_env().items()}
cl = shutil.which("cl.exe", path=env["PATH"])
out = ROOT / "data/derived/hv2" / (sys.argv[1] + ".exe")
extra = sys.argv[2:]
subprocess.run([cl, *FLAGS, "/O2", "/MT", *extra, "net_bench.cpp", f"/Fe:{out}"], cwd=Path(__file__).parent, env=env, check=True)
