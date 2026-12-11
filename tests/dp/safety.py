"""Run the fixed-history gates and independently execute the certificates."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from pilot import CONFIG, PROFILES, ROOT, WORK, digest, panel


def launch(profile, seed, mode):
    result = subprocess.run([WORK / "safety.exe", ROOT / "config" / PROFILES[profile], str(seed), CONFIG, mode],
                            cwd=WORK, capture_output=True, timeout=1200)
    if result.returncode:
        reason = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"{profile}/{seed}/{mode}: {reason}")
    return dict(json.loads(result.stdout), profile=profile, mode=mode)


def cli(complete=False):
    engine = ROOT / "build/junqi.exe"
    subprocess.run([engine, "has-policy", "v3-native-proof"], check=True)
    events = 0
    panels = (("dark", 2019127000), ("reveal", 2019127102)) if complete else (("dark", 2019127201),)
    with TemporaryDirectory(prefix="cli-", dir=WORK) as scratch:
        output = Path(scratch)
        args = [ROOT / "config" / PROFILES["dark"], ROOT / "config/observation.json"]
        seed = panels[0][1]
        missing = subprocess.run([engine, "simulate", str(seed), output / "missing.jsonl", *args, "v3-native-proof"],
                                 capture_output=True)
        if missing.returncode == 0 or (output / "missing.jsonl").exists():
            raise ValueError("proof configuration must be required before the output starts")
        for profile,seed in panels:
            obs = "observation-reveal.json" if profile=="reveal" else "observation.json"
            args = [ROOT / "config" / PROFILES[profile], ROOT / "config" / obs]
            paths = []
            for policy in ("v3-native", "v3-native-proof"):
                extra = [CONFIG] if policy.endswith("-proof") else []
                path = output / f"{profile}-{policy}.jsonl"
                subprocess.run([engine, "simulate", str(seed), path, *args, policy, *extra],
                               check=True, capture_output=True)
                paths.append(path)
            baseline, treatment = [path.read_bytes().splitlines()[2:] for path in paths]
            if not complete:
                baseline, treatment = baseline[:32], treatment[:32]
            if len(baseline)<32 or baseline!=treatment:
                raise ValueError(f"CLI fallback changed native event frames for {profile}/{seed}")
            events += len(baseline)
    return dict(cli=True, fallback_events=events, full_games=len(panels) if complete else 0)


def build():
    sys.path.insert(0, str(ROOT / "tests/nb"))
    import build as native
    native.WORK = WORK
    native.build("safety", Path(__file__).with_name("safety.cpp"))


def run(args):
    cfg = json.loads(CONFIG.read_bytes())
    rows = panel(args.baseline, args.probe)
    out = WORK / args.output
    out.mkdir()
    files = [CONFIG, args.baseline, WORK / "safety.exe", Path(__file__), Path(__file__).with_name("safety.cpp"),
             ROOT / "sim/dark_proof.h", ROOT / "build/junqi.exe"]
    files.extend(ROOT / "config" / name for name in PROFILES.values())
    manifest = out / "inputs.json"
    manifest.write_text(json.dumps({path.name: digest(path) for path in files}), encoding="utf-8")
    swaps = [(key, 2019127300 + 100 * i, "swap") for i, key in enumerate(PROFILES)] if not args.probe else []
    jobs = [(row["profile"], row["seed"], "sample") for row in rows] + swaps
    proved = {"sampled_wins": 0, "proofs": 0, "sampled_different_from_truth": 0, "truth_wins": 0}
    isolation = {}
    start = cli()
    log = out / "runs.jsonl"
    with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool, log.open("x", encoding="utf-8") as stream:
        for item in pool.map(lambda job: launch(*job), jobs):
            print(json.dumps(item), file=stream, flush=True)
            if item["mode"] == "sample":
                for key in proved:
                    proved[key] += item[key]
            else:
                isolation[item["profile"]] = item["isolation"]
    summary = dict(**start, **proved, isolation=isolation, sample_games=len(rows), runs_sha256=digest(log),
                   inputs_sha256=digest(manifest))
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))
    if not (proved["proofs"] and proved["sampled_different_from_truth"] and
            proved["sampled_wins"] == 3 * proved["proofs"] == 3 * proved["truth_wins"]):
        raise ValueError("DP safety quota or certificate verification failed")
    if not args.probe and isolation != {key: 16 for key in PROFILES}:
        raise ValueError("DP fixed-history policy gate failed")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output")
    parser.add_argument("--cli-only", action="store_true")
    parser.add_argument("--probe", type=int, default=0)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    if args.cli_only:
        print(json.dumps(cli(complete=True)))
        return
    if not args.baseline or not args.output:
        parser.error("--baseline and --output are required for the safety run")
    if args.build:
        build()
    run(args)


if __name__ == "__main__":
    main()
