"""Compare production CLI simulations against the baseline and native FX harness."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

from run import BASE, ENGINE, ROOT, WORK, append, config, digest, rows


PROOF = ROOT / "config/dp-practice.json"
BASE_OBSERVATION = ROOT / "config/observation.json"
DARK = ROOT / "config/observation-reveal.json"
DARK_RULES = ROOT / "config/ruleset-selfplay-reveal-cw.json"


def play(engine, mode, seed, path, rules, observation):
    subprocess.run([engine, mode, str(seed), path, rules, observation, "v3-native-proof", PROOF],
                   check=True, cwd=ROOT, stdout=subprocess.DEVNULL, timeout=540)
    header, *frames = rows(path)
    assert header["policy"] == "v3-native-proof" and frames[-1]["result"] in (1, 2, 3, 4)
    return frames


def dark(seed, directory):
    left, right = (directory / f"dark-{seed}-{tag}.jsonl" for tag in ("base", "candidate"))
    before = play(BASE, "simulate", seed, left, DARK_RULES, DARK)
    after = play(ENGINE, "simulate", seed, right, DARK_RULES, DARK)
    assert before == after and digest(left) == digest(right), f"FX four-dark changed for seed {seed}"
    return dict(seed=seed, plies=len(after)-1, before_sha256=digest(left), after_sha256=digest(right))


def smoke(cfg, directory):
    game, = rows(WORK / "smoke.jsonl")
    seed = game["seed"]
    path = directory / f"full-{seed}.jsonl"
    frames = play(ENGINE, "simulate-full", seed, path, ROOT / cfg["rules"], BASE_OBSERVATION)
    moves = [(r["actor"], *r["proof"]["new"]) for r in game["roots"]]
    assert moves == [tuple(f["event"][:3]) for f in frames[1:]]
    assert game["end"][:2] == [frames[-1]["result"], len(moves)]
    assert any(r["old"] != r["proof"]["new"] for r in game["roots"]), "FX smoke never changed a move"
    assert all(all(view == f["truth"] for view in f["views"]) for f in frames)
    return dict(seed=seed, plies=len(moves), sha256=digest(path),
                changed=sum(r["old"] != r["proof"]["new"] for r in game["roots"]),
                actors=sorted({f["event"][0] for f in frames[1:]}),
                after_elimination=sum(any(f["out"]) for f in frames[:-1]),
                collisions=sum(f["event"][3] != 0 for f in frames[1:]))


def main():
    import sys

    cfg = config()
    stage = sys.argv[1]
    assert stage in ("dark", "smoke")
    directory = WORK / "cli"
    directory.mkdir(exist_ok=True)
    path = WORK / f"cli-{stage}.jsonl"
    assert not path.exists(), f"{path.name} already exists"
    hashes = {p.relative_to(ROOT).as_posix(): digest(p)
              for p in (BASE, ENGINE, PROOF, BASE_OBSERVATION, DARK, DARK_RULES)}
    if stage == "dark":
        first = cfg["dark_first_seed"]
        with ThreadPoolExecutor(max_workers=cfg["lanes"]) as pool:
            for row in pool.map(lambda seed: dark(seed, directory), range(first, first+cfg["dark_games"])):
                append(path, dict(row, fingerprints=hashes))
        print(f"PASS FX four-dark byte parity {cfg['dark_games']} games")
    else:
        row = dict(smoke(cfg, directory), fingerprints=hashes)
        append(path, row)
        print(f"PASS FX full CLI {row['plies']} moves, {row['changed']} overrides")


if __name__ == "__main__":
    main()
