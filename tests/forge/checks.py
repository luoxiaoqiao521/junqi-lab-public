"""Run a ticket gate as one lock block and keep its full output local."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from records import ROOT, OUT


def run(fast):
    args = ["pwsh", "-NoProfile", "-File", "tools/check.ps1", "-Ticket", "fg-forge"]
    if fast:
        args.append("-Fast")
    prefix = "fast" if fast else "full"
    with tempfile.NamedTemporaryFile(dir=ROOT / "build", prefix=prefix, suffix=".log", delete=False) as log:
        result = subprocess.run(args, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    path = Path(log.name)
    subprocess.run([sys.executable, "tools/agent_lint.py", "--log", path], check=True)
    destination = OUT / path.name
    os.rename(path, destination)
    print(f"{prefix}: {result.returncode} log={destination.name}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] == "fast"))
