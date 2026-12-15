"""One locked block at a time, e.g. python tools/cpu_lock.py -- python -B tests/hv1/run.py train1 generate 0 96."""
import json
import re
import subprocess
import sys
from time import monotonic
from build import WORK, ROOT, HERE, PLAN, digest, check_inputs


def identify_models(entry, args):
    profiles = json.loads((HERE/"profiles.json").read_bytes())
    variants, weights = [], []
    if entry == "arena":
        variants.append(args[2])
        weights.append(args[4])
        if args[0] == "play":
            variants.append(args[6])
            if len(args) == 12:
                weights.append(args[8])
    elif entry == "generate" and len(args) == 7:
        variants, weights = [args[2], args[4]], [args[6]]
    elif entry in ("bench", "late"):
        variants, weights = [args[1]], [args[3]]
    elif entry == "rank_audit":
        weights.extend(args[1:3])
    elif entry in ("controls", "choice_data", "forecast"):
        weights.append(args[1])
    if entry == "package" and args == ["verify"]:
        selection = json.loads((HERE/"final.json").read_bytes())
        for mode in ("double_open", "four_dark"):
            variants.append(selection[mode]["profile"])
            weights.append(selection[mode]["weights"])
    if entry == "controls":
        variants.append("learned")
    for name in variants:
        if name not in ("champ", "belief") and profiles[name]["calibrated_plies"]:
            weights.append(profiles["choice_model"]["model"])
    result = {}
    for name in sorted(set(weights) - {"none"}):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("invalid model name")
        sha = digest(WORK / f"{name}.model")
        if sha != json.loads((WORK/f"{name}.fit.json").read_bytes())["model"]:
            raise ValueError("training artifact mismatch")
        result[name] = sha
    return result


def execute(label, tag, args):
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in (label, tag)):
        raise ValueError("invalid experiment name")
    lib = check_inputs()
    build = WORK / f"{tag}.build.json"
    exe = WORK / f"{tag}.exe"
    meta = json.loads(build.read_bytes())
    if digest(exe) != meta["exe"] or digest(HERE/"plan.json") != meta["inputs"]["tests/hv1/plan.json"]:
        raise ValueError("build drift")
    if "tests/hv1/profiles.json" in meta["inputs"] and (
            digest(HERE/"profiles.json") != meta["inputs"]["tests/hv1/profiles.json"]):
        raise ValueError("search profile drift")
    models = identify_models(meta.get("entry"), args)
    frozen = None
    if args and args[0] == "play" and int(args[-3]) == 2:
        from freeze import authorize
        frozen = authorize(meta, args, models)
    path = WORK / f"{label}.jsonl"
    start = monotonic()
    with path.open("x", encoding="ascii", buffering=1) as log:
        def save(row):
            log.write(json.dumps(row, separators=(",", ":"))+"\n")
        save(dict(schema=PLAN["schema"], seed=PLAN["seed"], program=meta["exe"], build=digest(build),
                  library=lib, tag=tag, args=args, plan=digest(HERE/"plan.json"),
                  models=models, launcher=digest(HERE/"run.py"), freeze=frozen))
        with subprocess.Popen([exe, *args], cwd=ROOT, stdout=subprocess.PIPE, text=True) as p:
            count = 0
            for line in p.stdout:
                row = json.loads(line)
                save(row)
                if count == 0:
                    print(row, flush=True)
                elif count % 8 == 0:
                    print(f"{label} {count} records, {monotonic()-start:.1f}s", flush=True)
                count += 1
            if p.wait() or count == 0:
                raise RuntimeError("native block failed, incomplete ledger retained")
        if models != identify_models(meta.get("entry"), args):
            raise ValueError("model drift during evaluation")
        save(dict(seconds=monotonic()-start, records=count-1, complete=True))
    print(label, count-1, round(monotonic()-start, 3), digest(path), flush=True)


if __name__ == "__main__":
    execute(sys.argv[1], sys.argv[2], sys.argv[3:])
