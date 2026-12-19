"""Flywheel r1 runner: one arena call under tools/cpu_lock.py with a hidden console; inputs hash-pinned,
experiment values only from tests/fw1/config.json (a missing value refuses to start).

  python tests/fw1/run.py <tag> <name> parity
  python tests/fw1/run.py <tag> <name> xcheck
  python tests/fw1/run.py <tag> <name> self <begin> <count>
  python tests/fw1/run.py <tag> <name> extract <out.f32> <spec>...      spec = hv2:j0:14400:17906 | fw1:j1:20000:30000
Run from the worktree root (data junction). Outputs: D:/junqi-lab/build/fw1/runs/<name>.jsonl/.err/.run.json.
"""
from hashlib import sha256
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path("D:/junqi-lab/build/fw1")
RUNS = WORK / "runs"
B3 = Path("data/derived/hv3/b3-1.bin")
NET = Path("D:/junqi-lab/build/b7/runs/mixadj/net.bin")
CHOSEN = Path("build/b5/chosen.txt")
H7 = Path("D:/junqi-lab/build/c1w/runs/h7.jsonl")
PINS = {B3: "584ea1cecbc42664d2b7f8b62391bf62aaed998a9c5d6e14002c72d8730771d9",
        NET: "f2724a527b986365e3e5c403f1b37d78e06b41bba549ab98ceceb0e42af3048e",
        Path("data/derived/hv2/c1w-s1.model"): "9687657e0762fbb802eaf119f16ffc0ab71a2f996f029b7dbd257236f8eee313"}
CHOSEN_SHA = "6afcd285dd4a96e3dcc2b7f1802967b6efa9baa3b686bc8aebd8b3775bee433a"
SELF_KEYS = ("split", "dir", "delta_centi", "explore_milli", "explore_moves", "mix_milli", "seed")


def digest(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def config():
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))["self"]
    missing = [k for k in SELF_KEYS if k not in cfg]
    if missing:
        raise SystemExit(f"config.json self: missing {missing}; refusing to start")
    return cfg


EXT_KEYS = {"e4": ("hold_ply",), "e5": ("bomb_adjacent_centi", "bomb_toward_centi", "toward_radius", "layout_seed"),
            "e6": ("probe_centi", "big_min_rank")}


def ext_config():
    cfg = json.loads((HERE.parent / "ext/config.json").read_text(encoding="utf-8"))
    missing = [f"{g}.{k}" for g, ks in EXT_KEYS.items() for k in ks if k not in cfg.get(g, {})]
    if missing:
        raise SystemExit(f"tests/ext/config.json: missing {missing}; refusing to start")
    return cfg


LEAGUE_KEYS = ("holder_milli", "bait_milli", "base_milli", "current_milli", "self_milli", "delta_centi", "explore_milli", "explore_moves")


def league_config():
    cfg = json.loads((HERE.parent / "ext/league.json").read_text(encoding="utf-8"))
    missing = [k for k in LEAGUE_KEYS if k not in cfg]
    if missing:
        raise SystemExit(f"tests/ext/league.json: missing {missing}; refusing to start")
    return cfg


def main(tag, name, stage, *args):
    exe = WORK / f"{tag}.exe"
    pins = dict(PINS)
    pins[exe] = json.loads((WORK / f"{tag}.build.json").read_text())["exe"]
    chosen = Path("D:/junqi-lab") / CHOSEN
    pins[chosen] = CHOSEN_SHA
    bad = {str(p): digest(p) for p, h in pins.items() if digest(p) != h}
    assert not bad, bad
    if stage in ("yard", "extiso", "league"):
        ext_config()
    if stage == "league":
        league_config()
    if stage == "parity":
        tail = [str(chosen), str(H7)]
    elif stage in ("flagoracle", "flagdebug", "kplay", "bomboracle", "bombarm", "principle", "bombcap", "pac", "yard", "league"):
        tail = [str(chosen), *args]
    elif stage in ("xcheck", "extiso"):
        tail = []
    elif stage == "self":
        c = config()
        begin, count = args
        tail = [str(chosen), str(c["split"]), begin, count, c["dir"], *(str(c[k]) for k in SELF_KEYS[2:])]
    elif stage in ("extract", "belief", "drops", "bombrows", "bombinject", "pacgate", "events", "cands"):
        tail = list(args)
    else:
        raise SystemExit("unknown stage")
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{name}.jsonl"
    assert not out.exists(), "new name per run"
    cmd = [sys.executable, "D:/junqi-lab/tools/cpu_lock.py", "--", str(exe), stage, str(B3), str(NET), *tail]
    t0 = time.time()
    with out.open("xb") as so, (RUNS / f"{name}.err").open("wb") as se:
        rc = subprocess.run(cmd, stdout=so, stderr=se, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    meta = dict(name=name, stage=stage, cmd=cmd[3:], rc=rc, seconds=round(time.time() - t0, 1),
                pins={str(p): h for p, h in pins.items()})
    if stage == "self":
        meta["config"] = config()
    if stage in ("yard", "extiso", "league"):
        meta["ext_config"] = digest(HERE.parent / "ext/config.json")
    if stage == "league":
        meta["league_config"] = digest(HERE.parent / "ext/league.json")
    (RUNS / f"{name}.run.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(dict(name=name, rc=rc, seconds=meta["seconds"])))
    sys.exit(rc)


if __name__ == "__main__":
    main(*sys.argv[1:])
