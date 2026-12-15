"""Queue one bounded CPU block. Recheck PAUSE and remaining allowance after acquiring the shared lock."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/derived/forge"


def available():
    if (OUT / "PAUSE").exists():
        raise SystemExit("FG paused")
    cfg = json.loads((ROOT / "config/forge.json").read_bytes())
    remaining = float(os.environ.get("FG_END", "inf")) - time.monotonic()
    limit = int(min(cfg["block_seconds"], 1150, cfg["max_lock_seconds"], remaining))
    if limit < 5:
        raise SystemExit("FG wall-clock budget exhausted")
    print(f"FG block limit={limit}s", flush=True)
    return limit


def main():
    os.chdir(ROOT)
    limit = available()
    if sys.argv[1] != "--locked":
        return subprocess.call([sys.executable, "tools/cpu_lock.py", "--", sys.executable,
                                "tests/forge/block.py", "--locked", *sys.argv[1:]])
    from records import OUT as local
    local.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    proc = subprocess.Popen(sys.argv[2:], env={**os.environ, "FG_DEADLINE": str(started + limit - 5)})
    try:
        return proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"], check=True)
        raise
    finally:
        with (local / "blocks.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(dict(end=datetime.now(timezone.utc).isoformat(), task=Path(sys.argv[3]).name,
                                    action=sys.argv[4] if len(sys.argv)>4 and sys.argv[4].isalpha() else None,
                                    returncode=proc.poll(), seconds=time.monotonic()-started)) + "\n")


if __name__ == "__main__":
    sys.exit(main())
