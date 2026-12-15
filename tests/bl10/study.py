"""Local diagnostics. Only aggregated statistics may leave the worktree."""
import ctypes as ct
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "data/derived/bl10"
os.chdir(ROOT)
sys.path[:0] = [str(ROOT / name) for name in ("tests/do1/screen", "tests/bd2", "tests/bd1", "tests/rv2")]
from runner import common, compiler_env, CORE, FLAGS, require, digest, source_hash
from packages import PINS, WEIGHTS, SHA

PLAN = json.loads((HERE / "plan.json").read_bytes())
DO1 = json.loads((ROOT / "tests/do1/screen/evidence.json").read_bytes())
ARMS = ["practice", "B"]
threading.stack_size(16*1024*1024)


def config():
    meta = common()
    require(PLAN["schema"] == "BL10-1" and PLAN["pilot"] == 20 and PLAN["cap"] == PLAN["probe"] == 100
            and PLAN["elo"] == meta["elo"] and PLAN["alpha_pct"] == PLAN["beta_pct"] == 5
            and list(PLAN["seeds"]) == ARMS and PLAN["seeds"]["practice"] >= 73180001
            and PLAN["seeds"]["B"] - PLAN["seeds"]["practice"] >= 20000, "BL10 design")
    require(0 < PLAN["prior_pct"] < 100 and PLAN["stride_if_over_1200s"] >= 1 and PLAN["threads"] >= 2
            and PLAN["draws"] == 2000 and PLAN["bootstrap_seed"] > 0 and PLAN["sample_seed"] > 0, "ledger design")
    require(digest(WEIGHTS) == SHA and all(source_hash([ROOT / "tests/bd3" / name]) == sha
            for name, sha in PINS.items()), "BD3 drift")
    files = [ROOT/"tests/do1/screen"/s for s in ("match.cpp","learned.h","checks.h",
                                                "series.py","runner.py","packages.py")]
    require(source_hash(files) == DO1["BL"]["header"]["driver"], "DO1 driver")
    meta.update(plan=PLAN, weights=SHA, driver=source_hash(files), schema=PLAN["schema"])
    return meta


def build(name):
    OUT.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    native = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    dll = OUT / (name+".dll")
    require(driver and native and OUT.resolve() == OUT, "compiler and local output required")
    subprocess.run([driver, *FLAGS, "/MP4", "/O2", "/MT", "/LD", "/DDO1_BD3_WEIGHTS",
                    "/I"+str(ROOT/"core"), "/I"+str(ROOT/"tests/bd3"), "/I"+str(WEIGHTS.parent),
                    HERE/(name+".cpp"), *CORE, *native, ROOT/"tests/c3_layout_native.cpp",
                    f"/Fe:{dll}"], cwd=OUT, env=env, check=True, timeout=180)
    return dll


def screen(dll):
    call = ct.CDLL(str(dll)).bl_screen
    call.argtypes = [ct.c_int]*3
    call.restype = ct.c_char_p

    def game(indices):
        reply = call(*indices)
        require(reply, "screen failed")
        return json.loads(reply)
    return game


def store(name, value):
    dest = OUT/(name+".json")
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, allow_nan=False, sort_keys=True)+"\n", encoding="utf8")
    tmp.replace(dest)


def read(name):
    return json.loads((OUT/(name+".json")).read_bytes())


def stamp():
    return source_hash([HERE/s for s in ("screen.cpp", "diagnostic.h", "plan.json")])


def probe():
    meta = config()
    dll = build("screen")
    with ThreadPoolExecutor(1) as pool:
        p = pool.submit(screen(dll), (-1, 0, 0)).result()
    require(p["decisions"] == PLAN["probe"] and p["rules"] == meta["rule"] and
            all(p[k] == meta[k] for k in ("observation", "prior")), "probe mismatch")
    p.update(source=stamp(), dll=digest(dll), config=meta)
    p["D1_roots"] = sum(v["stats"]["d1"]["n"] for v in DO1.values()) + DO1["BL"]["stats"]["gate"]["n"]
    p["engine_seconds_serial"] = p["ms"]*p["D1_roots"]/p["decisions"]/1000
    p["stride"] = PLAN["stride_if_over_1200s"] if p["engine_seconds_serial"] > 1200 else 1
    store("probe", p)
    print(json.dumps({k:v for k,v in p.items() if k!="config"}), flush=True)


if __name__ == "__main__":
    probe()
