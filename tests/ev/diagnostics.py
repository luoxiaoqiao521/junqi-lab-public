"""Common diagnostic splits for decision changes across evaluator rules."""
from collections import Counter, defaultdict
from statistics import mean

from statistics_ev import pair

AXES = {
    "timing": ("first", "later", "other"),
    "intruder_rank": ("division", "corps", "marshal", "other"),
    "v3_action": ("quiet", "other_capture", "bomb_intruder", "other_hit_intruder"),
    "flag_distance": ("near", "far", "unreachable", "no_flag", "other"),
    "timing_distance": ("first", "later_near", "later_far", "later_unreachable", "later_no_flag", "other"),
}


def levels(change):
    distance = change["flag_distance"]
    if distance >= 0:
        distance_label = "near" if distance <= 2 else "unreachable" if distance == 130 else "far"
    else:
        distance_label = "no_flag" if distance == -1 else "other"
    timing = change["timing"]
    return dict(timing=timing, intruder_rank={9: "division", 10: "corps", 11: "marshal"}.get(change["rank"], "other"),
                v3_action=change["v3_action"], flag_distance=distance_label,
                timing_distance=f"later_{distance_label}" if timing == "later" else timing)


def split_table(rows, mode):
    counts, effects, examples = Counter(), defaultdict(list), {}
    for row in rows:
        sources = row["rotations"] if mode == "whole" else [row]
        roots = {r["ply"]: r for r in row.get("roots", [])}
        for source in sources:
            for change in source["panel"]["changes"]:
                fields = levels(change)
                example = dict(change, seed=row["seed"], rotation=source.get("rotation"),
                               layout=row["layout"], splits=fields)
                examples.setdefault(fields["timing_distance"], example)
                root = roots.get(change["ply"])
                bounds = None
                if root:
                    values = [pair(a, b, root["actor"])[0] for a, b in root["heuristic"]]
                    bounds = [mean(column) for column in zip(*values)]
                for axis, level in fields.items():
                    counts[axis, level] += 1
                    if bounds is not None:
                        effects[axis, level].append(bounds)
    table = {}
    for axis, labels in AXES.items():
        table[axis] = {}
        for label in labels:
            values = effects[axis, label]
            bounds = [mean(column) for column in zip(*values)] if values else None
            table[axis][label] = dict(changed=counts[axis, label], heuristic_identified_pp=bounds)
    return dict(splits=table, positions=[examples[label] for label in AXES["timing_distance"]
                                        if label in examples][:3])
