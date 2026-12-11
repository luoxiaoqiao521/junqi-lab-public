"""Calculate overall and tagged layout-block estimates for divergence trials."""

from collections import Counter, defaultdict
from random import Random
from statistics import mean

import rt2_followup as follow
from rt2_design import read
from rt2_variant_harness import WORK, rt
from c2_paired_evidence import labels


def boot(rows, seeds, alpha, ratio):
    numbers = {seed: [0., 0., 0.] for seed in seeds}
    for seed, low, high, weight in rows:
        values = numbers[seed]
        values[0] += weight * low
        values[1] += weight * high
        values[2] += weight
    nonempty = sum(row[2]>0 for row in numbers.values())
    if not seeds or (ratio and not nonempty):
        return dict(interval=None, mean=None, layouts=len(seeds), supporting_layouts=nonempty, observations=0)
    def estimate(sample):
        lo, hi, weight = map(sum, zip(*sample, strict=True))
        den = weight if ratio else len(sample) * 4
        return (lo/den, hi/den) if den else None
    pair = estimate(list(numbers.values()))
    interval = None
    if len(seeds)>=2 and (not ratio or nonempty>=2):
        rng = Random(787003)
        draws = [estimate(rng.choices(list(numbers.values()), k=len(seeds))) for _ in range(6000)]
        ends = [row for row in draws if row is not None]
        lows, highs = map(sorted, zip(*ends, strict=True))
        cut = int(len(lows)*alpha/2)
        interval = [lows[cut], highs[-cut-1]]
    return dict(interval=interval, mean=mean(pair), bounds=pair,
                layouts=len(seeds), supporting_layouts=nonempty, observations=sum(row[2] for row in numbers.values()))


def score_tags(group, points, pairs):
    for key, root in points.items():
        seed, _, ply = key
        old_kind, new_kind = root["old_type"], root["new_type"]
        phase_start = ply//50*50
        tags = ("overall", f"old_move/{old_kind}", f"new_move/{new_kind}", f"move_pair/{old_kind}->{new_kind}",
                f"phase/{phase_start}-{phase_start+49}")
        for repeat in range(follow.REPEATS):
            old, new = (pairs[*key, repeat, arm] for arm in ("old", "new"))
            _, low_a, high_a = labels(old)
            _, low_b, high_b = labels(new)
            row = (seed, low_b-high_a, high_b-low_a, 1/follow.REPEATS)
            for tag in tags:
                group[tag].append(row)
            group[f"post_settlement_reply/{old['reply']}->{new['reply']}"].append(row)
            group[f"post_settlement_reply/old/{old['reply']}"].append(row)
            group[f"post_settlement_reply/new/{new['reply']}"].append(row)


def trial_data(names):
    all_seeds, all_roots, continuations = [], [], 0
    rows = defaultdict(list)
    source_hashes = {}
    time = 0
    for name in names:
        directory = WORK / name
        header, timing = read(directory / "inputs.json"), read(directory / "timing.json")
        fingerprint = rt.digest(directory / "inputs.json")
        if timing["fingerprint"] != fingerprint:
            raise ValueError("variant timing provenance differs")
        fields = ("seed", "focal")
        dial = header["seeds"][:timing["layouts"]]
        all_seeds.extend(dial)
        shadow = {key: row for key, row in follow.indexed(directory / "shadow.jsonl", fields, fingerprint).items()
                  if key[0] in dial}
        if len(shadow)!=len(dial)*4:
            raise ValueError("incomplete variant layout block")
        for seed in dial:
            rows_in_block = [shadow[seed, focal] for focal in range(4)]
            if len({(row["opening"], row["first"]) for row in rows_in_block}) != 1:
                raise ValueError("variant layout fingerprint differs across seat rotations")
            desks = Counter(row["companions"] for row in rows_in_block)
            expected = {"t1": 2, "heuristic-3-all": 2} if header["lineup"]=="mixed" else {"v3": 4}
            if desks != expected:
                raise ValueError("variant continuation lineup placement differs")
        points = follow.changed(shadow)
        if timing["layouts"] and not dial:
            raise ValueError("recorded time-box lacks its layouts")
        paired_path = directory / "branch.jsonl"
        pairs = {key: row for key, row in follow.indexed(
            paired_path, ("seed", "focal", "ply", "repeat", "arm"), fingerprint).items() if key[0] in dial}
        if len(pairs)!=len(points)*follow.REPEATS*2:
            raise ValueError("incomplete continuation pairs")
        score_tags(rows, points, pairs)
        continuations += len(pairs)
        all_roots.extend(root for all_game in shadow.values() for root in all_game["rt"])
        source_hashes[name] = fingerprint
        time += timing["seconds"]
    if len(set(all_seeds))!=len(all_seeds):
        raise ValueError("variant trial pools overlap")
    return all_seeds, all_roots, rows, continuations, time, source_hashes


def summarize(names, alpha):
    seeds, roots, tags, continuations, seconds, hashes = trial_data(names)
    primary = boot(tags["overall"], seeds, alpha, ratio=False)
    for stage in range(0, 400, 50):
        tags.setdefault(f"phase/{stage}-{stage+49}", [])
    for branch in ("old", "new"):
        for move in ("hidden_contact", "known_capture", "flag_related", "quiet"):
            tags.setdefault(f"{branch}_move/{move}", [])
        for reply in ("enemy_next", "partner", "enemy_previous", "focal_later", "no_reply"):
            tags.setdefault(f"post_settlement_reply/{branch}/{reply}", [])
    tag_metrics = {tag: boot(rows, seeds, alpha, ratio=True) for tag, rows in sorted(tags.items())}
    changed = sum(root["old"]!=root["new"] for root in roots)
    no_world = sum(root["empty"] for root in roots)
    return dict(estimate_per_game=primary, estimate_per_move=tag_metrics.get("overall"), tags=tag_metrics,
                roots=len(roots), changed=changed, empty=no_world, layouts=len(seeds), continuations=continuations,
                alpha=alpha, inputs=hashes, seconds=seconds, seeds=seeds,
                switch_rate=changed/len(roots) if roots else None,
                mean_decision_seconds=mean(root["ns"] for root in roots)*1e-9 if roots else None)
