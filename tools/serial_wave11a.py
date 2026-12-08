"""Single-writer Wave 11A research gates, invoked by junqi-serial."""
import json
import os
from pathlib import Path
import subprocess
import time

from serial_wave1_policy import CANDIDATE, REVEAL, RULES, build
from serial_wave2_value_gate import MODEL
from serial_wave2_belief import materialize_prior
from serial_worker import ROOT, read, write_receipt

WORK = ROOT / "build/wave11a"
PROFILES = {"dark": RULES, "reveal": REVEAL}


def native(profile, *args):
    cmd = [WORK / "policy.exe", args[0], PROFILES[profile], *map(str, args[1:])]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:])
    return json.loads(result.stdout)


def boundary():
    build(WORK)
    prior = materialize_prior(WORK)
    result = {k: native(k, "wave11-boundary", CANDIDATE, prior, MODEL) for k in PROFILES}
    assert all(row == dict(enemy=16, partner=16, own_private_public_proxy=16, event_pairs=352)
               for row in result.values())
    write_receipt(WORK / "boundary.json", result)


def run(stage):
    if stage == "boundary":
        boundary()
    elif stage.startswith("regression"):
        from serial_wave4_v5 import isolated_check
        isolated_check(WORK, stage)
    else:
        from wave11_experiment import execute
        execute(stage)


if __name__ == "__main__":
    folder = ROOT / "build/serial" / os.environ["JUNQI_SERIAL_KEY"]
    stage, = [r["stage"] for p in folder.glob("[0-9].json") if (r := read(p))["status"] == "running"]
    run(stage)
    print("JUNQI_RESEARCH inconclusive")
    print("JUNQI_VERDICT accepted")
