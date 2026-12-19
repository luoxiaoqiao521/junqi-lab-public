"""N9 runner: one arena call under tools/cpu_lock.py, hidden console, inputs hash-pinned; the direct-term constants
come only from tests/n9/config.json (written after the export; a missing value refuses to start).

  python tests/n9/run.py <tag> <name> hookparity
  python tests/n9/run.py <tag> <name> rows <rows.f32> <pairs> <out.f64>
  python tests/n9/run.py <tag> <name> gate|check
  python tests/n9/run.py <tag> <name> play <split> <start> <pairs>
Run from the worktree root (data junction). Outputs D:/junqi-lab/build/n9/runs/<name>.jsonl/.err/.run.json.
"""
from hashlib import sha256
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path("D:/junqi-lab/build/n9")
RUNS = WORK / "runs"
B3 = Path("data/derived/hv3/b3-0.bin")
CHOSEN = Path("D:/junqi-lab/build/b5do/chosen.txt")
PINS = {B3: "5c6699b77251ab8423bbdafd1ef2f923978dde5be3fe4250d647ac893d52d111",
        Path("data/derived/hv2/v1-0-gbdt.model"): "f5f684236d15a3e28b5034dd417ec107ad6d91bc3d2dc74b9184f336c39719bc",
        CHOSEN: "97b8c195b0d0c844b5d7b4c0d108069442165d3adb0ff0a18b5288e098f6f525"}
KEYS = ("model", "model_sha256", "form", "a_hand", "b_hand", "k_centi", "cap")


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def config():
    path = HERE / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    missing = [k for k in KEYS if k not in cfg]
    if missing:
        raise SystemExit(f"tests/n9/config.json missing {missing}; refusing to start")
    return cfg


def main(tag, name, stage, *args):
    exe = WORK / f"{tag}.exe"
    pins = dict(PINS)
    pins[exe] = json.loads((WORK / f"{tag}.build.json").read_text())["exe"]
    meta_cfg = None
    if stage == "hookparity":
        tail = []
    else:
        c = meta_cfg = config()
        pins[Path(f"data/derived/hv2/{c['model']}.model")] = c["model_sha256"]
        head = [c["model"], c["form"], repr(c["a_hand"]), repr(c["b_hand"])]
        if stage == "rows":
            tail = head + list(args)
        elif stage in ("gate", "check"):
            tail = [str(CHOSEN), *head, str(c["k_centi"]), str(c["cap"])]
        elif stage in ("play", "repro", "rvself"):
            tail = [str(CHOSEN), *head, str(c["k_centi"]), str(c["cap"]), *args]
        else:
            raise SystemExit("unknown stage")
    bad = {str(p): digest(p) for p, h in pins.items() if digest(p) != h}
    assert not bad, bad
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{name}.jsonl"
    assert not out.exists(), "new name per run"
    cmd = [sys.executable, "D:/junqi-lab/tools/cpu_lock.py", "--", str(exe), stage, str(B3), *tail]
    t0 = time.time()
    with out.open("xb") as so, (RUNS / f"{name}.err").open("wb") as se:
        rc = subprocess.run(cmd, stdout=so, stderr=se, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    meta = dict(name=name, stage=stage, cmd=cmd[3:], rc=rc, seconds=round(time.time() - t0, 1),
                pins={str(p): h for p, h in pins.items()}, config=meta_cfg)
    (RUNS / f"{name}.run.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(dict(name=name, rc=rc, seconds=meta["seconds"])))
    sys.exit(rc)


if __name__ == "__main__":
    main(*sys.argv[1:])
