"""Build local DG1 tools (or just the archived controls) with the project MSVC flags."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from fast_check import CORE, FLAGS, compiler_env


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(assets, tag, reference):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tag):
        raise ValueError("invalid build tag")
    source = ROOT / "archive/lab/hv3-scratch" if reference else HERE
    work = assets.resolve() / "data/derived/diag" / tag
    work.mkdir(parents=True, exist_ok=False)
    env = {k.upper(): v for k, v in compiler_env().items()}
    compiler = shutil.which("cl.exe", path=env["PATH"])
    args = [compiler, *FLAGS, "/O2", "/MT", "/MP5", f"/I{ROOT / 'core'}"]
    if reference:  # Resolve the archive's original ../../tests/ includes without editing it.
        args.extend([f"/I{ROOT / 'tests/hv1'}", f"/FI{HERE / 'reference_precision.h'}"])
    names = ["blunder_mine", "coop_audit", "arena" if reference else "headroom"]
    sources = [source / f"{name}.cpp" for name in names]
    subprocess.run([*args, "/c", *CORE, *sources], cwd=work, env=env, timeout=240, check=True)
    objects = [f"{p.stem}.obj" for p in CORE]
    outputs = {}
    for name in names:
        exe = work / f"{name}.exe"
        subprocess.run([compiler, "/nologo", f"{name}.obj", *objects, f"/Fe:{exe}", "/link", "/STACK:16777216"],
                       cwd=work, env=env, timeout=60, check=True)
        outputs[name] = digest(exe)
    files = [*sources, *CORE, HERE / "build.py"]
    if reference:
        files.append(HERE / "reference_precision.h")
    for directory in {source, ROOT / "core", *(ROOT / f"tests/hv{i}" for i in range(1, 4))}:
        files.extend(directory.glob("*.h"))
    stamp = dict(base=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                 compiler=env["VCTOOLSVERSION"], reference=reference, exe=outputs,
                 inputs={p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(files)})
    (work / "build.json").write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(outputs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="fresh subdirectory under data/derived/diag")
    parser.add_argument("--assets", type=Path, default=ROOT, help="checkout containing the local assets")
    parser.add_argument("--reference", action="store_true", help="build the archived controls only")
    options = parser.parse_args()
    build(options.assets, options.tag, options.reference)
