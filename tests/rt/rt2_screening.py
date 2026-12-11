"""Time fresh and recorded CW divergence points with three continuation lineups."""

import json
from pathlib import Path
import sys
from time import perf_counter

import rt2_followup as follow
from rt2_design import read

rt = follow.rt
WORK = follow.WORK / "screen"
NATIVE = {"t1": rt.STUDENT, "heuristic-3-all": "heuristic-3-all"}


def replace(source, before, after):
    if source.count(before) != 1:
        raise ValueError("native continuation fixture anchor differs")
    return source.replace(before, after)


def native_harness():
    root = follow.probe.ROOT / "tests/rt"
    source = (root / "continuation.cpp").read_text(encoding="utf-8")
    source = replace(source, '#include "match.cpp"', f'#include "{(root / "match.cpp").as_posix()}"')
    first = source.index("  if (state.to_move!=match.focal) {")
    end = source.index("  if (branch && ply<branch->prefix.size()) return branch->prefix[ply];", first)
    source = source[:first] + """  if (state.to_move!=match.focal) {
    if (branch && ply<branch->prefix.size()) return branch->prefix[ply];
    return choose(view,match,history,match.focal_mode,rng);
  }
""" + source[end:]
    source = replace(source, 'const auto teacher=simulation_policy("rt-flag-route-belief",&config);',
                     "const auto teacher=simulation_policy(argv[5]);")
    path = WORK / "continuation_native.cpp"
    if not path.is_file() or path.read_text(encoding="utf-8") != source:
        path.write_text(source, encoding="utf-8")
        rt.build(str(path), WORK / "continuation_native.exe")
    elif not (WORK / "continuation_native.exe").is_file():
        rt.build(str(path), WORK / "continuation_native.exe")
    return path


def recorded_roots(shadow):
    old = rt.records(follow.probe.WORK / "probe-prefix.jsonl")
    recorded = {(seed, focal, root["ply"]): root for (seed, focal, _), row in old.items()
                for root in row["rt"] if root["old"] != root["new"]}
    fresh = follow.changed(shadow)
    for key, root in recorded.items():
        if (root["old"], root["new"]) != (fresh[key]["old"], fresh[key]["new"]):
            raise ValueError("recorded CW divergence does not match the captured prefix")
    return recorded


def run_variant(lineup, sampling, shadow, points, fingerprint, v3_player):
    work = WORK / f"{sampling}-{lineup}"
    work.mkdir(exist_ok=True)
    receipt = work / "run.json"
    fields = ("seed", "focal", "ply", "repeat", "arm")
    result = work / "branch.jsonl"
    count = 2 * follow.REPEATS * len(points)
    if receipt.is_file():
        saved = read(receipt)
        if (saved["fingerprint"] != fingerprint or saved["sha256"] != rt.digest(result) or
                len(follow.indexed(result, fields, fingerprint)) != count):
            raise ValueError("screening evidence differs on resume")
        return saved
    (work / "branches").mkdir(exist_ok=True)
    follow.WORK = rt.WORK = work
    rt.EXE = (WORK.parent / "continuation.exe") if lineup == "v3" else (WORK / "continuation_native.exe")
    follow.Followup = v3_player if lineup == "v3" else native_player(v3_player, lineup)
    keys = [(*key, repeat, arm) for key in sorted(points) for repeat in range(follow.REPEATS)
            for arm in ("old", "new")]
    start = perf_counter()
    follow.run_queue(result, fields, keys, lambda *key: follow.branch_leg(*key, shadow, points), fingerprint)
    summary = dict(lineup=lineup, sampling=sampling, games=count, points=len(points), seconds=perf_counter()-start,
                   sha256=rt.digest(result), fingerprint=fingerprint)
    rt.save(receipt, summary)
    return summary


def native_player(v3_player, lineup):
    class Native(v3_player):
        def __init__(self, seed, focal, mode):
            super().__init__(seed, focal, mode)
            self.command[5] = NATIVE[lineup]
            self.identity["companions"] = lineup

        def start_players(self, stack, init):
            return {}

    return Native


def main():
    source_manifest = follow.WORK / "inputs.json"
    if follow.configure() != read(source_manifest):
        raise ValueError("fresh CW shadow provenance differs")
    source_hash = rt.digest(source_manifest)
    fields = ("seed", "focal")
    shadow = follow.indexed(follow.WORK / "shadow.jsonl", fields, source_hash)
    if len(shadow) != 24 or not (follow.WORK / "shadow-run.json").is_file():
        raise ValueError("complete CW shadow capture required")
    fresh = follow.changed(shadow)
    recorded = recorded_roots(shadow)
    v3_player = follow.Followup
    WORK.mkdir(exist_ok=True)
    rt.WORK = WORK
    native = native_harness()
    manifest = WORK / "inputs.json"
    input_hashes = dict(shadow=rt.digest(WORK.parent / "shadow.jsonl"), original=source_hash,
                        native=rt.digest(native), native_exe=rt.digest(WORK / "continuation_native.exe"),
                        script=rt.digest(Path(__file__)))
    if not manifest.is_file():
        rt.save(manifest, input_hashes)
    elif read(manifest) != input_hashes:
        raise ValueError("screening inputs changed during resume")
    fingerprint = rt.digest(manifest)
    for lineup, sampling in (("v3", "recorded"), ("t1", "fresh"), ("t1", "recorded"),
                             ("heuristic-3-all", "fresh"), ("heuristic-3-all", "recorded")):
        points = fresh if sampling == "fresh" else recorded
        result = run_variant(lineup, sampling, shadow, points, fingerprint, v3_player)
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    sys.exit(main())
