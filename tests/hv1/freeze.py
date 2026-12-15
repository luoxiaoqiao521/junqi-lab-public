"""Bind the confirmatory design before a single test game is run."""
from hashlib import sha256
import json
import re
import sys
from build import WORK, HERE, ROOT, PLAN, check_inputs, digest


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    return json.loads(name.read_bytes())


def signature(build):
    ensure(build.get("entry") == "arena", "the match binary must be the arena")
    for path, stored in build["inputs"].items():
        ensure(digest(ROOT/path) == stored, "match source changed after compilation")
    material = json.dumps(build["inputs"], sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(material).hexdigest()


def fingerprint(path):
    value = 0xCBF29CE484222325
    for b in path.read_bytes():
        value = ((value ^ b)*0x100000001B3) & ((1 << 64)-1)
    return str(value)


def entry(profile, model, scale):
    profiles = read(HERE/"profiles.json")
    ensure(profile in profiles and "depth" in profiles[profile], "unknown policy")
    ensure(re.fullmatch(r"[A-Za-z0-9_-]+", model) and 0 <= int(scale) <= 200, "invalid posterior")
    names = [model]
    if profiles[profile]["calibrated_plies"]:
        names.append(profiles["choice_model"]["model"])
    sha = {}
    for name in names:
        digest_value = digest(WORK/f"{name}.model")
        ensure(digest_value == read(WORK/f"{name}.fit.json")["model"], "fit and weights disagree")
        sha[name] = digest_value
    return dict(profile=profile, weights=model, scale=int(scale), models=sha,
                fnv=fingerprint(WORK/f"{model}.model"),
                calibration_fnv="0" if len(names) == 1 else fingerprint(WORK/f"{names[1]}.model"))


def freeze(utc, tag, pairs, block, open_profile, open_model, open_scale, dark_profile, dark_model, dark_scale):
    ensure(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", utc), "UTC timestamp required")
    n, k = int(pairs), int(block)
    ensure(100 <= n <= 2000 and 8 <= k <= 120 and n % k == 0, "invalid schedule")
    meta = read(WORK/f"{tag}.build.json")
    ensure(digest(WORK/f"{tag}.exe") == meta["exe"], "binary mismatch")
    check_inputs()
    result = dict(schema=PLAN["schema"], frozen_utc=utc, base=meta["base"], inputs=signature(meta),
                  plan=digest(HERE/"plan.json"), profiles=digest(HERE/"profiles.json"),
                  scripts={name: digest(HERE/name) for name in ("run.py", "freeze.py", "score.py", "validate.py")},
                  profiles_fnv=fingerprint(HERE/"profiles.json"),
                  split=2, first=0, pairs=n, block=k, cases=36, matched_stride=5, serial_stride=17,
                  replay_start=0, replay_pairs=2, repeat_excluded=True,
                  target_elo=150, per_mode_alpha_ppm=25000, resamples=PLAN["bootstrap"],
                  score_units=[2, 1, 0, 1], test="paired bounded-mean 40-fraction uniform mixture",
                  sensitivity="charge every truncation and every native retry as a loss",
                  double_open=entry(open_profile, open_model, open_scale),
                  four_dark=entry(dark_profile, dark_model, dark_scale))
    output = HERE/"final.json"
    with output.open("x", encoding="ascii", newline="\n") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print("frozen", digest(output), n, "pairs per mode")


def authorize(meta, args, models):
    """Only the frozen candidate and native champion may open split 2."""
    path = HERE/"final.json"
    f = read(path)
    ensure(len(args) == 11 and args[1] in ("0", "1") and args[0] == "play", "unrecognized final run")
    item = f["four_dark" if int(args[1]) else "double_open"]
    ensure(args[2:9] == [item["profile"], str(item["scale"]), item["weights"], "0", "champ", "0", "2"],
           "unregistered final opponent or player")
    start, count = map(int, args[-2:])
    permitted = (count == f["block"] and start % count == 0) or (start == 0 and count == 2)
    ensure(permitted and start >= 0 and start+count <= f["pairs"],
           "outside frozen sample")
    ensure(signature(meta) == f["inputs"] and models == item["models"] and f["split"] == 2 and
           f["plan"] == digest(HERE/"plan.json") and f["profiles"] == digest(HERE/"profiles.json"),
           "final source, model or parameter drift")
    for name, sha in f["scripts"].items():
        ensure(sha == digest(HERE/name), "frozen protocol drift")
    return digest(path)


if __name__ == "__main__":
    freeze(*sys.argv[1:])
