"""Compare every score component against C1 on the same generated decisions."""

from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from hashlib import sha256


ROOT = Path(__file__).resolve().parents[1]
BASE = "9f9ddbe27fa528729dddd3fd765e3eb9a4d90fe0"
VC = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat")
SOURCES = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp")


def build(source_root, output):
    source = ROOT / "tests/c2_flag_score_trace.cpp"
    inputs = " ".join(f'"{source_root / name}"' for name in SOURCES)
    includes = " ".join(f'/I"{source_root / name}"' for name in ("strategy", "observe", "core"))
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 '
               f'{includes} {inputs} "{source}" /Fe:"{output}"')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=output.parent, timeout=120, check=True)


def main():
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", BASE, "--", "core", "observe", "strategy"], cwd=ROOT,
    )
    with TemporaryDirectory(prefix="junqi-c2-score-") as folder:
        work = Path(folder)
        with ZipFile(BytesIO(archive)) as source:
            source.extractall(work / "legacy")
        before, after = work / "before.exe", work / "after.exe"
        build(work / "legacy", before)
        build(ROOT, after)
        for profile in ("dark", "reveal"):
            expected = subprocess.check_output([before, profile], timeout=60)
            actual = subprocess.check_output([after, profile], timeout=60)
            assert actual and actual == expected, f"{profile}: null-evidence scores differ from C1"
            print(f"PASS {profile} frozen score components rows={actual.count(b'\n')} sha256={sha256(actual).hexdigest()}")


if __name__ == "__main__":
    main()
